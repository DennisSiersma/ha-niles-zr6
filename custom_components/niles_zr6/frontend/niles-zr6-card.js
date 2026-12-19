/*
 * Niles ZR-6 card for Home Assistant.
 *
 * Shipped with the niles_zr6 integration and loaded automatically, so no
 * dashboard resource has to be added. Finds the zones of a receiver by
 * itself and offers every function of the integration: power, source,
 * volume (slider and steps), mute, bass/treble, party mode, all zones off,
 * tuner and the connection status.
 *
 * Plain custom elements without external libraries: nothing is fetched
 * from a CDN and no build step is needed.
 */

const CARD_VERSION = "1.5.1";
const DOMAIN = "niles_zr6";
const TONE_MIN = -7;
const TONE_MAX = 7;
// Same check as the tune action: FM "102.7" or AM "0560".
const FREQUENCY_RE = /^(\d{2,3}\.\d|\d{4})$/;

const STRINGS = {
  en: {
    default_title: "Niles ZR-6",
    no_receiver: "No Niles ZR-6 zones found. Is the integration set up?",
    on: "On",
    off: "Off",
    unavailable: "Unavailable",
    power: "Power",
    source: "Source",
    volume: "Volume",
    volume_down: "Volume down",
    volume_up: "Volume up",
    mute: "Mute",
    unmute: "Unmute",
    bass: "Bass",
    treble: "Treble",
    all_zones: "All zones",
    party_hint: "Choose a source",
    party_go: "Play",
    muted: "muted",
    party_title: "Party mode: this source in all party-mode zones",
    all_off: "All off",
    tuner: "Tuner",
    tune: "Tune",
    tune_invalid: "Use FM 102.7 or AM 0560",
    connected: "Connected",
    disconnected: "No connection",
    zones_on: "{on} of {total} on",
    failed: "Niles ZR-6: {error}",
    editor_title: "Title",
    editor_device_id: "Receiver (only with more than one)",
    editor_entities: "Zones (empty = all zones of the receiver)",
    editor_show_tone: "Bass and treble",
    editor_show_party: "Party mode and all off",
    editor_show_tuner: "Tuner",
    editor_show_status: "Connection status",
    card_description: "All zones of a Niles ZR-6: power, source, volume, tone, party mode and tuner.",
  },
  nl: {
    default_title: "Niles ZR-6",
    no_receiver: "Geen Niles ZR-6-zones gevonden. Is de integratie ingesteld?",
    on: "Aan",
    off: "Uit",
    unavailable: "Niet beschikbaar",
    power: "Aan/uit",
    source: "Bron",
    volume: "Volume",
    volume_down: "Zachter",
    volume_up: "Harder",
    mute: "Dempen",
    unmute: "Dempen opheffen",
    bass: "Bas",
    treble: "Hoog",
    all_zones: "Alle zones",
    party_hint: "Kies een bron",
    party_go: "Afspelen",
    muted: "gedempt",
    party_title: "Party mode: deze bron in alle party-mode-zones",
    all_off: "Alles uit",
    tuner: "Tuner",
    tune: "Afstemmen",
    tune_invalid: "Gebruik FM 102.7 of AM 0560",
    connected: "Verbonden",
    disconnected: "Geen verbinding",
    zones_on: "{on} van {total} aan",
    failed: "Niles ZR-6: {error}",
    editor_title: "Titel",
    editor_device_id: "Receiver (alleen bij meer dan één)",
    editor_entities: "Zones (leeg = alle zones van de receiver)",
    editor_show_tone: "Bas en hoog",
    editor_show_party: "Party mode en alles uit",
    editor_show_tuner: "Tuner",
    editor_show_status: "Verbindingsstatus",
    card_description: "Alle zones van een Niles ZR-6: aan/uit, bron, volume, klank, party mode en tuner.",
  },
};

function strings(hass) {
  const lang = (hass && (hass.locale?.language || hass.language)) || "en";
  return STRINGS[lang.split("-")[0]] || STRINGS.en;
}

function fmt(text, values) {
  return text.replace(/\{(\w+)\}/g, (_, key) => (key in values ? values[key] : `{${key}}`));
}

const DEFAULTS = {
  show_tone: true,
  show_party: true,
  show_tuner: true,
  show_status: true,
};

/** Everything the card needs to know about one receiver, read from hass. */
function discover(hass, config) {
  const all = Object.values(hass.entities || {}).filter((e) => e.platform === DOMAIN);
  let zoneIds;
  if (Array.isArray(config.entities) && config.entities.length) {
    zoneIds = config.entities.filter((id) => id.startsWith("media_player."));
  } else {
    const players = all.filter((e) => e.entity_id.startsWith("media_player.") && !e.hidden);
    // Several receivers: take the one asked for, otherwise the first device.
    const devices = [...new Set(players.map((e) => e.device_id))].sort();
    const device = config.device_id || devices[0];
    zoneIds = players.filter((e) => e.device_id === device).map((e) => e.entity_id);
  }
  zoneIds = zoneIds.filter((id) => hass.states[id]);
  zoneIds.sort((a, b) => (zoneNumber(hass, a) ?? 99) - (zoneNumber(hass, b) ?? 99));

  const deviceId = zoneIds.length ? hass.entities?.[zoneIds[0]]?.device_id : undefined;
  const device = deviceId ? hass.devices?.[deviceId] : undefined;
  const onDevice = all.filter((e) => e.device_id && e.device_id === deviceId);

  const tone = {};
  for (const e of onDevice) {
    if (!e.entity_id.startsWith("number.")) continue;
    const attrs = hass.states[e.entity_id]?.attributes || {};
    if (attrs.zone !== undefined && attrs.control) {
      tone[`${attrs.zone}_${attrs.control}`] = e.entity_id;
    }
  }
  const find = (domain) => onDevice.find((e) => e.entity_id.startsWith(`${domain}.`))?.entity_id;

  return {
    zoneIds,
    tone,
    deviceName: device ? device.name_by_user || device.name : undefined,
    configEntryId: device?.config_entries?.length === 1 ? device.config_entries[0] : undefined,
    connection: find("binary_sensor"),
    lastResponse: find("sensor"),
  };
}

function zoneNumber(hass, entityId) {
  const zone = hass.states[entityId]?.attributes?.zone;
  return typeof zone === "number" ? zone : undefined;
}

function zoneLabel(stateObj, deviceName) {
  const name = stateObj.attributes.friendly_name || stateObj.entity_id;
  if (deviceName && name.startsWith(`${deviceName} `)) return name.slice(deviceName.length + 1);
  return name;
}

function relativeTime(iso, lang) {
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return "";
  const seconds = Math.round((then - Date.now()) / 1000);
  const rtf = new Intl.RelativeTimeFormat(lang || "en", { numeric: "auto" });
  const abs = Math.abs(seconds);
  if (abs < 60) return rtf.format(seconds, "second");
  if (abs < 3600) return rtf.format(Math.round(seconds / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(seconds / 3600), "hour");
  return rtf.format(Math.round(seconds / 86400), "day");
}

const STYLE = `
  :host { display: block; }
  ha-card { padding: 12px 0 8px; overflow: hidden; container-type: inline-size; }
  .header { display: flex; align-items: center; gap: 8px; padding: 0 16px 8px; }
  .title { flex: 1; font-size: var(--ha-card-header-font-size, 20px); font-weight: 500; color: var(--primary-text-color); }
  .status { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--secondary-text-color); text-align: right; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--disabled-text-color, #9e9e9e); flex: none; }
  .dot.ok { background: var(--success-color, #43a047); }
  .dot.bad { background: var(--error-color, #db4437); }
  .zone { padding: 8px 16px; border-top: 1px solid var(--divider-color); transition: opacity 0.2s; }
  .zone.busy { opacity: 0.6; }
  .zone.unavailable { opacity: 0.5; }
  .zone-head { display: flex; align-items: center; gap: 10px; min-height: 40px; }
  .zone-name { font-weight: 500; color: var(--primary-text-color); }
  .zone-text { flex: 1; min-width: 0; }
  .zone-meta { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .zone-body { display: grid; grid-template-columns: minmax(0, 1fr); gap: 6px; padding: 6px 0 2px 50px; }
  .zone-body .row { min-width: 0; }
  @container (max-width: 360px) { .zone-body { padding-left: 0; } }
  .zone.off .zone-body, .zone.unavailable .zone-body { display: none; }
  button { font: inherit; color: var(--primary-text-color); background: none; border: none; cursor: pointer; border-radius: 18px; }
  button:disabled { cursor: default; opacity: 0.4; }
  button:focus-visible, select:focus-visible, input:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .icon-btn { width: 36px; height: 36px; display: inline-flex; align-items: center; justify-content: center; flex: none; }
  .icon-btn:hover:not(:disabled) { background: var(--secondary-background-color); }
  .power { width: 40px; height: 40px; border-radius: 50%; background: var(--secondary-background-color); color: var(--secondary-text-color); }
  .zone.on .power { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .mute.active { color: var(--error-color, #db4437); }
  .row { display: flex; align-items: center; gap: 6px; }
  .label { font-size: 13px; color: var(--secondary-text-color); min-width: 44px; }
  select, input[type="text"] {
    font: inherit; color: var(--primary-text-color); background: var(--card-background-color, var(--ha-card-background));
    border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px 8px; min-width: 0;
  }
  select { flex: 1 1 0; width: 0; }
  input[type="range"] { flex: 1; min-width: 60px; accent-color: var(--primary-color); }
  .value { min-width: 34px; text-align: right; font-variant-numeric: tabular-nums; font-size: 13px; color: var(--primary-text-color); }
  .tone { display: flex; flex-wrap: wrap; gap: 4px 16px; }
  .tone .row { gap: 2px; }
  .tone .value { min-width: 24px; text-align: center; }
  .global { border-top: 1px solid var(--divider-color); padding: 10px 16px 4px; display: grid; gap: 8px; }
  .global .row { flex-wrap: wrap; }
  .global select { flex: 1 1 120px; }
  .global .label { min-width: 72px; }
  .text-btn { padding: 6px 12px; border: 1px solid var(--divider-color); white-space: nowrap; }
  .text-btn:hover:not(:disabled) { background: var(--secondary-background-color); }
  .text-btn.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
  .freq { width: 80px; flex: 1; max-width: 140px; }
  .freq.invalid { border-color: var(--error-color, #db4437); }
  .empty { padding: 8px 16px 12px; color: var(--secondary-text-color); }
  ha-icon { --mdc-icon-size: 20px; }
  .power ha-icon { --mdc-icon-size: 22px; }
`;

function icon(name) {
  const el = document.createElement("ha-icon");
  el.setAttribute("icon", name);
  return el;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) if (child) node.append(child);
  return node;
}

class NilesZR6Card extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._structureKey = undefined;
    this._zones = new Map(); // entity_id -> DOM references
    this._pending = new Set(); // keys of calls in progress
    this._dragging = new Set(); // zones whose volume slider is held
  }

  static getConfigElement() {
    return document.createElement("niles-zr6-card-editor");
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Invalid configuration");
    if (config.entities !== undefined && !Array.isArray(config.entities)) {
      throw new Error("entities must be a list of media_player entities");
    }
    this._config = { ...DEFAULTS, ...config };
    this._structureKey = undefined;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config) this._render();
  }

  get hass() {
    return this._hass;
  }

  getCardSize() {
    const zones = this._info ? this._info.zoneIds.length : 4;
    return 1 + zones * 2 + (this._config?.show_party || this._config?.show_tuner ? 2 : 0);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  // ---- rendering -------------------------------------------------------

  _render() {
    const hass = this._hass;
    this._t = strings(hass);
    this._info = discover(hass, this._config);
    const key = JSON.stringify([this._info, this._config, this._t === STRINGS.nl]);
    if (key !== this._structureKey) {
      this._structureKey = key;
      this._build();
    }
    this._update();
  }

  _build() {
    const t = this._t;
    const info = this._info;
    const cfg = this._config;
    const root = this.shadowRoot;
    root.textContent = "";
    root.append(el("style", { text: STYLE }));
    const card = el("ha-card");
    root.append(card);
    this._zones.clear();

    const header = el("div", { class: "header" });
    this._title = el("div", { class: "title" });
    header.append(this._title);
    if (cfg.show_status) {
      this._dot = el("span", { class: "dot" });
      this._statusText = el("span");
      header.append(el("div", { class: "status" }, this._dot, this._statusText));
    }
    card.append(header);

    if (!info.zoneIds.length) {
      card.append(el("div", { class: "empty", text: t.no_receiver }));
      return;
    }

    for (const entityId of info.zoneIds) card.append(this._buildZone(entityId));

    if (cfg.show_party || cfg.show_tuner) {
      const global = el("div", { class: "global" });
      if (cfg.show_party) global.append(this._buildParty());
      if (cfg.show_tuner) global.append(this._buildTuner());
      card.append(global);
    }
  }

  _buildZone(entityId) {
    const t = this._t;
    const zone = el("div", { class: "zone" });
    const power = el("button", { class: "icon-btn power", title: t.power, "aria-label": t.power }, icon("mdi:power"));
    const name = el("div", { class: "zone-name" });
    const meta = el("div", { class: "zone-meta" });
    zone.append(el("div", { class: "zone-head" }, power, el("div", { class: "zone-text" }, name, meta)));

    const source = el("select", { "aria-label": t.source });
    const mute = el("button", { class: "icon-btn mute" }, icon("mdi:volume-high"));
    const down = el("button", { class: "icon-btn", title: t.volume_down, "aria-label": t.volume_down }, icon("mdi:minus"));
    const slider = el("input", { type: "range", min: "0", max: "100", step: "1", "aria-label": t.volume });
    const up = el("button", { class: "icon-btn", title: t.volume_up, "aria-label": t.volume_up }, icon("mdi:plus"));
    const volume = el("span", { class: "value" });
    const body = el(
      "div",
      { class: "zone-body" },
      el("div", { class: "row" }, el("span", { class: "label", text: t.source }), source),
      el("div", { class: "row" }, mute, down, slider, up, volume),
    );

    const tone = {};
    if (this._config.show_tone) {
      const toneRow = el("div", { class: "tone" });
      for (const control of ["bass", "treble"]) {
        const label = t[control];
        const minus = el("button", { class: "icon-btn", "aria-label": `${label} -` }, icon("mdi:minus"));
        const value = el("span", { class: "value" });
        const plus = el("button", { class: "icon-btn", "aria-label": `${label} +` }, icon("mdi:plus"));
        minus.addEventListener("click", () => this._stepTone(entityId, control, -1));
        plus.addEventListener("click", () => this._stepTone(entityId, control, 1));
        toneRow.append(el("div", { class: "row" }, el("span", { class: "label", text: label }), minus, value, plus));
        tone[control] = { minus, value, plus };
      }
      body.append(toneRow);
    }
    zone.append(body);

    power.addEventListener("click", () => {
      const on = this._hass.states[entityId]?.state === "on";
      this._call(entityId, "media_player", on ? "turn_off" : "turn_on", { entity_id: entityId });
    });
    source.addEventListener("change", () => {
      if (source.value) {
        this._call(entityId, "media_player", "select_source", { entity_id: entityId, source: source.value });
      }
    });
    mute.addEventListener("click", () => {
      const muted = !!this._hass.states[entityId]?.attributes?.is_volume_muted;
      this._call(entityId, "media_player", "volume_mute", { entity_id: entityId, is_volume_muted: !muted });
    });
    down.addEventListener("click", () => this._call(entityId, "media_player", "volume_down", { entity_id: entityId }));
    up.addEventListener("click", () => this._call(entityId, "media_player", "volume_up", { entity_id: entityId }));
    slider.addEventListener("input", () => {
      this._dragging.add(entityId);
      volume.textContent = `${slider.value}%`;
    });
    slider.addEventListener("change", async () => {
      const level = Number(slider.value) / 100;
      await this._call(entityId, "media_player", "volume_set", { entity_id: entityId, volume_level: level });
      this._dragging.delete(entityId);
      this._update();
    });

    this._zones.set(entityId, { zone, power, name, meta, source, mute, down, slider, up, volume, tone });
    return zone;
  }

  _buildParty() {
    const t = this._t;
    this._partySource = el("select", { "aria-label": t.party_hint, title: t.party_title });
    this._partyGo = el("button", { class: "text-btn primary", title: t.party_title, text: t.party_go });
    this._allOff = el("button", { class: "text-btn", text: t.all_off });
    this._partySource.addEventListener("change", () => this._update());
    this._partyGo.addEventListener("click", () => {
      const index = Number(this._partySource.value);
      if (index >= 1 && index <= 6) {
        this._call("party", DOMAIN, "all_zones_source", this._withEntry({ source: index }));
      }
    });
    this._allOff.addEventListener("click", () => this._call("party", DOMAIN, "all_zones_off", this._withEntry({})));
    return el(
      "div",
      { class: "row" },
      el("span", { class: "label", text: t.all_zones }),
      this._partySource,
      this._partyGo,
      this._allOff,
    );
  }

  _buildTuner() {
    const t = this._t;
    this._freq = el("input", {
      type: "text",
      class: "freq",
      inputmode: "decimal",
      placeholder: "102.7",
      "aria-label": t.tuner,
      title: t.tune_invalid,
    });
    this._tune = el("button", { class: "text-btn", text: t.tune });
    const submit = () => {
      const value = this._freq.value.trim().replace(",", ".");
      if (!FREQUENCY_RE.test(value)) {
        this._freq.classList.add("invalid");
        this._notify(t.tune_invalid);
        return;
      }
      this._freq.classList.remove("invalid");
      this._call("tune", DOMAIN, "tune", this._withEntry({ frequency: value }));
    };
    this._tune.addEventListener("click", submit);
    this._freq.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") submit();
    });
    this._freq.addEventListener("input", () => this._freq.classList.remove("invalid"));
    return el("div", { class: "row" }, el("span", { class: "label", text: t.tuner }), this._freq, this._tune);
  }

  _update() {
    const hass = this._hass;
    const t = this._t;
    const info = this._info;
    if (!this._title) return;
    this._title.textContent = this._config.title || info.deviceName || t.default_title;

    let on = 0;
    let sources = [];
    for (const [entityId, refs] of this._zones) {
      const stateObj = hass.states[entityId];
      if (!stateObj) continue;
      const attrs = stateObj.attributes;
      const available = stateObj.state !== "unavailable" && stateObj.state !== "unknown";
      const isOn = stateObj.state === "on";
      if (isOn) on += 1;
      if (!sources.length && Array.isArray(attrs.source_list)) sources = attrs.source_list;
      const busy = this._pending.has(entityId);

      refs.zone.classList.toggle("on", isOn);
      refs.zone.classList.toggle("off", available && !isOn);
      refs.zone.classList.toggle("unavailable", !available);
      refs.zone.classList.toggle("busy", busy);
      refs.name.textContent = zoneLabel(stateObj, info.deviceName);
      refs.power.disabled = !available || busy;

      const volume = typeof attrs.volume_level === "number" ? Math.round(attrs.volume_level * 100) : undefined;
      if (!available) refs.meta.textContent = t.unavailable;
      else if (!isOn) refs.meta.textContent = t.off;
      else {
        const parts = [attrs.source, volume !== undefined ? `${volume}%` : undefined];
        if (attrs.is_volume_muted) parts.push(t.muted);
        refs.meta.textContent = parts.filter(Boolean).join(" · ");
      }

      this._fillOptions(refs.source, attrs.source_list || [], attrs.source);
      refs.source.disabled = busy;

      const muted = !!attrs.is_volume_muted;
      refs.mute.classList.toggle("active", muted);
      refs.mute.firstChild.setAttribute("icon", muted ? "mdi:volume-off" : "mdi:volume-high");
      refs.mute.title = muted ? t.unmute : t.mute;
      refs.mute.setAttribute("aria-label", refs.mute.title);
      refs.mute.setAttribute("aria-pressed", String(muted));
      for (const control of [refs.mute, refs.down, refs.up]) control.disabled = busy;

      if (!this._dragging.has(entityId) && volume !== undefined) {
        refs.slider.value = String(volume);
        refs.volume.textContent = `${volume}%`;
      }
      refs.slider.disabled = busy && !this._dragging.has(entityId);

      const zone = attrs.zone;
      for (const [control, parts] of Object.entries(refs.tone)) {
        const numberId = info.tone[`${zone}_${control}`];
        const numberState = numberId ? hass.states[numberId] : undefined;
        let value = numberState ? Number(numberState.state) : attrs[control];
        if (typeof value !== "number" || Number.isNaN(value)) value = undefined;
        parts.value.textContent = value === undefined ? "-" : value > 0 ? `+${value}` : String(value);
        const toneBusy = this._pending.has(`${entityId}_${control}`) || busy;
        const settable = !!numberId && numberState?.state !== "unavailable" && value !== undefined;
        parts.minus.disabled = toneBusy || !settable || value <= TONE_MIN;
        parts.plus.disabled = toneBusy || !settable || value >= TONE_MAX;
      }
    }

    if (this._dot) {
      const connection = info.connection ? hass.states[info.connection] : undefined;
      const last = info.lastResponse ? hass.states[info.lastResponse] : undefined;
      const ok = connection?.state === "on";
      this._dot.classList.toggle("ok", ok);
      this._dot.classList.toggle("bad", !!connection && !ok);
      const lang = hass.locale?.language || hass.language;
      const parts = [fmt(t.zones_on, { on, total: this._zones.size })];
      if (connection) parts.push(ok ? t.connected : t.disconnected);
      this._statusText.textContent = parts.join(" · ");
      if (last && last.state && last.state !== "unknown" && last.state !== "unavailable") {
        this._statusText.title = `${relativeTime(last.state, lang)} (${new Date(last.state).toLocaleString(lang)})`;
      } else {
        this._statusText.removeAttribute("title");
      }
    }

    if (this._partySource) {
      const options = sources.map((name, index) => ({ value: String(index + 1), label: name }));
      this._fillOptions(this._partySource, options, this._partySource.value, t.party_hint);
      const busy = this._pending.has("party");
      this._partyGo.disabled = busy || !this._partySource.value;
      this._allOff.disabled = busy;
    }
    if (this._tune) this._tune.disabled = this._pending.has("tune");
  }

  /** Fill a select; options are strings or {value, label}. Keeps focus/selection. */
  _fillOptions(select, options, selected, placeholder) {
    const items = options.map((o) => (typeof o === "string" ? { value: o, label: o } : o));
    const key = JSON.stringify([items, placeholder || ""]);
    if (select._key !== key) {
      select._key = key;
      select.textContent = "";
      select.append(el("option", { value: "", text: placeholder || "" }));
      for (const item of items) select.append(el("option", { value: item.value, text: item.label }));
    }
    const value = selected && items.some((i) => i.value === selected) ? selected : "";
    if (select.value !== value) select.value = value;
    // The empty option is only offered when nothing real is selected.
    select.firstChild.hidden = !placeholder && value !== "";
  }

  // ---- actions ---------------------------------------------------------

  _withEntry(data) {
    return this._info.configEntryId ? { ...data, config_entry_id: this._info.configEntryId } : data;
  }

  _stepTone(entityId, control, delta) {
    const zone = this._hass.states[entityId]?.attributes?.zone;
    const numberId = this._info.tone[`${zone}_${control}`];
    if (!numberId) return;
    const current = Number(this._hass.states[numberId]?.state);
    if (Number.isNaN(current)) return;
    const value = Math.max(TONE_MIN, Math.min(TONE_MAX, current + delta));
    if (value === current) return;
    this._call(`${entityId}_${control}`, "number", "set_value", { entity_id: numberId, value });
  }

  async _call(key, domain, service, data) {
    this._pending.add(key);
    this._update();
    try {
      await this._hass.callService(domain, service, data);
    } catch (err) {
      this._notify(fmt(this._t.failed, { error: err?.message || String(err) }));
    } finally {
      this._pending.delete(key);
      this._update();
    }
  }

  _notify(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }
}

class NilesZR6CardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _schema() {
    return [
      { name: "title", selector: { text: {} } },
      { name: "device_id", selector: { device: { integration: DOMAIN } } },
      {
        name: "entities",
        selector: { entity: { multiple: true, filter: { integration: DOMAIN, domain: "media_player" } } },
      },
      {
        type: "grid",
        name: "",
        schema: [
          { name: "show_tone", selector: { boolean: {} } },
          { name: "show_party", selector: { boolean: {} } },
          { name: "show_tuner", selector: { boolean: {} } },
          { name: "show_status", selector: { boolean: {} } },
        ],
      },
    ];
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (schema) => strings(this._hass)[`editor_${schema.name}`] || schema.name;
      this._form.addEventListener("value-changed", (ev) => {
        const config = { ...ev.detail.value };
        for (const [key, value] of Object.entries(config)) {
          if (value === "" || (Array.isArray(value) && !value.length) || DEFAULTS[key] === value) delete config[key];
        }
        config.type = this._config.type;
        this._config = config;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
      });
      this.append(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { ...DEFAULTS, ...this._config };
    this._form.schema = this._schema();
  }
}

if (!customElements.get("niles-zr6-card")) {
  customElements.define("niles-zr6-card", NilesZR6Card);
  customElements.define("niles-zr6-card-editor", NilesZR6CardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "niles-zr6-card",
    name: "Niles ZR-6",
    // hass is not there yet when this module loads; the page language is.
    description: strings({ language: document.documentElement.lang || navigator.language }).card_description,
    preview: true,
    documentationURL: "https://github.com/DennisSiersma/ha-niles-zr6#dashboard-card",
  });
  console.info(`%c NILES-ZR6-CARD %c ${CARD_VERSION} `, "color:#fff;background:#555", "color:#fff;background:#e65100");
}
