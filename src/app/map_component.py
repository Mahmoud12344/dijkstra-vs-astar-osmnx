"""Persistent interactive Leaflet route map using Streamlit Custom Components v2.

Keeps a single Leaflet map mounted across Streamlit reruns (via a WeakMap keyed
by ``parentElement``) so that:
- Picking Start and Destination caches clicks locally with 0 reruns and 0 blinks.
- Pressing "Find route" sends both coordinates once; Python computes Dijkstra / A*
  and passes the result back without rebuilding or flashing the map.
- Search playback streams visited dots smoothly on dedicated ``L.canvas()`` panes
  by incrementally appending only newly revealed dots (0 reruns during animation,
  0 map blinks), notifying Python once on completion to score game modes and
  unlock final metrics.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import streamlit as st

MAX_SAMPLED_DOTS = 1000

_MAP_HTML = """\
<div class="avengers-map-shell">
  <div class="avengers-route-bar" role="toolbar" aria-label="Route point selection">
    <div class="avengers-points">
      <div class="avengers-point-chip" data-role="start-chip">
        <span class="avengers-swatch avengers-swatch-start" aria-hidden="true"></span>
        <div class="avengers-point-meta">
          <span class="avengers-point-label">Start point <span class="avengers-next-tag" data-role="start-next">Next click</span></span>
          <code class="avengers-point-coords" data-role="start-coords">Click map to set</code>
        </div>
      </div>
      <div class="avengers-point-chip" data-role="dest-chip">
        <span class="avengers-swatch avengers-swatch-dest" aria-hidden="true"></span>
        <div class="avengers-point-meta">
          <span class="avengers-point-label">Destination <span class="avengers-next-tag" data-role="dest-next" hidden>Next click</span></span>
          <code class="avengers-point-coords" data-role="dest-coords">Click map to set</code>
        </div>
      </div>
    </div>
    <div class="avengers-route-actions">
      <button type="button" class="avengers-btn avengers-btn-primary" data-action="find" disabled>
        Find route
      </button>
      <button type="button" class="avengers-btn avengers-btn-secondary" data-action="clear" disabled>
        Clear
      </button>
    </div>
  </div>

  <div class="avengers-status-row" aria-live="polite" data-role="status-text">
    Click the map to set the start point.
  </div>

  <div class="avengers-map-stage">
    <div
      class="avengers-map-canvas"
      data-role="map-canvas"
      role="region"
      aria-label="Interactive route map of the road network"
    ></div>
    <div class="avengers-map-banner" data-role="astar-first-banner" hidden aria-live="polite">
      <span class="avengers-swatch avengers-swatch-astar" aria-hidden="true"></span>
      <span>A* reached the destination first — Dijkstra is still searching…</span>
    </div>
    <div class="avengers-map-error" data-role="map-error" hidden role="alert"></div>
  </div>

  <div class="avengers-legend-row" aria-label="Map legend">
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-start" aria-hidden="true"></span>Start</span>
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-dest" aria-hidden="true"></span>Destination</span>
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-dij" aria-hidden="true"></span>Dijkstra (explored + path)</span>
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-astar" aria-hidden="true"></span>A* (explored + path)</span>
    <span class="avengers-controls-hint">Left-click: set points · Right-click drag / 2-finger swipe / Space+drag: move · Scroll / pinch: zoom</span>
  </div>

  <div class="avengers-playback-bar" data-role="playback-bar" hidden>
    <div class="avengers-lock-notice" data-role="lock-notice" hidden></div>

    <div class="avengers-playback-header">
      <div class="avengers-live-stats">
        <span class="avengers-stat">
          <span class="avengers-stat-label">Progress</span>
          <strong class="avengers-stat-value" data-role="stat-progress">0%</strong>
        </span>
        <span class="avengers-stat">
          <span class="avengers-stat-label">Explored</span>
          <strong class="avengers-stat-value" data-role="stat-visited">0</strong>
        </span>
      </div>
      <div class="avengers-speed-group" role="group" aria-label="Playback speed">
        <span class="avengers-speed-label">Speed</span>
        <button type="button" class="avengers-seg-btn" data-speed="Fast" aria-pressed="false">Fast</button>
        <button type="button" class="avengers-seg-btn is-active" data-speed="Normal" aria-pressed="true">Normal</button>
        <button type="button" class="avengers-seg-btn" data-speed="Slow" aria-pressed="false">Slow</button>
      </div>
    </div>

    <div class="avengers-lanes">
      <div class="avengers-lane" data-role="lane-d">
        <div class="avengers-lane-head">
          <span class="avengers-lane-title">
            <span class="avengers-swatch avengers-swatch-dij" aria-hidden="true"></span>
            Dijkstra
          </span>
          <span class="avengers-lane-count" data-role="count-d">0 / 0 nodes</span>
        </div>
        <div class="avengers-track" role="progressbar" aria-label="Dijkstra exploration progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" data-role="track-d">
          <div class="avengers-fill avengers-fill-dij" data-role="fill-d"></div>
        </div>
      </div>

      <div class="avengers-lane" data-role="lane-a">
        <div class="avengers-lane-head">
          <span class="avengers-lane-title">
            <span class="avengers-swatch avengers-swatch-astar" aria-hidden="true"></span>
            A*
          </span>
          <span class="avengers-lane-count" data-role="count-a">0 / 0 nodes</span>
        </div>
        <div class="avengers-track" role="progressbar" aria-label="A* exploration progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" data-role="track-a">
          <div class="avengers-fill avengers-fill-astar" data-role="fill-a"></div>
        </div>
      </div>
    </div>

    <div class="avengers-playback-controls">
      <button type="button" class="avengers-btn avengers-btn-primary" data-action="play">
        Auto play
      </button>
      <button type="button" class="avengers-btn avengers-btn-secondary" data-action="step">
        Next step
      </button>
      <button type="button" class="avengers-btn avengers-btn-secondary" data-action="finish">
        Finish
      </button>
      <button type="button" class="avengers-btn avengers-btn-secondary" data-action="restart">
        Restart
      </button>
    </div>
  </div>
</div>
"""

_MAP_CSS = """\
.avengers-map-shell {
  isolation: isolate;
  position: relative;
  z-index: 0;
  font-family: var(--st-font, system-ui, -apple-system, sans-serif);
  color: var(--st-text-color, #1f2328);
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
  box-sizing: border-box;
}

.avengers-map-shell *,
.avengers-map-shell *::before,
.avengers-map-shell *::after {
  box-sizing: border-box;
}

.avengers-map-shell [hidden] {
  display: none !important;
}

.avengers-map-shell .leaflet-tile-pane img,
.avengers-map-shell .leaflet-pane img {
  max-width: none !important;
  max-height: none !important;
}

.avengers-map-shell .avengers-route-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: stretch;
  justify-content: space-between;
  gap: 0.65rem;
}

.avengers-map-shell .avengers-points {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.5rem;
  flex: 1 1 22rem;
}

.avengers-map-shell .avengers-point-chip {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.5rem 0.7rem;
  border-radius: var(--st-base-radius, 0.5rem);
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.25));
  background: var(--st-secondary-background-color, rgba(128, 128, 128, 0.08));
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.avengers-map-shell .avengers-point-chip.is-next {
  border-color: var(--st-primary-color, #ff4b4b);
  box-shadow: 0 0 0 1px var(--st-primary-color, #ff4b4b);
}

.avengers-map-shell .avengers-point-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 0.12rem;
}

.avengers-map-shell .avengers-point-label {
  font-size: 0.8rem;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.avengers-map-shell .avengers-next-tag {
  font-size: 0.68rem;
  font-weight: 600;
  padding: 0.05rem 0.4rem;
  border-radius: 999px;
  background: var(--st-primary-color, #ff4b4b);
  color: #ffffff;
}

.avengers-map-shell .avengers-point-coords {
  font-family: var(--st-code-font, ui-monospace, SFMono-Regular, monospace);
  font-size: 0.76rem;
  opacity: 0.85;
  background: transparent;
  padding: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.avengers-map-shell .avengers-route-actions {
  display: flex;
  align-items: stretch;
  gap: 0.45rem;
  flex: 0 0 auto;
}

.avengers-map-shell .avengers-btn {
  appearance: none;
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.3));
  border-radius: var(--st-button-radius, var(--st-base-radius, 0.5rem));
  padding: 0.45rem 0.9rem;
  font-family: inherit;
  font-size: 0.86rem;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 120ms ease, background-color 120ms ease, border-color 120ms ease;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  min-height: 2.35rem;
}

.avengers-map-shell .avengers-btn:focus-visible,
.avengers-map-shell .avengers-seg-btn:focus-visible {
  outline: 2px solid var(--st-primary-color, #ff4b4b);
  outline-offset: 2px;
}

.avengers-map-shell .avengers-btn-primary {
  background: var(--st-primary-color, #ff4b4b);
  border-color: var(--st-primary-color, #ff4b4b);
  color: #ffffff;
}

.avengers-map-shell .avengers-btn-primary:hover:not(:disabled) {
  filter: brightness(0.95);
}

.avengers-map-shell .avengers-btn-secondary {
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, #1f2328);
}

.avengers-map-shell .avengers-btn-secondary:hover:not(:disabled) {
  border-color: var(--st-primary-color, #ff4b4b);
  color: var(--st-primary-color, #ff4b4b);
}

.avengers-map-shell .avengers-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.avengers-map-shell .avengers-status-row {
  font-size: 0.82rem;
  opacity: 0.85;
  padding: 0.1rem 0.15rem;
}

.avengers-map-shell .avengers-map-stage {
  position: relative;
  border-radius: var(--st-base-radius, 0.5rem);
  overflow: hidden;
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.25));
  background: var(--st-secondary-background-color, #eef1f5);
}

.avengers-map-shell .avengers-map-canvas {
  width: 100%;
  height: 540px;
  position: relative;
  z-index: 0;
  cursor: crosshair;
  touch-action: none;
  user-select: none;
}

.avengers-map-shell .avengers-map-canvas.is-grab {
  cursor: grab;
}

.avengers-map-shell .avengers-map-canvas.is-panning {
  cursor: grabbing !important;
}

.avengers-map-shell .avengers-map-banner {
  position: absolute;
  top: 0.75rem;
  right: 0.75rem;
  z-index: 900;
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  padding: 0.45rem 0.75rem;
  border-radius: var(--st-base-radius, 0.5rem);
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, #1f2328);
  border: 1px solid var(--st-blue-color, #4a86e8);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.16);
  font-size: 0.8rem;
  font-weight: 600;
  pointer-events: none;
}

.avengers-map-shell .avengers-map-error {
  position: absolute;
  inset: 0;
  z-index: 950;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 1.5rem;
  background: var(--st-secondary-background-color, #f6f8fa);
  color: var(--st-red-text-color, #b91c1c);
  font-weight: 600;
}

.avengers-map-shell .avengers-swatch {
  width: 0.7rem;
  height: 0.7rem;
  border-radius: 999px;
  display: inline-block;
  flex: 0 0 auto;
}

.avengers-map-shell .avengers-swatch-start {
  background: #22a06b;
  box-shadow: 0 0 0 2px rgba(34, 160, 107, 0.25);
}

.avengers-map-shell .avengers-swatch-dest {
  background: #d9383a;
  box-shadow: 0 0 0 2px rgba(217, 56, 58, 0.25);
}

.avengers-map-shell .avengers-swatch-dij {
  background: #e0605a;
}

.avengers-map-shell .avengers-swatch-astar {
  background: #4a86e8;
}

.avengers-map-shell .avengers-legend-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.9rem;
  font-size: 0.78rem;
  opacity: 0.85;
  padding: 0 0.15rem;
}

.avengers-map-shell .avengers-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
}

.avengers-map-shell .avengers-controls-hint {
  margin-left: auto;
  opacity: 0.78;
}

.avengers-map-shell .avengers-playback-bar {
  display: flex;
  flex-direction: column;
  gap: 0.7rem;
  padding: 0.8rem 0.9rem;
  border-radius: var(--st-base-radius, 0.5rem);
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.25));
  background: var(--st-secondary-background-color, rgba(128, 128, 128, 0.06));
}

.avengers-map-shell .avengers-lock-notice {
  font-size: 0.84rem;
  font-weight: 500;
  padding: 0.5rem 0.7rem;
  border-radius: var(--st-base-radius, 0.5rem);
  background: var(--st-blue-background-color, rgba(74, 134, 232, 0.12));
  color: var(--st-blue-text-color, var(--st-text-color, #1f2328));
  border: 1px solid var(--st-blue-color, rgba(74, 134, 232, 0.35));
}

.avengers-map-shell .avengers-playback-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.65rem;
}

.avengers-map-shell .avengers-live-stats {
  display: flex;
  align-items: baseline;
  gap: 1.25rem;
}

.avengers-map-shell .avengers-stat {
  display: inline-flex;
  align-items: baseline;
  gap: 0.4rem;
}

.avengers-map-shell .avengers-stat-label {
  font-size: 0.78rem;
  opacity: 0.75;
}

.avengers-map-shell .avengers-stat-value {
  font-size: 0.98rem;
  font-variant-numeric: tabular-nums;
}

.avengers-map-shell .avengers-speed-group {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}

.avengers-map-shell .avengers-speed-label {
  font-size: 0.78rem;
  opacity: 0.75;
  margin-right: 0.25rem;
}

.avengers-map-shell .avengers-seg-btn {
  appearance: none;
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.3));
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, #1f2328);
  border-radius: var(--st-button-radius, 0.4rem);
  padding: 0.25rem 0.6rem;
  font-family: inherit;
  font-size: 0.78rem;
  font-weight: 600;
  cursor: pointer;
}

.avengers-map-shell .avengers-seg-btn.is-active {
  background: var(--st-primary-color, #ff4b4b);
  border-color: var(--st-primary-color, #ff4b4b);
  color: #ffffff;
}

.avengers-map-shell .avengers-lanes {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
}

.avengers-map-shell .avengers-lane {
  display: flex;
  flex-direction: column;
  gap: 0.22rem;
}

.avengers-map-shell .avengers-lane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 0.82rem;
}

.avengers-map-shell .avengers-lane-title {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-weight: 600;
}

.avengers-map-shell .avengers-lane-count {
  font-variant-numeric: tabular-nums;
  opacity: 0.85;
}

.avengers-map-shell .avengers-track {
  height: 0.5rem;
  border-radius: 999px;
  background: var(--st-border-color, rgba(128, 128, 128, 0.22));
  overflow: hidden;
}

.avengers-map-shell .avengers-fill {
  height: 100%;
  width: 0%;
  border-radius: 999px;
  will-change: width;
}

.avengers-map-shell .avengers-fill-dij {
  background: #e0605a;
}

.avengers-map-shell .avengers-fill-astar {
  background: #4a86e8;
}

.avengers-map-shell .avengers-playback-controls {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.45rem;
}

.avengers-map-shell .avengers-pin-icon {
  background: transparent;
  border: 0;
}

@media (max-width: 640px) {
  .avengers-map-shell .avengers-points {
    grid-template-columns: 1fr;
  }
  .avengers-map-shell .avengers-playback-controls {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .avengers-map-shell .avengers-map-canvas {
    height: 440px;
  }
}
"""

_MAP_JS = """\
const LEAFLET_CSS_ID = "avengers-leaflet-css";
const LEAFLET_CSS_URL = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css";
const LEAFLET_JS_URL = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js";

const DIJ_COLOR = "#e0605a";
const DIJ_DARK = "#9c2f2a";
const AST_COLOR = "#4a86e8";
const AST_DARK = "#2a57a6";

const SPEED_DURATION_SEC = {
  Fast: 1.4,
  Normal: 3.8,
  Slow: 8.5,
};

const INSTANCES = new WeakMap();

function ensureLeaflet() {
  if (!document.getElementById(LEAFLET_CSS_ID)) {
    const link = document.createElement("link");
    link.id = LEAFLET_CSS_ID;
    link.rel = "stylesheet";
    link.href = LEAFLET_CSS_URL;
    link.crossOrigin = "";
    document.head.appendChild(link);
  }

  if (window.L) {
    return Promise.resolve(window.L);
  }

  if (!window.__avengersLeafletPromise) {
    window.__avengersLeafletPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = LEAFLET_JS_URL;
      script.async = true;
      script.crossOrigin = "";
      script.onload = () => {
        if (window.L) {
          resolve(window.L);
        } else {
          reject(new Error("Leaflet script loaded without window.L"));
        }
      };
      script.onerror = () => {
        window.__avengersLeafletPromise = null;
        reject(new Error("Could not load Leaflet map library. Check network access."));
      };
      document.head.appendChild(script);
    });
  }

  return window.__avengersLeafletPromise;
}

function makePinIcon(L, color, glyphSvg) {
  const html = `
    <svg width="28" height="36" viewBox="0 0 28 36" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M14 1C7.373 1 2 6.373 2 13c0 8.5 10.2 20.6 11.2 21.7a1.05 1.05 0 0 0 1.6 0C15.8 33.6 26 21.5 26 13 26 6.373 20.627 1 14 1Z" fill="${color}" stroke="#ffffff" stroke-width="2"/>
      ${glyphSvg}
    </svg>
  `;
  return L.divIcon({
    className: "avengers-pin-icon",
    html,
    iconSize: [28, 36],
    iconAnchor: [14, 35],
    tooltipAnchor: [0, -30],
  });
}

function fmtCoord(pt) {
  if (!pt || pt.length < 2) return "Click map to set";
  return `${Number(pt[0]).toFixed(6)}, ${Number(pt[1]).toFixed(6)}`;
}

function stopAnimation(state) {
  if (state.rafId !== null) {
    cancelAnimationFrame(state.rafId);
    state.rafId = null;
  }
  state.playing = false;
  state.lastFrameTs = null;
}

function clearRaceLayers(state) {
  stopAnimation(state);
  if (state.visitedDLayer) state.visitedDLayer.clearLayers();
  if (state.visitedALayer) state.visitedALayer.clearLayers();
  if (state.pathDLayer) state.pathDLayer.clearLayers();
  if (state.pathALayer) state.pathALayer.clearLayers();
  state.shownFloat = 0;
  state.drawnDIndex = 0;
  state.drawnAIndex = 0;
  state.pathDDrawn = false;
  state.pathADrawn = false;
}

function getBiggest(race) {
  if (!race) return 0;
  const totalD = race.show_d ? (race.dijkstra?.total || 0) : 0;
  const totalA = race.show_a ? (race.astar?.total || 0) : 0;
  return Math.max(totalD, totalA, 0);
}

function syncMarkers(state) {
  if (!state.map || !state.L || !state.markerLayer) return;
  const L = state.L;
  state.markerLayer.clearLayers();

  const start = state.draftStart;
  const dest = state.draftDest;

  if (start) {
    L.marker(start, {
      icon: state.startIcon,
      title: "Start point",
    })
      .bindTooltip("Start point", { direction: "top" })
      .addTo(state.markerLayer);
  }

  if (dest) {
    L.marker(dest, {
      icon: state.destIcon,
      title: "Destination",
    })
      .bindTooltip("Destination", { direction: "top" })
      .addTo(state.markerLayer);
  }

  const activeRace = !state.draftDirty && state.latestData?.race;
  const raceHasRendered = activeRace && (state.drawnDIndex > 0 || state.drawnAIndex > 0 || state.pathDDrawn || state.pathADrawn);

  if (start && dest && !raceHasRendered) {
    L.polyline([start, dest], {
      color: "#8a8a92",
      weight: 3,
      dashArray: "8 8",
      opacity: 0.9,
    })
      .bindTooltip("Direct preview — not a road route")
      .addTo(state.markerLayer);
  }
}

function renderIncrementalRace(state, targetFloat) {
  const race = state.latestData?.race;
  if (!race || !state.map || !state.L) return;

  const L = state.L;
  const biggest = getBiggest(race);
  const clamped = Math.max(0, Math.min(biggest, targetFloat));
  state.shownFloat = clamped;

  const shownInt = biggest > 0 && clamped >= biggest - 1e-6 ? biggest : Math.floor(clamped);
  const totalD = race.show_d ? (race.dijkstra?.total || 0) : 0;
  const totalA = race.show_a ? (race.astar?.total || 0) : 0;
  const shownD = race.show_d ? Math.min(shownInt, totalD) : 0;
  const shownA = race.show_a ? Math.min(shownInt, totalA) : 0;

  if (race.show_d && race.dijkstra?.dots) {
    const dots = race.dijkstra.dots;
    while (state.drawnDIndex < dots.length && dots[state.drawnDIndex][2] <= shownD) {
      const [lat, lon, origIdx] = dots[state.drawnDIndex];
      L.circleMarker([lat, lon], {
        renderer: state.dCanvas,
        pane: "dijkstraDotsPane",
        radius: 5,
        color: DIJ_COLOR,
        weight: 1,
        fill: true,
        fillColor: DIJ_COLOR,
        fillOpacity: 0.35,
      })
        .bindTooltip(`Dijkstra — visited #${origIdx}`)
        .addTo(state.visitedDLayer);
      state.drawnDIndex += 1;
    }
  }

  if (race.show_a && race.astar?.dots) {
    const dots = race.astar.dots;
    while (state.drawnAIndex < dots.length && dots[state.drawnAIndex][2] <= shownA) {
      const [lat, lon, origIdx] = dots[state.drawnAIndex];
      L.circleMarker([lat, lon], {
        renderer: state.aCanvas,
        pane: "astarDotsPane",
        radius: 4,
        color: AST_COLOR,
        weight: 1,
        fill: true,
        fillColor: AST_COLOR,
        fillOpacity: 0.42,
      })
        .bindTooltip(`A* — visited #${origIdx}`)
        .addTo(state.visitedALayer);
      state.drawnAIndex += 1;
    }
  }

  if (race.show_d && !state.pathDDrawn && shownD >= totalD && race.dijkstra?.path?.length >= 2) {
    L.polyline(race.dijkstra.path, {
      pane: "dijkstraPathPane",
      color: DIJ_DARK,
      weight: 12,
      opacity: 0.95,
    }).addTo(state.pathDLayer);
    L.polyline(race.dijkstra.path, {
      pane: "dijkstraPathPane",
      color: DIJ_COLOR,
      weight: 8,
      opacity: 1,
    })
      .bindTooltip("Dijkstra shortest path")
      .addTo(state.pathDLayer);
    state.pathDDrawn = true;
  }

  if (race.show_a && !state.pathADrawn && shownA >= totalA && race.astar?.path?.length >= 2) {
    L.polyline(race.astar.path, {
      pane: "astarPathPane",
      color: AST_DARK,
      weight: 8,
      opacity: 0.95,
    }).addTo(state.pathALayer);
    L.polyline(race.astar.path, {
      pane: "astarPathPane",
      color: AST_COLOR,
      weight: 4,
      opacity: 1,
    })
      .bindTooltip("A* shortest path")
      .addTo(state.pathALayer);
    state.pathADrawn = true;
  }

  if (shownInt > 0 && state.previewPresent) {
    state.previewPresent = false;
    syncMarkers(state);
  }
}

function maybeNotifyStarted(state) {
  const race = state.latestData?.race;
  if (!race || !race.needs_lock) return;
  if (state.startedSentRoundId === race.round_id) return;
  state.startedSentRoundId = race.round_id;
  state.setTriggerValue("race_started", {
    round_id: race.round_id,
    seq: ++state.seq,
  });
}

function maybeNotifyCompleted(state) {
  const race = state.latestData?.race;
  if (!race) return;
  if (race.completed || state.completedSentRoundId === race.round_id) return;
  state.completedSentRoundId = race.round_id;
  state.setTriggerValue("race_completed", {
    round_id: race.round_id,
    seq: ++state.seq,
  });
}

function updateUI(state) {
  const el = state.el;
  const data = state.latestData || {};
  const start = state.draftStart;
  const dest = state.draftDest;
  const nextIsStart = !start || Boolean(dest);

  el.startCoords.textContent = fmtCoord(start);
  el.destCoords.textContent = fmtCoord(dest);
  el.startChip.classList.toggle("is-next", nextIsStart);
  el.destChip.classList.toggle("is-next", !nextIsStart);
  el.startNext.hidden = !nextIsStart;
  el.destNext.hidden = nextIsStart;

  const samePoint = Boolean(start && dest && start[0] === dest[0] && start[1] === dest[1]);
  const canFind = Boolean(start && dest && !samePoint);
  const hasAnythingToClear = Boolean(start || dest || data.committed_start || data.race);

  el.findBtn.disabled = !canFind;
  el.clearBtn.disabled = !hasAnythingToClear;

  const activeRace = !state.draftDirty ? data.race : null;

  if (!start) {
    el.statusText.textContent = "Click the map to set the start point.";
  } else if (!dest) {
    el.statusText.textContent = "Now click the map to set the destination.";
  } else if (samePoint) {
    el.statusText.textContent = "Start and destination are identical — click a different location.";
  } else if (state.draftDirty || !activeRace) {
    el.statusText.textContent = "Ready — press Find route to compute the shortest paths (clicks stay local until you submit).";
  } else if (!activeRace.unlocked) {
    el.statusText.textContent = activeRace.lock_reason || "Complete the Game mode prompt to unlock playback.";
  } else {
    el.statusText.textContent = "Route ready — play or step through the search, or click the map to pick a new route.";
  }

  for (const btn of el.speedBtns) {
    const active = btn.dataset.speed === state.speed;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }

  if (!activeRace) {
    el.playbackBar.hidden = true;
    el.astarFirstBanner.hidden = true;
    return;
  }

  el.playbackBar.hidden = false;

  const biggest = getBiggest(activeRace);
  const shownInt = biggest > 0 && state.shownFloat >= biggest - 1e-6 ? biggest : Math.floor(state.shownFloat);
  const totalD = activeRace.show_d ? (activeRace.dijkstra?.total || 0) : 0;
  const totalA = activeRace.show_a ? (activeRace.astar?.total || 0) : 0;
  const shownD = activeRace.show_d ? Math.min(shownInt, totalD) : 0;
  const shownA = activeRace.show_a ? Math.min(shownInt, totalA) : 0;

  const overallPct = biggest > 0 ? Math.round((shownInt / biggest) * 100) : 100;
  el.statProgress.textContent = `${overallPct}%`;
  el.statVisited.textContent = `${(shownD + shownA).toLocaleString()} nodes`;

  el.laneD.hidden = !activeRace.show_d;
  el.laneA.hidden = !activeRace.show_a;

  if (activeRace.show_d) {
    const pctD = totalD > 0 ? Math.min(100, (shownD / totalD) * 100) : 100;
    const doneD = totalD > 0 && shownD >= totalD ? " ✓" : "";
    el.countD.textContent = `${shownD.toLocaleString()} / ${totalD.toLocaleString()} nodes${doneD}`;
    el.fillD.style.width = `${pctD}%`;
    el.trackD.setAttribute("aria-valuenow", String(Math.round(pctD)));
  }

  if (activeRace.show_a) {
    const pctA = totalA > 0 ? Math.min(100, (shownA / totalA) * 100) : 100;
    const doneA = totalA > 0 && shownA >= totalA ? " ✓" : "";
    el.countA.textContent = `${shownA.toLocaleString()} / ${totalA.toLocaleString()} nodes${doneA}`;
    el.fillA.style.width = `${pctA}%`;
    el.trackA.setAttribute("aria-valuenow", String(Math.round(pctA)));
  }

  const astarFinishedFirst = Boolean(
    activeRace.compare &&
      activeRace.show_a &&
      activeRace.show_d &&
      totalA > 0 &&
      shownA >= totalA &&
      shownD < totalD
  );
  el.astarFirstBanner.hidden = !astarFinishedFirst;

  const unlocked = Boolean(activeRace.unlocked);
  const done = biggest === 0 || shownInt >= biggest;

  if (!unlocked && activeRace.lock_reason) {
    el.lockNotice.textContent = activeRace.lock_reason;
    el.lockNotice.hidden = false;
  } else {
    el.lockNotice.hidden = true;
  }

  el.playBtn.textContent = state.playing ? "Pause" : "Auto play";
  el.playBtn.disabled = !unlocked || done;
  el.stepBtn.disabled = !unlocked || done;
  el.finishBtn.disabled = !unlocked || done;
  el.restartBtn.disabled = !unlocked && shownInt === 0 && !activeRace.completed;
}

function tickAnimation(state, ts) {
  if (!state.playing) return;
  const race = state.latestData?.race;
  if (!race || !race.unlocked || state.draftDirty) {
    stopAnimation(state);
    updateUI(state);
    return;
  }

  const biggest = getBiggest(race);
  if (biggest <= 0) {
    stopAnimation(state);
    maybeNotifyCompleted(state);
    updateUI(state);
    return;
  }

  if (state.lastFrameTs === null) {
    state.lastFrameTs = ts;
  }
  const dtSec = Math.min(Math.max((ts - state.lastFrameTs) / 1000, 0), 0.1);
  state.lastFrameTs = ts;

  const baseDuration = SPEED_DURATION_SEC[state.speed] ?? SPEED_DURATION_SEC.Normal;
  const effectiveDuration = Math.min(baseDuration, Math.max(0.55, biggest * 0.045));
  const ratePerSec = biggest / effectiveDuration;

  const nextFloat = Math.min(biggest, state.shownFloat + ratePerSec * dtSec);
  renderIncrementalRace(state, nextFloat);

  if (nextFloat >= biggest - 1e-6) {
    stopAnimation(state);
    renderIncrementalRace(state, biggest);
    updateUI(state);
    maybeNotifyCompleted(state);
    return;
  }

  updateUI(state);
  state.rafId = requestAnimationFrame((nextTs) => tickAnimation(state, nextTs));
}

function startPlayback(state) {
  const race = state.latestData?.race;
  if (!race || !race.unlocked || state.draftDirty) return;

  const biggest = getBiggest(race);
  if (biggest <= 0 || state.shownFloat >= biggest - 1e-6) {
    renderIncrementalRace(state, biggest);
    updateUI(state);
    maybeNotifyCompleted(state);
    return;
  }

  maybeNotifyStarted(state);
  state.playing = true;
  state.lastFrameTs = null;
  updateUI(state);
  state.rafId = requestAnimationFrame((ts) => tickAnimation(state, ts));
}

function stepForward(state) {
  const race = state.latestData?.race;
  if (!race || !race.unlocked || state.draftDirty) return;

  stopAnimation(state);
  const biggest = getBiggest(race);
  if (biggest <= 0) {
    maybeNotifyCompleted(state);
    updateUI(state);
    return;
  }

  const chunk = Math.max(1, Math.ceil(biggest * 0.06));
  const nextVal = Math.min(biggest, Math.floor(state.shownFloat) + chunk);
  if (nextVal < biggest) {
    maybeNotifyStarted(state);
  }
  renderIncrementalRace(state, nextVal);
  updateUI(state);

  if (nextVal >= biggest) {
    maybeNotifyCompleted(state);
  }
}

function jumpToFinish(state) {
  const race = state.latestData?.race;
  if (!race || !race.unlocked || state.draftDirty) return;

  stopAnimation(state);
  const biggest = getBiggest(race);
  renderIncrementalRace(state, biggest);
  updateUI(state);
  maybeNotifyCompleted(state);
}

function restartPlayback(state) {
  const race = state.latestData?.race;
  if (!race || state.draftDirty) return;

  const shouldNotifyPython = Boolean(
    race.completed ||
      state.startedSentRoundId === race.round_id ||
      state.completedSentRoundId === race.round_id
  );

  clearRaceLayers(state);
  state.previewPresent = true;
  syncMarkers(state);
  updateUI(state);

  if (shouldNotifyPython) {
    state.setTriggerValue("race_restarted", {
      round_id: race.round_id,
      seq: ++state.seq,
    });
  }
}

function syncFromData(state, data) {
  state.latestData = data || {};
  const clearNonce = state.latestData.clear_nonce ?? 0;
  const race = state.latestData.race ?? null;
  const routeId = race ? race.route_id : null;
  const roundId = race ? race.round_id : null;

  if (state.lastClearNonce !== clearNonce) {
    state.lastClearNonce = clearNonce;
    state.draftStart = state.latestData.committed_start ? [...state.latestData.committed_start] : null;
    state.draftDest = state.latestData.committed_destination ? [...state.latestData.committed_destination] : null;
    state.draftDirty = false;
    state.lastAppliedRouteId = routeId;
    state.lastAppliedRoundId = roundId;
    state.fittedRouteId = null;
    state.startedSentRoundId = null;
    state.completedSentRoundId = null;
    clearRaceLayers(state);
    state.previewPresent = Boolean(state.draftStart && state.draftDest);
    syncMarkers(state);
    updateUI(state);
    return;
  }

  const routeChanged = routeId !== state.lastAppliedRouteId;
  const roundChanged = roundId !== state.lastAppliedRoundId;
  const visibilityKey = race ? `${race.show_d}-${race.show_a}-${race.algorithm}` : "none";
  const visibilityChanged = visibilityKey !== state.lastVisibilityKey;

  if (routeChanged) {
    state.lastAppliedRouteId = routeId;
    state.lastAppliedRoundId = roundId;
    state.lastVisibilityKey = visibilityKey;
    state.draftDirty = false;
    state.draftStart = state.latestData.committed_start ? [...state.latestData.committed_start] : state.draftStart;
    state.draftDest = state.latestData.committed_destination ? [...state.latestData.committed_destination] : state.draftDest;
    state.startedSentRoundId = null;
    state.completedSentRoundId = null;

    clearRaceLayers(state);
    state.previewPresent = Boolean(state.draftStart && state.draftDest);
    syncMarkers(state);

    if (race && state.map && state.draftStart && state.draftDest && state.fittedRouteId !== routeId) {
      state.fittedRouteId = routeId;
      state.map.fitBounds([state.draftStart, state.draftDest], {
        padding: [56, 56],
        maxZoom: 16,
        animate: true,
      });
    }

    if (race && race.completed) {
      renderIncrementalRace(state, getBiggest(race));
    }
  } else if (roundChanged || visibilityChanged) {
    state.lastAppliedRoundId = roundId;
    state.lastVisibilityKey = visibilityKey;
    if (!state.draftDirty) {
      const prevShown = state.shownFloat;
      const wasPlaying = state.playing;
      clearRaceLayers(state);
      state.previewPresent = Boolean(state.draftStart && state.draftDest);
      syncMarkers(state);
      if (race && race.completed) {
        renderIncrementalRace(state, getBiggest(race));
      } else if (visibilityChanged && !roundChanged && prevShown > 0 && race) {
        renderIncrementalRace(state, prevShown);
        if (wasPlaying && race.unlocked) {
          startPlayback(state);
        }
      }
    }
  } else if (race && race.completed && !state.draftDirty) {
    const biggest = getBiggest(race);
    if (state.shownFloat < biggest - 1e-6) {
      stopAnimation(state);
      renderIncrementalRace(state, biggest);
    }
  }

  if (race && !race.unlocked && state.playing) {
    stopAnimation(state);
  }

  updateUI(state);
}

function attachNavigationInput(state) {
  const canvas = state.el.mapCanvas;
  let panPointerId = null;
  let panStartX = 0;
  let panStartY = 0;
  let panLastX = 0;
  let panLastY = 0;
  let panMoved = false;
  let panIsTouch = false;
  let panCaptured = false;

  const isFormTarget = (node) => {
    if (!node || typeof node !== "object") return false;
    const tag = node.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(node.isContentEditable);
  };

  const onContextMenu = (e) => {
    e.preventDefault();
  };

  const onPointerEnter = () => {
    state.mapHovered = true;
  };

  const onPointerLeave = () => {
    state.mapHovered = false;
  };

  const onPointerDown = (e) => {
    if (!state.map) return;
    if (e.target && typeof e.target.closest === "function" && e.target.closest(".leaflet-control")) {
      return;
    }

    const isRightOrMiddle = e.button === 2 || e.button === 1;
    const isSpaceLeft = e.button === 0 && state.spaceHeld;
    const isTouch = e.pointerType === "touch";

    if (!isRightOrMiddle && !isSpaceLeft && !isTouch) {
      return;
    }

    if (isRightOrMiddle || isSpaceLeft) {
      e.preventDefault();
    }

    panPointerId = e.pointerId;
    panStartX = panLastX = e.clientX;
    panStartY = panLastY = e.clientY;
    panMoved = false;
    panIsTouch = isTouch;
    panCaptured = false;

    if (!isTouch) {
      canvas.classList.add("is-panning");
      if (typeof canvas.setPointerCapture === "function") {
        try {
          canvas.setPointerCapture(e.pointerId);
          panCaptured = true;
        } catch (_) {}
      }
    }
  };

  const onPointerMove = (e) => {
    if (!state.map || panPointerId === null || e.pointerId !== panPointerId) return;

    if (!panMoved) {
      const dist = Math.hypot(e.clientX - panStartX, e.clientY - panStartY);
      if (panIsTouch && dist < 6) {
        return;
      }
      if (dist >= 3) {
        panMoved = true;
        canvas.classList.add("is-panning");
        if (!panCaptured && typeof canvas.setPointerCapture === "function") {
          try {
            canvas.setPointerCapture(e.pointerId);
            panCaptured = true;
          } catch (_) {}
        }
      }
    }

    const dx = panLastX - e.clientX;
    const dy = panLastY - e.clientY;
    panLastX = e.clientX;
    panLastY = e.clientY;

    if (dx !== 0 || dy !== 0) {
      state.map.panBy([dx, dy], { animate: false });
    }
  };

  const endPan = (e) => {
    if (panPointerId === null || (e && e.pointerId !== undefined && e.pointerId !== panPointerId)) {
      return;
    }
    if (panMoved) {
      state.suppressNextClickUntil = performance.now() + 250;
    }
    if (panCaptured && typeof canvas.releasePointerCapture === "function") {
      try {
        canvas.releasePointerCapture(panPointerId);
      } catch (_) {}
    }
    panPointerId = null;
    panMoved = false;
    panIsTouch = false;
    panCaptured = false;
    canvas.classList.remove("is-panning");
  };

  const onWheel = (e) => {
    if (!state.map) return;
    e.preventDefault();

    const scale = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
    const dx = e.deltaX * scale;
    const dy = e.deltaY * scale;

    const zoomAroundCursor = (zoomDelta) => {
      const pt = state.map.mouseEventToContainerPoint(e);
      const latlng = state.map.containerPointToLatLng(pt);
      const minZ = state.map.getMinZoom ? state.map.getMinZoom() : 0;
      const maxZ = state.map.getMaxZoom ? state.map.getMaxZoom() : 19;
      const nextZoom = Math.max(minZ, Math.min(maxZ, state.map.getZoom() + zoomDelta));
      state.map.setZoomAround(latlng, nextZoom, { animate: false });
    };

    if (e.ctrlKey) {
      const delta = Math.max(-0.5, Math.min(0.5, -dy * 0.01));
      if (delta !== 0) {
        zoomAroundCursor(delta);
      }
      return;
    }

    const now = performance.now();
    const inTouchpadGesture = now - state.lastTouchpadWheelTs < 300;
    const absY = Math.abs(e.deltaY);
    const looksDiscreteMouse =
      !inTouchpadGesture &&
      (e.deltaMode !== 0 ||
        (e.deltaX === 0 &&
          Number.isInteger(e.deltaY) &&
          absY >= 50 &&
          (absY % 50 === 0 || absY % 40 === 0)));

    if (looksDiscreteMouse) {
      if (dy !== 0) {
        zoomAroundCursor(dy < 0 ? 0.5 : -0.5);
      }
      return;
    }

    state.lastTouchpadWheelTs = now;
    if (dx !== 0 || dy !== 0) {
      state.map.panBy([dx, dy], { animate: false });
    }
  };

  const onKeyDown = (e) => {
    if (e.code !== "Space" || isFormTarget(document.activeElement)) return;
    if (state.mapHovered) {
      e.preventDefault();
    }
    if (!state.spaceHeld) {
      state.spaceHeld = true;
      canvas.classList.add("is-grab");
    }
  };

  const releaseSpace = () => {
    if (state.spaceHeld) {
      state.spaceHeld = false;
      canvas.classList.remove("is-grab");
    }
  };

  const onKeyUp = (e) => {
    if (e.code === "Space") releaseSpace();
  };

  if (typeof canvas.addEventListener === "function") {
    canvas.addEventListener("contextmenu", onContextMenu);
    canvas.addEventListener("pointerenter", onPointerEnter);
    canvas.addEventListener("pointerleave", onPointerLeave);
    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", endPan);
    canvas.addEventListener("pointercancel", endPan);
    canvas.addEventListener("lostpointercapture", endPan);
    canvas.addEventListener("wheel", onWheel, { passive: false });
  }
  if (typeof window.addEventListener === "function") {
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", releaseSpace);
  }

  return () => {
    if (typeof canvas.removeEventListener === "function") {
      canvas.removeEventListener("contextmenu", onContextMenu);
      canvas.removeEventListener("pointerenter", onPointerEnter);
      canvas.removeEventListener("pointerleave", onPointerLeave);
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerup", endPan);
      canvas.removeEventListener("pointercancel", endPan);
      canvas.removeEventListener("lostpointercapture", endPan);
      canvas.removeEventListener("wheel", onWheel);
    }
    if (typeof window.removeEventListener === "function") {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", releaseSpace);
    }
  };
}

function initMap(state) {
  ensureLeaflet()
    .then((L) => {
      if (state.unmounted) return;
      state.L = L;
      const data = state.latestData || {};
      const center = data.center || [29.3084, 30.8428];
      const zoom = data.zoom || 14;

      const map = L.map(state.el.mapCanvas, {
        center,
        zoom,
        preferCanvas: true,
        dragging: false,
        scrollWheelZoom: false,
        doubleClickZoom: false,
        zoomSnap: 0.25,
        zoomDelta: 1,
      });

      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(map);

      L.control.scale({ metric: true, imperial: false }).addTo(map);

      map.createPane("dijkstraDotsPane").style.zIndex = "410";
      map.createPane("astarDotsPane").style.zIndex = "420";
      map.createPane("dijkstraPathPane").style.zIndex = "430";
      map.createPane("astarPathPane").style.zIndex = "440";

      state.dCanvas = L.canvas({ pane: "dijkstraDotsPane", padding: 0.5 });
      state.aCanvas = L.canvas({ pane: "astarDotsPane", padding: 0.5 });

      state.visitedDLayer = L.layerGroup().addTo(map);
      state.visitedALayer = L.layerGroup().addTo(map);
      state.pathDLayer = L.layerGroup().addTo(map);
      state.pathALayer = L.layerGroup().addTo(map);
      state.markerLayer = L.layerGroup().addTo(map);

      state.startIcon = makePinIcon(
        L,
        "#22a06b",
        '<polygon points="11.5,8.5 19,13 11.5,17.5" fill="#ffffff"/>'
      );
      state.destIcon = makePinIcon(
        L,
        "#d9383a",
        '<rect x="10" y="9" width="8" height="8" rx="1.5" fill="#ffffff"/>'
      );

      map.on("click", (evt) => {
        if (performance.now() < state.suppressNextClickUntil) return;
        if (state.spaceHeld) return;
        if (evt.originalEvent && evt.originalEvent.button !== undefined && evt.originalEvent.button !== 0) {
          return;
        }
        const pt = [Number(evt.latlng.lat.toFixed(6)), Number(evt.latlng.lng.toFixed(6))];
        if (!state.draftStart || state.draftDest) {
          state.draftStart = pt;
          state.draftDest = null;
        } else {
          state.draftDest = pt;
        }
        state.draftDirty = true;
        clearRaceLayers(state);
        state.previewPresent = Boolean(state.draftStart && state.draftDest);
        syncMarkers(state);
        updateUI(state);
      });

      state.map = map;
      state.detachNavigation = attachNavigationInput(state);

      if (typeof ResizeObserver !== "undefined") {
        state.resizeObserver = new ResizeObserver(() => {
          if (state.map && !state.unmounted) {
            state.map.invalidateSize({ animate: false });
          }
        });
        state.resizeObserver.observe(state.el.mapCanvas);
      }

      // Sync latest Python data once map is ready
      state.lastAppliedRouteId = null;
      state.lastAppliedRoundId = null;
      state.lastVisibilityKey = "";
      syncFromData(state, state.latestData);
    })
    .catch((err) => {
      if (state.unmounted) return;
      state.el.mapError.textContent = err?.message || "Unable to load interactive map.";
      state.el.mapError.hidden = false;
    });
}

function bindEvents(state) {
  const el = state.el;

  el.findBtn.onclick = () => {
    if (!state.draftStart || !state.draftDest) return;
    if (state.draftStart[0] === state.draftDest[0] && state.draftStart[1] === state.draftDest[1]) {
      return;
    }
    state.setTriggerValue("find_route", {
      start: state.draftStart,
      destination: state.draftDest,
      seq: ++state.seq,
    });
  };

  el.clearBtn.onclick = () => {
    const hadServerState = Boolean(state.latestData?.committed_start || state.latestData?.race);
    state.draftStart = null;
    state.draftDest = null;
    state.draftDirty = false;
    clearRaceLayers(state);
    state.previewPresent = false;
    syncMarkers(state);
    updateUI(state);

    if (hadServerState) {
      state.setTriggerValue("clear_route", { seq: ++state.seq });
    }
  };

  el.playBtn.onclick = () => {
    if (state.playing) {
      stopAnimation(state);
      updateUI(state);
    } else {
      startPlayback(state);
    }
  };

  el.stepBtn.onclick = () => stepForward(state);
  el.finishBtn.onclick = () => jumpToFinish(state);
  el.restartBtn.onclick = () => restartPlayback(state);

  for (const btn of el.speedBtns) {
    btn.onclick = () => {
      state.speed = btn.dataset.speed || "Normal";
      updateUI(state);
    };
  }
}

export default function (component) {
  const { data, parentElement, setStateValue, setTriggerValue } = component;

  let state = INSTANCES.get(parentElement);
  if (!state) {
    const q = (sel) => parentElement.querySelector(sel);
    state = {
      unmounted: false,
      L: null,
      map: null,
      dCanvas: null,
      aCanvas: null,
      visitedDLayer: null,
      visitedALayer: null,
      pathDLayer: null,
      pathALayer: null,
      markerLayer: null,
      startIcon: null,
      destIcon: null,
      resizeObserver: null,
      detachNavigation: null,
      spaceHeld: false,
      mapHovered: false,
      suppressNextClickUntil: 0,
      lastTouchpadWheelTs: -1000,
      draftStart: data?.committed_start ? [...data.committed_start] : null,
      draftDest: data?.committed_destination ? [...data.committed_destination] : null,
      draftDirty: false,
      previewPresent: false,
      lastClearNonce: data?.clear_nonce ?? 0,
      lastAppliedRouteId: null,
      lastAppliedRoundId: null,
      lastVisibilityKey: "",
      fittedRouteId: null,
      latestData: data || {},
      speed: "Normal",
      playing: false,
      rafId: null,
      lastFrameTs: null,
      shownFloat: 0,
      drawnDIndex: 0,
      drawnAIndex: 0,
      pathDDrawn: false,
      pathADrawn: false,
      startedSentRoundId: null,
      completedSentRoundId: null,
      seq: 0,
      setStateValue,
      setTriggerValue,
      el: {
        startChip: q('[data-role="start-chip"]'),
        destChip: q('[data-role="dest-chip"]'),
        startNext: q('[data-role="start-next"]'),
        destNext: q('[data-role="dest-next"]'),
        startCoords: q('[data-role="start-coords"]'),
        destCoords: q('[data-role="dest-coords"]'),
        statusText: q('[data-role="status-text"]'),
        mapCanvas: q('[data-role="map-canvas"]'),
        astarFirstBanner: q('[data-role="astar-first-banner"]'),
        mapError: q('[data-role="map-error"]'),
        playbackBar: q('[data-role="playback-bar"]'),
        lockNotice: q('[data-role="lock-notice"]'),
        statProgress: q('[data-role="stat-progress"]'),
        statVisited: q('[data-role="stat-visited"]'),
        laneD: q('[data-role="lane-d"]'),
        laneA: q('[data-role="lane-a"]'),
        countD: q('[data-role="count-d"]'),
        countA: q('[data-role="count-a"]'),
        trackD: q('[data-role="track-d"]'),
        trackA: q('[data-role="track-a"]'),
        fillD: q('[data-role="fill-d"]'),
        fillA: q('[data-role="fill-a"]'),
        findBtn: q('[data-action="find"]'),
        clearBtn: q('[data-action="clear"]'),
        playBtn: q('[data-action="play"]'),
        stepBtn: q('[data-action="step"]'),
        finishBtn: q('[data-action="finish"]'),
        restartBtn: q('[data-action="restart"]'),
        speedBtns: Array.from(parentElement.querySelectorAll("[data-speed]")),
      },
      cleanup: null,
    };

    state.cleanup = () => {
      state.unmounted = true;
      stopAnimation(state);
      if (state.detachNavigation) {
        state.detachNavigation();
        state.detachNavigation = null;
      }
      if (state.resizeObserver) {
        state.resizeObserver.disconnect();
        state.resizeObserver = null;
      }
      if (state.map) {
        state.map.remove();
        state.map = null;
      }
      INSTANCES.delete(parentElement);
    };

    INSTANCES.set(parentElement, state);
    bindEvents(state);
    updateUI(state);
    initMap(state);
    return state.cleanup;
  }

  state.setStateValue = setStateValue;
  state.setTriggerValue = setTriggerValue;
  syncFromData(state, data);
  return state.cleanup;
}
"""

_ROUTE_MAP_COMPONENT = st.components.v2.component(
    "avengers_route_map",
    html=_MAP_HTML,
    css=_MAP_CSS,
    js=_MAP_JS,
    isolate_styles=False,
)


def sample_visited_coords(
    coords_list: Sequence[tuple[float, float]],
    max_dots: int = MAX_SAMPLED_DOTS,
) -> list[list[float | int]]:
    """Pre-sample visited coordinates once while preserving original 1-based visit indices.

    Returns ``[[lat, lon, orig_1based_idx], ...]`` capped at ``max_dots`` while always
    retaining the final finalized node so the destination arrival frame stays exact.
    """
    total = len(coords_list)
    if total == 0:
        return []

    stride = max(1, math.ceil(total / max_dots))
    sampled: list[list[float | int]] = [
        [round(float(coords_list[idx][0]), 6), round(float(coords_list[idx][1]), 6), idx + 1]
        for idx in range(0, total, stride)
    ]

    last_idx = total - 1
    if sampled[-1][2] != total:
        sampled.append(
            [
                round(float(coords_list[last_idx][0]), 6),
                round(float(coords_list[last_idx][1]), 6),
                total,
            ]
        )

    return sampled


def serialize_path_coords(
    path_coords: Sequence[tuple[float, float]],
) -> list[list[float]]:
    """Serialize a route polyline as compact ``[[lat, lon], ...]`` pairs."""
    return [[round(float(lat), 6), round(float(lon), 6)] for lat, lon in path_coords]


def route_map(
    *,
    center: tuple[float, float] | list[float],
    zoom: int = 14,
    committed_start: tuple[float, float] | None = None,
    committed_destination: tuple[float, float] | None = None,
    clear_nonce: int = 0,
    race_payload: dict[str, Any] | None = None,
    key: str = "route_map",
    on_find_route_change: Callable[[], None] | None = None,
    on_clear_route_change: Callable[[], None] | None = None,
    on_race_started_change: Callable[[], None] | None = None,
    on_race_completed_change: Callable[[], None] | None = None,
    on_race_restarted_change: Callable[[], None] | None = None,
) -> Any:
    """Mount the persistent interactive Leaflet route map component."""
    data: dict[str, Any] = {
        "center": [float(center[0]), float(center[1])],
        "zoom": int(zoom),
        "clear_nonce": int(clear_nonce),
        "committed_start": (
            [round(float(committed_start[0]), 6), round(float(committed_start[1]), 6)]
            if committed_start is not None
            else None
        ),
        "committed_destination": (
            [round(float(committed_destination[0]), 6), round(float(committed_destination[1]), 6)]
            if committed_destination is not None
            else None
        ),
        "race": race_payload,
    }

    return _ROUTE_MAP_COMPONENT(
        key=key,
        data=data,
        width="stretch",
        on_find_route_change=on_find_route_change or (lambda: None),
        on_clear_route_change=on_clear_route_change or (lambda: None),
        on_race_started_change=on_race_started_change or (lambda: None),
        on_race_completed_change=on_race_completed_change or (lambda: None),
        on_race_restarted_change=on_race_restarted_change or (lambda: None),
    )
