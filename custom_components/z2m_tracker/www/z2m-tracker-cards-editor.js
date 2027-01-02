// /config/custom_components/z2m_tracker/www/z2m-tracker-cards-editor.js
// The visual editors of the battery, health, network, device, mesh score, incidents, batteries due, floor plan and Zigbee2MQTT update cards. z2m-tracker-cards.js
// fetches this file the first time one of them is edited.
(() => {
  const shared = window.Z2MTrackerCards;
  if (!shared) return;
  const { STORE, T, nameOf, netLabel } = shared;
  const I18N = () => window.Z2MTrackerI18n;

  const HELPERS = new Set(["show_all", "show_info", "area", "name", "network", "days", "plan", "only_problems"]);

  class Z2MCardEditor extends HTMLElement {
    set hass(hass) {
      this._hass = hass;
      this._lang = this._lang || (() => this._render());
      I18N()?.use(hass, this._lang);
      if (this._form) this._form.hass = hass;
    }
    disconnectedCallback() { if (this._lang) I18N()?.forget(this._lang); }
    setConfig(config) { this._config = config; this._render(); }
    _render() {
      if (!this._form) {
        this._form = document.createElement("ha-form");
        this._form.computeLabel = (s) => T(`card.editor.${s.name}`, null, s.name);
        this._form.computeHelper = (s) => (HELPERS.has(s.name) ? T(`card.editor.${s.name}_help`) : undefined);
        this._form.addEventListener("value-changed", (e) => {
          this._config = e.detail.value;
          this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
        });
      }
      this._form.hass = this._hass;
      this._form.data = { ...this.constructor.defaults, ...this._config };
      // A new schema array makes ha-form ask for the labels again after the language arrives.
      this._form.schema = [...(this._schema?.() || this.constructor.schema)];
      // Added once it has what it needs to draw.
      if (!this._form.isConnected) this.appendChild(this._form);
    }
  }
  const TITLE = { name: "title", selector: { text: {} } };
  const MAX = { name: "max_items", selector: { number: { min: 1, max: 50, mode: "box" } } };
  const FLOOR = { name: "floor", selector: { floor: {} } };
  const AREA = { name: "area", selector: { area: {} } };

  class BatteryEditor extends Z2MCardEditor {}
  BatteryEditor.schema = [TITLE, FLOOR, AREA, MAX, { name: "show_all", selector: { boolean: {} } }];

  class HealthEditor extends Z2MCardEditor {}
  HealthEditor.schema = [TITLE, FLOOR, AREA, MAX, { name: "show_info", selector: { boolean: {} } }];

  class NetworkEditor extends Z2MCardEditor {}
  NetworkEditor.schema = [TITLE, FLOOR, AREA, { name: "show_weak_spots", selector: { boolean: {} } }];

  class DeviceEditor extends Z2MCardEditor {
    get hass() { return this._hass; }
    set hass(hass) {
      super.hass = hass;
      if (this._asked || !hass?.callWS) return;
      this._asked = true;
      // The list to pick from: the open cards have it already, otherwise ask once.
      (STORE.data ? Promise.resolve(STORE.data) : hass.callWS({ type: "z2m_tracker/devices", view: "cards" }))
        .then((data) => {
          this._options = (data.devices || [])
            .filter((d) => d.type !== "Coordinator" && d.status !== "removed")
            .map((d) => ({ value: d.ieee, label: d.area ? `${nameOf(d)} · ${d.area}` : nameOf(d) }))
            .sort((a, b) => a.label.localeCompare(b.label));
          this._render();
        })
        .catch(() => {});
    }
    _schema() {
      return [
        { name: "device", required: true, selector: this._options ? { select: { mode: "dropdown", options: this._options } } : { text: {} } },
        { name: "name", selector: { text: {} } },
        { name: "show_chart", selector: { boolean: {} } },
        { name: "show_events", selector: { boolean: {} } },
        { name: "show_actions", selector: { boolean: {} } },
      ];
    }
  }

  class ScoreEditor extends Z2MCardEditor {
    _schema() {
      // The networks that have a score; typed by hand while the list isn't known yet.
      const topics = Object.keys(STORE.data?.mesh_scores || {}).sort();
      const options = topics.map((value) => ({ value, label: netLabel ? netLabel(value) : value }));
      return [TITLE, { name: "network", selector: options.length ? { select: { mode: "dropdown", options } } : { text: {} } }];
    }
  }

  class IncidentsEditor extends Z2MCardEditor {}
  IncidentsEditor.schema = [TITLE, MAX];

  class DueEditor extends Z2MCardEditor {}
  DueEditor.schema = [TITLE, FLOOR, AREA, MAX, { name: "days", selector: { number: { min: 1, max: 365, mode: "box" } } }];

  class FloorplanEditor extends Z2MCardEditor {
    get hass() { return this._hass; }
    set hass(hass) {
      super.hass = hass;
      if (this._asked || STORE.data || !hass?.callWS) return;
      this._asked = true;
      // The plans to pick from: the open cards have them already, otherwise ask once.
      hass.callWS({ type: "z2m_tracker/devices", view: "cards" }).then((data) => { this._plans = data.floorplans; this._render(); }).catch(() => {});
    }
    _schema() {
      const plans = STORE.data?.floorplans || this._plans || [];
      const options = plans.map((f) => ({ value: f.id, label: f.name }));
      return [
        { name: "plan", selector: options.length ? { select: { mode: "dropdown", options } } : { text: {} } },
        TITLE,
        { name: "show_legend", selector: { boolean: {} } },
        { name: "show_names", selector: { boolean: {} } },
        { name: "only_problems", selector: { boolean: {} } },
      ];
    }
  }

  class UpdateEditor extends Z2MCardEditor {}
  UpdateEditor.schema = [TITLE, MAX];

  const EDITORS = { "z2m-tracker-update-card": UpdateEditor, "z2m-tracker-battery-card": BatteryEditor, "z2m-tracker-health-card": HealthEditor, "z2m-tracker-network-card": NetworkEditor, "z2m-tracker-device-card": DeviceEditor, "z2m-tracker-score-card": ScoreEditor, "z2m-tracker-incidents-card": IncidentsEditor, "z2m-tracker-due-card": DueEditor, "z2m-tracker-floorplan-card": FloorplanEditor };
  for (const [type, Editor] of Object.entries(EDITORS)) {
    // The defaults are the card's own, so the form shows what the card does with an empty setting.
    Editor.defaults = customElements.get(type)?.defaults || {};
    if (!customElements.get(`${type}-editor`)) customElements.define(`${type}-editor`, Editor);
  }
})();
