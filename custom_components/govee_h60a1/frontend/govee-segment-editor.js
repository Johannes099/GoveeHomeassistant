// Paint the segments of a lamp and save the result as a snapshot, like "Subsection" in the Govee app.

const TEXTS = {
  en: {
    hint: "Tap segments to select them, then choose a colour. The lamp follows at once.",
    invert: "Invert selection",
    all: "Select all",
    none: "Select none",
    colour: "Colour",
    custom: "Other colour",
    off: "Off",
    hue: "Hue",
    saturation: "Saturation",
    level: "Relative brightness",
    master: "Brightness of the lamp",
    white: "White main light",
    whiteHint: "White lights the panel alone. As soon as you paint a segment, it goes off, as in the Govee app.",
    whiteUse: "Use white",
    save: "Save as snapshot",
    saveShort: "Save",
    name: "Name, such as 1% blue",
    saved: "Snapshots",
    savedHint: "You also find them under Effect when you hold the lamp in a dashboard.",
    nothing: "No snapshots yet.",
    replace: "Replace with what is shown",
    remove: "Delete",
    removeSure: "Really delete?",
    replaceSure: "Really replace?",
    done: "Saved",
    segment: "Segment",
    panel: "Panel",
    invalid_name: "Enter a name.",
    name_taken: "This name is taken.",
  },
  de: {
    hint: "Tippe Segmente an, um sie auszuwählen, und wähle dann eine Farbe. Die Lampe zieht sofort mit.",
    invert: "Auswahl umkehren",
    all: "Alle auswählen",
    none: "Auswahl aufheben",
    colour: "Farbe",
    custom: "Andere Farbe",
    off: "Aus",
    hue: "Farbton",
    saturation: "Sättigung",
    level: "Relative Helligkeit",
    master: "Helligkeit der Lampe",
    white: "Weißes Hauptlicht",
    whiteHint: "Weiß beleuchtet nur das Panel. Sobald du ein Segment färbst, geht es aus, wie in der Govee-App.",
    whiteUse: "Weiß verwenden",
    save: "Als Snapshot speichern",
    saveShort: "Speichern",
    name: "Name, zum Beispiel 1% blue",
    saved: "Snapshots",
    savedHint: "Du findest sie auch unter „Effekt“, wenn du im Dashboard lange auf die Lampe drückst.",
    nothing: "Noch keine Snapshots.",
    replace: "Mit dem ersetzen, was gerade zu sehen ist",
    remove: "Löschen",
    removeSure: "Wirklich löschen?",
    replaceSure: "Wirklich ersetzen?",
    done: "Gespeichert",
    segment: "Segment",
    panel: "Panel",
    invalid_name: "Gib einen Namen ein.",
    name_taken: "Diesen Namen gibt es schon.",
  },
};

const SWATCHES = ["#ff0000", "#ff7a00", "#ffd000", "#00ff00", "#00ffd0", "#0080ff", "#0000ff", "#8b00ff", "#ff00a0", "#ffffff"];
const SEND_EVERY = 80; // milliseconds between two previews while a slider moves
const SETTLE = 2500; // how long after a change the lamp's own reports are ignored
const DARK = { rgb: [0, 0, 0], kelvin: null };

const isDark = (zone) => zone.rgb.every((value) => value === 0);
const css = (rgb) => `rgb(${rgb.join(",")})`;
const fromHex = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
const toHex = (rgb) => `#${rgb.map((value) => value.toString(16).padStart(2, "0")).join("")}`;
const copy = (value) => JSON.parse(JSON.stringify(value));

function fromHsv(hue, saturation) {
  const channel = (n) => {
    const k = (n + hue / 60) % 6;
    return Math.round(255 * (1 - (saturation / 100) * Math.max(0, Math.min(k, 4 - k, 1))));
  };
  return [channel(5), channel(3), channel(1)];
}

function toHsv([red, green, blue]) {
  const max = Math.max(red, green, blue);
  const span = max - Math.min(red, green, blue);
  if (!span) return [0, 0];
  const hue =
    max === red ? (green - blue) / span : max === green ? 2 + (blue - red) / span : 4 + (red - green) / span;
  return [Math.round(((hue * 60) + 360) % 360), Math.round((span / max) * 100)];
}

// Roughly how a white temperature looks, only for the picture.
function whiteLook(kelvin) {
  const warm = Math.max(0, Math.min(1, (6500 - kelvin) / 4300));
  return [255, Math.round(249 - 100 * warm), Math.round(253 - 200 * warm)];
}

const STYLE = `
  :host { display: block; }
  p { margin: 0 0 12px; color: var(--secondary-text-color, #aaa); font-size: 14px; line-height: 1.4; }
  section { background: var(--card-background-color, #1c1c1c); border-radius: 12px; padding: 16px; margin-bottom: 16px; }
  h2 { margin: 0 0 8px; font-size: 16px; font-weight: 500; }
  button { font: inherit; cursor: pointer; color: inherit; }
  button:focus-visible, .zone:focus-visible, input:focus-visible { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
  button:disabled { opacity: .45; cursor: default; }
  .links { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 4px 8px; }
  .links button { border: 0; background: none; min-height: 40px; padding: 0 8px; color: var(--primary-color, #03a9f4); }
  svg.lamp { display: block; width: 100%; max-width: 440px; margin: 0 auto; touch-action: manipulation; user-select: none; -webkit-user-select: none; }
  .zone { cursor: pointer; stroke: var(--card-background-color, #1c1c1c); stroke-width: 1.5; }
  .zone.dark { fill: var(--secondary-background-color, #2b2b2b); }
  .edge { fill: none; stroke: var(--primary-color, #03a9f4); stroke-width: 2.5; pointer-events: none; }
  .check { pointer-events: none; }
  .check circle { fill: rgba(0,0,0,.45); stroke: #fff; stroke-width: 1; }
  .check path { fill: none; stroke: #fff; stroke-width: 1.6; }
  text { fill: var(--secondary-text-color, #aaa); font-size: 11px; text-anchor: middle; dominant-baseline: middle; pointer-events: none; }
  .swatches { display: grid; grid-template-columns: repeat(6, 1fr); gap: 10px; margin-bottom: 16px; }
  .swatch { aspect-ratio: 1; max-height: 48px; width: 100%; box-sizing: border-box; border-radius: 10px; border: 1px solid var(--divider-color, #555); padding: 0; font-size: 12px; background: none; }
  label.swatch { position: relative; display: block; cursor: pointer; background: conic-gradient(red, yellow, lime, cyan, blue, magenta, red); }
  label.swatch input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
  .slider { display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; margin-top: 12px; font-size: 14px; }
  .slider input { grid-column: 1 / -1; width: 100%; height: 32px; margin: 0; accent-color: var(--primary-color, #03a9f4); }
  .slider output { color: var(--secondary-text-color, #aaa); }
  .track { appearance: none; -webkit-appearance: none; background: none; }
  .track::-webkit-slider-runnable-track { height: 14px; border-radius: 7px; background: var(--track); }
  .track::-moz-range-track { height: 14px; border-radius: 7px; background: var(--track); }
  .track::-webkit-slider-thumb { -webkit-appearance: none; width: 26px; height: 26px; margin-top: -6px; border-radius: 50%; background: #fff; border: 1px solid #0006; box-shadow: 0 1px 4px #0008; }
  .track::-moz-range-thumb { width: 26px; height: 26px; border-radius: 50%; background: #fff; border: 1px solid #0006; }
  .main { min-height: 44px; border: 0; border-radius: 22px; padding: 0 20px; background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  .plain { min-height: 40px; border: 1px solid var(--divider-color, #555); border-radius: 20px; padding: 0 16px; background: none; margin-top: 8px; }
  form { display: flex; flex-wrap: wrap; gap: 8px; }
  form input { flex: 1 1 180px; min-width: 0; min-height: 44px; box-sizing: border-box; padding: 0 14px; font: inherit; font-size: 16px; border-radius: 22px; border: 1px solid var(--divider-color, #555); background: var(--primary-background-color, #111); color: inherit; }
  .message { min-height: 20px; margin: 8px 0 0; font-size: 14px; }
  .message.bad { color: var(--error-color, #e57373); }
  ul { list-style: none; margin: 0; padding: 0; }
  li { display: flex; align-items: center; gap: 4px; border-top: 1px solid var(--divider-color, #333); }
  li .show { flex: 1; min-width: 0; display: flex; align-items: center; gap: 12px; min-height: 60px; border: 0; background: none; text-align: left; padding: 0; }
  li .show span { overflow: hidden; text-overflow: ellipsis; }
  li.active .show span { color: var(--primary-color, #03a9f4); font-weight: 500; }
  li svg { width: 40px; height: 40px; flex: none; }
  .icon { min-width: 44px; height: 44px; padding: 0 8px; border: 0; background: none; border-radius: 22px; color: var(--secondary-text-color, #aaa); font-size: 13px; }
  .icon svg { width: 22px; height: 22px; fill: currentColor; display: block; margin: auto; }
  .icon.sure { background: var(--error-color, #c62828); color: #fff; }
  [hidden] { display: none !important; }
`;

const ICONS = {
  replace: "M17 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V7l-4-4m-5 16a3 3 0 1 1 0-6 3 3 0 0 1 0 6m3-10H5V5h10v4z",
  remove: "M19 4h-3.5l-1-1h-5l-1 1H5v2h14M6 19a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7H6v12z",
};

const point = (radius, angle) => {
  const radians = ((angle - 90) * Math.PI) / 180;
  return [200 + radius * Math.cos(radians), 200 + radius * Math.sin(radians)];
};

// Shape, label position and centre of every zone. A lamp with a panel is a ring, any other one a strip.
function layout(device) {
  const count = device.segments;
  const zones = [];
  if (device.panel_zone === null || device.panel_zone === undefined) {
    const width = 380 / count;
    for (let index = 0; index < count; index++) {
      const x = 10 + index * width;
      zones.push({ d: `M${x} 30h${width}v44h${-width}z`, centre: [x + width / 2, 52], label: [x + width / 2, 90] });
    }
    return { box: "0 14 400 90", zones };
  }
  const step = 360 / count;
  for (let index = 0; index < count; index++) {
    const [from, to] = [index * step, (index + 1) * step];
    const [a, b, c, e] = [point(158, from), point(158, to), point(116, to), point(116, from)];
    zones[index] = {
      d: `M${a}A158 158 0 0 1 ${b}L${c}A116 116 0 0 0 ${e}z`,
      centre: point(137, (from + to) / 2),
      label: point(178, (from + to) / 2),
    };
  }
  zones[device.panel_zone] = {
    d: "M200 104a96 96 0 1 1 0 192a96 96 0 1 1 0-192z",
    centre: [200, 192],
    label: [200, 222],
  };
  return { box: "4 4 392 392", zones };
}

const shade = (zone) => css(zone.kelvin ? whiteLook(zone.kelvin) : zone.rgb);

class GoveeSegmentEditor extends HTMLElement {
  constructor() {
    super();
    this._selected = new Set();
    this._touched = 0;
    this.attachShadow({ mode: "open" });
  }

  set hass(hass) {
    this._hass = hass;
  }

  set device(device) {
    const other = this._device?.entry_id !== device.entry_id || this._language !== this._hass?.language;
    this._device = device;
    if (other) {
      this._touched = 0;
      this._state = copy(device.state);
      this._selected = new Set(device.state.zones.map((_, index) => index).filter((index) => index !== device.panel_zone));
      this._build();
    } else if (Date.now() - this._touched > SETTLE) {
      this._state = copy(device.state);
    }
    this._render();
  }

  get device() {
    return this._device;
  }

  get _text() {
    return TEXTS[this._hass?.language?.startsWith("de") ? "de" : "en"];
  }

  _get(id) {
    return this.shadowRoot.getElementById(id);
  }

  get _white() {
    const panel = this._state.zones[this._device.panel_zone];
    return panel?.kelvin ?? null;
  }

  _build() {
    this._language = this._hass?.language;
    this._itemsShown = undefined;
    const text = this._text;
    const { box, zones } = layout(this._device);
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <section>
        <p>${text.hint}</p>
        <div class="links"><button id="invert">${text.invert}</button><button id="all"></button></div>
        <svg class="lamp" viewBox="${box}">
          ${zones.map((zone, index) => `<path class="zone" data-zone="${index}" d="${zone.d}" tabindex="0" role="checkbox"/>`).join("")}
          ${zones.map((zone, index) => `<path class="edge" data-edge="${index}" d="${zone.d}"/>
            <g class="check" data-check="${index}" transform="translate(${zone.centre})"><circle r="8"/><path d="M-3.5 0l2.5 2.5 4.5-5"/></g>
            <text data-label="${index}" x="${zone.label[0]}" y="${zone.label[1]}"></text>`).join("")}
        </svg>
      </section>
      <section id="paint">
        <h2>${text.colour}</h2>
        <div class="swatches">
          ${SWATCHES.map((colour) => `<button class="swatch" data-colour="${colour}" style="background:${colour}" aria-label="${colour}"></button>`).join("")}
          <label class="swatch" title="${text.custom}"><input type="color" id="custom" aria-label="${text.custom}"></label>
          <button class="swatch" id="off">${text.off}</button>
        </div>
        <label class="slider">${text.hue}<output></output><input class="track" id="hue" type="range" min="0" max="359"
          style="--track:linear-gradient(90deg,red,yellow,lime,cyan,blue,magenta,red)"></label>
        <label class="slider">${text.saturation}<output id="saturationText"></output><input class="track" id="saturation" type="range" min="0" max="100"></label>
        <label class="slider" id="levelBox">${text.level}<output id="levelText"></output><input id="level" type="range" min="1" max="100"></label>
      </section>
      <section>
        <label class="slider" style="margin-top:0">${text.master}<output id="masterText"></output><input id="master" type="range" min="1" max="100"></label>
      </section>
      <section id="whiteBox">
        <h2>${text.white}</h2>
        <p>${text.whiteHint}</p>
        <label class="slider"><span></span><output id="kelvinText"></output><input class="track" id="kelvin" type="range" step="100"
          style="--track:linear-gradient(90deg,${css(whiteLook(2200))},${css(whiteLook(6500))})" aria-label="${text.white}"></label>
        <button class="plain" id="useWhite">${text.whiteUse}</button>
      </section>
      <section>
        <h2>${text.save}</h2>
        <form id="form"><input id="name" maxlength="60" autocomplete="off" aria-label="${text.name}" placeholder="${text.name}"><button class="main">${text.saveShort}</button></form>
        <div class="message" id="message" role="status"></div>
        <h2 style="margin-top:16px">${text.saved}</h2>
        <p>${text.savedHint}</p>
        <ul id="items"></ul>
      </section>`;

    for (const path of this.shadowRoot.querySelectorAll(".zone")) {
      const index = Number(path.dataset.zone);
      const toggle = () => {
        if (!this._selected.delete(index)) this._selected.add(index);
        this._render();
      };
      path.addEventListener("click", toggle);
      path.addEventListener("keydown", (event) => {
        if (event.key !== " " && event.key !== "Enter") return;
        event.preventDefault();
        toggle();
      });
    }
    this._get("invert").addEventListener("click", () => {
      this._selected = new Set(this._state.zones.map((_, index) => index).filter((index) => !this._selected.has(index)));
      this._render();
    });
    this._get("all").addEventListener("click", () => {
      const everything = this._selected.size === this._state.zones.length;
      this._selected = new Set(everything ? [] : this._state.zones.keys());
      this._render();
    });
    for (const button of this.shadowRoot.querySelectorAll("[data-colour]")) {
      button.addEventListener("click", () => this._paint(fromHex(button.dataset.colour)));
    }
    this._get("custom").addEventListener("input", (event) => this._paint(fromHex(event.target.value)));
    this._get("off").addEventListener("click", () => this._paint(DARK.rgb));
    for (const id of ["hue", "saturation"]) {
      this._get(id).addEventListener("input", () =>
        this._paint(fromHsv(Number(this._get("hue").value), Number(this._get("saturation").value)), true),
      );
    }
    this._get("level").addEventListener("input", (event) => {
      this._change(() => {
        for (const index of this._selected) this._state.zones[index].brightness = Number(event.target.value);
      });
    });
    this._get("master").addEventListener("input", (event) => {
      this._change(() => (this._state.brightness = Number(event.target.value)));
    });
    const white = () => this._useWhite(Number(this._get("kelvin").value));
    this._get("kelvin").addEventListener("input", white);
    this._get("useWhite").addEventListener("click", white);
    this._get("form").addEventListener("submit", (event) => {
      event.preventDefault();
      this._save(this._get("name").value).then((saved) => {
        if (saved) this._get("name").value = "";
      });
    });
  }

  _change(edit) {
    edit();
    this._touched = Date.now();
    this._render();
    this._preview();
  }

  _paint(rgb, fromSlider = false) {
    if (!this._selected.size) return;
    this._fromSlider = fromSlider;
    this._change(() => {
      // Colour mode switches the white main light off, and next to it the ring was dark.
      if (this._white) for (const zone of this._state.zones) Object.assign(zone, copy(DARK));
      for (const index of this._selected) Object.assign(this._state.zones[index], { rgb: [...rgb], kelvin: null });
    });
    this._fromSlider = false;
  }

  _useWhite(kelvin) {
    this._change(() => {
      for (const zone of this._state.zones) Object.assign(zone, { rgb: whiteLook(kelvin), kelvin });
    });
  }

  _call(type, data) {
    return this._hass.connection.sendMessagePromise({
      type: `govee_h60a1/effects/${type}`,
      entry_id: this._device.entry_id,
      ...data,
    });
  }

  // One preview at a time; what changes meanwhile goes out as the next one.
  async _preview() {
    this._waiting = true;
    if (this._sending) return;
    this._sending = true;
    while (this._waiting) {
      this._waiting = false;
      const pause = new Promise((resolve) => setTimeout(resolve, SEND_EVERY));
      try {
        await this._call("preview", { item: { kind: "snapshot", data: this._data() } });
        this._say("");
      } catch (error) {
        this._say(error.message, true);
      }
      this._touched = Date.now();
      await pause;
    }
    this._sending = false;
  }

  _data() {
    const data = copy(this._state);
    for (const zone of data.zones) if (isDark(zone)) Object.assign(zone, copy(DARK), { brightness: 100 });
    return data;
  }

  _say(message, bad = false) {
    const line = this._get("message");
    line.textContent = this._text[message] ?? message;
    line.classList.toggle("bad", bad);
  }

  async _save(name, id = null) {
    try {
      await this._call("save", { item: { id, name, kind: "snapshot", data: this._data() } });
      this._say("done");
      return true;
    } catch (error) {
      this._say(error.message, true);
      return false;
    }
  }

  async _run(action) {
    try {
      await action();
      this._say("");
    } catch (error) {
      this._say(error.message, true);
    }
  }

  _render() {
    const { zones } = this._state;
    const ringDark = this._white !== null;
    zones.forEach((zone, index) => {
      const find = (name) => this.shadowRoot.querySelector(`[data-${name}="${index}"]`);
      const dark = isDark(zone) || (ringDark && index !== this._device.panel_zone);
      const chosen = this._selected.has(index);
      const path = find("zone");
      path.classList.toggle("dark", dark);
      path.style.fill = dark ? "" : shade(zone);
      path.style.fillOpacity = dark ? 1 : 0.35 + (0.65 * zone.brightness) / 100;
      path.setAttribute("aria-checked", chosen);
      const isPanel = index === this._device.panel_zone;
      path.setAttribute("aria-label", isPanel ? this._text.panel : `${this._text.segment} ${index + 1}`);
      find("check").toggleAttribute("hidden", !chosen);
      find("check").style.display = chosen ? "" : "none";
      find("edge").style.display = chosen ? "" : "none";
      const label = find("label");
      label.textContent = dark ? "–" : `${zone.brightness}${this._device?.panel_zone == null ? "" : "%"}`;
      // On a lit panel the label needs contrast.
      label.style.fill = isPanel && !dark ? "#111" : "";
    });

    const everything = this._selected.size === zones.length;
    this._get("all").textContent = everything ? this._text.none : this._text.all;
    for (const input of this._get("paint").querySelectorAll("button, input")) input.disabled = !this._selected.size;
    const first = [...this._selected].sort((a, b) => a - b).map((index) => zones[index]);
    const shown = first.find((zone) => !isDark(zone)) ?? first[0];
    if (shown) {
      if (!this._fromSlider && !isDark(shown)) {
        const [hue, saturation] = toHsv(shown.rgb);
        if (saturation) this._get("hue").value = hue;
        this._get("saturation").value = saturation;
        this._get("custom").value = toHex(shown.rgb);
      }
      this._get("level").value = shown.brightness;
      this._get("levelText").textContent = `${shown.brightness}%`;
    }
    this._get("saturationText").textContent = `${this._get("saturation").value}%`;
    this._get("saturation").style.setProperty("--track", `linear-gradient(90deg,#fff,${css(fromHsv(Number(this._get("hue").value), 100))})`);
    this._get("master").value = this._state.brightness;
    this._get("masterText").textContent = `${this._state.brightness}%`;

    // A bulb has one colour and one brightness.
    this._get("levelBox").hidden = this._device.segments === 1;
    this._get("whiteBox").hidden = this._device.panel_zone === null || this._device.panel_zone === undefined;
    const kelvin = this._get("kelvin");
    kelvin.min = this._device.min_kelvin;
    kelvin.max = this._device.max_kelvin;
    if (this._white) kelvin.value = this._white;
    this._get("kelvinText").textContent = `${kelvin.value} K`;
    this._get("useWhite").hidden = this._white !== null;
    this._renderItems();
  }

  _renderItems() {
    const items = this._device.items.filter((item) => item.kind === "snapshot");
    // Rebuild only after a change, so that a "Really delete?" stays.
    const key = JSON.stringify([items, this._device.effect]);
    if (key === this._itemsShown) return;
    this._itemsShown = key;
    const { box, zones } = layout(this._device);
    const list = this._get("items");
    list.replaceChildren();
    if (!items.length) {
      const empty = document.createElement("p");
      empty.textContent = this._text.nothing;
      list.append(empty);
    }
    for (const item of items) {
      const row = document.createElement("li");
      row.classList.toggle("active", item.name === this._device.effect);
      const white = item.data.zones[this._device.panel_zone]?.kelvin;
      const picture = zones
        .map((zone, index) => {
          const look = item.data.zones[index];
          const dark = isDark(look) || (white && index !== this._device.panel_zone);
          return `<path class="zone ${dark ? "dark" : ""}" d="${zone.d}" ${dark ? "" : `style="fill:${shade(look)}"`}/>`;
        })
        .join("");
      const show = document.createElement("button");
      show.className = "show";
      show.innerHTML = `<svg viewBox="${box}" aria-hidden="true">${picture}</svg><span></span>`;
      show.querySelector("span").textContent = item.name;
      show.addEventListener("click", () => {
        this._touched = 0;
        this._run(() => this._call("apply", { item_id: item.id }));
      });
      row.append(
        show,
        this._twice("replace", () => this._save(item.name, item.id)),
        this._twice("remove", () => this._run(() => this._call("delete", { item_id: item.id }))),
      );
      list.append(row);
    }
  }

  // A button that asks once more, because the Home Assistant app has no dialog to spare for this.
  _twice(kind, action) {
    const button = document.createElement("button");
    const reset = () => {
      button.className = "icon";
      button.innerHTML = `<svg viewBox="0 0 24 24"><path d="${ICONS[kind]}"/></svg>`;
      button.title = this._text[kind];
      button.setAttribute("aria-label", this._text[kind]);
    };
    reset();
    button.addEventListener("click", () => {
      if (button.classList.contains("sure")) {
        reset();
        action();
        return;
      }
      button.classList.add("sure");
      button.textContent = this._text[`${kind}Sure`];
      button.removeAttribute("aria-label");
      setTimeout(reset, 4000);
    });
    return button;
  }
}

if (!customElements.get("govee-segment-editor")) customElements.define("govee-segment-editor", GoveeSegmentEditor);
