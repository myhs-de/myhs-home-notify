// One page for all settings. Every read and save goes through the integration's options flow.
const OUTPUTS = ["topic_phone", "topic_speak", "topic_light"];
const ICONS = ["mdi:cellphone", "mdi:volume-high", "mdi:lightbulb"];
const DEVICES = ["output", "home", "selection", "quiet"];

const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

// ha-form and its pickers are only loaded once a settings page of Home Assistant needs them.
async function loadForm() {
  if (customElements.get("ha-form") && customElements.get("ha-selector")) return;
  await customElements.whenDefined("partial-panel-resolver");
  const resolver = document.createElement("partial-panel-resolver");
  resolver.hass = { panels: [{ url_path: "tmp", component_name: "config" }] };
  resolver._updateRoutes();
  await resolver.routerOptions.routes.tmp.load();
  await customElements.whenDefined("ha-panel-config");
  await document.createElement("ha-panel-config").routerOptions.routes.automation.load();
}

class HomeNotifyPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    this.shadowRoot?.querySelectorAll("ha-form").forEach((form) => (form.hass = hass));
    this._start();
  }

  set panel(panel) {
    this._config = panel.config;
    this._start();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  async _start() {
    if (this._started || !this._hass || !this._config) return;
    this._started = true;
    this.attachShadow({ mode: "open" });
    this._menu = el("ha-menu-button", { hass: this._hass, narrow: this._narrow });
    this._body = el("div", { className: "body" }, "Lädt …");
    this.shadowRoot.append(el("style", { textContent: STYLE }),
      el("div", { className: "bar" }, this._menu, el("span", {}, "Home Notify")), this._body);
    try {
      await loadForm();
      const texts = await this._hass.callWS({ type: "frontend/get_translations", language: this._hass.language,
        category: "options", integration: "home_notify" });
      this._texts = texts.resources;
      const entries = await this._hass.callWS({ type: "config_entries/get", domain: "home_notify" });
      if (!entries.length) {
        this._body.textContent = "Noch nicht eingerichtet: Einstellungen → Geräte & Dienste → Integration hinzufügen.";
        return;
      }
      this._entries = entries;
      this._entry = entries[0].entry_id;
      await this._render();
    } catch (error) {
      this._body.textContent = "Die Seite konnte nicht geladen werden: " + (error.message || error.body?.message || error);
    }
  }

  t(key, fallback = "") {
    return this._texts[`component.home_notify.options.${key}`] || fallback;
  }

  // Open the options flow on one step. The caller submits or closes it.
  async _open(step) {
    let result = await this._hass.callApi("POST", "config/config_entries/options/flow", { handler: this._entry });
    for (const next of this._config.paths[step]) {
      result = await this._submit(result.flow_id, { next_step_id: next });
    }
    return result;
  }

  _submit(flow, data) {
    return this._hass.callApi("POST", `config/config_entries/options/flow/${flow}`, data);
  }

  _close(flow) {
    return this._hass.callApi("DELETE", `config/config_entries/options/flow/${flow}`).catch(() => {});
  }

  _values(schema) {
    const data = {};
    for (const field of schema) {
      const value = field.description?.suggested_value ?? field.default;
      if (value !== undefined && value !== null) data[field.name] = value;
    }
    return data;
  }

  _errors(step, errors) {
    return Object.values(errors || {}).map((code) => this.t("error." + code, code)).join(" ");
  }

  async _render() {
    const body = el("div");
    if (this._entries.length > 1) {
      const select = el("select", { onchange: async () => { this._entry = select.value; await this._render(); } },
        ...this._entries.map((e) => el("option", { value: e.entry_id, textContent: e.title })));
      select.value = this._entry;
      body.append(el("div", { className: "card" }, el("h2", {}, "Person"), select));
    }
    body.append(el("h1", {}, "1. Meine Geräte"));
    for (const step of DEVICES.slice(0, 3)) body.append(await this._form(step));
    body.append(el("h1", {}, "2. Meldungen"), await this._topics(), await this._form("quiet"));
    body.append(el("h1", {}, "3. Ausprobieren"), await this._test());
    body.append(el("h1", {}, "Erweitert"), this._advanced());
    this._body.replaceChildren(body);
  }

  // One card with the fields of a step and a save button.
  async _form(step) {
    const card = el("div", { className: "card" });
    const fill = async (note = "") => {
      const result = await this._open(step);
      await this._close(result.flow_id);
      let data = this._values(result.data_schema);
      const status = el("span", { className: "status", textContent: note });
      const form = el("ha-form", { hass: this._hass, schema: result.data_schema, data,
        computeLabel: (field) => this.t(`step.${step}.data.${field.name}`, field.name),
        computeHelper: (field) => this.t(`step.${step}.data_description.${field.name}`) });
      form.addEventListener("value-changed", (event) => {
        data = event.detail.value;
        form.data = data;
        status.textContent = "Noch nicht gespeichert";
      });
      const save = el("button", { textContent: "Speichern", onclick: async () => {
        save.disabled = true;
        try {
          const flow = await this._open(step);
          const input = Object.fromEntries(Object.entries(data).filter(([, v]) => v !== "" && v !== null && v !== undefined));
          const answer = await this._submit(flow.flow_id, input);
          if (answer.type === "create_entry") return await fill("Gespeichert");
          status.textContent = this._errors(step, answer.errors);
          await this._close(flow.flow_id);
        } catch (error) {
          status.textContent = "Nicht gespeichert: " + (error.body?.message || error.message || error);
        }
        save.disabled = false;
      } });
      const description = this.t(`step.${step}.description`);
      card.replaceChildren(el("h2", {}, this.t(`step.${step}.title`, step)),
        ...(description ? [el("p", {}, description)] : []), form,
        el("div", { className: "row" }, status, save));
    };
    await fill();
    return card;
  }

  // Nine topics with three switches each; a tap saves.
  async _topics() {
    const note = el("p", { className: "status", textContent: "" });
    note.setAttribute("aria-live", "polite");
    const table = el("div", { className: "card" },
      el("div", { className: "grid head" }, el("span"), el("span", {}, "Handy"), el("span", {}, "Ansage"), el("span", {}, "Licht")));
    for (const step of this._config.topics) {
      const first = await this._open(step);
      await this._close(first.flow_id);
      let values = this._values(first.data_schema);
      const buttons = OUTPUTS.map((name, i) => {
        const button = el("button", { className: "switch" }, el("ha-icon", { icon: ICONS[i] }));
        const show = () => button.setAttribute("aria-pressed", String(!!values[name]));
        button.setAttribute("aria-label", `${this.t(`step.${step}.title`)}: ${this.t(`step.${step}.data.${name}`)}`);
        button.title = this.t(`step.${step}.data.${name}`);
        show();
        button.onclick = async () => {
          if (this._busy) return;
          this._busy = true;
          try {
            const flow = await this._open(step);
            const wanted = { ...this._values(flow.data_schema), [name]: !values[name] };
            const answer = await this._submit(flow.flow_id, wanted);
            if (answer.type === "create_entry") {
              values = wanted;
              show();
              note.textContent = "Gespeichert";
            } else {
              note.textContent = this._errors(step, answer.errors);
              await this._close(flow.flow_id);
            }
          } catch (error) {
            note.textContent = "Nicht gespeichert: " + (error.body?.message || error.message || error);
          }
          this._busy = false;
        };
        return button;
      });
      table.append(el("div", { className: "grid" }, el("span", {}, this.t(`step.${step}.title`, step)), ...buttons));
    }
    table.append(note);
    return table;
  }

  async _test() {
    const result = await this._open("test");
    await this._close(result.flow_id);
    let data = this._values(result.data_schema);
    const report = el("div", { className: "report" });
    const form = el("ha-form", { hass: this._hass, schema: result.data_schema, data,
      computeLabel: () => this.t("step.test.data.kind", "Beispiel") });
    form.addEventListener("value-changed", (event) => { data = event.detail.value; form.data = data; });
    const run = async (step, input) => {
      const flow = await this._open(step);
      const answer = input ? await this._submit(flow.flow_id, input) : flow;
      await this._close(flow.flow_id);
      const text = answer.description_placeholders;
      report.textContent = !text ? "Home Notify startet gerade neu, bitte gleich noch einmal tippen."
        : (text.report || `${text.monitored}\n\nAusgeblendet (${text.hidden_count})\n\n${text.hidden}`).replace(/\*\*/g, "");
    };
    return el("div", { className: "card" }, form, el("div", { className: "row" },
      el("button", { className: "plain", textContent: "Was wird überwacht?", onclick: () => run("preview") }),
      el("button", { textContent: "Test senden", onclick: () => run("test", data) })), report);
  }

  _advanced() {
    const holder = el("div");
    const chips = el("div", { className: "chips" });
    for (const step of this._config.advanced) {
      const chip = el("button", { className: "plain", textContent: this.t(`step.${step}.title`, step), onclick: async () => {
        chips.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === chip)));
        holder.replaceChildren(await this._form(step));
      } });
      chips.append(chip);
    }
    return el("div", {}, chips, holder);
  }
}

const STYLE = `
:host { display: block; background: var(--primary-background-color); color: var(--primary-text-color); min-height: 100vh; }
.bar { display: flex; align-items: center; gap: 12px; height: 56px; padding: 0 8px; font-size: 20px;
  background: var(--app-header-background-color); color: var(--app-header-text-color); position: sticky; top: 0; z-index: 2; }
.body { max-width: 640px; margin: 0 auto; padding: 12px 12px 48px; white-space: normal; }
h1 { font-size: 20px; margin: 24px 4px 8px; }
h2 { font-size: 16px; margin: 0 0 12px; }
.card { background: var(--card-background-color); border-radius: 12px; border: 1px solid var(--divider-color);
  padding: 16px; margin-bottom: 12px; }
.row { display: flex; justify-content: flex-end; align-items: center; gap: 12px; margin-top: 12px; flex-wrap: wrap; }
.status { color: var(--secondary-text-color); font-size: 14px; margin-right: auto; }
button { font: inherit; min-height: 40px; padding: 0 16px; border-radius: 20px; border: 0; cursor: pointer;
  background: var(--primary-color); color: var(--text-primary-color, #fff); }
button.plain, button.switch { background: var(--secondary-background-color); color: var(--primary-text-color); }
button.switch { padding: 0; color: var(--disabled-text-color); }
button[aria-pressed="true"] { background: var(--primary-color); color: var(--text-primary-color, #fff); }
.grid { display: grid; grid-template-columns: minmax(0, 1fr) 56px 56px 56px; gap: 6px; align-items: center;
  padding: 6px 0; border-top: 1px solid var(--divider-color); }
.grid.head { border-top: 0; text-align: center; font-size: 12px; color: var(--secondary-text-color); }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.report { white-space: pre-wrap; margin-top: 12px; font-size: 14px; }
select { font: inherit; padding: 8px; width: 100%; }
`;

customElements.define("home-notify-panel", HomeNotifyPanel);
