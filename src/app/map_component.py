"""Persistent interactive Leaflet + Canvas connected-graph route map (CCv2).

Keeps a single Leaflet map and a dual-canvas HiDPI Web Mercator overlay mounted
across Streamlit reruns (via a WeakMap keyed by ``parentElement``) so that:
- Picking Start and Destination caches clicks locally with 0 reruns and 0 blinks.
- Left-click exclusively places markers; right-click drag, two-finger touchpad
  swipe, Space+drag, and touchscreen drag pan smoothly; pinch / scroll zoom.
- The entire road network renders as a delicate connected-dot constellation web,
  switchable client-side between Dark Map, Pure Graph, and Street Map with 0 reruns.
- Search playback streams 100% of visited intersections and connecting street
  edges smoothly at 60 fps via batched HTML5 Canvas calls (0 reruns during
  animation, 0 map blinks), culminating in a glowing optimal path with crisp
  highlighted vertex dots at every hop.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import streamlit as st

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

  <div class="avengers-toolbar-sub">
    <div class="avengers-status-row" aria-live="polite" data-role="status-text">
      Left-click the map to set the start point.
    </div>
    <div class="avengers-view-controls" role="group" aria-label="Map visual style">
      <button type="button" class="avengers-seg-btn is-active" data-style="dark" aria-pressed="true">Dark map</button>
      <button type="button" class="avengers-seg-btn" data-style="graph" aria-pressed="false">Pure graph</button>
      <button type="button" class="avengers-seg-btn" data-style="street" aria-pressed="false">Street map</button>
      <button type="button" class="avengers-seg-btn is-active" data-action="toggle-web" aria-pressed="true">Graph web</button>
    </div>
  </div>

  <div class="avengers-map-stage" data-style-mode="dark" data-role="map-stage">
    <div
      class="avengers-map-canvas"
      data-role="map-canvas"
      role="region"
      aria-label="Interactive road network graph map"
    ></div>
    <div class="avengers-hover-tip" data-role="hover-tip" hidden aria-hidden="true"></div>
    <div class="avengers-map-banner" data-role="astar-first-banner" hidden aria-live="polite">
      <span class="avengers-swatch avengers-swatch-astar" aria-hidden="true"></span>
      <span>A* reached the destination first — Dijkstra is still searching…</span>
    </div>
    <div class="avengers-map-error" data-role="map-error" hidden role="alert"></div>
  </div>

  <div class="avengers-legend-row" aria-label="Map legend">
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-start" aria-hidden="true"></span>Start</span>
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-dest" aria-hidden="true"></span>Destination</span>
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-dij" aria-hidden="true"></span>Dijkstra web</span>
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-astar" aria-hidden="true"></span>A* web</span>
    <span class="avengers-legend-item"><span class="avengers-swatch avengers-swatch-opt" aria-hidden="true"></span>Optimal path + nodes</span>
    <span class="avengers-controls-hint">Left-click: set points · Right-click drag / 2-finger swipe / Space+drag: move · Pinch / scroll: zoom</span>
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
      <div class="avengers-playback-options">
        <div class="avengers-speed-group" role="group" aria-label="Step granularity">
          <span class="avengers-speed-label">Mode</span>
          <button type="button" class="avengers-seg-btn is-active" data-stepmode="batch" aria-pressed="true">Batch</button>
          <button type="button" class="avengers-seg-btn" data-stepmode="node" aria-pressed="false">Node by node</button>
        </div>
        <div class="avengers-speed-group" role="group" aria-label="Playback speed">
          <span class="avengers-speed-label">Speed</span>
          <button type="button" class="avengers-seg-btn" data-speed="Fast" aria-pressed="false">Fast</button>
          <button type="button" class="avengers-seg-btn is-active" data-speed="Normal" aria-pressed="true">Normal</button>
          <button type="button" class="avengers-seg-btn" data-speed="Slow" aria-pressed="false">Slow</button>
        </div>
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
  gap: 0.6rem;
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

.avengers-map-shell .avengers-toolbar-sub {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.avengers-map-shell .avengers-view-controls {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.28rem;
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

.avengers-map-shell .avengers-btn:disabled,
.avengers-map-shell .avengers-seg-btn:disabled {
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
  background: #0b0e14;
}

.avengers-map-shell .avengers-map-stage[data-style-mode="graph"] {
  background: #05070b;
}

.avengers-map-shell .avengers-map-stage[data-style-mode="street"] {
  background: #eef1f5;
}

.avengers-map-shell .avengers-map-canvas {
  width: 100%;
  height: 550px;
  position: relative;
  z-index: 0;
  cursor: crosshair;
  touch-action: none;
  user-select: none;
  background: transparent;
}

.avengers-map-shell .avengers-map-stage[data-style-mode="dark"] .leaflet-container,
.avengers-map-shell .avengers-map-stage[data-style-mode="graph"] .leaflet-container {
  background: transparent;
}

.avengers-map-shell .avengers-map-stage[data-style-mode="dark"] .leaflet-control-attribution,
.avengers-map-shell .avengers-map-stage[data-style-mode="graph"] .leaflet-control-attribution {
  background: rgba(10, 14, 22, 0.72);
  color: rgba(226, 232, 240, 0.72);
}

.avengers-map-shell .avengers-map-stage[data-style-mode="dark"] .leaflet-control-attribution a,
.avengers-map-shell .avengers-map-stage[data-style-mode="graph"] .leaflet-control-attribution a {
  color: #7dd3fc;
}

.avengers-map-shell .avengers-map-stage[data-style-mode="dark"] .leaflet-control-scale-line,
.avengers-map-shell .avengers-map-stage[data-style-mode="graph"] .leaflet-control-scale-line {
  background: rgba(10, 14, 22, 0.72);
  border-color: rgba(226, 232, 240, 0.45);
  color: #e2e8f0;
}

.avengers-map-shell .avengers-map-canvas.is-grab {
  cursor: grab;
}

.avengers-map-shell .avengers-map-canvas.is-panning {
  cursor: grabbing !important;
}

.avengers-map-shell .avengers-graph-overlay {
  position: absolute;
  top: 0;
  left: 0;
  pointer-events: none;
}

.avengers-map-shell .avengers-graph-canvas {
  position: absolute;
  top: 0;
  left: 0;
  pointer-events: none;
}

.avengers-map-shell .avengers-hover-tip {
  position: absolute;
  top: 0;
  left: 0;
  z-index: 920;
  pointer-events: none;
  padding: 0.28rem 0.55rem;
  border-radius: 0.35rem;
  background: rgba(10, 14, 22, 0.9);
  color: #f8fafc;
  border: 1px solid rgba(148, 163, 184, 0.35);
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.32);
  font-size: 0.74rem;
  font-weight: 600;
  white-space: nowrap;
  will-change: transform;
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
  background: rgba(13, 18, 28, 0.92);
  color: #f1f5f9;
  border: 1px solid rgba(56, 189, 248, 0.65);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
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
  background: #22c55e;
  box-shadow: 0 0 0 2px rgba(34, 197, 94, 0.28);
}

.avengers-map-shell .avengers-swatch-dest {
  background: #ef4444;
  box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.28);
}

.avengers-map-shell .avengers-swatch-dij {
  background: #f4665c;
}

.avengers-map-shell .avengers-swatch-astar {
  background: #38bdf8;
}

.avengers-map-shell .avengers-swatch-opt {
  background: #22c55e;
  box-shadow: 0 0 8px rgba(34, 197, 94, 0.7);
}

.avengers-map-shell .avengers-legend-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.85rem;
  font-size: 0.78rem;
  opacity: 0.88;
  padding: 0 0.15rem;
}

.avengers-map-shell .avengers-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
}

.avengers-map-shell .avengers-controls-hint {
  margin-left: auto;
  opacity: 0.76;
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
  background: var(--st-blue-background-color, rgba(56, 189, 248, 0.12));
  color: var(--st-blue-text-color, var(--st-text-color, #1f2328));
  border: 1px solid var(--st-blue-color, rgba(56, 189, 248, 0.35));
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

.avengers-map-shell .avengers-playback-options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.85rem;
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
  padding: 0.24rem 0.58rem;
  font-family: inherit;
  font-size: 0.76rem;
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
  background: #f4665c;
}

.avengers-map-shell .avengers-fill-astar {
  background: #38bdf8;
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

const DARK_TILES_URL = "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png";
const STREET_TILES_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

const SPEED_DURATION_SEC = {
  Fast: 1.5,
  Normal: 4.0,
  Slow: 9.0,
};

const NODE_SPEED_PER_SEC = {
  Fast: 28,
  Normal: 8,
  Slow: 2,
};

const PALETTES = {
  dark: {
    webEdge: "rgba(186, 206, 236, 0.16)",
    webNode: "rgba(232, 240, 255, 0.44)",
    dijEdge: "rgba(244, 102, 92, 0.56)",
    dijNode: "rgba(255, 148, 138, 0.85)",
    dijPulse: "rgba(255, 205, 198, 0.96)",
    astEdge: "rgba(56, 189, 248, 0.78)",
    astNode: "rgba(147, 224, 255, 0.95)",
    astPulse: "rgba(224, 247, 255, 0.98)",
    optGlow: "rgba(34, 197, 94, 0.36)",
    optLine: "#22c55e",
    optNodeOuter: "rgba(34, 197, 94, 0.42)",
    optNodeFill: "#22c55e",
    optNodeCore: "#dcfce7",
    altDijPath: "rgba(244, 102, 92, 0.85)",
    previewLine: "rgba(186, 206, 236, 0.55)",
  },
  graph: {
    webEdge: "rgba(255, 255, 255, 0.22)",
    webNode: "rgba(255, 255, 255, 0.86)",
    dijEdge: "rgba(244, 102, 92, 0.62)",
    dijNode: "rgba(255, 148, 138, 0.9)",
    dijPulse: "rgba(255, 214, 208, 0.98)",
    astEdge: "rgba(56, 189, 248, 0.82)",
    astNode: "rgba(147, 224, 255, 0.96)",
    astPulse: "rgba(224, 247, 255, 1.0)",
    optGlow: "rgba(34, 197, 94, 0.42)",
    optLine: "#22c55e",
    optNodeOuter: "rgba(34, 197, 94, 0.46)",
    optNodeFill: "#22c55e",
    optNodeCore: "#ecfdf5",
    altDijPath: "rgba(244, 102, 92, 0.88)",
    previewLine: "rgba(255, 255, 255, 0.48)",
  },
  street: {
    webEdge: "rgba(30, 41, 59, 0.16)",
    webNode: "rgba(30, 41, 59, 0.4)",
    dijEdge: "rgba(220, 62, 54, 0.62)",
    dijNode: "rgba(220, 62, 54, 0.88)",
    dijPulse: "rgba(239, 68, 68, 0.98)",
    astEdge: "rgba(37, 99, 235, 0.78)",
    astNode: "rgba(37, 99, 235, 0.95)",
    astPulse: "rgba(56, 189, 248, 0.98)",
    optGlow: "rgba(20, 83, 45, 0.45)",
    optLine: "#16a34a",
    optNodeOuter: "rgba(20, 83, 45, 0.55)",
    optNodeFill: "#16a34a",
    optNodeCore: "#ffffff",
    altDijPath: "rgba(220, 62, 54, 0.82)",
    previewLine: "rgba(71, 85, 105, 0.65)",
  },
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
    <svg width="26" height="34" viewBox="0 0 28 36" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M14 1C7.373 1 2 6.373 2 13c0 8.5 10.2 20.6 11.2 21.7a1.05 1.05 0 0 0 1.6 0C15.8 33.6 26 21.5 26 13 26 6.373 20.627 1 14 1Z" fill="${color}" stroke="#ffffff" stroke-width="2"/>
      ${glyphSvg}
    </svg>
  `;
  return L.divIcon({
    className: "avengers-pin-icon",
    html,
    iconSize: [26, 34],
    iconAnchor: [13, 33],
    tooltipAnchor: [0, -28],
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

function getBiggest(race) {
  if (!race) return 0;
  const totalD = race.show_d ? (race.dijkstra?.total || 0) : 0;
  const totalA = race.show_a ? (race.astar?.total || 0) : 0;
  return Math.max(totalD, totalA, 0);
}

function unpackTopology(state, topo) {
  if (!topo || !Array.isArray(topo.nodes) || !Array.isArray(topo.edges)) return;
  const topoId = topo.id || `${topo.nodes.length}:${topo.edges.length}`;
  if (state.topoId === topoId && state.mercXY) return;

  const numNodes = Math.floor(topo.nodes.length / 2);
  const mercXY = new Float64Array(numNodes * 2);
  for (let i = 0; i < numNodes; i++) {
    const lat = topo.nodes[i * 2];
    const lon = topo.nodes[i * 2 + 1];
    const sinLat = Math.sin((lat * Math.PI) / 180);
    const clampedSin = Math.max(-0.999999, Math.min(0.999999, sinLat));
    mercXY[i * 2] = (lon + 180) / 360;
    mercXY[i * 2 + 1] =
      0.5 - Math.log((1 + clampedSin) / (1 - clampedSin)) / (4 * Math.PI);
  }

  state.topoId = topoId;
  state.numNodes = numNodes;
  state.mercXY = mercXY;
  state.edges = Int32Array.from(topo.edges);
  state.screenXY = new Float32Array(numNodes * 2);
  state.screenDirty = true;
}

function buildSortedVisitedEdges(numNodes, edges, visitedIdx) {
  if (!numNodes || !edges || !visitedIdx || visitedIdx.length === 0) {
    return {
      visited: new Int32Array(0),
      rank: new Int32Array(0),
      edgeU: new Int32Array(0),
      edgeV: new Int32Array(0),
      edgeStep: new Int32Array(0),
    };
  }

  const total = visitedIdx.length;
  const visited = Int32Array.from(visitedIdx);
  const rank = new Int32Array(numNodes);
  for (let i = 0; i < total; i++) {
    const idx = visited[i];
    if (idx >= 0 && idx < numNodes && rank[idx] === 0) {
      rank[idx] = i + 1;
    }
  }

  // O(E) counting sort of edges revealed by step = max(rank[u], rank[v])
  const counts = new Int32Array(total + 2);
  let revealedCount = 0;
  for (let i = 0; i < edges.length; i += 2) {
    const ru = rank[edges[i]];
    const rv = rank[edges[i + 1]];
    if (ru > 0 && rv > 0) {
      const step = ru > rv ? ru : rv;
      counts[step] += 1;
      revealedCount += 1;
    }
  }

  const offsets = new Int32Array(total + 2);
  let running = 0;
  for (let s = 1; s <= total; s++) {
    offsets[s] = running;
    running += counts[s];
  }

  const edgeU = new Int32Array(revealedCount);
  const edgeV = new Int32Array(revealedCount);
  const edgeStep = new Int32Array(revealedCount);

  for (let i = 0; i < edges.length; i += 2) {
    const u = edges[i];
    const v = edges[i + 1];
    const ru = rank[u];
    const rv = rank[v];
    if (ru > 0 && rv > 0) {
      const step = ru > rv ? ru : rv;
      const pos = offsets[step]++;
      edgeU[pos] = u;
      edgeV[pos] = v;
      edgeStep[pos] = step;
    }
  }

  return { visited, rank, edgeU, edgeV, edgeStep };
}

function prepareRaceIndex(state, race) {
  if (!race || !state.numNodes || !state.edges) {
    state.compiledRace = null;
    return;
  }

  const dVisited = race.dijkstra?.visited_idx || [];
  const aVisited = race.astar?.visited_idx || [];
  const dPath = Int32Array.from(race.dijkstra?.path_idx || []);
  const aPath = Int32Array.from(race.astar?.path_idx || []);

  let pathsIdentical = dPath.length > 0 && dPath.length === aPath.length;
  if (pathsIdentical) {
    for (let i = 0; i < dPath.length; i++) {
      if (dPath[i] !== aPath[i]) {
        pathsIdentical = false;
        break;
      }
    }
  }

  state.compiledRace = {
    routeId: race.route_id,
    d: buildSortedVisitedEdges(state.numNodes, state.edges, dVisited),
    a: buildSortedVisitedEdges(state.numNodes, state.edges, aVisited),
    dPath,
    aPath,
    pathsIdentical,
  };
}

function upperBound(arr, target) {
  let lo = 0;
  let hi = arr.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (arr[mid] <= target) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function projectGraphToScreen(state) {
  if (!state.map || !state.mercXY || !state.screenXY) return false;
  const map = state.map;
  const size = map.getSize();
  const zoom = map.getZoom();
  const bounds = map.getPixelBounds();
  if (!size || !bounds) return false;

  const worldSize = 256 * Math.pow(2, zoom);
  const ox = bounds.min.x;
  const oy = bounds.min.y;
  const mercXY = state.mercXY;
  const screenXY = state.screenXY;
  const n = state.numNodes;

  for (let i = 0; i < n; i++) {
    const k = i * 2;
    screenXY[k] = mercXY[k] * worldSize - ox;
    screenXY[k + 1] = mercXY[k + 1] * worldSize - oy;
  }

  state.viewW = size.x;
  state.viewH = size.y;
  state.viewZoom = zoom;
  state.screenDirty = false;
  return true;
}

function syncCanvasSizing(state) {
  if (!state.map || !state.overlayDiv || !state.webCanvas || !state.raceCanvas) return false;
  const L = state.L;
  const size = state.map.getSize();
  const topLeft = state.map.containerPointToLayerPoint([0, 0]);
  if (L && L.DomUtil && typeof L.DomUtil.setPosition === "function") {
    L.DomUtil.setPosition(state.overlayDiv, topLeft);
  }
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const pw = Math.max(1, Math.round(size.x * dpr));
  const ph = Math.max(1, Math.round(size.y * dpr));

  for (const canvas of [state.webCanvas, state.raceCanvas]) {
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
      canvas.style.width = `${size.x}px`;
      canvas.style.height = `${size.y}px`;
    }
  }
  state.dpr = dpr;
  return true;
}

function drawStaticWeb(state) {
  if (!state.webCanvas || !state.webCtx) return;
  const ctx = state.webCtx;
  const dpr = state.dpr || 1;
  const w = state.viewW || 0;
  const h = state.viewH || 0;

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  if (!state.showWeb || !state.screenXY || !state.edges || state.numNodes === 0) return;

  const palette = PALETTES[state.mapStyle] || PALETTES.dark;
  const screenXY = state.screenXY;
  const edges = state.edges;
  const pad = 24;
  const zoom = state.viewZoom || 14;

  // 1. Hairline connected graph edges
  ctx.beginPath();
  ctx.strokeStyle = palette.webEdge;
  ctx.lineWidth = zoom >= 16 ? 1.0 : 0.8;
  for (let i = 0; i < edges.length; i += 2) {
    const a = edges[i] * 2;
    const b = edges[i + 1] * 2;
    const x1 = screenXY[a];
    const y1 = screenXY[a + 1];
    const x2 = screenXY[b];
    const y2 = screenXY[b + 1];
    if (
      (x1 < -pad && x2 < -pad) ||
      (x1 > w + pad && x2 > w + pad) ||
      (y1 < -pad && y2 < -pad) ||
      (y1 > h + pad && y2 > h + pad)
    ) {
      continue;
    }
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
  }
  ctx.stroke();

  // 2. Crisp intersection dots
  const baseScale = state.mapStyle === "graph" ? 0.5 : 0.42;
  const r = Math.max(1.15, Math.min(2.75, (zoom - 11.4) * baseScale));
  const twoPi = Math.PI * 2;
  ctx.beginPath();
  ctx.fillStyle = palette.webNode;
  for (let i = 0; i < state.numNodes; i++) {
    const x = screenXY[i * 2];
    const y = screenXY[i * 2 + 1];
    if (x < -pad || x > w + pad || y < -pad || y > h + pad) continue;
    ctx.moveTo(x + r, y);
    ctx.arc(x, y, r, 0, twoPi);
  }
  ctx.fill();
}

function drawExploredSubgraph(ctx, screenXY, compiled, shown, w, h, zoom, edgeColor, nodeColor, pulseColor, edgeW, nodeR, showPulse, singleSpotlight) {
  if (!compiled || shown <= 0) return;
  const pad = 28;
  const twoPi = Math.PI * 2;

  // Connected explored road segments
  const edgeLimit = upperBound(compiled.edgeStep, shown);
  if (edgeLimit > 0) {
    ctx.beginPath();
    ctx.strokeStyle = edgeColor;
    ctx.lineWidth = edgeW;
    ctx.lineCap = "round";
    for (let i = 0; i < edgeLimit; i++) {
      const a = compiled.edgeU[i] * 2;
      const b = compiled.edgeV[i] * 2;
      const x1 = screenXY[a];
      const y1 = screenXY[a + 1];
      const x2 = screenXY[b];
      const y2 = screenXY[b + 1];
      if (
        (x1 < -pad && x2 < -pad) ||
        (x1 > w + pad && x2 > w + pad) ||
        (y1 < -pad && y2 < -pad) ||
        (y1 > h + pad && y2 > h + pad)
      ) {
        continue;
      }
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
    }
    ctx.stroke();
  }

  // Explored intersection nodes
  const nodeLimit = Math.min(shown, compiled.visited.length);
  const pulseCount = singleSpotlight
    ? 1
    : showPulse
      ? Math.min(24, Math.max(4, Math.floor(nodeLimit * 0.04)))
      : 0;
  const normalEnd = Math.max(0, nodeLimit - pulseCount);

  if (normalEnd > 0) {
    ctx.beginPath();
    ctx.fillStyle = nodeColor;
    for (let i = 0; i < normalEnd; i++) {
      const k = compiled.visited[i] * 2;
      const x = screenXY[k];
      const y = screenXY[k + 1];
      if (x < -pad || x > w + pad || y < -pad || y > h + pad) continue;
      ctx.moveTo(x + nodeR, y);
      ctx.arc(x, y, nodeR, 0, twoPi);
    }
    ctx.fill();
  }

  if (pulseCount > 0) {
    const pr = singleSpotlight ? nodeR * 1.65 : nodeR * 1.38;
    ctx.beginPath();
    ctx.fillStyle = pulseColor;
    for (let i = normalEnd; i < nodeLimit; i++) {
      const k = compiled.visited[i] * 2;
      const x = screenXY[k];
      const y = screenXY[k + 1];
      if (x < -pad || x > w + pad || y < -pad || y > h + pad) continue;
      ctx.moveTo(x + pr, y);
      ctx.arc(x, y, pr, 0, twoPi);
    }
    ctx.fill();

    if (singleSpotlight && nodeLimit > 0) {
      const k = compiled.visited[nodeLimit - 1] * 2;
      const x = screenXY[k];
      const y = screenXY[k + 1];
      if (x >= -pad && x <= w + pad && y >= -pad && y <= h + pad) {
        ctx.beginPath();
        ctx.strokeStyle = pulseColor;
        ctx.lineWidth = 1.6;
        ctx.arc(x, y, pr + 3.2, 0, twoPi);
        ctx.stroke();
      }
    }
  }
}

function drawOptimalPath(ctx, screenXY, pathIdx, w, h, zoom, palette, isSecondaryDiff) {
  if (!pathIdx || pathIdx.length < 2) return;
  const pad = 40;
  const twoPi = Math.PI * 2;

  if (isSecondaryDiff) {
    ctx.beginPath();
    ctx.strokeStyle = palette.altDijPath;
    ctx.lineWidth = 6.5;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (let i = 0; i < pathIdx.length; i++) {
      const k = pathIdx[i] * 2;
      const x = screenXY[k];
      const y = screenXY[k + 1];
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
    return;
  }

  // 1. Soft outer emerald halo
  ctx.beginPath();
  ctx.strokeStyle = palette.optGlow;
  ctx.lineWidth = Math.max(6.5, Math.min(10, (zoom - 10) * 1.4));
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (let i = 0; i < pathIdx.length; i++) {
    const k = pathIdx[i] * 2;
    const x = screenXY[k];
    const y = screenXY[k + 1];
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();

  // 2. Razor-crisp emerald core line
  ctx.beginPath();
  ctx.strokeStyle = palette.optLine;
  ctx.lineWidth = Math.max(2.3, Math.min(3.4, (zoom - 10) * 0.55));
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (let i = 0; i < pathIdx.length; i++) {
    const k = pathIdx[i] * 2;
    const x = screenXY[k];
    const y = screenXY[k + 1];
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();

  // 3. Visible glowing vertex dots at EVERY node along the optimal path
  const nodeR = Math.max(3.0, Math.min(5.0, (zoom - 10.5) * 0.72));
  const outerR = nodeR + 2.4;
  const coreR = Math.max(1.3, nodeR * 0.45);

  ctx.beginPath();
  ctx.fillStyle = palette.optNodeOuter;
  for (let i = 0; i < pathIdx.length; i++) {
    const k = pathIdx[i] * 2;
    const x = screenXY[k];
    const y = screenXY[k + 1];
    if (x < -pad || x > w + pad || y < -pad || y > h + pad) continue;
    ctx.moveTo(x + outerR, y);
    ctx.arc(x, y, outerR, 0, twoPi);
  }
  ctx.fill();

  ctx.beginPath();
  ctx.fillStyle = palette.optNodeFill;
  for (let i = 0; i < pathIdx.length; i++) {
    const k = pathIdx[i] * 2;
    const x = screenXY[k];
    const y = screenXY[k + 1];
    if (x < -pad || x > w + pad || y < -pad || y > h + pad) continue;
    ctx.moveTo(x + nodeR, y);
    ctx.arc(x, y, nodeR, 0, twoPi);
  }
  ctx.fill();

  ctx.beginPath();
  ctx.fillStyle = palette.optNodeCore;
  for (let i = 0; i < pathIdx.length; i++) {
    const k = pathIdx[i] * 2;
    const x = screenXY[k];
    const y = screenXY[k + 1];
    if (x < -pad || x > w + pad || y < -pad || y > h + pad) continue;
    ctx.moveTo(x + coreR, y);
    ctx.arc(x, y, coreR, 0, twoPi);
  }
  ctx.fill();
}

function drawDynamicRace(state) {
  if (!state.raceCanvas || !state.raceCtx) return;
  const ctx = state.raceCtx;
  const dpr = state.dpr || 1;
  const w = state.viewW || 0;
  const h = state.viewH || 0;
  const zoom = state.viewZoom || 14;

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const activeRace = !state.draftDirty ? state.latestData?.race : null;
  const compiled = state.compiledRace;
  const screenXY = state.screenXY;
  if (!activeRace || !compiled || !screenXY) return;

  const palette = PALETTES[state.mapStyle] || PALETTES.dark;
  const biggest = getBiggest(activeRace);
  const shownInt =
    biggest > 0 && state.shownFloat >= biggest - 1e-6
      ? biggest
      : Math.floor(state.shownFloat + 1e-6);
  const totalD = activeRace.show_d ? (activeRace.dijkstra?.total || 0) : 0;
  const totalA = activeRace.show_a ? (activeRace.astar?.total || 0) : 0;
  const shownD = activeRace.show_d ? Math.min(shownInt, totalD) : 0;
  const shownA = activeRace.show_a ? Math.min(shownInt, totalA) : 0;

  const dijNodeR = Math.max(1.7, Math.min(3.3, (zoom - 11) * 0.48));
  const astNodeR = Math.max(1.9, Math.min(3.6, (zoom - 11) * 0.54));
  const dijEdgeW = zoom >= 16 ? 1.8 : 1.35;
  const astEdgeW = zoom >= 16 ? 2.1 : 1.65;

  const isNodeMode = state.stepMode === "node";

  // 1. Dijkstra explored web (underneath A*)
  if (activeRace.show_d && shownD > 0) {
    drawExploredSubgraph(
      ctx,
      screenXY,
      compiled.d,
      shownD,
      w,
      h,
      zoom,
      palette.dijEdge,
      palette.dijNode,
      palette.dijPulse,
      dijEdgeW,
      dijNodeR,
      state.playing && shownD < totalD,
      isNodeMode && shownD < totalD
    );
  }

  // 2. A* explored web (on top of Dijkstra)
  if (activeRace.show_a && shownA > 0) {
    drawExploredSubgraph(
      ctx,
      screenXY,
      compiled.a,
      shownA,
      w,
      h,
      zoom,
      palette.astEdge,
      palette.astNode,
      palette.astPulse,
      astEdgeW,
      astNodeR,
      state.playing && shownA < totalA,
      isNodeMode && shownA < totalA
    );
  }

  // 3. Optimal shortest path(s) with crisp visible vertex dots
  const dDone = activeRace.show_d && totalD > 0 && shownD >= totalD && compiled.dPath.length >= 2;
  const aDone = activeRace.show_a && totalA > 0 && shownA >= totalA && compiled.aPath.length >= 2;

  if (dDone && aDone) {
    if (!compiled.pathsIdentical) {
      drawOptimalPath(ctx, screenXY, compiled.dPath, w, h, zoom, palette, true);
    }
    drawOptimalPath(ctx, screenXY, compiled.aPath, w, h, zoom, palette, false);
  } else if (aDone) {
    drawOptimalPath(ctx, screenXY, compiled.aPath, w, h, zoom, palette, false);
  } else if (dDone) {
    drawOptimalPath(ctx, screenXY, compiled.dPath, w, h, zoom, palette, false);
  }

  if (shownInt > 0 && state.previewPresent) {
    state.previewPresent = false;
    syncMarkers(state);
  }
}

function redrawAllCanvases(state) {
  if (!state.map) return;
  if (!syncCanvasSizing(state)) return;
  if (projectGraphToScreen(state)) {
    drawStaticWeb(state);
    drawDynamicRace(state);
  }
}

function clearRaceOverlay(state) {
  stopAnimation(state);
  state.shownFloat = 0;
  drawDynamicRace(state);
}

function applyMapStyle(state) {
  if (state.mapStyle === "dark" && !state.hasDarkTiles) {
    state.mapStyle = "street";
  }

  const stage = state.el.mapStage;
  if (stage) {
    stage.setAttribute("data-style-mode", state.mapStyle);
  }

  for (const btn of state.el.styleBtns) {
    const isDarkBtn = btn.dataset.style === "dark";
    const unavailable = isDarkBtn && !state.hasDarkTiles;
    btn.disabled = unavailable;
    if (unavailable) {
      btn.title = "Set CARTO_API_KEY or .streamlit/secrets.toml (carto_api_key) to enable Dark map";
    } else {
      btn.removeAttribute("title");
    }
    const active = !unavailable && btn.dataset.style === state.mapStyle;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }

  if (state.el.toggleWebBtn) {
    state.el.toggleWebBtn.classList.toggle("is-active", state.showWeb);
    state.el.toggleWebBtn.setAttribute("aria-pressed", state.showWeb ? "true" : "false");
  }

  if (state.map && state.streetTiles) {
    if (state.darkTiles && state.map.hasLayer(state.darkTiles)) state.map.removeLayer(state.darkTiles);
    if (state.map.hasLayer(state.streetTiles)) state.map.removeLayer(state.streetTiles);
    if (state.mapStyle === "dark" && state.darkTiles) {
      state.darkTiles.addTo(state.map);
    } else if (state.mapStyle === "street") {
      state.streetTiles.addTo(state.map);
    }
    syncMarkers(state);
    drawStaticWeb(state);
    drawDynamicRace(state);
  }
}

function syncMarkers(state) {
  if (!state.map || !state.L || !state.markerLayer) return;
  const L = state.L;
  state.markerLayer.clearLayers();

  const start = state.draftStart;
  const dest = state.draftDest;
  const palette = PALETTES[state.mapStyle] || PALETTES.dark;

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
  const raceHasRendered = activeRace && state.shownFloat > 0;

  if (start && dest && !raceHasRendered) {
    L.polyline([start, dest], {
      color: palette.previewLine,
      weight: 2.5,
      dashArray: "7 7",
      opacity: 0.9,
    })
      .bindTooltip("Direct preview — not a road route")
      .addTo(state.markerLayer);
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
    el.statusText.textContent = "Left-click the map to set the start point.";
  } else if (!dest) {
    el.statusText.textContent = "Now left-click the map to set the destination.";
  } else if (samePoint) {
    el.statusText.textContent = "Start and destination are identical — click a different location.";
  } else if (state.draftDirty || !activeRace) {
    el.statusText.textContent = "Ready — press Find route to compute the shortest paths.";
  } else if (!activeRace.unlocked) {
    el.statusText.textContent = activeRace.lock_reason || "Complete the Game mode prompt to unlock playback.";
  } else {
    el.statusText.textContent = "Route ready — play or step through the connected search web.";
  }

  for (const btn of el.speedBtns) {
    const active = btn.dataset.speed === state.speed;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }

  for (const btn of el.stepModeBtns) {
    const active = btn.dataset.stepmode === state.stepMode;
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
  const shownInt =
    biggest > 0 && state.shownFloat >= biggest - 1e-6
      ? biggest
      : Math.floor(state.shownFloat + 1e-6);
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
  el.stepBtn.textContent = state.stepMode === "node" ? "Next node (+1)" : "Next step";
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
    drawDynamicRace(state);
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

  const prevInt = Math.floor(state.shownFloat + 1e-6);
  let ratePerSec;
  if (state.stepMode === "node") {
    ratePerSec = NODE_SPEED_PER_SEC[state.speed] ?? NODE_SPEED_PER_SEC.Normal;
  } else {
    const baseDuration = SPEED_DURATION_SEC[state.speed] ?? SPEED_DURATION_SEC.Normal;
    const effectiveDuration = Math.min(baseDuration, Math.max(0.6, biggest * 0.04));
    ratePerSec = biggest / effectiveDuration;
  }

  const rawNext = state.shownFloat + ratePerSec * dtSec;
  const nextFloat =
    state.stepMode === "node"
      ? Math.min(biggest, Math.min(prevInt + 1.99, rawNext))
      : Math.min(biggest, rawNext);
  state.shownFloat = nextFloat;

  if (nextFloat >= biggest - 1e-6) {
    stopAnimation(state);
    state.shownFloat = biggest;
    drawDynamicRace(state);
    updateUI(state);
    maybeNotifyCompleted(state);
    return;
  }

  if (state.stepMode !== "node" || Math.floor(nextFloat + 1e-6) > prevInt) {
    drawDynamicRace(state);
    updateUI(state);
  }
  state.rafId = requestAnimationFrame((nextTs) => tickAnimation(state, nextTs));
}

function startPlayback(state) {
  const race = state.latestData?.race;
  if (!race || !race.unlocked || state.draftDirty) return;

  const biggest = getBiggest(race);
  if (biggest <= 0 || state.shownFloat >= biggest - 1e-6) {
    state.shownFloat = biggest;
    drawDynamicRace(state);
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

  const chunk = state.stepMode === "node" ? 1 : Math.max(1, Math.ceil(biggest * 0.06));
  const nextVal = Math.min(biggest, Math.floor(state.shownFloat) + chunk);
  if (nextVal < biggest) {
    maybeNotifyStarted(state);
  }
  state.shownFloat = nextVal;
  drawDynamicRace(state);
  updateUI(state);

  if (nextVal >= biggest) {
    maybeNotifyCompleted(state);
  }
}

function jumpToFinish(state) {
  const race = state.latestData?.race;
  if (!race || !race.unlocked || state.draftDirty) return;

  stopAnimation(state);
  state.shownFloat = getBiggest(race);
  drawDynamicRace(state);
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

  clearRaceOverlay(state);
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
  if (state.latestData.topology) {
    const prevTopoId = state.topoId;
    unpackTopology(state, state.latestData.topology);
    if (prevTopoId !== state.topoId && state.map) {
      redrawAllCanvases(state);
    }
  }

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
    state.compiledRace = null;
    clearRaceOverlay(state);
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

    prepareRaceIndex(state, race);
    clearRaceOverlay(state);
    state.previewPresent = Boolean(state.draftStart && state.draftDest);
    syncMarkers(state);

    if (race && state.map && state.draftStart && state.draftDest && state.fittedRouteId !== routeId) {
      state.fittedRouteId = routeId;
      state.map.fitBounds([state.draftStart, state.draftDest], {
        padding: [64, 64],
        maxZoom: 16,
        animate: true,
      });
    }

    if (race && race.completed) {
      state.shownFloat = getBiggest(race);
    }
    redrawAllCanvases(state);
  } else if (roundChanged || visibilityChanged) {
    state.lastAppliedRoundId = roundId;
    state.lastVisibilityKey = visibilityKey;
    if (!state.draftDirty) {
      const prevShown = state.shownFloat;
      const wasPlaying = state.playing;
      prepareRaceIndex(state, race);
      clearRaceOverlay(state);
      state.previewPresent = Boolean(state.draftStart && state.draftDest);
      syncMarkers(state);
      if (race && race.completed) {
        state.shownFloat = getBiggest(race);
      } else if (visibilityChanged && !roundChanged && prevShown > 0 && race) {
        state.shownFloat = Math.min(getBiggest(race), prevShown);
        if (wasPlaying && race.unlocked) {
          startPlayback(state);
        }
      }
      drawDynamicRace(state);
    }
  } else if (race && race.completed && !state.draftDirty) {
    const biggest = getBiggest(race);
    if (state.shownFloat < biggest - 1e-6) {
      stopAnimation(state);
      state.shownFloat = biggest;
      drawDynamicRace(state);
    }
  }

  if (race && !race.unlocked && state.playing) {
    stopAnimation(state);
    drawDynamicRace(state);
  }

  updateUI(state);
}

function updateHoverTooltip(state, evt) {
  const tip = state.el.hoverTip;
  if (!tip || !state.map || !state.screenXY || state.isPanning) {
    if (tip) tip.hidden = true;
    return;
  }
  const rect = state.el.mapCanvas.getBoundingClientRect
    ? state.el.mapCanvas.getBoundingClientRect()
    : null;
  if (!rect) return;
  const mx = evt.clientX - rect.left;
  const my = evt.clientY - rect.top;
  const screenXY = state.screenXY;
  const hitR2 = 100; // 10px radius

  const activeRace = !state.draftDirty ? state.latestData?.race : null;
  const compiled = state.compiledRace;
  let label = "";

  if (activeRace && compiled) {
    const biggest = getBiggest(activeRace);
    const shownInt =
      biggest > 0 && state.shownFloat >= biggest - 1e-6
        ? biggest
        : Math.floor(state.shownFloat);
    const totalD = activeRace.show_d ? (activeRace.dijkstra?.total || 0) : 0;
    const totalA = activeRace.show_a ? (activeRace.astar?.total || 0) : 0;
    const shownD = activeRace.show_d ? Math.min(shownInt, totalD) : 0;
    const shownA = activeRace.show_a ? Math.min(shownInt, totalA) : 0;

    // 1. Check optimal path vertices first
    const pathToCheck =
      activeRace.show_a && shownA >= totalA && compiled.aPath.length >= 2
        ? compiled.aPath
        : activeRace.show_d && shownD >= totalD && compiled.dPath.length >= 2
          ? compiled.dPath
          : null;

    if (pathToCheck) {
      let bestDist = hitR2;
      let bestHop = -1;
      for (let i = 0; i < pathToCheck.length; i++) {
        const k = pathToCheck[i] * 2;
        const dx = screenXY[k] - mx;
        const dy = screenXY[k + 1] - my;
        const d2 = dx * dx + dy * dy;
        if (d2 < bestDist) {
          bestDist = d2;
          bestHop = i;
        }
      }
      if (bestHop >= 0) {
        label = `Optimal path · node #${bestHop + 1} of ${pathToCheck.length}`;
      }
    }

    // 2. Check A* explored nodes
    if (!label && activeRace.show_a && shownA > 0) {
      let bestDist = hitR2;
      let bestIdx = -1;
      const lim = Math.min(shownA, compiled.a.visited.length);
      for (let i = 0; i < lim; i++) {
        const k = compiled.a.visited[i] * 2;
        const dx = screenXY[k] - mx;
        const dy = screenXY[k + 1] - my;
        const d2 = dx * dx + dy * dy;
        if (d2 < bestDist) {
          bestDist = d2;
          bestIdx = i + 1;
        }
      }
      if (bestIdx > 0) label = `A* · visited #${bestIdx.toLocaleString()}`;
    }

    // 3. Check Dijkstra explored nodes
    if (!label && activeRace.show_d && shownD > 0) {
      let bestDist = hitR2;
      let bestIdx = -1;
      const lim = Math.min(shownD, compiled.d.visited.length);
      for (let i = 0; i < lim; i++) {
        const k = compiled.d.visited[i] * 2;
        const dx = screenXY[k] - mx;
        const dy = screenXY[k + 1] - my;
        const d2 = dx * dx + dy * dy;
        if (d2 < bestDist) {
          bestDist = d2;
          bestIdx = i + 1;
        }
      }
      if (bestIdx > 0) label = `Dijkstra · visited #${bestIdx.toLocaleString()}`;
    }
  }

  if (!label) {
    tip.hidden = true;
    return;
  }

  tip.textContent = label;
  tip.hidden = false;
  const tx = Math.min(Math.max(10, mx + 14), Math.max(10, (state.viewW || 300) - 180));
  const ty = Math.max(10, my - 34);
  tip.style.transform = `translate3d(${Math.round(tx)}px, ${Math.round(ty)}px, 0)`;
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
    if (state.el.hoverTip) state.el.hoverTip.hidden = true;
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
      state.isPanning = true;
      if (state.el.hoverTip) state.el.hoverTip.hidden = true;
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
    if (!state.map) return;
    if (panPointerId === null || e.pointerId !== panPointerId) {
      if (e.pointerType !== "touch") {
        updateHoverTooltip(state, e);
      }
      return;
    }

    if (!panMoved) {
      const dist = Math.hypot(e.clientX - panStartX, e.clientY - panStartY);
      if (panIsTouch && dist < 6) {
        return;
      }
      if (dist >= 3) {
        panMoved = true;
        state.isPanning = true;
        if (state.el.hoverTip) state.el.hoverTip.hidden = true;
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
    state.isPanning = false;
    canvas.classList.remove("is-panning");
  };

  const onWheel = (e) => {
    if (!state.map) return;
    e.preventDefault();
    if (state.el.hoverTip) state.el.hoverTip.hidden = true;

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

      state.darkTiles = state.hasDarkTiles
        ? L.tileLayer(data.dark_tile_url, {
            maxZoom: 20,
            subdomains: "abcd",
            opacity: 0.86,
            attribution:
              '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
          })
        : null;
      state.streetTiles = L.tileLayer(STREET_TILES_URL, {
        maxZoom: 19,
        opacity: 0.88,
        attribution: "&copy; OpenStreetMap contributors",
      });

      L.control.scale({ metric: true, imperial: false }).addTo(map);

      // Dedicated dual-canvas overlay pane above tiles (200) and below pin markers (600)
      const graphPane = map.createPane("graphOverlayPane");
      graphPane.style.zIndex = "420";
      graphPane.style.pointerEvents = "none";

      const overlayDiv = document.createElement("div");
      overlayDiv.className = "avengers-graph-overlay leaflet-zoom-animated";
      const webCanvas = document.createElement("canvas");
      webCanvas.className = "avengers-graph-canvas";
      const raceCanvas = document.createElement("canvas");
      raceCanvas.className = "avengers-graph-canvas";
      overlayDiv.appendChild(webCanvas);
      overlayDiv.appendChild(raceCanvas);
      graphPane.appendChild(overlayDiv);

      state.overlayDiv = overlayDiv;
      state.webCanvas = webCanvas;
      state.raceCanvas = raceCanvas;
      state.webCtx = typeof webCanvas.getContext === "function" ? webCanvas.getContext("2d") : null;
      state.raceCtx = typeof raceCanvas.getContext === "function" ? raceCanvas.getContext("2d") : null;

      state.markerLayer = L.layerGroup().addTo(map);

      state.startIcon = makePinIcon(
        L,
        "#22c55e",
        '<polygon points="11.5,8.5 19,13 11.5,17.5" fill="#ffffff"/>'
      );
      state.destIcon = makePinIcon(
        L,
        "#ef4444",
        '<rect x="10" y="9" width="8" height="8" rx="1.5" fill="#ffffff"/>'
      );

      map.on("move zoom viewreset moveend zoomend resize", () => {
        if (state.unmounted) return;
        redrawAllCanvases(state);
      });

      map.on("zoomanim", (e) => {
        if (state.unmounted || !state.overlayDiv || !L.DomUtil) return;
        if (typeof map._latLngToNewLayerPoint === "function" && typeof map.getZoomScale === "function") {
          const topLeftLatLng = map.containerPointToLatLng([0, 0]);
          const offset = map._latLngToNewLayerPoint(topLeftLatLng, e.zoom, e.center);
          const scale = map.getZoomScale(e.zoom);
          L.DomUtil.setTransform(state.overlayDiv, offset, scale);
        }
      });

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
        clearRaceOverlay(state);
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
            redrawAllCanvases(state);
          }
        });
        state.resizeObserver.observe(state.el.mapCanvas);
      }

      applyMapStyle(state);
      state.lastAppliedRouteId = null;
      state.lastAppliedRoundId = null;
      state.lastVisibilityKey = "";
      syncFromData(state, state.latestData);
      redrawAllCanvases(state);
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
    state.compiledRace = null;
    clearRaceOverlay(state);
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
      drawDynamicRace(state);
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

  for (const btn of el.stepModeBtns) {
    btn.onclick = () => {
      state.stepMode = btn.dataset.stepmode || "batch";
      drawDynamicRace(state);
      updateUI(state);
    };
  }

  for (const btn of el.styleBtns) {
    btn.onclick = () => {
      const nextStyle = btn.dataset.style || "street";
      if (nextStyle === "dark" && !state.hasDarkTiles) return;
      state.mapStyle = nextStyle;
      applyMapStyle(state);
    };
  }

  if (el.toggleWebBtn) {
    el.toggleWebBtn.onclick = () => {
      state.showWeb = !state.showWeb;
      applyMapStyle(state);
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
      darkTiles: null,
      streetTiles: null,
      overlayDiv: null,
      webCanvas: null,
      raceCanvas: null,
      webCtx: null,
      raceCtx: null,
      markerLayer: null,
      startIcon: null,
      destIcon: null,
      resizeObserver: null,
      detachNavigation: null,
      hasDarkTiles: Boolean(data?.dark_tile_url),
      mapStyle: data?.default_style || (data?.dark_tile_url ? "dark" : "street"),
      showWeb: true,
      topoId: null,
      numNodes: 0,
      mercXY: null,
      edges: null,
      screenXY: null,
      screenDirty: true,
      viewW: 0,
      viewH: 0,
      viewZoom: 14,
      dpr: 1,
      compiledRace: null,
      spaceHeld: false,
      mapHovered: false,
      isPanning: false,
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
      stepMode: "batch",
      playing: false,
      rafId: null,
      lastFrameTs: null,
      shownFloat: 0,
      startedSentRoundId: null,
      completedSentRoundId: null,
      seq: 0,
      setStateValue,
      setTriggerValue,
      el: {
        mapStage: q('[data-role="map-stage"]'),
        startChip: q('[data-role="start-chip"]'),
        destChip: q('[data-role="dest-chip"]'),
        startNext: q('[data-role="start-next"]'),
        destNext: q('[data-role="dest-next"]'),
        startCoords: q('[data-role="start-coords"]'),
        destCoords: q('[data-role="dest-coords"]'),
        statusText: q('[data-role="status-text"]'),
        mapCanvas: q('[data-role="map-canvas"]'),
        hoverTip: q('[data-role="hover-tip"]'),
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
        toggleWebBtn: q('[data-action="toggle-web"]'),
        speedBtns: Array.from(parentElement.querySelectorAll("[data-speed]")),
        stepModeBtns: Array.from(parentElement.querySelectorAll("[data-stepmode]")),
        styleBtns: Array.from(parentElement.querySelectorAll("[data-style]")),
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
    if (data?.topology) {
      unpackTopology(state, data.topology);
    }
    applyMapStyle(state);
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


def build_graph_topology(graph: Any, topology_id: str = "fayoum_center") -> tuple[dict[str, Any], dict[int, int]]:
    """Serialize a NetworkX road graph into compact indexed flat arrays for Canvas rendering.

    Returns ``(topology_payload, node_to_idx)`` where:
    - ``topology_payload["nodes"]`` is ``[lat_0, lon_0, lat_1, lon_1, ...]``
    - ``topology_payload["edges"]`` is deduplicated undirected index pairs ``[u_0, v_0, ...]``
    """
    node_ids = list(graph.nodes)
    node_to_idx: dict[int, int] = {node_id: idx for idx, node_id in enumerate(node_ids)}

    nodes_flat: list[float] = []
    for node_id in node_ids:
        attrs = graph.nodes[node_id]
        nodes_flat.append(round(float(attrs["y"]), 5))
        nodes_flat.append(round(float(attrs["x"]), 5))

    seen_edges: set[tuple[int, int]] = set()
    edges_flat: list[int] = []
    for u, v in graph.edges():
        a = node_to_idx[u]
        b = node_to_idx[v]
        if a == b:
            continue
        pair = (a, b) if a < b else (b, a)
        if pair not in seen_edges:
            seen_edges.add(pair)
            edges_flat.append(pair[0])
            edges_flat.append(pair[1])

    topology_payload: dict[str, Any] = {
        "id": topology_id,
        "nodes": nodes_flat,
        "edges": edges_flat,
    }
    return topology_payload, node_to_idx


def map_nodes_to_indices(
    node_ids: Sequence[int],
    node_to_idx: Mapping[int, int],
) -> list[int]:
    """Translate graph node IDs to compact integer topology indices."""
    return [node_to_idx[u] for u in node_ids if u in node_to_idx]


def route_map(
    *,
    center: tuple[float, float] | list[float],
    zoom: int = 14,
    topology: dict[str, Any] | None = None,
    dark_tile_url: str | None = None,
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
    """Mount the persistent interactive connected-graph Leaflet map component."""
    data: dict[str, Any] = {
        "center": [float(center[0]), float(center[1])],
        "zoom": int(zoom),
        "topology": topology,
        "dark_tile_url": dark_tile_url,
        "default_style": "dark" if dark_tile_url else "street",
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
