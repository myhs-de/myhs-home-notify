/* MYHS-compatible display bridge. No polling of Home Assistant state. */
(() => {
  if (customElements.get("home-notify-display-card")) return;
  const KEY = "home-notify-display-id";
  const ENABLE = "home-notify-display-enabled";
  const UPDATE = "home-notify-display-update";
  const get = k => { try {return localStorage.getItem(k);} catch (_) {return null;} };
  const put = (k,v) => {try {localStorage.setItem(k,v);} catch (_) {}};
  const getId = () => {
    let id = get(KEY);
    if (!id) {
      id = "hn-" + Array.from(crypto.getRandomValues(new Uint8Array(16)), i=>i.toString(16).padStart(2,"0")).join("");
      put(KEY,id);
    }
    return id;
  };
  let hassRef = null, activeConnection = null, unsubscribe = null, connecting = null;
  let connected = false, connectError = "", current = null;
  let ecoMinutes=0, ecoBrightness=10, held=false, alarmHold=false, ecoTimer=null, shade=null;
  function wakeUI() {
    clearTimeout(ecoTimer);
    shade?.remove();shade=null;
    if (get(ENABLE)==="1" && ecoMinutes>0 && !held && !alarmHold) {
      ecoTimer=setTimeout(()=>{
        if(held||alarmHold||get(ENABLE)!=="1")return;
        shade=document.createElement("div");
        shade.setAttribute("aria-label","Display aktivieren");
        shade.setAttribute("role","button");shade.tabIndex=0;
        shade.style.cssText="position:fixed;inset:0;z-index:2147483647;background:rgba(0,0,0,"+(1-ecoBrightness/100)+");touch-action:manipulation";
        shade.addEventListener("pointerdown",e=>{e.preventDefault();e.stopPropagation();wakeUI();});
        shade.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();e.stopPropagation();wakeUI();}});
        document.body.append(shade);
      },ecoMinutes*60000);
    }
  }
  window.addEventListener("pointerdown",()=>{if(get(ENABLE)==="1"&&!shade)wakeUI();},{passive:true});
  window.addEventListener("keydown",()=>{if(get(ENABLE)==="1"&&!shade)wakeUI();});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden&&get(ENABLE)==="1")wakeUI();});

  const emit = () => window.dispatchEvent(new CustomEvent(UPDATE));
  const localPath = p => typeof p === "string" && (/^#[\w.-]+$/.test(p) || (p.startsWith("/") && !p.startsWith("//") && !p.includes("\\")));
  function navigate(path) {
    if (!localPath(path)) return;
    if (path.startsWith("#")) {
      // Incoming live navigation must not retain context from a previously tapped push.
      const url = new URL(location.href);
      if (["hn_profile","hn_event","hn_incident"].some(k=>url.searchParams.has(k))) {
        for (const k of ["hn_profile","hn_event","hn_incident"]) url.searchParams.delete(k);
        history.replaceState(null,"",url.pathname+url.search+url.hash);
      }
      // The user's existing MYHS engine listens to the native hashchange event.
      if (location.hash !== path) location.hash = path;
      return;
    }
    if (location.pathname + location.search + location.hash === path) return;
    const oldHash = location.hash;
    history.pushState(null,"",path);
    window.dispatchEvent(new CustomEvent("location-changed",{detail:{replace:false}}));
    if (oldHash !== location.hash) window.dispatchEvent(new HashChangeEvent("hashchange"));
  }
  async function connect(hass,force=false) {
    if (hass) hassRef = hass;
    if (!hassRef?.connection || get(ENABLE)!=="1") return;
    if (connecting) return connecting;
    if (!force && activeConnection === hassRef.connection && (connected || connectError)) return;
    if (unsubscribe) {try {await unsubscribe();} catch (_) {} unsubscribe=null;}
    activeConnection=hassRef.connection;
    connecting=(async()=>{
      try {
        unsubscribe=await activeConnection.subscribeMessage(data=>{
          if (data.action==="settings") {
            ecoMinutes=Number(data.eco_minutes)||0;ecoBrightness=Math.max(0,Math.min(90,Number(data.brightness)||0));held=!!data.hold;alarmHold=!!data.alarm_hold;
            if(held||alarmHold||ecoMinutes===0||!shade)wakeUI();
          } else if (data.action==="wake") {
            wakeUI();
          } else if (data.action==="open") {
            alarmHold=!!data.critical;wakeUI();
            current=data;
            // Set current before navigation, then update existing cards with the new context.
            navigate(data.path);
            emit();
          } else if (data.action==="status") {
            if(current?.incident===data.incident){alarmHold=false;wakeUI();}
            emit(); // query the same incident; never close another manually-opened view
          }
        },{type:"home_notify/display_subscribe",browser_id:getId()});
        connected=true; connectError="";
      } catch(e) {
        connected=false;
        connectError=e?.message||"Display noch nicht zugeordnet.";
      } finally {connecting=null; emit();}
    })();
    return connecting;
  }
  function startBridge(attempt=0) {
    if (get(ENABLE)!=="1") return; // Only marked displays subscribe, not every HA browser.
    const hass=document.querySelector("home-assistant")?.hass;
    if (hass?.connection) connect(hass);
    else if (attempt<40) setTimeout(()=>startBridge(attempt+1),250);
  }
  function el(tag,text,props={}) {
    const node=document.createElement(tag);
    if (text!==undefined) node.textContent=text;
    Object.assign(node,props);
    return node;
  }
  const styles=`
    :host{display:block;color:var(--primary-text-color);font-family:var(--ha-font-family-body,inherit)}
    ha-card{padding:20px;box-sizing:border-box;border-radius:var(--ha-card-border-radius,14px)}
    .headline{display:flex;align-items:center;gap:12px;margin:0 0 12px}
    .icon{width:42px;height:42px;display:grid;place-items:center;border-radius:12px;background:var(--secondary-background-color)}
    .danger .icon{color:var(--error-color,#d34848);background:rgba(216,65,65,.14)}
    h2{font-size:20px;line-height:1.3;margin:0;font-weight:600;overflow-wrap:anywhere}
    p{margin:8px 0 16px;line-height:1.45;overflow-wrap:anywhere}
    .muted{color:var(--secondary-text-color);font-size:13px;margin:8px 0}
    label{font-size:14px;display:block;margin:14px 0 6px}
    input{box-sizing:border-box;width:100%;max-width:320px;padding:12px;background:var(--secondary-background-color);
      border:1px solid var(--divider-color);border-radius:8px;color:var(--primary-text-color);font-size:23px;letter-spacing:5px}
    button{border:0;border-radius:9px;padding:12px 18px;font:inherit;font-weight:600;min-height:44px;color:var(--text-primary-color,#fff);
      background:var(--primary-color);cursor:pointer;margin-top:12px}
    button:disabled{opacity:.5;cursor:default}
    .ok{color:var(--success-color,#4caf50)}.error{color:var(--error-color,#d34848)}
    code{font-size:13px;overflow-wrap:anywhere;user-select:all;display:block;background:var(--secondary-background-color);padding:12px;border-radius:8px}
    .setup-actions{display:flex;gap:10px;flex-wrap:wrap}
  `;
  function base(host) {
    if (!host.shadowRoot) host.attachShadow({mode:"open"});
    const css=el("style",styles), card=el("ha-card");
    host.shadowRoot.replaceChildren(css,card);
    return card;
  }
  function heading(card,title,icon,danger=false) {
    const row=el("div",undefined,{className:"headline"+(danger?" danger":"")});
    const box=el("div",undefined,{className:"icon"});
    const sym=el("ha-icon");sym.setAttribute("icon",icon);
    box.append(sym);row.append(box,el("h2",title));card.append(row);
  }
  function context() {
    const q=new URLSearchParams(location.search);
    if (q.get("hn_profile") && q.get("hn_event")) return {
      profile:q.get("hn_profile"),event_id:q.get("hn_event"),incident:q.get("hn_incident")||""
    };
    return current ? {profile:current.profile,event_id:current.event_id||"",incident:current.incident||""} : {};
  }
  class DisplayCard extends HTMLElement {
    setConfig(c) {this.config=c||{};}
    set hass(h) {
      this._hass=h;
      if (get(ENABLE)==="1") connect(h);
      if (this.isConnected && !this.loaded) {this.loaded=true;this.refresh();}
    }
    connectedCallback() {
      this.handler=()=>this.refresh();
      window.addEventListener(UPDATE,this.handler);
      window.addEventListener("hashchange",this.handler);
      if (this._hass) {this.loaded=true;this.refresh();}
    }
    disconnectedCallback() {window.removeEventListener(UPDATE,this.handler);window.removeEventListener("hashchange",this.handler);this.loaded=false;}
    async refresh() {
      const hass=this._hass||hassRef;
      if (!hass||!this.isConnected) return;
      const seq=(this.seq||0)+1;this.seq=seq;
      const params=context();
      try {
        const data=await hass.callWS({type:"home_notify/display_status",browser_id:getId(),...params});
        if (this.seq!==seq || !this.isConnected) return;
        this.data=data;this.render();
      } catch(e) {
        if(this.seq!==seq||!this.isConnected)return;
        this.data={status:"error",message:e?.message||"Meldung nicht verfügbar."};this.render();
      }
    }
    render() {
      const data=this.data||{status:"idle"};
      const card=base(this);
      if(data.status==="idle") {
        heading(card,"Keine aktuelle Meldung","mdi:bell-check-outline");
        if(current?.player) {
          const s=this._hass?.states?.[current.player];
          if (s) {heading(card,s.attributes.media_title||s.attributes.friendly_name||"Musik läuft","mdi:music");card.append(el("p",s.attributes.media_artist||""));}
        }
        return;
      }
      if(data.status==="resolved") {heading(card,"Ereignis beendet","mdi:check-circle-outline");return;}
      if(data.status==="error") {heading(card,"Meldung nicht verfügbar","mdi:alert-outline");card.append(el("p",data.message));return;}
      const danger=["alarm","water"].includes(data.category);
      heading(card,data.title||"Adaptive Notification",danger?"mdi:shield-alert-outline":"mdi:bell-outline",danger);
      card.append(el("p",data.message||""));
      if(data.status==="acknowledged") {
        card.append(el("p","Quittiert · Alarmanlage bleibt unverändert.",{className:"ok"}));return;
      }
      if(!data.can_ack) return;
      const form=el("form");
      const label=el("label","Quittiercode");label.htmlFor="hn-pin";
      const field=el("input",undefined,{id:"hn-pin",type:"password",inputMode:"numeric",autocomplete:"off",maxLength:12,required:true,placeholder:"••••••"});
      field.pattern="[0-9]{6,12}";
      const button=el("button","Alarmmeldung quittieren",{type:"submit"});
      const feedback=el("p","Nur wiederholte Home-Notify-Meldungen stoppen; keine Unscharfschaltung.",{className:"muted"});
      feedback.setAttribute("aria-live","polite");
      form.append(label,field,el("div",undefined),button,feedback);card.append(form);
      form.onsubmit=async ev=>{
        ev.preventDefault();button.disabled=true;
        const pin=field.value;field.value="";
        try {
          await (this._hass||hassRef).callWS({type:"home_notify/display_ack",browser_id:getId(),profile:data.profile,
            event_id:data.event_id,incident:data.incident,pin});
          await this.refresh();
        } catch(e) {feedback.textContent=e?.message||"Quittierung fehlgeschlagen.";feedback.className="error";button.disabled=false;field.focus();}
      };
    }
    getCardSize(){return 4;}
  }
  class DisplaySetup extends HTMLElement {
    setConfig(c){this.config=c||{};}
    set hass(h){this._hass=h;if(get(ENABLE)==="1") connect(h);if(this.isConnected&&!this.rendered)this.render();}
    connectedCallback(){this.handler=()=>this.render();window.addEventListener(UPDATE,this.handler);this.render();}
    disconnectedCallback(){window.removeEventListener(UPDATE,this.handler);}
    render(){
      this.rendered=true;
      const card=base(this);
      heading(card,"Display verbinden","mdi:tablet-dashboard");
      card.append(el("p","Die ID einmal unter Adaptive Notification → Meine Geräte → Displays eintragen."));
      const id=getId();card.append(el("code",id));
      const row=el("div",undefined,{className:"setup-actions"});
      const copy=el("button","ID kopieren",{onclick:async()=>{try{await navigator.clipboard.writeText(id);copy.textContent="Kopiert";}catch(_){copy.textContent="ID oben markieren";}}});
      const link=el("button",get(ENABLE)==="1"?"Erneut verbinden":"Dieses Display verbinden",{onclick:()=>{put(ENABLE,"1");connect(this._hass||hassRef,true);this.render();}});
      const off=el("button","Trennen",{onclick:async()=>{put(ENABLE,"0");if(unsubscribe){try{await unsubscribe();}catch(_){} unsubscribe=null;}connected=false;connectError="";current=null;held=false;alarmHold=false;ecoMinutes=0;wakeUI();emit();}});
      row.append(copy,link);if(get(ENABLE)==="1")row.append(off);card.append(row,el("p",connected?"Verbunden":connectError||"Noch nicht verbunden",{className:connected?"ok":"muted"}));
    }
    getCardSize(){return 3;}
  }
  class DisplayPanel extends HTMLElement {
    set hass(h){this._hass=h;if(!this.shadowRoot)this.render();for(const child of this.shadowRoot.querySelectorAll("home-notify-display-card,home-notify-display-setup"))child.hass=h;}
    connectedCallback(){if(!this.shadowRoot)this.render();}
    render(){
      if(!this.shadowRoot)this.attachShadow({mode:"open"});
      const wrap=el("div");wrap.style.cssText="max-width:640px;margin:24px auto;padding:0 16px;display:grid;gap:16px";
      const setup=el("home-notify-display-setup"),card=el("home-notify-display-card");
      const query=new URLSearchParams(location.search);
      if(query.has("hn_event"))wrap.append(card,setup);else wrap.append(setup,card);
      this.shadowRoot.replaceChildren(wrap);
      if(this._hass){setup.hass=this._hass;card.hass=this._hass;}
    }
  }
  customElements.define("home-notify-display-card",DisplayCard);
  customElements.define("home-notify-display-setup",DisplaySetup);
  customElements.define("home-notify-display-panel",DisplayPanel);
  window.customCards=window.customCards||[];
  window.customCards.push({type:"home-notify-display-card",name:"Adaptive Notification Meldung",description:"Aktuelles Ereignis und Alarmquittierung per PIN."},
    {type:"home-notify-display-setup",name:"Adaptive Notification Display-Verbindung",description:"Display-ID anzeigen und Display verbinden."});
  startBridge();
})();
