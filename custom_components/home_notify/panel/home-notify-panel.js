// The sidebar uses the same validated Home Assistant options flows as Configure.
const OUTPUTS = ["topic_phone", "topic_speak", "topic_light"];
const ICONS = ["mdi:cellphone", "mdi:volume-high", "mdi:lightbulb"];
const NAV = [
  ["devices", "mdi:devices", "1. Geräte"], ["topics", "mdi:bell-cog-outline", "2. Meldungen"],
  ["test", "mdi:play-circle-outline", "3. Testen"], ["advanced", "mdi:tune-variant", "4. Einstellungen"],
];
const TOPIC_GROUPS = {
  daily: ["mdi:weather-sunset", "Tagesablauf & Erinnerungen"],
  safety: ["mdi:shield-alert-outline", "Sicherheit & Klingel"],
  home: ["mdi:home-thermometer-outline", "Fenster, Türen & Raumklima"],
  devices: ["mdi:power-plug-outline", "Geräte, Energie & Garten"],
  maintenance: ["mdi:wrench-outline", "Technik & Wartung"],
};
const SETTINGS_GROUPS = {
  daily: ["mdi:weather-sunset", "Tagesablauf", "Morgen, Gute Nacht, Müll und Fahrzeuge"],
  audio: ["mdi:volume-high", "Ansagen & Töne", "Stimmen, eigene Audiodateien und Texte"],
  lighting: ["mdi:lightbulb-outline", "Lichtsignale", "Dauer, Fensterlicht und Wiederherstellung"],
  home: ["mdi:home-thermometer-outline", "Haus & Umgebung", "Lüften, Wetter, Geräte und Energie"],
  maintenance: ["mdi:cog-outline", "Weitere Einstellungen", "Technik, Benachrichtigungen, Bilder und Filter"],
};

const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const icon = (name) => el("ha-icon", { icon: name });
const errorText = (error) => error?.body?.message || error?.message || String(error);
const changePage = "Du hast noch nicht gespeicherte Änderungen. Möchtest du sie verwerfen?";

// The native selectors are loaded when HA's settings page is first accessed.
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

  set panel(panel) { this._config = panel.config; this._start(); }
  set narrow(narrow) { this._narrow = narrow; if (this._menu) this._menu.narrow = narrow; }

  async _start() {
    if (this._started || !this._hass || !this._config) return;
    this._started = true;
    this._view = "topics";
    this._dirty = new Set();
    this.attachShadow({ mode: "open" });
    this._menu = el("ha-menu-button", { hass: this._hass, narrow: this._narrow });
    this._body = el("main", { className: "body" }, "Lädt …");
    this._nav = el("nav", { className: "nav" });
    this._nav.setAttribute("aria-label", "Adaptive Notification Bereiche");
    this.shadowRoot.append(el("style", { textContent: STYLE }),
      el("header", { className: "bar" }, this._menu, el("span", { className: "brand" }, "Adaptive Notification")),
      this._nav, this._body);
    try {
      await loadForm();
      const translations = await this._hass.callWS({ type: "frontend/get_translations", language: this._hass.language,
        category: "options", integration: "home_notify" });
      this._texts = translations.resources;
      this._entries = await this._hass.callWS({ type: "config_entries/get", domain: "home_notify" });
      if (!this._entries.length) {
        this._body.textContent = "Noch nicht eingerichtet: Einstellungen → Geräte & Dienste → Integration hinzufügen.";
        return;
      }
      this._entry = this._entries[0].entry_id;
      await this._render();
    } catch (error) {
      this._body.textContent = "Die Seite konnte nicht geladen werden: " + errorText(error);
    }
  }

  t(key, fallback = "") { return this._texts[`component.home_notify.options.${key}`] || fallback; }
  title(step) { return this.t(`step.${step}.title`, step); }

  async _open(step) {
    let result = await this._hass.callApi("POST", "config/config_entries/options/flow", { handler: this._entry });
    for (const next of this._config.paths[step]) {
      result = await this._submit(result.flow_id, { next_step_id: next });
    }
    return result;
  }

  _submit(flow, data) { return this._hass.callApi("POST", `config/config_entries/options/flow/${flow}`, data); }
  _close(flow) { return this._hass.callApi("DELETE", `config/config_entries/options/flow/${flow}`).catch(() => {}); }
  _values(schema) {
    const data = {};
    for (const field of schema) {
      const value = field.description?.suggested_value ?? field.default;
      if (value !== undefined && value !== null) data[field.name] = value;
    }
    return data;
  }
  _errors(errors) { return Object.values(errors || {}).map((code) => this.t("error." + code, code)).join(" ") || "Bitte Eingaben prüfen."; }

  async _navigate(view, page = null) {
    if (this._view === view && !page) return;
    if (this._dirty.size && !window.confirm(changePage)) return;
    this._dirty.clear();
    this._view = view;
    this._targetPage = page;
    await this._render();
  }

  // The main navigation is short and stays visible; each page loads only its own forms.
  async _render() {
    const generation = (this._generation || 0) + 1;
    this._generation = generation;
    this._nav.replaceChildren(...NAV.map(([view, symbol, label]) => {
      const b = el("button", { className: "nav-button", onclick: () => this._navigate(view) }, icon(symbol), el("span", {}, label));
      b.setAttribute("aria-current", this._view === view ? "page" : "false");
      return b;
    }));
    const body = el("div", { className: "view" });
    this._body.replaceChildren(body);
    if (this._entries.length > 1) {
      const select = el("select", {}, ...this._entries.map(e => el("option", { value: e.entry_id, textContent: e.title })));
      select.value = this._entry;
      select.onchange = async () => {
        if (this._dirty.size && !window.confirm(changePage)) { select.value = this._entry; return; }
        this._dirty.clear(); this._entry = select.value; await this._render();
      };
      body.append(el("label", { className: "profile" }, "Person", select));
    }
    try {
      if (this._view === "devices") {
        body.append(el("h1", {}, "Meine Geräte"));
        for (const [step, symbol, hint] of [
          ["output", "mdi:volume-high", "Handys, Lautsprecher und Lampen"],
          ["home", "mdi:home-outline", "Klingel, Wetter und Hausmodus"],
          ["selection", "mdi:checkbox-multiple-marked-outline", "Welche Geräte überwacht werden"],
          ["telephone", "mdi:phone", "Anrufmonitor, Anrufliste und Lautsprecher"],
          ["displays", "mdi:tablet-dashboard", "Aufwecken, Präsenz, MYHS-Popups und Alarmcode"],
        ]) body.append(this._accordion(symbol, this.title(step), hint, () => this._form(step), step === "output"));
      } else if (this._view === "topics") {
        body.append(el("h1", {}, "Meldungen"), el("p", { className: "intro" }, "Wähle für jede Meldungsart, wie du sie erhalten möchtest. Änderungen werden sofort gespeichert."));
        for (const [key, steps] of Object.entries(this._config.topic_groups)) {
          const [symbol, title] = TOPIC_GROUPS[key];
          body.append(this._accordion(symbol, title, "", () => this._topics(steps), key === "daily" || key === "safety"));
        }
        body.append(this._accordion("mdi:account-clock-outline", "Ruhezeit & Gastmodus", "Wann und wo Meldungen stumm bleiben", () => this._form("quiet")));
      } else if (this._view === "test") {
        body.append(el("h1", {}, "Testen & Prüfen"), await this._test());
      } else {
        body.append(el("h1", {}, "Einstellungen"));
        for (const [key, steps] of Object.entries(this._config.advanced_groups)) {
          const [symbol, title, hint] = SETTINGS_GROUPS[key];
          const target = steps.includes(this._targetPage) ? this._targetPage : null;
          body.append(this._accordion(symbol, title, hint, () => this._settings(steps, target), key === "daily" || !!target));
        }
        this._targetPage = null;
      }
    } catch (error) {
      if (generation === this._generation) body.append(el("p", { className: "error" }, errorText(error)));
    }
  }

  _accordion(symbol, title, hint, loader, open = false) {
    const content = el("div", { className: "accordion-content" });
    const details = el("details", { className: "accordion", open },
      el("summary", {}, icon(symbol), el("div", { className: "summary-label" }, el("strong", {}, title),
        ...(hint ? [el("span", {}, hint)] : [])), icon("mdi:chevron-down")),
      content);
    let loaded = false, loading = false;
    const load = async () => {
      if (!details.open || loaded || loading) return;
      loading = true;
      content.replaceChildren(el("p", { className: "status" }, "Lädt …"));
      try { content.replaceChildren(await loader()); loaded = true; }
      catch (e) { content.replaceChildren(el("p", { className: "error" }, "Nicht geladen: " + errorText(e))); }
      finally { loading = false; }
    };
    details.addEventListener("toggle", load);
    if (open) load();
    return details;
  }

  async _form(step) {
    const card = el("section", { className: "form-card" });
    const fill = async (notice = "") => {
      const result = await this._open(step);
      await this._close(result.flow_id);
      let data = this._values(result.data_schema);
      const status = el("span", { className: "status", textContent: notice });
      status.setAttribute("role", "status");
      const changed = () => { this._dirty.add(card); status.textContent = "Ungespeichert"; };
      const isText = result.data_schema.length && result.data_schema.every(f => f.name.startsWith("voice_"));
      let form;
      if (isText) {
        form = el("div", { className: "text-list" });
        for (const field of result.data_schema) {
          const name = field.name, standard = this._config.speech_defaults[name];
          if ((name.startsWith("voice_morning_") || name.startsWith("voice_night_")) && data[name] === standard) delete data[name];
          const fields = this._config.speech_placeholders[name] || [];
          const editor = el("ha-form", { hass: this._hass, schema: [field], data: { [name]: data[name] || "" },
            computeLabel: () => "Eigener Text (optional)",
            computeHelper: () => fields.length ? "Platzhalter: " + fields.map(x => "{" + x + "}").join(", ") : "Frei formulierbar" });
          editor.addEventListener("value-changed", event => {
            data[name] = event.detail.value[name] || ""; editor.data = { [name]: data[name] }; changed();
          });
          const defaultLabel = name.startsWith("voice_morning_") || name.startsWith("voice_night_") ? "Standardsatz" : "Standard (Beispiel)";
          form.append(el("div", { className: "text-field" }, el("h3", {}, this.t(`step.${step}.data.${name}`, name)),
            el("div", { className: "standard" }, el("span", {}, defaultLabel), el("p", {}, standard || "Automatisch aus der Meldung gebildet.")), editor));
        }
      } else {
        form = el("ha-form", { hass: this._hass, schema: result.data_schema, data,
          computeLabel: field => this.t(`step.${step}.data.${field.name}`, field.name),
          computeHelper: field => this.t(`step.${step}.data_description.${field.name}`) });
        form.addEventListener("value-changed", event => { data = event.detail.value; form.data = data; changed(); });
      }
      const save = el("button", { className: "primary", textContent: "Speichern", onclick: async () => {
        save.disabled = true; status.textContent = "Speichert …";
        try {
          const flow = await this._open(step);
          const input = Object.fromEntries(Object.entries(data).filter(([, value]) => value !== "" && value !== null && value !== undefined));
          const answer = await this._submit(flow.flow_id, input);
          if (answer.type === "create_entry") {
            this._dirty.delete(card); await fill("Gespeichert"); return;
          }
          status.textContent = this._errors(answer.errors); await this._close(flow.flow_id);
        } catch (error) { status.textContent = "Nicht gespeichert: " + errorText(error); }
        finally { save.disabled = false; }
      } });
      const description = this.t(`step.${step}.description`);
      card.replaceChildren(el("h2", {}, this.title(step)), ...(description ? [el("p", { className: "intro" }, description)] : []),
        form, el("div", { className: "actions" }, status, save));
    };
    await fill(); return card;
  }

  async _topics(steps) {
    const note = el("p", { className: "status", textContent: "" });
    note.setAttribute("role", "status");
    const table = el("div", { className: "topics" },
      el("div", { className: "topic-row topic-head" }, el("span", {}, "Meldungsart"),
        ...["Handy", "Audio", "Licht"].map((label, i) => el("span", {}, icon(ICONS[i]), label))));
    const rows = await Promise.all(steps.map(async step => {
      const first = await this._open(step);
      await this._close(first.flow_id);
      let values = this._values(first.data_schema);
      const buttons = OUTPUTS.map((name, i) => {
        const button = el("button", { className: "switch" });
        const show = () => {
          button.setAttribute("aria-pressed", String(!!values[name]));
          button.replaceChildren(icon(values[name] ? "mdi:check" : "mdi:minus"), el("span", {}, values[name] ? "An" : "Aus"));
        };
        button.setAttribute("aria-label", `${this.title(step)}: ${this.t(`step.${step}.data.${name}`)}`);
        button.title = this.t(`step.${step}.data.${name}`);
        show();
        button.onclick = async () => {
          if (this._busy) return;
          this._busy = true; button.disabled = true; note.textContent = "Speichert …";
          try {
            const flow = await this._open(step);
            const wanted = { ...this._values(flow.data_schema), [name]: !values[name] };
            const answer = await this._submit(flow.flow_id, wanted);
            if (answer.type === "create_entry") { values = wanted; show(); note.textContent = "Gespeichert"; }
            else { note.textContent = this._errors(answer.errors); await this._close(flow.flow_id); }
          } catch (error) { note.textContent = "Nicht gespeichert: " + errorText(error); }
          finally { this._busy = false; button.disabled = false; }
        };
        return button;
      });
      const page = { topic_morning: "morning_settings", topic_goodnight: "night_settings",
        topic_trash: "trash_settings", topic_vehicles: "vehicle_settings" }[step];
      const label = page
        ? el("button", { className: "topic-link", onclick: () => this._navigate("advanced", page), title: "Einstellungen öffnen" }, this.title(step), icon("mdi:chevron-right"))
        : el("span", {}, this.title(step));
      return el("div", { className: "topic-row" }, label, ...buttons);
    }));
    table.append(...rows, note); return table;
  }

  async _settings(steps, target) {
    const holder = el("div", { className: "settings-holder" });
    const list = el("div", { className: "settings-list" });
    let selected = null, active = null;
    const open = async (step, button) => {
      if (step === active) return;
      if (selected && this._dirty.has(selected)) {
        if (!window.confirm(changePage)) return;
        this._dirty.delete(selected);
      }
      active = step;
      list.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === button)));
      holder.replaceChildren(el("p", { className: "status" }, "Lädt …"));
      try {
        const card = await this._form(step);
        if (active === step) { selected = card; holder.replaceChildren(card); }
      } catch (error) { if (active === step) holder.replaceChildren(el("p", { className: "error" }, errorText(error))); }
    };
    for (const step of steps) {
      const button = el("button", { className: "setting-link", onclick: () => open(step, button) },
        el("span", {}, this.title(step)), icon("mdi:chevron-right"));
      button.setAttribute("aria-pressed", "false");
      list.append(button);
      if (step === target) open(step, button);
    }
    return el("div", {}, list, holder);
  }

  async _test() {
    const result = await this._open("test");
    await this._close(result.flow_id);
    let data = this._values(result.data_schema);
    const report = el("div", { className: "report" });
    report.setAttribute("role", "status");
    const preview = el("div", { className: "report" });
    preview.setAttribute("role", "status");
    const form = el("ha-form", { hass: this._hass, schema: result.data_schema, data,
      computeLabel: field => field.name === "room" ? "Displaygruppe (nur für Displaytests)" : "Welche Funktion möchtest du ausprobieren?" });
    form.addEventListener("value-changed", event => { data = event.detail.value; form.data = data; });
    const run = async (step, input, output, button) => {
      button.disabled = true; output.textContent = "Lädt …";
      try {
        const flow = await this._open(step);
        const answer = input ? await this._submit(flow.flow_id, input) : flow;
        await this._close(flow.flow_id);
        const info = answer.description_placeholders;
        output.textContent = !info ? "Adaptive Notification startet gerade neu. Bitte gleich noch einmal versuchen."
          : (info.report || `${info.monitored}\n\nAusgeblendet (${info.hidden_count})\n\n${info.hidden}`).replace(/\*\*/g, "");
      } catch (error) { output.textContent = "Fehler: " + errorText(error); }
      finally { button.disabled = false; }
    };
    const testButton = el("button", { className: "primary", textContent: "Testmeldung senden", onclick: () => run("test", data, report, testButton) });
    const previewButton = el("button", { className: "primary", textContent: "Geräteübersicht anzeigen", onclick: () => run("preview", null, preview, previewButton) });
    return el("div", { className: "test-grid" },
      el("section", { className: "card" }, el("h2", {}, "Testmeldung senden"), form, el("div", { className: "actions" }, testButton), report),
      el("section", { className: "card" }, el("h2", {}, "Überwachte Geräte"), el("p", { className: "intro" }, "Prüfe, welche Geräte erkannt oder ausgeblendet werden."),
        el("div", { className: "actions" }, previewButton), preview));
  }
}

const STYLE = `
:host { display:block; min-height:100vh; color:var(--primary-text-color); background:var(--primary-background-color); }
* { box-sizing:border-box; }
.bar { display:flex; align-items:center; gap:12px; height:56px; padding:0 12px; background:var(--app-header-background-color); color:var(--app-header-text-color); position:sticky; top:0; z-index:3; }
.brand { font-size:20px; font-weight:550; }
.nav { position:sticky; top:56px; z-index:2; display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:4px; background:var(--card-background-color); border-bottom:1px solid var(--divider-color); padding:6px max(8px,calc((100% - 900px) / 2)); }
button { font:inherit; border:0; cursor:pointer; color:var(--primary-text-color); background:transparent; min-height:40px; }
button:focus-visible, summary:focus-visible { outline:2px solid var(--primary-color); outline-offset:2px; }
button:disabled { opacity:.55; cursor:wait; }
.nav-button { border-radius:10px; padding:8px 4px; display:flex; align-items:center; justify-content:center; gap:6px; font-size:14px; white-space:nowrap; }
.nav-button[aria-current="page"] { color:var(--primary-color); background:color-mix(in srgb,var(--primary-color) 12%,transparent); font-weight:600; }
.body { max-width:900px; margin:auto; padding:22px 18px 56px; }
.view { min-width:0; }
h1 { font-size:25px; font-weight:600; margin:0 0 14px; }
h2 { font-size:18px; font-weight:600; margin:0 0 14px; }
h3 { font-size:15px; font-weight:600; margin:0 0 9px; }
.intro { color:var(--secondary-text-color); font-size:14px; line-height:1.55; margin:0 0 15px; }
.accordion, .card { background:var(--card-background-color); border:1px solid var(--divider-color); border-radius:14px; margin:0 0 12px; }
.accordion > summary { cursor:pointer; display:flex; gap:12px; align-items:center; padding:16px; list-style:none; min-height:60px; }
.accordion > summary::-webkit-details-marker { display:none; }
.accordion > summary > ha-icon:first-child { color:var(--primary-color); flex:none; }
.accordion > summary > ha-icon:last-child { color:var(--secondary-text-color); flex:none; transition:transform .15s; }
.accordion[open] > summary > ha-icon:last-child { transform:rotate(180deg); }
.summary-label { flex:1; min-width:0; }
.summary-label strong { display:block; font-size:16px; font-weight:600; }
.summary-label span { display:block; margin-top:4px; font-size:13px; color:var(--secondary-text-color); }
.accordion-content { padding:0 16px 16px; }
.form-card { border-top:1px solid var(--divider-color); padding-top:16px; }
.actions { display:flex; justify-content:flex-end; align-items:center; gap:12px; margin-top:14px; flex-wrap:wrap; }
.primary { color:var(--text-primary-color,#fff); background:var(--primary-color); border-radius:10px; padding:0 16px; font-weight:550; }
.status { color:var(--secondary-text-color); font-size:13px; margin:8px 0 0; min-height:16px; }
.actions .status { margin:0 auto 0 0; }
.error { color:var(--error-color,#c62828); }
.topic-row { display:grid; grid-template-columns:minmax(0,1fr) repeat(3,76px); gap:8px; align-items:center; padding:7px 0; border-top:1px solid var(--divider-color); }
.topic-head { border-top:0; font-size:12px; color:var(--secondary-text-color); }
.topic-head span:not(:first-child) { display:flex; flex-direction:column; align-items:center; gap:3px; }
.topic-head ha-icon { --mdc-icon-size:18px; }
.topic-link { text-align:left; display:flex; align-items:center; gap:4px; padding:0; min-height:38px; color:var(--primary-text-color); }
.topic-link ha-icon { flex:none; color:var(--primary-color); --mdc-icon-size:18px; }
.switch { display:flex; align-items:center; justify-content:center; gap:4px; padding:0; border-radius:9px; min-height:37px; background:var(--secondary-background-color); color:var(--secondary-text-color); font-size:12px; }
.switch ha-icon { --mdc-icon-size:17px; }
.switch[aria-pressed="true"] { background:color-mix(in srgb,var(--primary-color) 16%,var(--card-background-color)); color:var(--primary-color); font-weight:600; }
.settings-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:8px; }
.setting-link { display:flex; justify-content:space-between; align-items:center; text-align:left; min-height:48px; background:var(--secondary-background-color); padding:10px 12px; border-radius:9px; }
.setting-link[aria-pressed="true"] { color:var(--primary-color); background:color-mix(in srgb,var(--primary-color) 12%,transparent); font-weight:600; }
.settings-holder:not(:empty) { margin-top:16px; }
.text-field { padding:16px 0; border-bottom:1px solid var(--divider-color); }
.text-field:first-child { padding-top:0; }
.standard { border-left:3px solid var(--primary-color); background:var(--secondary-background-color); border-radius:0 8px 8px 0; padding:10px 12px; margin:0 0 12px; }
.standard span { color:var(--secondary-text-color); font-size:12px; font-weight:600; }
.standard p { margin:5px 0 0; font-size:14px; line-height:1.5; white-space:normal; overflow-wrap:anywhere; }
.card { padding:16px; }
.test-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr)); gap:16px; align-items:start; }
.report { white-space:pre-wrap; font-size:14px; line-height:1.55; margin-top:16px; overflow-wrap:anywhere; }
.report:empty { margin-top:0; }
.profile { display:flex; align-items:center; gap:10px; margin-bottom:16px; }
select { font:inherit; padding:8px; border-radius:8px; color:var(--primary-text-color); background:var(--card-background-color); flex:1; }
@media (max-width:560px) {
  .nav-button { flex-direction:column; gap:3px; font-size:11px; padding:6px 1px; }
  .nav-button ha-icon { --mdc-icon-size:20px; }
  .body { padding:16px 10px 40px; }
  h1 { font-size:21px; }
  .accordion > summary { padding:13px 10px; gap:8px; }
  .accordion-content { padding:0 10px 12px; }
  .topic-row { grid-template-columns:minmax(0,1fr) repeat(3,46px); gap:5px; font-size:13px; }
  .topic-head { font-size:11px; }
  .switch { flex-direction:column; gap:0; font-size:10px; min-height:38px; }
  .switch ha-icon { --mdc-icon-size:14px; }
}
`;
customElements.define("home-notify-panel", HomeNotifyPanel);
