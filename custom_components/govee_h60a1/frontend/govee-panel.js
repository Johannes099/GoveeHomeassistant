// The Govee side panel. Plain JavaScript, no build step.
// A second tab appears when <govee-effect-lab> is defined; it gets .hass and .device.
import "./govee-segment-editor.js";
import "./govee-effect-lab.js";

const TEXTS = {
  en: {
    empty: "No lamp is set up over Bluetooth yet.",
    offline: "Not connected over Bluetooth right now",
    connected: "Connected over Bluetooth",
    segments: "Segments",
    lab: "Effect Lab",
    power: "On or off",
    lost: "The connection to Home Assistant was lost.",
  },
  de: {
    empty: "Noch ist keine Lampe über Bluetooth eingerichtet.",
    offline: "Gerade nicht über Bluetooth verbunden",
    connected: "Über Bluetooth verbunden",
    segments: "Segmente",
    lab: "Effect Lab",
    power: "Ein oder aus",
    lost: "Die Verbindung zu Home Assistant ist abgebrochen.",
  },
};

const STYLE = `
  :host { display: block; min-height: 100vh; background: var(--primary-background-color, #111);
    color: var(--primary-text-color, #eee); font-family: var(--ha-font-family-body, Roboto, sans-serif); }
  header { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 8px;
    min-height: 56px; padding: env(safe-area-inset-top) 12px 0;
    background: var(--app-header-background-color, var(--primary-color, #03a9f4));
    color: var(--app-header-text-color, #fff); }
  h1 { flex: 1; margin: 0; font-size: 20px; font-weight: 400; }
  main { max-width: 560px; margin: 0 auto; padding: 16px 16px calc(32px + env(safe-area-inset-bottom)); }
  .device { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
  .device > div { flex: 1; min-width: 0; }
  .name { font-size: 18px; font-weight: 500; }
  .status { font-size: 13px; color: var(--secondary-text-color, #aaa); }
  .status.bad { color: var(--error-color, #e57373); }
  select { max-width: 100%; font: inherit; font-size: 16px; padding: 8px; border-radius: 8px;
    border: 1px solid var(--divider-color, #444); background: var(--card-background-color, #1c1c1c); color: inherit; }
  .power { width: 48px; height: 48px; border-radius: 50%; border: 0; cursor: pointer;
    background: var(--card-background-color, #1c1c1c); color: var(--secondary-text-color, #aaa); }
  .power[aria-pressed="true"] { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  .power svg { width: 24px; height: 24px; fill: currentColor; display: block; margin: auto; }
  nav { display: flex; gap: 4px; margin-bottom: 16px; border-bottom: 1px solid var(--divider-color, #444); }
  nav button { flex: 1; min-height: 44px; border: 0; background: none; font: inherit; cursor: pointer;
    color: var(--secondary-text-color, #aaa); border-bottom: 2px solid transparent; }
  nav button[aria-selected="true"] { color: var(--primary-color, #03a9f4); border-color: currentColor; }
  .note { text-align: center; padding: 48px 16px; color: var(--secondary-text-color, #aaa); }
  [hidden] { display: none !important; }
`;

class GoveePanel extends HTMLElement {
  constructor() {
    super();
    this._devices = null;
    this._tab = "segments";
    this.attachShadow({ mode: "open" }).innerHTML = `<style>${STYLE}</style>
      <header><span id="menu"></span><h1>Govee</h1></header>
      <main>
        <div class="note" id="empty" hidden></div>
        <div id="content" hidden>
          <div class="device">
            <div><div class="name" id="name"></div><select id="pick" hidden></select><div class="status" id="status"></div></div>
            <button class="power" id="power"><svg viewBox="0 0 24 24"><path d="M16.56 5.44 15.11 6.89A6 6 0 0 1 18 12a6 6 0 0 1-12 0c0-2.17 1.16-4.06 2.88-5.12L7.44 5.44A7.96 7.96 0 0 0 4 12a8 8 0 0 0 16 0c0-2.72-1.36-5.12-3.44-6.56M13 3h-2v10h2"/></svg></button>
          </div>
          <nav id="tabs" role="tablist" hidden>
            <button role="tab" data-tab="segments"></button><button role="tab" data-tab="lab"></button>
          </nav>
          <govee-segment-editor id="segments"></govee-segment-editor>
          <div id="lab"></div>
        </div>
      </main>`;
    this._get("pick").addEventListener("change", (event) => {
      this._chosen = event.target.value;
      this._render();
    });
    this._get("power").addEventListener("click", () => {
      const device = this._device;
      if (!device?.entity_id) return;
      this._hass.callService("light", device.on ? "turn_off" : "turn_on", { entity_id: device.entity_id });
    });
    for (const button of this.shadowRoot.querySelectorAll("nav button")) {
      button.addEventListener("click", () => {
        this._tab = button.dataset.tab;
        this._render();
      });
    }
    customElements.whenDefined("govee-effect-lab").then(() => {
      this._lab = document.createElement("govee-effect-lab");
      this._get("lab").append(this._lab);
      this._render();
    });
  }

  _get(id) {
    return this.shadowRoot.getElementById(id);
  }

  get _text() {
    return TEXTS[this._hass?.language?.startsWith("de") ? "de" : "en"];
  }

  get _device() {
    return this._devices?.find((device) => device.entry_id === this._chosen) ?? this._devices?.[0];
  }

  set narrow(value) {
    this._narrow = value;
    this._menu();
  }

  set hass(hass) {
    const connection = this._hass?.connection;
    this._hass = hass;
    this._menu();
    if (this._get("segments")) this._get("segments").hass = hass;
    if (this._lab) this._lab.hass = hass;
    if (this.isConnected && connection !== hass.connection) this._subscribe();
  }

  connectedCallback() {
    if (this._hass) this._subscribe();
  }

  disconnectedCallback() {
    this._unsubscribe();
  }

  _menu() {
    // Home Assistant's own button opens the sidebar on phones.
    if (!this._menuButton && customElements.get("ha-menu-button")) {
      this._menuButton = document.createElement("ha-menu-button");
      this._get("menu").append(this._menuButton);
    }
    if (this._menuButton) {
      this._menuButton.hass = this._hass;
      this._menuButton.narrow = this._narrow;
    }
  }

  _unsubscribe() {
    this._subscription?.then((stop) => stop()).catch(() => {});
    this._subscription = undefined;
  }

  _subscribe() {
    this._unsubscribe();
    this._subscription = this._hass.connection.subscribeMessage(
      (message) => {
        this._devices = message.devices;
        this._render();
      },
      { type: "govee_h60a1/subscribe" },
    );
    this._subscription.catch((error) => {
      this._error = error?.message ?? this._text.lost;
      this._render();
    });
  }

  _render() {
    const text = this._text;
    const device = this._device;
    this._get("empty").hidden = Boolean(device) || (!this._devices && !this._error);
    this._get("empty").textContent = this._devices ? text.empty : this._error;
    this._get("content").hidden = !device;
    if (!device) return;

    const several = this._devices.length > 1;
    const pick = this._get("pick");
    pick.hidden = !several;
    this._get("name").hidden = several;
    this._get("name").textContent = device.name;
    if (several) {
      pick.replaceChildren(...this._devices.map((each) => new Option(each.name, each.entry_id)));
      pick.value = device.entry_id;
    }
    this._get("status").textContent = `${device.model} · ${device.available ? text.connected : [text.offline, device.error].filter(Boolean).join(": ")}`;
    this._get("status").classList.toggle("bad", !device.available);
    const power = this._get("power");
    power.setAttribute("aria-pressed", device.on);
    power.setAttribute("aria-label", text.power);

    const tab = this._lab ? this._tab : "segments";
    this._get("tabs").hidden = !this._lab;
    for (const button of this.shadowRoot.querySelectorAll("nav button")) {
      button.textContent = text[button.dataset.tab];
      button.setAttribute("aria-selected", button.dataset.tab === tab);
    }
    this._get("segments").hidden = tab !== "segments";
    this._get("lab").hidden = tab !== "lab";
    this._get("segments").hass = this._hass;
    this._get("segments").device = device;
    if (this._lab) {
      this._lab.hass = this._hass;
      this._lab.device = device;
    }
  }
}

if (!customElements.get("govee-panel")) customElements.define("govee-panel", GoveePanel);
