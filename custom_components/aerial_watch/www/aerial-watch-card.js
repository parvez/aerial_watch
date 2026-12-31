/**
 * Dashboard card for Aerial Watch: live aircraft on a map, with a slider for the
 * radius. The integration loads this file by itself; there's nothing to add as
 * a resource. Plain JavaScript with no build step. The map is Leaflet, from the
 * same folder.
 */

// While it starts, Home Assistant replaces the browser's list of elements. Cards
// defined before that are lost ("Configuration error"), and this file can load
// first. So nothing below runs until Home Assistant's own element is there. The
// time limit is for pages without it, such as a dashboard on a Cast device.
await Promise.race([
  customElements.whenDefined("home-assistant"),
  new Promise((resolve) => setTimeout(resolve, 5000)),
]);

const DOMAIN = "aerial_watch";
const METERS = 1609.344;
const LIST_LENGTH = 8;
const LEAFLET = (file) => new URL(`${file}?v=1.9.4`, import.meta.url).href;

const SHAPES = {
  // These point north. They're turned to the way it flies, except for a balloon.
  plane: "M16 1.5c1.3 0 2 1.7 2 3.6v6.3l11 7v2.8l-11-3.6v7l3.4 2.6v2.3L16 28l-5.4 1.5v-2.3L14 24.6v-7L3 21.2v-2.8l11-7V5.1c0-1.9.7-3.6 2-3.6z",
  helicopter: "M16 8c2.6 0 4.2 2.4 4.2 5.4 0 2.7-1.3 4.7-3.2 5.3V26h3v2h-8v-2h3v-7.3c-1.9-.6-3.2-2.6-3.2-5.3C11.8 10.4 13.4 8 16 8zM5 3.6 16 12 27 3.6l1.3 1.7L18.1 13.4l10.2 7.9-1.3 1.7L16 14.9 5 23l-1.3-1.7 10.2-7.9L3.7 5.3z",
  glider: "M16 5c.9 0 1.3 1.3 1.3 3v2.8L31 13v2l-13.7-.5-.6 10 3.3 1v1.5h-8v-1.5l3.3-1-.6-10L1 15v-2l13.7-2.2V8c0-1.7.4-3 1.3-3z",
  balloon: "M16 2c5.5 0 9.5 4 9.5 9 0 4.5-4 8.5-6.5 11h-6c-2.5-2.5-6.5-6.5-6.5-11 0-5 4-9 9.5-9zM13 24h6v5h-6z",
  drone: "M8 3.5a4.5 4.5 0 0 1 4.3 5.8l2 2h3.4l2-2a4.5 4.5 0 1 1 3 3l-2 2v3.4l2 2a4.5 4.5 0 1 1-3 3l-2-2h-3.4l-2 2a4.5 4.5 0 1 1-3-3l2-2v-3.4l-2-2A4.5 4.5 0 1 1 8 3.5z",
};

const CSS = `
  :host { display: block; --plane: #0277bd; --star: #e65100; --alarm: #c62828; }
  :host(.dark) { --plane: #4fc3f7; --star: #ffb300; --alarm: #ff6e6e; }
  ha-card { overflow: hidden; height: 100%; box-sizing: border-box; }
  .map { height: 420px; isolation: isolate; background: #ddd; }
  :host(.dark) .map { background: #222; }
  :host(.dark) .leaflet-tile-pane { filter: invert(1) hue-rotate(180deg) brightness(.85) contrast(.9) saturate(.5); }
  .leaflet-container { font: inherit; font-size: 12px; }
  .marker { color: var(--plane); }
  .marker svg { display: block; width: 100%; height: 100%; fill: currentColor; stroke: #fff; stroke-width: 1.2;
    filter: drop-shadow(0 1px 1px rgba(0,0,0,.45)); }
  :host(.dark) .marker svg { stroke: #111; }
  .marker.tracked { color: var(--star); }
  .marker.alarm { color: var(--alarm); }
  .marker.selected svg { stroke-width: 2.5; }
  .home { color: var(--primary-text-color); font-size: 20px; line-height: 24px; text-align: center; }
  .home svg { width: 24px; height: 24px; fill: #37474f; stroke: #fff; stroke-width: 1; }
  :host(.dark) .home svg { fill: #eceff1; stroke: #111; }
  .leaflet-tooltip.name { padding: 1px 5px; border: 0; border-radius: 4px; font-size: 11px; font-weight: 500;
    background: var(--card-background-color, #fff); color: var(--primary-text-color, #111); box-shadow: 0 1px 2px rgba(0,0,0,.35); }
  .leaflet-tooltip.name::before { display: none; }
  .radius { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 14px 16px 4px;
    font-size: 15px; font-weight: 500; color: var(--primary-text-color); }
  .radius input { appearance: none; width: 100%; height: 28px; margin: 0; background: none; cursor: pointer; }
  .radius input::-webkit-slider-runnable-track { height: 6px; border-radius: 3px; background: linear-gradient(to right, var(--primary-color) var(--done, 0%), var(--divider-color) var(--done, 0%)); }
  .radius input::-webkit-slider-thumb { appearance: none; width: 22px; height: 22px; margin-top: -8px; border: 0; border-radius: 50%; background: var(--primary-color); }
  .radius input::-moz-range-track { height: 6px; border-radius: 3px; background: var(--divider-color); }
  .radius input::-moz-range-progress { height: 6px; border-radius: 3px; background: var(--primary-color); }
  .radius input::-moz-range-thumb { width: 22px; height: 22px; border: 0; border-radius: 50%; background: var(--primary-color); }
  .radius output { min-width: 5em; text-align: end; font-variant-numeric: tabular-nums; }
  .info { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 4px 16px; padding: 0 16px 10px;
    font-size: 13px; color: var(--secondary-text-color); }
  .info select { margin-inline-start: 6px; padding: 5px 8px; border: 1px solid var(--divider-color); border-radius: 8px; font: inherit;
    color: var(--primary-text-color); background: var(--card-background-color, #fff); cursor: pointer; }
  .status.bad { color: var(--error-color, #c62828); }
  button { font: inherit; color: var(--primary-text-color); background: none; border: 0; cursor: pointer; }
  button:focus-visible, input:focus-visible, select:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 12px; width: 100%; padding: 9px 16px; text-align: start;
    border-top: 1px solid var(--divider-color); }
  .row.selected { background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .row b { font-size: 15px; font-weight: 600; }
  .row .star { color: var(--star); }
  .row .alarm { color: var(--alarm); }
  .row small { font-size: 13px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  .row .far { text-align: end; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .more { width: 100%; padding: 11px; border-top: 1px solid var(--divider-color); color: var(--primary-color); font-weight: 500; }
  .panel { padding: 14px 16px; border-top: 1px solid var(--divider-color); }
  .panel .top { display: flex; justify-content: space-between; gap: 12px; align-items: start; }
  .panel h3 { margin: 0; font-size: 19px; font-weight: 600; }
  .panel p { margin: 2px 0 0; font-size: 14px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
  .panel .alarm { color: var(--alarm); font-weight: 600; }
  .panel .close { padding: 4px 10px; font-size: 20px; line-height: 1; }
  .body { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 10px; }
  .photo { flex: 1 1 200px; max-width: 320px; }
  .photo img { display: block; width: 100%; border-radius: 8px; }
  .photo small { font-size: 11px; color: var(--secondary-text-color); }
  dl { flex: 1 1 200px; display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 14px; margin: 0; align-content: start; font-size: 14px; }
  dt { color: var(--secondary-text-color); }
  dd { margin: 0; color: var(--primary-text-color); overflow-wrap: anywhere; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  .actions button { padding: 8px 16px; border: 1px solid var(--primary-color); border-radius: 18px; color: var(--primary-color); font-weight: 500; font-size: 14px; }
  .actions button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .error { margin-top: 8px; font-size: 13px; color: var(--error-color, #c62828); }
`;

/** Make an element. Text is always set as text, never as HTML. */
function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== ""));
  return node;
}

function button(className, focus, action, ...children) {
  const node = el("button", className, ...children);
  node.type = "button";
  node.dataset.focus = focus;
  node.addEventListener("click", action);
  return node;
}

const miles = (value) => `${value} ${value === 1 ? "mile" : "miles"}`;

const number = (value) => Math.round(value).toLocaleString();

function height(plane) {
  if (plane.ground) return "On the ground";
  if (plane.height === null) return "";
  const way = plane.climb > 300 ? " ↑" : plane.climb < -300 ? " ↓" : "";
  return `${number(plane.height)} ft${way}`;
}

const route = (plane) => (plane.route ? plane.route.map((stop) => stop.code || stop.city).join(" → ") : "");

/** Leaflet, loaded once. It leaves another Leaflet on the page alone. */
let leaflet;
function loadLeaflet() {
  leaflet ??= Promise.all([
    import(LEAFLET("leaflet.js")).then(() => window.L.noConflict()),
    fetch(LEAFLET("leaflet.css")).then((response) => response.text()),
  ]).then(([L, css]) => ({ L, css }));
  leaflet.catch(() => { leaflet = undefined; });
  return leaflet;
}

class AerialWatchCard extends HTMLElement {
  static getStubConfig() { return {}; }

  static getConfigForm() {
    const labels = { height: "Height of the map", show_list: "Show the list of aircraft" };
    return {
      schema: [
        { name: "height", selector: { number: { min: 200, max: 1200, step: 10, mode: "box", unit_of_measurement: "px" } } },
        { name: "show_list", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (field) => labels[field.name],
    };
  }

  getCardSize() { return 12; }

  getGridOptions() { return { columns: "full", min_columns: 6 }; }

  setConfig(config) {
    this._config = config;
    if (this._parts) this._configure();
  }

  set hass(hass) {
    this._hass = hass;
    this.classList.toggle("dark", !!hass.themes?.darkMode);
    this._start();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._tick(), 1000);
    this._visible = () => {
      if (document.hidden) this._unsubscribe();
      else this._start();
    };
    document.addEventListener("visibilitychange", this._visible);
    this._start();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._resize?.disconnect();
    document.removeEventListener("visibilitychange", this._visible);
    this._unsubscribe();
    this._map?.remove();
    this._map = undefined;
  }

  _unsubscribe() {
    this._stop?.();
    this._stop = undefined;
  }

  /* ---------- Start ---------- */

  _start() {
    if (!this.isConnected || !this._hass || !this._config) return;
    if (!this._parts) this._build();
    if (!this._map && !this._loading) this._openMap();
    // A tab in the background counts as closed.
    if (!this._stop && !document.hidden) this._subscribe();
  }

  _build() {
    const slider = el("input");
    Object.assign(slider, { type: "range", min: 5, max: 100, step: 1, disabled: true });
    slider.setAttribute("aria-label", "Radius in miles");
    slider.addEventListener("input", () => { this._dragging = true; this._showRadius(+slider.value); });
    slider.addEventListener("change", () => this._chooseRadius(+slider.value));
    const parts = {
      map: el("div", "map"), slider, miles: el("output", "", "–"),
      status: el("div", "status", "Looking for aircraft…"), background: el("select"), panel: el("div"), list: el("div"), css: el("style"),
    };
    parts.background.disabled = true;
    parts.background.addEventListener("change", () => this._ask({ type: `${DOMAIN}/background`, minutes: +parts.background.value }));
    this._parts = parts;
    this.attachShadow({ mode: "open" }).append(parts.css, el("style", "", CSS), el("ha-card", "",
      parts.map, el("label", "radius", "Radius", slider, parts.miles),
      el("div", "info", parts.status, el("label", "", "Update when closed", parts.background)), parts.panel, parts.list));
    this._configure();
  }

  _configure() {
    this._parts.map.style.height = this._config.height ? `${this._config.height}px` : "";
    this._map?.invalidateSize();
    this._draw();
  }

  async _openMap() {
    this._loading = true;
    try {
      const { L, css } = await loadLeaflet();
      if (!this.isConnected) return;
      this._L = L;
      this._parts.css.textContent = css;
      const map = L.map(this._parts.map, { zoomSnap: 0.5, attributionControl: false });
      L.control.attribution({ prefix: false }).addTo(map);
      map.setView(this._snap?.home ?? [this._hass.config.latitude, this._hass.config.longitude], 9);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        // Home Assistant sends no referrer, and OpenStreetMap needs one.
        referrerPolicy: "strict-origin-when-cross-origin",
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
          + ' · Aircraft: <a href="https://adsb.fi" target="_blank" rel="noopener">adsb.fi</a>, <a href="https://adsb.lol" target="_blank" rel="noopener">adsb.lol</a>',
      }).addTo(map);
      map.on("dragstart", () => { if (this._follow) { this._follow = undefined; this._drawPanel(); } });
      map.on("click", () => this._select(undefined));
      this._map = map;
      this._markers = new Map();
      this._circle = undefined;
      this._resize = new ResizeObserver(() => { map.invalidateSize(); if (!this._framed) this._frame(); });
      this._resize.observe(this._parts.map);
      this._draw();
    } catch (error) {
      this._parts.map.replaceChildren(el("div", "status bad", "The map couldn't be loaded. Refresh the page to try again."));
      console.error("Aerial Watch map:", error);
    } finally {
      this._loading = false;
    }
  }

  async _subscribe() {
    let stopped = false;
    let end;
    const stop = () => { stopped = true; end?.(); };
    this._stop = stop;
    this._since = Date.now();
    try {
      // After a lost connection, Home Assistant's own code subscribes again.
      end = await this._hass.connection.subscribeMessage((snap) => { if (!stopped) this._receive(snap); }, { type: `${DOMAIN}/subscribe` });
      if (stopped) end();
    } catch {
      this._say("Aerial Watch isn't running. Trying again…", true);
      // It may still be starting, or it was reloaded.
      setTimeout(() => { if (this._stop === stop) { this._stop = undefined; this._start(); } }, 10000);
    }
  }

  _receive(snap) {
    this._snap = snap;
    // This device's clock can differ from Home Assistant's.
    this._ahead = Date.now() / 1000 - snap.now;
    if (this._selected && ![...snap.planes, ...snap.lost].some((plane) => plane.hex === this._selected)) this._selected = undefined;
    this._draw();
  }

  /* ---------- Actions ---------- */

  async _ask(message) {
    try {
      this._problem = undefined;
      return await this._hass.callWS(message);
    } catch (error) {
      this._problem = error?.message ?? "That didn't work.";
      this._drawPanel();
      return undefined;
    }
  }

  async _chooseRadius(miles) {
    this._follow = undefined;
    this._framed = false;
    await this._ask({ type: `${DOMAIN}/radius`, miles });
    this._dragging = false;
    this._draw();
  }

  async _select(hex) {
    this._selected = hex;
    this._details = undefined;
    this._problem = undefined;
    if (hex !== this._follow) this._follow = undefined;
    this._draw();
    if (!hex) return;
    const details = await this._ask({ type: `${DOMAIN}/details`, hex });
    if (this._selected !== hex) return;
    this._details = details ?? {};
    this._drawPanel();
  }

  _toggleTrack(hex, track) {
    if (!track && this._follow === hex) this._follow = undefined;
    return this._ask({ type: `${DOMAIN}/track`, hex, track });
  }

  _toggleFollow(hex) {
    this._follow = this._follow === hex ? undefined : hex;
    const plane = this._plane(hex);
    if (this._follow && plane) this._map?.setView(this._position(plane), Math.max(this._map.getZoom(), 10));
    this._drawPanel();
  }

  /* ---------- Drawing ---------- */

  _plane(hex) { return this._snap?.planes.find((plane) => plane.hex === hex); }

  /** Where a plane is by now: it kept flying since it was last heard. */
  _position(plane) {
    if (plane.ground || !plane.speed || plane.track === null) return [plane.lat, plane.lon];
    const seconds = Math.min(60, Math.max(0, Date.now() / 1000 - this._ahead - plane.seen));
    const degrees = (plane.speed * seconds) / 3600 / 69.05;
    const way = (plane.track * Math.PI) / 180;
    return [plane.lat + degrees * Math.cos(way), plane.lon + (degrees * Math.sin(way)) / Math.cos((plane.lat * Math.PI) / 180)];
  }

  _draw() {
    if (!this._snap || !this._parts) return;
    const { slider } = this._parts;
    slider.disabled = false;
    slider.min = this._snap.min_radius;
    slider.max = this._snap.max_radius;
    this._drawBackground();
    if (!this._dragging) {
      slider.value = this._snap.radius;
      this._showRadius(this._snap.radius);
    }
    this._drawPlanes();
    this._drawPanel();
    this._drawList();
    this._tick();
  }

  _drawBackground() {
    const { background } = this._parts;
    const { background: minutes, background_choices: choices } = this._snap;
    if (background.options.length !== choices.length) {
      background.replaceChildren(...choices.map((choice) => new Option(choice ? `Every ${choice} min` : "Off", choice)));
    }
    background.disabled = false;
    background.value = minutes;
  }

  _showRadius(miles) {
    const { slider } = this._parts;
    slider.style.setProperty("--done", `${((miles - slider.min) / (slider.max - slider.min)) * 100}%`);
    this._parts.miles.textContent = `${miles} miles`;
    if (!this._map) return;
    const { home } = this._snap;
    if (!this._circle) {
      const color = getComputedStyle(this).getPropertyValue("--primary-color").trim() || "#0277bd";
      this._circle = this._L.circle(home, { radius: miles * METERS, color, weight: 2, dashArray: "6 6", fillOpacity: 0.05, interactive: false }).addTo(this._map);
      const icon = this._L.divIcon({ className: "home", iconSize: [24, 24], html: '<svg viewBox="0 0 24 24"><path d="M12 3 2.500 11.500H5V20h5v-6h4v6h5v-8.500h2.500z"/></svg>' });
      this._home = this._L.marker(home, { icon, interactive: false, keyboard: false }).addTo(this._map);
    }
    this._circle.setLatLng(home).setRadius(miles * METERS);
    this._home.setLatLng(home);
    if (this._shownRadius !== miles && !this._dragging) this._framed = false;
    this._shownRadius = miles;
    if (!this._framed && !this._follow && !this._dragging) this._frame();
  }

  /** Fit the circle in the map. */
  _frame() {
    // A hidden map has no size yet; it's done when it gets one.
    if (!this._circle || this._follow || !this._parts.map.offsetHeight) return;
    this._map.invalidateSize();
    this._map.fitBounds(this._circle.getBounds(), { padding: [12, 12] });
    this._framed = true;
  }

  _drawPlanes() {
    if (!this._map) return;
    const L = this._L;
    const { planes } = this._snap;
    const here = new Set(planes.map((plane) => plane.hex));
    for (const [hex, marker] of this._markers) {
      if (here.has(hex)) continue;
      marker.trail?.remove();
      marker.remove();
      this._markers.delete(hex);
    }
    for (const plane of planes) {
      let marker = this._markers.get(plane.hex);
      if (!marker) {
        marker = L.marker(this._position(plane), { keyboard: false, bubblingMouseEvents: false }).addTo(this._map);
        marker.on("click", () => this._select(plane.hex));
        this._markers.set(plane.hex, marker);
      }
      const size = plane.tracked || plane.hex === this._selected ? 34 : 26;
      const look = [
        plane.tracked && "tracked", plane.emergency && "alarm", plane.hex === this._selected && "selected",
      ].filter(Boolean).join(" ");
      const shape = SHAPES[plane.kind] ? plane.kind : "plane";
      // With many planes the names would cover the map.
      const always = plane.tracked || plane.hex === this._selected || planes.length <= 25;
      const name = `${plane.tracked ? "★ " : ""}${plane.name}`;
      const key = [size, look, shape, Math.round(plane.track ?? 0), always, name].join("|");
      if (marker.key !== key) {
        marker.key = key;
        marker.setIcon(L.divIcon({
          className: `marker ${look}`, iconSize: [size, size],
          html: `<svg viewBox="0 0 32 32" style="transform:rotate(${shape === "balloon" ? 0 : Math.round(plane.track ?? 0)}deg)"><path d="${SHAPES[shape]}"/></svg>`,
        }));
        marker.unbindTooltip();
        marker.bindTooltip(el("span", "", name), { permanent: always, direction: "bottom", offset: [0, size / 2 - 4], className: "name" });
        marker.setZIndexOffset(plane.tracked || look ? 1000 : 0);
      }
      if (plane.trail) {
        marker.trail ??= L.polyline([], { color: "#fb8c00", weight: 3, opacity: 0.85, interactive: false }).addTo(this._map);
      } else {
        marker.trail?.remove();
        marker.trail = undefined;
      }
    }
  }

  /** Every second: move the planes along, and count the age of the data. */
  _tick() {
    if (!this._snap) return;
    const { planes, updated, ok, radius } = this._snap;
    if (this._map) {
      for (const plane of planes) {
        const marker = this._markers.get(plane.hex);
        const position = this._position(plane);
        marker?.setLatLng(position);
        marker?.trail?.setLatLngs([...plane.trail, position]);
        if (plane.hex === this._follow) this._map.panTo(position, { animate: true });
      }
    }
    const age = updated ? Math.max(0, Math.round(Date.now() / 1000 - this._ahead - updated)) : null;
    const old = age === null ? "" : age < 60 ? `${age} s ago` : `${Math.floor(age / 60)} min ago`;
    // Just opened: the first update is on its way.
    if (ok && age > 90 && Date.now() - this._since < 10000) {
      this._say("Updating…");
      return;
    }
    if (!ok || age === null || age > 90) {
      this._say(`No live data right now. Trying again…${old && ` Last update ${old}.`}`, true);
      return;
    }
    const count = planes.filter((plane) => plane.distance <= radius && !plane.ground).length;
    this._say(`${count} aircraft in range · updated ${old}`);
  }

  _say(text, bad = false) {
    this._parts.status.textContent = text;
    this._parts.status.classList.toggle("bad", bad);
  }

  /** Replace a part of the card, keeping the focus where it was. */
  _fill(part, ...children) {
    const focused = this.shadowRoot.activeElement;
    const key = part.contains(focused) ? focused.dataset.focus : undefined;
    part.replaceChildren(...children);
    if (key) [...part.querySelectorAll("[data-focus]")].find((node) => node.dataset.focus === key)?.focus({ preventScroll: true });
  }

  _drawPanel() {
    const { panel } = this._parts;
    const hex = this._selected;
    const plane = this._plane(hex);
    const lost = this._snap?.lost.find((item) => item.hex === hex);
    if (!plane && !lost) return this._fill(panel);

    const known = this._details;
    const facts = el("dl");
    const fact = (label, value) => { if (value) facts.append(el("dt", "", label), el("dd", "", value)); };
    if (plane) {
      fact("Type", plane.type || known?.type);
      fact("Airline", plane.airline);
      fact("Owner", known?.owner || plane.owner);
      fact("Registration", plane.registration || known?.registration);
      fact("Height", height(plane));
      fact("Speed", plane.speed === null ? "" : `${number(plane.speed)} mph`);
      fact("Distance", `${miles(plane.distance)} from home`);
    } else {
      fact("Type", known?.type);
      fact("Owner", known?.owner);
      fact("Registration", known?.registration);
    }
    let photo = null;
    const source = known?.photo || known?.thumbnail;
    if (source) {
      // The same picture stays in place, so it doesn't flicker at every update.
      if (this._photo?.source !== source) {
        const image = el("img");
        image.alt = `Photo of ${plane?.name ?? lost.name}`;
        image.referrerPolicy = "no-referrer";
        const node = el("div", "photo", image, el("small", "", `Photo: ${new URL(source).hostname.split(".").slice(-2).join(".")}`));
        image.addEventListener("error", () => {
          if (known.thumbnail && image.src !== known.thumbnail) image.src = known.thumbnail;
          else node.remove();
        });
        image.src = source;
        this._photo = { source, node };
      }
      photo = this._photo.node;
    }
    const tracked = plane ? plane.tracked : true;
    const stops = plane?.route?.map((stop) => (stop.city && stop.code ? `${stop.city} (${stop.code})` : stop.city || stop.code)).join(" → ");
    return this._fill(panel, el("div", "panel",
      el("div", "top",
        el("div", "",
          el("h3", "", plane?.name ?? lost.name),
          plane?.emergency ? el("p", "alarm", `${plane.emergency} (reported by the aircraft)`) : null,
          plane?.military ? el("p", "", "Military") : null,
          el("p", "", plane ? stops || (known ? "Route not known" : "Looking up the route…") : "Not heard right now. It comes back by itself.")),
        (() => { const close = button("close", "close", () => this._select(undefined), "×"); close.setAttribute("aria-label", "Close"); return close; })()),
      el("div", "body", photo, facts),
      el("div", "actions",
        button(tracked ? "on" : "", "track", () => this._toggleTrack(hex, !tracked), tracked ? "★ Tracking" : "☆ Track"),
        plane ? button(this._follow === hex ? "on" : "", "follow", () => this._toggleFollow(hex), this._follow === hex ? "Following" : "Follow") : null),
      this._problem ? el("div", "error", this._problem) : null));
  }

  _drawList() {
    const { list } = this._parts;
    if (this._config.show_list === false) return this._fill(list);
    const { planes, lost } = this._snap;
    const sorted = [...planes.filter((plane) => plane.tracked), ...planes.filter((plane) => !plane.tracked)];
    const rows = (this._all ? sorted : sorted.slice(0, LIST_LENGTH)).map((plane) => button(
      `row${plane.hex === this._selected ? " selected" : ""}`, plane.hex, () => this._select(plane.hex),
      el("span", "",
        plane.tracked ? el("span", "star", "★ ") : null, el("b", "", plane.name),
        plane.emergency ? el("b", "alarm", ` ${plane.emergency}`) : null, " ", el("span", "", route(plane)),
        el("br"), el("small", "", [plane.operator, plane.type].filter(Boolean).join(" · ") || "Type not known")),
      el("span", "far", miles(plane.distance), el("br"), el("small", "", height(plane)))));
    const gone = lost.map((plane) => button(
      `row${plane.hex === this._selected ? " selected" : ""}`, plane.hex, () => this._select(plane.hex),
      el("span", "", el("span", "star", "★ "), el("b", "", plane.name), el("br"), el("small", "", "Not heard right now"))));
    const more = sorted.length > LIST_LENGTH
      ? [button("more", "more", () => { this._all = !this._all; this._drawList(); }, this._all ? "Show fewer" : `Show all ${sorted.length}`)] : [];
    return this._fill(list, ...gone, ...rows, ...more);
  }
}

// After an update an open page can load a second version; the first one stays.
if (!customElements.get("aerial-watch-card")) {
  customElements.define("aerial-watch-card", AerialWatchCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "aerial-watch-card", name: "Aerial Watch", preview: false,
    description: "Live aircraft on a map: planes, helicopters and more, with a slider for the radius.",
    documentationURL: "https://github.com/parvez/aerial_watch#the-card",
  });
}
