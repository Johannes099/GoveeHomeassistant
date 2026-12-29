// The effect lab: <govee-effect-lab>, shown by the side panel with .hass and .device set.

const DOMAIN = "govee_h60a1";
const LIVE_DELAY = 250;

const TEXT = {
  de: {
    scenes: "Szenen", palette: "Farbeffekt", paint: "Malen", layers: "Ebenen", music: "Musik",
    own: "Eigene Effekte", none: "Noch nichts gespeichert.", all: "Alle", search: "Szene suchen",
    play: "Abspielen", edit: "Bearbeiten", remove: "Löschen", really: "Wirklich löschen?", save: "Speichern", create: "Neu",
    update: "Änderungen speichern", name: "Name", live: "Live", liveHint: "Änderungen sofort am Gerät zeigen",
    effect: "Effekt", style: "Art", add: "Hinzufügen", speed: "Tempo", colours: "Farben", brightness: "Helligkeit",
    background: "Hintergrund", brush: "Pinsel", eraser: "Radierer", fill: "Alle füllen", clear: "Alle leeren",
    paintHint: "Lichter antippen oder darüberziehen. Leere Lichter zeigen den Hintergrund.",
    template: "Vorlage", layer: "Ebene", copy: "Kopieren", area: "Bereich", start: "Beginn", width: "Breite",
    select: "Muster", priority: "Vorrang", gradient: "Helligkeit weich", distribution: "Farbverteilung",
    colourSpeed: "Farbtempo", colourHold: "Farbe halten", moveIn: "Bewegung im Bereich", moveAll: "Bereich bewegen",
    direction: "Richtung", distance: "Schrittweite", enterExit: "Ein- und auslaufen", pulse: "Helligkeitsverlauf",
    from: "Hell", to: "Dunkel", order: "Ablauf", holdHigh: "Hell halten", holdLow: "Dunkel halten",
    mode: "Modus", sensitivity: "Empfindlichkeit", calm: "Sanft", ownColour: "Feste Farbe",
    musicHint: "Reagiert auf das Mikrofon in der Steuerbox.", taken: "Diesen Namen gibt es schon.", invalidName: "Dieser Name geht nicht.",
    saved: "Gespeichert.", needName: "Gib einen Namen ein.",
    asLayers: "Als Ebenen bearbeiten", loading: "Lädt …",
    f: { fade: "Überblenden", jumping: "Springen", twinkle: "Funkeln", marquee: "Lauflicht", chasing: "Jagen",
      rainbow: "Regenbogen", crossing: "Kreuzen" },
    s: { whole: "Ganz", sections: "Abschnitte", cycle: "Reihum", straight: "Gerade", gather: "Zusammen",
      disperse: "Auseinander", clockwise: "Vorwärts", counterclockwise: "Rückwärts", default: "Standard",
      twinkle: "Funkeln", gradient: "Verlauf", breathe: "Atmen" },
    m: { energetic: "Energie", rhythm: "Rhythmus", spectrum: "Spektrum", rolling: "Rollen" },
    selects: ["Abschnitte", "Zusammenhängend", "Zufällig", "Stück und Lücke"],
    params: [["Anzahl"], ["Lichter"], ["Höchstens", "Mindestens"], ["Stück", "Lücke"]],
    distributions: ["Alle gleich", "Einzeln", "Gruppen", "Gruppen mit Verlauf"],
    directions: ["Vorwärts", "Rückwärts", "Vor und zurück", "Zurück und vor"],
    orders: ["Hell nach dunkel", "Hell, dunkel, hell", "Dunkel nach hell", "Dunkel, hell, dunkel"],
  },
  en: {
    scenes: "Scenes", palette: "Colour effect", paint: "Paint", layers: "Layers", music: "Music",
    own: "My effects", none: "Nothing saved yet.", all: "All", search: "Find a scene",
    play: "Play", edit: "Edit", remove: "Delete", really: "Really delete?", save: "Save", create: "New",
    update: "Save changes", name: "Name", live: "Live", liveHint: "Show changes on the device at once",
    effect: "Effect", style: "Style", add: "Add", speed: "Speed", colours: "Colours", brightness: "Brightness",
    background: "Background", brush: "Brush", eraser: "Eraser", fill: "Fill all", clear: "Clear all",
    paintHint: "Tap lights or drag across them. Empty lights show the background.",
    template: "Template", layer: "Layer", copy: "Copy", area: "Area", start: "Start", width: "Width",
    select: "Pattern", priority: "Priority", gradient: "Smooth brightness", distribution: "Colour distribution",
    colourSpeed: "Colour speed", colourHold: "Hold colour", moveIn: "Movement inside the area", moveAll: "Move the area",
    direction: "Direction", distance: "Step", enterExit: "Enter and exit", pulse: "Brightness course",
    from: "Bright", to: "Dark", order: "Order", holdHigh: "Hold bright", holdLow: "Hold dark",
    mode: "Mode", sensitivity: "Sensitivity", calm: "Calm", ownColour: "Fixed colour",
    musicHint: "Reacts to the microphone in the control box.", taken: "This name is taken.", invalidName: "This name cannot be used.",
    saved: "Saved.", needName: "Enter a name.",
    asLayers: "Edit as layers", loading: "Loading …",
    f: { fade: "Fade", jumping: "Jumping", twinkle: "Twinkle", marquee: "Marquee", chasing: "Chasing",
      rainbow: "Rainbow", crossing: "Crossing" },
    s: { whole: "Whole", sections: "Sections", cycle: "Cycle", straight: "Straight", gather: "Gather",
      disperse: "Disperse", clockwise: "Forwards", counterclockwise: "Backwards", default: "Default",
      twinkle: "Twinkle", gradient: "Gradient", breathe: "Breathe" },
    m: { energetic: "Energetic", rhythm: "Rhythm", spectrum: "Spectrum", rolling: "Rolling" },
    selects: ["Sections", "Connected", "Random", "Piece and gap"],
    params: [["Number"], ["Lights"], ["At most", "At least"], ["Piece", "Gap"]],
    distributions: ["All the same", "One by one", "Groups", "Groups with gradient"],
    directions: ["Forwards", "Backwards", "Forwards and back", "Back and forwards"],
    orders: ["Bright to dark", "Bright, dark, bright", "Dark to bright", "Dark, bright, dark"],
  },
};

const STYLE = `
  :host { display: block; color: var(--primary-text-color); }
  * { box-sizing: border-box; }
  h3 { margin: 0 0 12px; font-size: 1rem; font-weight: 500; }
  .card { background: var(--card-background-color); border-radius: 12px; padding: 16px; margin-bottom: 16px;
    border: 1px solid var(--divider-color); }
  .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .row + .row, label.field + .row, .row + label.field { margin-top: 12px; }
  .grow { flex: 1 1 140px; min-width: 0; }
  button { font: inherit; min-height: 40px; padding: 0 14px; border-radius: 20px; cursor: pointer;
    border: 1px solid var(--divider-color); background: transparent; color: inherit; }
  button[aria-pressed="true"], button.main { background: var(--primary-color); border-color: var(--primary-color);
    color: var(--text-primary-color, #fff); }
  button.danger { color: var(--error-color); }
  button:focus-visible, input:focus-visible, select:focus-visible { outline: 2px solid var(--primary-color);
    outline-offset: 2px; }
  input[type="text"], input[type="search"], select { font: inherit; font-size: 16px; min-height: 40px; width: 100%;
    padding: 0 12px; border-radius: 8px; border: 1px solid var(--divider-color); color: inherit;
    background: var(--primary-background-color); }
  input[type="range"] { width: 100%; min-height: 32px; accent-color: var(--primary-color); }
  input[type="color"] { width: 44px; height: 44px; padding: 2px; border-radius: 8px; background: transparent;
    border: 1px solid var(--divider-color); cursor: pointer; }
  input[type="checkbox"] { width: 20px; height: 20px; accent-color: var(--primary-color); }
  label.field { display: block; }
  label.field > span { display: flex; justify-content: space-between; font-size: .875rem;
    color: var(--secondary-text-color); margin-bottom: 4px; }
  label.check { display: inline-flex; gap: 8px; align-items: center; min-height: 40px; }
  .grid { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); margin-top: 12px; }
  .swatch { position: relative; }
  .swatch button { position: absolute; top: -8px; right: -8px; min-height: 22px; width: 22px; padding: 0; line-height: 1;
    font-size: 14px; background: var(--card-background-color); }
  .scenes { display: grid; gap: 8px; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); max-height: 60vh;
    overflow-y: auto; margin-top: 12px; }
  .scenes button { border-radius: 8px; text-align: left; overflow-wrap: anywhere; padding: 8px 12px; }
  .item { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 4px 0; }
  .item b { flex: 1 1 100%; font-weight: 400; overflow-wrap: anywhere; }
  .strip { display: grid; grid-template-columns: repeat(15, 1fr); gap: 3px; touch-action: none; user-select: none; margin: 12px 0; }
  .strip i { height: 44px; border-radius: 4px; border: 1px solid var(--divider-color);
    cursor: pointer; }
  .hint + .row { margin-top: 12px; }
  .hint { color: var(--secondary-text-color); font-size: .875rem; margin: 8px 0 0; }
  .error { color: var(--error-color); }
  fieldset { border: 1px solid var(--divider-color); border-radius: 8px; margin: 12px 0 0; padding: 12px; min-width: 0; }
  legend { padding: 0 6px; }
`;

const RAINBOW = [[255, 0, 0], [255, 127, 0], [255, 255, 0], [0, 255, 0], [0, 0, 255], [0, 255, 255], [139, 0, 255]];
const hex = (rgb) => "#" + rgb.map((value) => value.toString(16).padStart(2, "0")).join("");
const rgb = (text) => [1, 3, 5].map((at) => parseInt(text.slice(at, at + 2), 16));
const clone = (value) => JSON.parse(JSON.stringify(value));

/** Create an element: attributes, on* handlers and .properties, then children. */
function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key.startsWith(".")) node[key.slice(1)] = value;
    else if (value !== undefined && value !== false) node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

class GoveeEffectLab extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "scenes";
    this._drafts = {};
    this._category = "";
    this._search = "";
    this._layer = 0;
    this._live = true;
    this._brush = [255, 0, 0];
    this._confirm = null;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
  }

  set device(device) {
    const old = this._device;
    this._device = device;
    if (!old || old.entry_id !== device.entry_id) {
      this._info = null;
      this._drafts = {};
      this._message = null;
      this._load();
    } else if (JSON.stringify(old.items) !== JSON.stringify(device.items)) {
      this._renderOwn();
    }
  }

  disconnectedCallback() {
    clearTimeout(this._timer);
  }

  get _t() {
    return (this._hass?.language || "").startsWith("de") ? TEXT.de : TEXT.en;
  }

  _call(command, data = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${command}`, entry_id: this._device.entry_id, ...data });
  }

  async _load() {
    if (!this._hass || !this._device) return;
    const entry = this._device.entry_id;
    try {
      const info = await this._call("lab");
      if (this._device.entry_id !== entry) return;
      this._info = info;
      this._say(null);
    } catch (error) {
      this._say(error.message || String(error), true);
    }
    this._render();
  }

  // What is being built

  _draft(kind) {
    return (this._drafts[kind] ??= { id: null, name: "", data: this._fresh(kind) });
  }

  _fresh(kind) {
    if (kind === "palette") return { effects: [["fade", "whole"]], speed: 50, colours: clone(RAINBOW) };
    if (kind === "paint") {
      return { style: "clockwise", speed: 50, brightness: 100, background: [0, 0, 0],
        lights: Array(this._info.lights).fill(null) };
    }
    if (kind === "music") return { mode: "rhythm", sensitivity: 50, calm: false, colour: null };
    return { layers: clone(this._info.templates[0].layers) };
  }

  /** The draft changed: show it on the device when Live is on, but only the newest version. */
  _changed(render = false) {
    if (render) this._render();
    clearTimeout(this._timer);
    if (this._live) this._timer = setTimeout(() => this._preview(), LIVE_DELAY);
  }

  async _preview() {
    if (this._sending) {
      this._again = true;
      return;
    }
    this._sending = true;
    const { data } = this._draft(this._tab);
    await this._try(() => this._call("effects/preview", { item: { kind: this._tab, data } }));
    this._sending = false;
    if (this._again) {
      this._again = false;
      this._preview();
    }
  }

  async _try(action, done) {
    try {
      const result = await action();
      this._say(done || null);
      return result;
    } catch (error) {
      const known = { name_taken: this._t.taken, invalid_name: this._t.invalidName };
      this._say(known[error.message] || error.message || String(error), true);
      return undefined;
    }
  }

  _say(text, bad = false) {
    this._message = text && { text, bad };
    const box = this.shadowRoot.getElementById("message");
    if (box) {
      box.textContent = text || "";
      box.className = bad ? "hint error" : "hint";
    }
  }

  async _save() {
    const draft = this._draft(this._tab);
    const name = draft.name.trim();
    if (!name) {
      this._say(this._t.needName, true);
      return;
    }
    const item = { name, kind: this._tab, data: draft.data };
    if (draft.id) item.id = draft.id;
    const saved = await this._try(() => this._call("effects/save", { item }), this._t.saved);
    if (saved?.id) {
      draft.id = saved.id;
      this._render();
    }
  }

  // Small parts

  _slider(label, value, low, high, change) {
    const shown = el("b", {}, String(value));
    return el("label", { class: "field" }, el("span", {}, label, shown),
      el("input", { type: "range", min: low, max: high, ".value": value, oninput: (event) => {
        shown.textContent = event.target.value;
        change(Number(event.target.value));
        this._changed();
      } }));
  }

  _choice(label, value, options, change) {
    const known = options.some(([key]) => key === value) ? options : [...options, [value, String(value)]];
    const list = el("select", { onchange: (event) => {
      change(known[event.target.selectedIndex][0]);
      this._changed(true);
    } }, known.map(([key, text]) => el("option", { ".selected": key === value }, text)));
    return el("label", { class: "field grow" }, el("span", {}, label), list);
  }

  _check(label, value, change) {
    return el("label", { class: "check" }, el("input", { type: "checkbox", ".checked": value, onchange: (event) => {
      change(event.target.checked);
      this._changed(true);
    } }), label);
  }

  _colour(value, change, label) {
    return el("input", { type: "color", ".value": hex(value), "aria-label": label, oninput: (event) => {
      change(rgb(event.target.value));
      this._changed();
    } });
  }

  _colours(list, most, least = 1) {
    const t = this._t;
    return el("div", { class: "row" }, list.map((colour, index) => el("span", { class: "swatch" },
      this._colour(colour, (value) => { list[index] = value; }, `${t.colours} ${index + 1}`),
      list.length > least && el("button", { "aria-label": `${t.remove} ${index + 1}`, onclick: () => {
        list.splice(index, 1);
        this._changed(true);
      } }, "×"))),
    list.length < most && el("button", { "aria-label": `${t.colours}: ${t.add}`, onclick: () => {
      list.push(clone(RAINBOW[list.length % RAINBOW.length]));
      this._changed(true);
    } }, "+"));
  }

  // Tabs

  _render() {
    const t = this._t;
    const root = this.shadowRoot;
    const scroll = root.querySelector(".scenes")?.scrollTop;
    root.replaceChildren(el("style", {}, STYLE));
    if (this._info) {
      const tabs = ["scenes", ...this._info.kinds];
      if (!tabs.includes(this._tab)) this._tab = "scenes";
      root.append(el("div", { class: "card", id: "own" }));
      this._renderOwn();
      root.append(el("div", { class: "row", role: "group", style: "margin-bottom:16px" }, tabs.map((tab) => el("button", {
        "aria-pressed": String(tab === this._tab), onclick: () => {
          clearTimeout(this._timer);
          this._tab = tab;
          this._say(null);
          this._render();
        } }, t[tab]))));
      root.append(this._tab === "scenes" ? this._scenes() : this._editor());
    }
    const message = this._message || (this._info ? null : { text: t.loading });
    root.append(el("p", { id: "message", role: "status", class: message?.bad ? "hint error" : "hint" }, message?.text || ""));
    if (scroll) root.querySelector(".scenes")?.scrollTo(0, scroll);
  }

  _renderOwn() {
    const box = this.shadowRoot.getElementById("own");
    if (!box || !this._info) return;
    const t = this._t;
    const items = (this._device.items || []).filter((item) => this._info.kinds.includes(item.kind));
    box.replaceChildren(el("h3", {}, t.own), ...(items.length ? items.map((item) => el("div", { class: "item" },
      el("b", {}, item.name),
      el("button", { onclick: () => this._try(() => this._call("effects/apply", { item_id: item.id })) }, t.play),
      el("button", { onclick: () => {
        this._drafts[item.kind] = { id: item.id, name: item.name, data: clone(item.data) };
        this._tab = item.kind;
        this._layer = 0;
        this._render();
      } }, t.edit),
      el("button", { class: "danger", onclick: () => {
        if (this._confirm !== item.id) {
          this._confirm = item.id;
          this._renderOwn();
          return;
        }
        this._confirm = null;
        for (const draft of Object.values(this._drafts)) if (draft.id === item.id) draft.id = null;
        this._try(() => this._call("effects/delete", { item_id: item.id }));
        this._renderOwn();
      } }, this._confirm === item.id ? t.really : t.remove))) : [el("p", { class: "hint" }, t.none)]));
  }

  _scenes() {
    const t = this._t;
    const { scenes, kinds } = this._info;
    const list = el("div", { class: "scenes" });
    const fill = () => list.replaceChildren(...scenes
      .filter((scene) => (!this._category || scene.category === this._category)
        && scene.name.toLowerCase().includes(this._search.toLowerCase()))
      .map((scene) => el("button", { "aria-pressed": String(scene.name === this._scene), onclick: async () => {
        this._scene = scene.name;
        this._render();
        await this._try(() => this._call("effects/preview", { item: { kind: "scene", data: { name: scene.name } } }));
      } }, scene.name)));
    fill();
    const chosen = scenes.find((scene) => scene.name === this._scene);
    return el("div", { class: "card" },
      el("div", { class: "row" },
        el("select", { class: "grow", "aria-label": t.scenes, onchange: (event) => {
          this._category = event.target.value;
          fill();
        } }, el("option", { value: "" }, t.all), [...new Set(scenes.map((scene) => scene.category))].map((name) =>
          el("option", { value: name, ".selected": name === this._category }, name))),
        el("input", { class: "grow", type: "search", placeholder: t.search, "aria-label": t.search, ".value": this._search,
          oninput: (event) => {
            this._search = event.target.value;
            fill();
          } })),
      list,
      chosen?.layered && kinds.includes("layers") && el("div", { class: "row", style: "margin-top:12px" },
        el("button", { onclick: async () => {
          const layers = await this._try(() => this._call("lab/scene", { name: chosen.name }));
          if (!layers) return;
          this._drafts.layers = { id: null, name: chosen.name, data: { layers } };
          this._tab = "layers";
          this._layer = 0;
          this._render();
        } }, `${chosen.name}: ${t.asLayers}`)));
  }

  _editor() {
    const t = this._t;
    const draft = this._draft(this._tab);
    return el("div", { class: "card" },
      this[`_${this._tab}`](draft.data),
      el("div", { class: "row", style: "margin-top:20px" },
        el("label", { class: "check", title: t.liveHint }, el("input", { type: "checkbox", ".checked": this._live,
          onchange: (event) => {
            this._live = event.target.checked;
            this._changed();
          } }), t.live),
        el("button", { onclick: () => this._preview() }, t.play)),
      el("div", { class: "row" },
        el("input", { class: "grow", type: "text", placeholder: t.name, "aria-label": t.name, ".value": draft.name,
          maxlength: 60, oninput: (event) => { draft.name = event.target.value; } }),
        el("button", { class: "main", onclick: () => this._save() }, draft.id ? t.update : t.save),
        draft.id && el("button", { onclick: () => {
          delete this._drafts[this._tab];
          this._layer = 0;
          this._render();
        } }, t.create)));
  }

  _palette(data) {
    const t = this._t;
    const { families } = this._info;
    const crossing = data.effects[0][0] === "crossing";
    return [
      data.effects.map((effect, index) => el("div", { class: "row" },
        this._choice(t.effect, effect[0], Object.keys(families)
          .filter((name) => name !== "crossing" || data.effects.length === 1).map((name) => [name, t.f[name]]), (name) => {
          data.effects[index] = [name, families[name][0]];
          if (name === "crossing") data.colours.splice(3);
        }),
        this._choice(t.style, effect[1], families[effect[0]].map((name) => [name, t.s[name]]), (style) => {
          effect[1] = style;
        }),
        data.effects.length > 1 && el("button", { "aria-label": `${t.remove} ${index + 1}`, onclick: () => {
          data.effects.splice(index, 1);
          this._changed(true);
        } }, "×"))),
      !crossing && data.effects.length < 4 && el("div", { class: "row" }, el("button", { onclick: () => {
        data.effects.push(["fade", "whole"]);
        this._changed(true);
      } }, `+ ${t.effect}`)),
      el("div", { class: "grid" }, this._slider(t.speed, data.speed, 0, 100, (value) => { data.speed = value; })),
      el("fieldset", {}, el("legend", {}, t.colours), this._colours(data.colours, crossing ? 3 : 8)),
    ];
  }

  _paint(data) {
    const t = this._t;
    const lights = data.lights.map((colour, index) => el("i", { "data-index": index, title: index + 1 }));
    const draw = () => lights.forEach((light, index) => {
      light.style.background = hex(data.lights[index] || data.background);
      light.style.opacity = data.lights[index] ? 1 : 0.45;
    });
    draw();
    const touch = (event) => {
      if (event.type === "pointermove" && !event.buttons) return;
      const index = this.shadowRoot.elementFromPoint(event.clientX, event.clientY)?.dataset?.index;
      if (index === undefined || hex(data.lights[index] || data.background) === (this._brush && hex(this._brush))) return;
      data.lights[index] = this._brush && [...this._brush];
      draw();
      this._changed();
    };
    const all = (value) => {
      data.lights = data.lights.map(() => value && [...value]);
      this._changed(true);
    };
    const brush = this._brush || this._lastBrush || [255, 0, 0];
    return [
      el("div", { class: "row" },
        el("input", { type: "color", ".value": hex(brush), "aria-label": t.brush, oninput: (event) => {
          this._brush = rgb(event.target.value);
        } }),
        el("button", { "aria-pressed": String(!!this._brush), onclick: () => {
          this._brush = brush;
          this._render();
        } }, t.brush),
        el("button", { "aria-pressed": String(!this._brush), onclick: () => {
          this._lastBrush = brush;
          this._brush = null;
          this._render();
        } }, t.eraser),
        el("button", { onclick: () => all(this._brush || brush) }, t.fill),
        el("button", { onclick: () => all(null) }, t.clear)),
      el("div", { class: "strip", onpointerdown: (event) => {
        event.target.releasePointerCapture?.(event.pointerId);
        touch(event);
      }, onpointermove: touch }, lights),
      el("p", { class: "hint" }, t.paintHint),
      el("div", { class: "row" },
        this._choice(t.style, data.style, this._info.paint_styles.map((name) => [name, t.s[name]]), (style) => {
          data.style = style;
        }),
        el("label", { class: "check" }, this._colour(data.background, (value) => {
          data.background = value;
          draw();
        }, t.background), t.background)),
      el("div", { class: "grid" },
        this._slider(t.speed, data.speed, 0, 100, (value) => { data.speed = value; }),
        this._slider(t.brightness, data.brightness, 1, 100, (value) => { data.brightness = value; })),
    ];
  }

  _music(data) {
    const t = this._t;
    return [
      el("div", { class: "row" }, this._choice(t.mode, data.mode, this._info.music_modes.map((name) => [name, t.m[name]]),
        (mode) => { data.mode = mode; })),
      el("div", { class: "grid" }, this._slider(t.sensitivity, data.sensitivity, 0, 99, (value) => {
        data.sensitivity = value;
      })),
      el("div", { class: "row" },
        data.mode === "rhythm" && this._check(t.calm, data.calm, (value) => { data.calm = value; }),
        data.mode !== "energetic" && this._check(t.ownColour, !!data.colour, (value) => {
          data.colour = value ? [255, 0, 0] : null;
        }),
        data.mode !== "energetic" && data.colour && this._colour(data.colour, (value) => { data.colour = value; },
          t.ownColour)),
      el("p", { class: "hint" }, t.musicHint),
    ];
  }

  _layers(data) {
    const t = this._t;
    const { layers } = data;
    this._layer = Math.min(this._layer, layers.length - 1);
    const layer = layers[this._layer];
    const put = (list, index) => (value) => { list[index] = value; };
    const bits = (list, index, mask, shift = 0) => (value) => {
      list[index] = (list[index] & ~mask) | (Number(value) << shift);
    };
    const [kind] = layer.select;
    // A number of lights takes two bytes, the other patterns have two separate values.
    const params = kind < 2
      ? [this._slider(t.params[kind][0], (layer.select[1] << 8) | layer.select[2], kind, this._info.lights, (value) => {
        layer.select[1] = value >> 8;
        layer.select[2] = value & 255;
      })]
      : (t.params[kind] || []).map((label, index) => this._slider(label, layer.select[index + 1], 0, this._info.lights,
        put(layer.select, index + 1)));
    const move = (title, values) => el("fieldset", {}, el("legend", {}, this._check(title, !!(values[0] & 16),
      bits(values, 0, 16, 4))),
    !!(values[0] & 16) && [
      el("div", { class: "row" },
        this._choice(t.direction, values[0] & 3, t.directions.map((text, index) => [index, text]), bits(values, 0, 3)),
        this._check(t.enterExit, !!(values[0] & 4), bits(values, 0, 4, 2))),
      el("div", { class: "grid" },
        this._slider(t.distance, values[1], 0, Math.max(values[1], this._info.lights - 2), put(values, 1)),
        this._slider(t.speed, values[2], 0, 255, put(values, 2))),
    ]);
    return [
      el("div", { class: "row" }, this._choice(t.template, -1, [[-1, "–"],
        ...this._info.templates.map((template, index) => [index, template.name])], (index) => {
        if (index >= 0) data.layers = clone(this._info.templates[index].layers);
        this._layer = 0;
      })),
      el("div", { class: "row" },
        layers.map((_, index) => el("button", { "aria-pressed": String(index === this._layer), onclick: () => {
          this._layer = index;
          this._render();
        } }, `${t.layer} ${index + 1}`)),
        layers.length < 8 && el("button", { onclick: () => {
          layers.push(clone(layer));
          this._layer = layers.length - 1;
          this._changed(true);
        } }, `${t.copy} +`),
        layers.length > 1 && el("button", { class: "danger", onclick: () => {
          layers.splice(this._layer, 1);
          this._changed(true);
        } }, t.remove)),
      el("fieldset", {}, el("legend", {}, t.colours), this._colours(layer.palette, 8),
        el("div", { class: "row" }, this._choice(t.distribution, layer.distribution & 15,
          t.distributions.map((text, index) => [index, text]), (value) => {
            layer.distribution = (layer.distribution & 240) | value;
          })),
        el("div", { class: "grid" },
          this._slider(t.colourSpeed, layer.colour_speed, 0, 255, (value) => { layer.colour_speed = value; }),
          this._slider(t.colourHold, layer.colour_retention, 0, 255, (value) => { layer.colour_retention = value; }))),
      el("fieldset", {}, el("legend", {}, t.area),
        el("div", { class: "grid" },
          this._slider(`${t.start} (/10)`, layer.area[0], 0, 9, put(layer.area, 0)),
          this._slider(`${t.width} (/10)`, layer.area[1] || 10, 1, 10, put(layer.area, 1)),
          this._slider(t.priority, layer.priority, 0, Math.max(5, layer.priority), (value) => { layer.priority = value; }))),
      el("fieldset", {}, el("legend", {}, t.select),
        this._choice(t.select, kind, t.selects.map((text, index) => [index, text]), (value) => {
          layer.select = [value, ...(value < 2 ? [0, 1] : value === 2 ? [10, 5] : [3, 3])];
        }),
        el("div", { class: "grid" }, params)),
      el("fieldset", {}, el("legend", {}, t.pulse),
        this._check(t.gradient, !!(layer.flags & 2), (value) => { layer.flags = (layer.flags & ~2) | (value ? 2 : 0); }),
        layer.brightness.map((block) => [
          el("div", { class: "row" }, this._choice(t.order, block[2], t.orders.map((text, index) => [index, text]),
            put(block, 2))),
          el("div", { class: "grid" },
            this._slider(t.from, block[0], 0, 255, put(block, 0)), this._slider(t.to, block[1], 0, 255, put(block, 1)),
            this._slider(t.speed, block[3], 0, 255, put(block, 3)),
            this._slider(t.holdHigh, block[4], 0, 255, put(block, 4)),
            this._slider(t.holdLow, block[5], 0, 255, put(block, 5))),
        ]).flat()),
      move(t.moveIn, layer.move),
      move(t.moveAll, layer.move_all),
    ];
  }
}

if (!customElements.get("govee-effect-lab")) customElements.define("govee-effect-lab", GoveeEffectLab);
