"""Zero-dependency self-contained HTML/SVG viewer for `LookmlLinksResult`."""

from __future__ import annotations

from html import escape as _html_escape

from lkr.parse.links import LookmlLinksResult

__all__ = ["render_links_html"]

_HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />__BASE_TAG__
<title>LookML Grouping &amp; Link Map</title>
<style>
  :root {
    --bg: #f6f8fc; --panel: #ffffff; --border: #e2e8f0; --text: #0f172a; --muted: #64748b;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; height: 100%; background: var(--bg); color: var(--text);
    font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  body { display: flex; flex-direction: column; overflow: hidden; }
  header {
    background: rgba(255, 255, 255, .96); backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--border); z-index: 15;
  }
  .toolbar {
    display: flex; flex-wrap: wrap; align-items: center; gap: 5px; padding: 5px 10px;
    border-bottom: 1px solid #f1f5f9;
  }
  .brand {
    display: inline-flex; align-items: center; gap: 5px; font-weight: 700; font-size: 12.5px;
    letter-spacing: -.01em; margin-right: 4px; color: #1e1b4b;
  }
  .brand-dot {
    width: 7px; height: 7px; border-radius: 999px;
    background: linear-gradient(135deg, #7c3aed, #2563eb);
    box-shadow: 0 0 0 2px rgba(124, 58, 237, .16);
  }
  input[type="text"], select {
    padding: 3px 7px; border: 1px solid #cbd5e1; border-radius: 5px; font-size: 11px;
    background: #fff; color: var(--text); outline: none;
  }
  #explore-filter { width: 155px; }
  input[type="text"]:focus, select:focus {
    border-color: #7c3aed; box-shadow: 0 0 0 2px rgba(124, 58, 237, .12);
  }
  button {
    padding: 3px 7px; border: 1px solid #cbd5e1; border-radius: 5px; background: #fff;
    color: var(--text); font-size: 11px; font-weight: 500; cursor: pointer;
  }
  button:hover { background: #f8fafc; border-color: #94a3b8; }
  .seg-toggle {
    display: inline-flex; align-items: center; padding: 1.5px; border: 1px solid #cbd5e1;
    border-radius: 6px; background: #f1f5f9; gap: 1px; margin-left: auto;
  }
  .seg-btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 3px;
    height: 21px; padding: 0 6px; border: none; border-radius: 4.5px; background: transparent;
    color: var(--muted); font-size: 10.5px; font-weight: 600;
  }
  .seg-btn:hover { background: rgba(255, 255, 255, .6); color: var(--text); border: none; }
  .seg-btn.active {
    background: #fff; color: #4f46e5; box-shadow: 0 1px 2px rgba(15, 23, 42, .08); border: none;
  }
  .legend-bar {
    display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 4px 10px;
    background: #fafbfe; font-size: 10.5px;
  }
  .legend-bar:not(:has(.legend-pill)) { display: none; }
  .legend-title {
    font-size: 9.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em;
    color: var(--muted); margin-right: 2px;
  }
  .legend-pill {
    display: inline-flex; align-items: center; gap: 4px; padding: 1.5px 6px; border-radius: 999px;
    border: 1px solid var(--pill-color, #cbd5e1); background: var(--pill-bg, #fff);
    color: var(--pill-fg, var(--text)); font-weight: 600; font-size: 10px; line-height: 1.3;
    cursor: pointer; user-select: none; transition: opacity .12s;
  }
  .legend-pill:hover { filter: brightness(.96); }
  .legend-pill.off {
    opacity: .38; background: #fff; border-color: #cbd5e1; color: var(--muted);
    text-decoration: line-through;
  }
  .legend-count {
    font-size: 9px; font-weight: 700; padding: 0 3.5px; border-radius: 999px;
    background: rgba(15, 23, 42, .08); color: inherit;
  }
  .chip-toggle {
    display: inline-flex; align-items: center; gap: 3px; padding: 2px 6px; border-radius: 5px;
    border: 1px solid var(--border); background: #fff; font-size: 10.5px; color: #334155;
    cursor: pointer; user-select: none;
  }
  main { flex: 1; display: flex; min-height: 0; }
  .canvas-pane { flex: 1; position: relative; display: flex; min-height: 0; min-width: 0; }
  #viewport {
    flex: 1; overflow: hidden; position: relative; cursor: grab; touch-action: none;
    background: radial-gradient(#d5dce6 1px, transparent 1px) 0 0 / 18px 18px var(--bg);
  }
  #viewport.panning { cursor: grabbing; user-select: none; }
  #canvas { display: block; width: 100%; height: 100%; }
  .zoom-dock {
    position: absolute; right: 16px; bottom: 16px; z-index: 10;
    display: inline-flex; align-items: center; gap: 2px; padding: 4px; border-radius: 999px;
    background: rgba(255, 255, 255, .96); border: 1px solid #cbd5e1;
    box-shadow: 0 4px 14px rgba(15, 23, 42, .12); backdrop-filter: blur(6px);
  }
  .zoom-btn {
    display: inline-flex; align-items: center; justify-content: center; width: 26px; height: 26px;
    padding: 0; border: none; border-radius: 999px; background: transparent; color: #334155;
  }
  .zoom-btn:hover { background: #f1f5f9; border: none; }
  .zoom-pct {
    min-width: 40px; padding: 3px 4px; border: none; border-radius: 6px; background: transparent;
    color: #334155; font-size: 11px; font-weight: 600; font-variant-numeric: tabular-nums;
  }
  .zoom-pct:hover { background: #f1f5f9; border: none; }
  .zoom-sep { width: 1px; height: 15px; background: #e2e8f0; margin: 0 2px; }
  aside {
    width: 315px; max-width: 38vw; background: var(--panel); border-left: 1px solid var(--border);
    box-shadow: -3px 0 14px rgba(15, 23, 42, .05); overflow: auto; padding: 10px 12px;
    font-size: 11px; display: none;
  }
  aside.open { display: block; }
  aside h2 { margin: 0 0 5px; font-size: 14px; font-weight: 700; color: #0f172a; word-break: break-word; }
  aside h3 {
    margin: 9px 0 4px; font-size: 9.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .05em; color: var(--muted);
  }
  .crumb { font-size: 10px; color: var(--muted); margin-bottom: 2px; display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
  .crumb-sep { color: #cbd5e1; }
  .exp-card {
    padding: 7px 8px; border: 1px solid var(--border); border-radius: 7px;
    margin-bottom: 7px; background: #fcfdff;
  }
  .exp-hdr {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    margin-bottom: 5px; flex-wrap: nowrap;
  }
  .exp-hdr .link-btn { font-size: 10px; padding: 1px 3px; }
  .exp-tag {
    font-size: 10px; padding: 1.5px 6px; border-radius: 4px; font-weight: 600;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0;
  }
  .exp-sec {
    font-size: 9px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em;
    color: var(--muted); margin: 6px 0 2px;
  }
  .tag-pill {
    display: inline-flex; align-items: center; justify-content: center; width: 14px; height: 14px;
    border-radius: 3px; font-size: 8.5px; font-weight: 700; flex: none;
  }
  .f-row {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 2px 4px; border-radius: 4px; font-size: 10.8px; cursor: pointer;
  }
  .f-row:hover { background: #f1f5f9; }
  .f-main { display: flex; align-items: center; gap: 5px; min-width: 0; }
  .f-lbl { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #0f172a; font-weight: 500; }
  .miss-row { font-size: 10px; color: #b91c1c; background: #fef2f2; border: 1px solid #fecaca; border-radius: 4px; padding: 4px 6px; margin-top: 5px; }
  .miss-hdr { font-size: 9px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; margin-bottom: 2px; }
  .miss-item { display: flex; align-items: baseline; justify-content: space-between; gap: 6px; padding: 1.5px 3px; border-radius: 3px; }
  .miss-item > :first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
  .miss-item[data-jump] { cursor: pointer; }
  .miss-item[data-jump]:hover { background: #fee2e2; }
  .miss-src { font-size: 9px; color: #991b1b; opacity: .82; text-align: right; flex: none; max-width: 46%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta-row { display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 5px; }
  .badge {
    font-size: 10px; padding: 1px 5px; border-radius: 4px; background: #f1f5f9; color: #334155;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 500;
  }
  .link-row { display: flex; flex-wrap: nowrap; align-items: center; gap: 2px; white-space: nowrap; margin: 2px 0; }
  .link-btn {
    display: inline-flex; align-items: center; padding: 2px 5px; border-radius: 4px;
    color: #4f46e5; text-decoration: none; font-size: 11px; font-weight: 600;
  }
  .link-btn:hover { background: #eef2ff; text-decoration: underline; }
  .link-sep { color: #cbd5e1; font-size: 10px; user-select: none; }
  .list-item {
    padding: 4px 6px; border: 1px solid var(--border); border-radius: 5px;
    margin-bottom: 4px; background: #f8fafc;
  }
  .list-item code { font-size: 10px; }
  .rel-group { margin-bottom: 6px; }
  .rel-hdr {
    display: flex; align-items: center; gap: 5px; font-size: 10px; font-weight: 700;
    color: #334155; margin-bottom: 2px;
  }
  .rel-dot { width: 7px; height: 7px; border-radius: 999px; flex: none; }
  .rel-row {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 1.5px 4px 1.5px 12px; border-radius: 4px; font-size: 10.5px;
  }
  .rel-row:hover { background: #f1f5f9; }
  .rel-row code, .rel-row .rel-lbl { font-size: 10.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rel-row code { font-size: 10px; }
  .rel-x { font-size: 9px; color: var(--muted); white-space: nowrap; flex: none; }
  .dag-row:hover { background: #f0f9ff; }
  .dag-row.unplaced .f-lbl { color: #475569; }
  .dag-arrow { color: #0284c7; font-weight: 700; font-size: 10px; flex: none; }
  .muted { color: var(--muted); }
  .node { cursor: pointer; transition: opacity .12s; }
  .node.dim { opacity: .42; }
  /* Edges stay subtle grey at rest; light up in their semantic color on hover or selection */
  .edge {
    stroke: #cbd5e1; stroke-width: 1.25; opacity: .5;
    cursor: pointer; transition: stroke .12s, stroke-width .12s, opacity .12s;
  }
  .edge.directed { marker-end: url(#arrow-rest); }
  .edge.dim { opacity: .15; }
  .edge.active, .edge:hover {
    stroke: var(--edge-color); stroke-width: 2.1; opacity: .95;
  }
  .edge.directed.active, .edge.directed:hover { marker-end: url(#arrow-active); }
</style>
</head>
<body>
<header>
  <div class="toolbar">__BRAND_HTML__
    <input id="search" type="text" placeholder="Search groupings and fields..." style="min-width:195px" />
    <select id="explore-filter" title="Filter by explore"><option value="">All explores</option></select>
    <button id="btn-l1" type="button">L1 only</button>
    <button id="btn-expand" type="button">Expand all</button>
    <label class="chip-toggle"><input id="toggle-uncat" type="checkbox" /> Uncategorized</label>
    <div class="seg-toggle" role="group" aria-label="Display mode">
      <button id="mode-user" class="seg-btn active" type="button" aria-pressed="true" title="End-user view: show Looker labels">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.59 13.41 13.42 20.58a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><circle cx="7" cy="7" r="1.5" fill="currentColor" stroke="none"/></svg>
        <span>Labels</span>
      </button>
      <button id="mode-dev" class="seg-btn" type="button" aria-pressed="false" title="Developer view: show LookML names (view.field &amp; model::explore)">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>
        <span>Names</span>
      </button>
    </div>
  </div>
  <div class="legend-bar" id="legend-bar">
    <span class="legend-title">Links:</span>
  </div>
</header>
<main>
  <div class="canvas-pane">
    <div id="viewport"><svg id="canvas" xmlns="http://www.w3.org/2000/svg"></svg></div>
    <div class="zoom-dock" role="group" aria-label="Canvas zoom controls">
      <button id="zoom-out" class="zoom-btn" type="button" title="Zoom out">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="5" y1="12" x2="19" y2="12"/></svg>
      </button>
      <button id="zoom-reset" class="zoom-pct" type="button" title="Reset to 100%">100%</button>
      <button id="zoom-in" class="zoom-btn" type="button" title="Zoom in">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>
      </button>
      <span class="zoom-sep"></span>
      <button id="zoom-fit" class="zoom-btn" type="button" title="Fit to bounds">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V5a1 1 0 0 1 1-1h4"/><path d="M15 4h4a1 1 0 0 1 1 1v4"/><path d="M20 15v4a1 1 0 0 1-1 1h-4"/><path d="M9 20H5a1 1 0 0 1-1-1v-4"/><rect x="8.5" y="8.5" width="7" height="7" rx="1"/></svg>
      </button>
    </div>
  </div>
  <aside id="drawer"></aside>
</main>
<script id="links-data" type="application/json">__LINKS_JSON__</script>
<script__NONCE_ATTR__>
(() => {
  const DATA = JSON.parse(document.getElementById("links-data").textContent);
  const E = DATA.entities || {};
  const GROUPINGS = E.groupings || [];
  const EXPLORES = E.explores || [];
  const QUERIES = E.explore_queries || [];
  const FIELDS = E.fields || [];
  const LINKS = DATA.links || [];

  const EDGE_STYLE = {
    filtered_measure:   { color: "#ea580c", bg: "#fff7ed", fg: "#9a3412", dash: "5,3", label: "Filtered Measure" },
    similar_measure:    { color: "#2563eb", bg: "#eff6ff", fg: "#1e40af", dash: "5,3", label: "Similar Measure" },
    equivalent_measure: { color: "#0d9488", bg: "#f0fdfa", fg: "#115e59", dash: "",    label: "Equivalent Measure" },
    date_measure:       { color: "#7c3aed", bg: "#f5f3ff", fg: "#5b21b6", dash: "2,3", label: "Date Measure" },
    cross_grouping:     { color: "#db2777", bg: "#fdf2f8", fg: "#9d174d", dash: "5,2", label: "Cross-Grouping" },
    sql_depends_on:     { color: "#0284c7", bg: "#f0f9ff", fg: "#0369a1", dash: "",    label: "Field DAG", directed: true },
    dimension_group:    { color: "#64748b", bg: "#f8fafc", fg: "#334155", dash: "3,3", label: "Dimension Group" },
    grouping_peer:      { color: "#d97706", bg: "#fffbeb", fg: "#92400e", dash: "4,4", label: "Grouping Peer" },
  };
  const DRAWER_STYLE = {
    ...EDGE_STYLE,
    used_in_query:      { color: "#4f46e5", bg: "#eef2ff", fg: "#3730a3", dash: "3,2", label: "Used in Query" },
  };
  const FIELD_STYLE = {
    measure:       { accent: "#16a34a", bg: "#dcfce7", fg: "#166534", tag: "M" },
    dimension:     { accent: "#d97706", bg: "#fef3c7", fg: "#92400e", tag: "D" },
    filter:        { accent: "#0284c7", bg: "#e0f2fe", fg: "#075985", tag: "F" },
    parameter:     { accent: "#7c3aed", bg: "#f3e8ff", fg: "#5b21b6", tag: "P" },
    explore_query: { accent: "#4f46e5", bg: "#eef2ff", fg: "#3730a3", tag: "Q" },
  };
  const DEFAULT_ON = new Set(["filtered_measure", "similar_measure", "equivalent_measure", "date_measure", "cross_grouping"]);

  const EXPLORE_PALETTE = [
    { bg: "#e0f2fe", fg: "#075985" },
    { bg: "#ede9fe", fg: "#5b21b6" },
    { bg: "#fef3c7", fg: "#92400e" },
    { bg: "#fce7f3", fg: "#9d174d" },
    { bg: "#dcfce7", fg: "#166534" },
  ];
  const exploreColors = Object.fromEntries(
    EXPLORES.map((e, i) => [e.id, EXPLORE_PALETTE[i % EXPLORE_PALETTE.length]])
  );

  const groupingById = Object.fromEntries(GROUPINGS.map(g => [g.id, g]));
  const fieldById = Object.fromEntries(FIELDS.map(f => [f.id, f]));
  const queryById = Object.fromEntries(QUERIES.map(q => [q.id, q]));
  const exploreById = Object.fromEntries(EXPLORES.map(e => [e.id, e]));

  let devView = false;
  function fieldText(f) { return devView ? f.name : (f.label_short || f.name); }
  function exploreText(eid) {
    if (devView) return eid;
    const ex = exploreById[eid];
    return (ex && ex.label) ? ex.label : eid;
  }
  function queryText(q) { return devView ? q.name : (q.label || q.name); }
  function itemSortKey(x) {
    if (x.category) return fieldText(x);
    return x.label_short || x.label || x.name || x.id || "";
  }
  const cmpName = (a, b) =>
    itemSortKey(a).localeCompare(itemSortKey(b), undefined, { sensitivity: "base" }) ||
    exploreText(a.explore_id || "").localeCompare(exploreText(b.explore_id || ""), undefined, { sensitivity: "base" }) ||
    (a.id || "").localeCompare(b.id || "");

  const childGroupings = {};
  for (const g of GROUPINGS) {
    if (g.parent_id) (childGroupings[g.parent_id] ||= []).push(g);
  }
  for (const k of Object.keys(childGroupings)) childGroupings[k].sort(cmpName);

  function sameBranch(a, b) {
    return a === b || a.startsWith(b + ":") || b.startsWith(a + ":");
  }

  // Place each tagged field in every distinct-branch grouping it belongs to;
  // multi-grouping fields connect 1:1 across groupings (node-to-node). Queries stay in the sidebar drawer.
  const directFieldsByGrouping = {};
  const entityGroupings = {};
  const fieldCands = {};
  const crossGroupingLinks = [];

  for (const l of LINKS) {
    if (l.link_type === "grouping_link" && groupingById[l.target] && fieldById[l.source]) {
      (fieldCands[l.source] ||= []).push(l.target);
    }
  }

  for (const [fid, rawGids] of Object.entries(fieldCands)) {
    const gids = [];
    for (const gid of new Set(rawGids)) {
      if (!gids.some(k => sameBranch(k, gid))) gids.push(gid);
    }
    entityGroupings[fid] = gids;
    for (const gid of gids) (directFieldsByGrouping[gid] ||= []).push(fieldById[fid]);
    for (let i = 0; i < gids.length; i++) {
      for (let j = i + 1; j < gids.length; j++) {
        crossGroupingLinks.push({
          source: `${gids[i]}@@${fid}`,
          target: `${gids[j]}@@${fid}`,
          entityId: fid,
          link_type: "cross_grouping",
          scope: "cross_explore",
          reason: "multi_grouping_node",
        });
      }
    }
  }
  const ALL_RENDER_LINKS = [...LINKS, ...crossGroupingLinks];
  const dagDepsBySource = {};
  const dagUsedByTarget = {};
  const linkedFieldIds = new Set();
  for (const l of LINKS) {
    if (l.link_type === "sql_depends_on" && fieldById[l.source] && fieldById[l.target]) {
      (dagDepsBySource[l.source] ||= []).push(l.target);
      (dagUsedByTarget[l.target] ||= []).push(l.source);
    }
    if (EDGE_STYLE[l.link_type]) {
      linkedFieldIds.add(l.source);
      linkedFieldIds.add(l.target);
    }
  }

  // State: L1 root groupings open by default; sub-groupings (depth >= 2) expand on click
  const expanded = new Set(GROUPINGS.filter(g => g.depth === 1).map(g => g.id));
  const enabledTypes = new Set(Object.keys(EDGE_STYLE).filter(t => DEFAULT_ON.has(t)));
  let selectedId = null;
  let hoveredId = null;
  let hoveredEdgeIdx = null;
  let searchQuery = "";
  let exploreFilter = "";
  let showUncat = false;
  let zoom = 1;
  let panX = 0;
  let panY = 0;
  let baseW = 680;
  let baseH = 360;

  const viewport = document.getElementById("viewport");
  const canvasSvg = document.getElementById("canvas");
  const zoomPctBtn = document.getElementById("zoom-reset");
  const expSel = document.getElementById("explore-filter");
  function syncExploreFilter() {
    const prev = expSel.value;
    expSel.innerHTML = `<option value="">All explores</option>`;
    for (const ex of EXPLORES) {
      const opt = document.createElement("option");
      opt.value = ex.id;
      opt.textContent = exploreText(ex.id);
      expSel.appendChild(opt);
    }
    expSel.value = prev;
  }
  syncExploreFilter();

  function applyTransform() {
    const stage = canvasSvg.querySelector("#stage");
    if (stage) stage.setAttribute("transform", `translate(${panX}, ${panY}) scale(${zoom})`);
    const step = 18 * zoom;
    viewport.style.backgroundPosition = `${panX}px ${panY}px`;
    viewport.style.backgroundSize = `${step}px ${step}px`;
    zoomPctBtn.textContent = `${Math.round(zoom * 100)}%`;
  }
  function setZoom(next, cx, cy) {
    const clamped = Math.max(0.25, Math.min(3, next));
    if (clamped !== zoom) {
      const rect = viewport.getBoundingClientRect();
      const ox = (cx == null ? rect.left + rect.width / 2 : cx) - rect.left;
      const oy = (cy == null ? rect.top + rect.height / 2 : cy) - rect.top;
      const wx = (ox - panX) / zoom;
      const wy = (oy - panY) / zoom;
      zoom = clamped;
      panX = ox - wx * zoom;
      panY = oy - wy * zoom;
    }
    applyTransform();
  }
  function fitBounds() {
    const vw = viewport.clientWidth, vh = viewport.clientHeight;
    if (!baseW || !baseH || !vw || !vh) { panX = 0; panY = 0; zoom = 1; return applyTransform(); }
    zoom = Math.max(0.25, Math.min(1, Math.min(vw / baseW, vh / baseH)));
    panX = 0;
    panY = 0;
    applyTransform();
  }

  function splitKey(k) {
    const i = k.indexOf("@@");
    return i === -1 ? [null, k] : [k.slice(0, i), k.slice(i + 2)];
  }
  function fieldMatchesExplore(f) { return !exploreFilter || f.explore_id === exploreFilter; }
  function inScope(id) {
    const f = fieldById[id];
    return Boolean(f && fieldMatchesExplore(f) && (entityGroupings[id]?.length || (showUncat && linkedFieldIds.has(id))));
  }

  const edgeKey = (lt, s, t) =>
    EDGE_STYLE[lt]?.directed ? `${s}->${t}|${lt}` : (s < t ? `${s}|${t}|${lt}` : `${t}|${s}|${lt}`);
  const legendBar = document.getElementById("legend-bar");
  function syncLegend() {
    const counts = {};
    const seen = new Set();
    for (const l of ALL_RENDER_LINKS) {
      if (!EDGE_STYLE[l.link_type]) continue;
      if (l.link_type === "cross_grouping") {
        if (!inScope(l.entityId)) continue;
      } else if (!inScope(l.source) || !inScope(l.target) || l.source === l.target) {
        continue;
      }
      const k = edgeKey(l.link_type, l.source, l.target);
      if (seen.has(k)) continue;
      seen.add(k);
      counts[l.link_type] = (counts[l.link_type] || 0) + 1;
    }
    legendBar.innerHTML = `<span class="legend-title">Links:</span>`;
    for (const [t, st] of Object.entries(EDGE_STYLE)) {
      if (!counts[t]) continue;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `legend-pill${enabledTypes.has(t) ? "" : " off"}`;
      btn.dataset.lt = t;
      btn.style.setProperty("--pill-color", st.color);
      btn.style.setProperty("--pill-bg", st.bg);
      btn.style.setProperty("--pill-fg", st.fg);
      const iconSvg = st.directed
        ? `<svg width="15" height="8" aria-hidden="true"><line x1="1" y1="4" x2="10" y2="4" stroke="${st.color}" stroke-width="1.8" stroke-linecap="round"${st.dash ? ` stroke-dasharray="${st.dash}"` : ""}/><path d="M9.5 1.5 L14 4 L9.5 6.5 Z" fill="${st.color}"/></svg>`
        : `<svg width="13" height="6" aria-hidden="true"><line x1="1" y1="3" x2="12" y2="3" stroke="${st.color}" stroke-width="2" stroke-linecap="round"${st.dash ? ` stroke-dasharray="${st.dash}"` : ""}/></svg>`;
      btn.innerHTML = `${iconSvg}<span>${st.label}</span><span class="legend-count">${counts[t]}</span>`;
      btn.addEventListener("click", () => {
        if (enabledTypes.has(t)) enabledTypes.delete(t); else enabledTypes.add(t);
        btn.classList.toggle("off", !enabledTypes.has(t));
        render();
      });
      legendBar.appendChild(btn);
    }
  }
  function countSubtreeItems(gid) {
    let n = (directFieldsByGrouping[gid] || []).filter(fieldMatchesExplore).length;
    for (const ch of (childGroupings[gid] || [])) n += 1 + countSubtreeItems(ch.id);
    return n;
  }
  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  }
  function trunc(s, max) {
    const str = String(s ?? "");
    return str.length > max ? str.slice(0, max - 1) + "…" : str;
  }

  // Fast DOM-only focus highlight on hover or selection (no SVG re-layout!)
  let currentVisibleEdges = [];
  let currentPlacedIds = new Set();
  function applyFocus() {
    const svg = canvasSvg;
    const focusId = hoveredId || selectedId;
    const q = searchQuery.trim().toLowerCase();
    const activeNodes = new Set();
    const activeEdgeIdx = new Set();

    if (hoveredEdgeIdx !== null && currentVisibleEdges[hoveredEdgeIdx]) {
      const e = currentVisibleEdges[hoveredEdgeIdx];
      activeEdgeIdx.add(hoveredEdgeIdx);
      activeNodes.add(e.source);
      activeNodes.add(e.target);
    } else if (focusId && currentPlacedIds.has(focusId)) {
      activeNodes.add(focusId);
      let [pGid] = splitKey(focusId);
      while (pGid && groupingById[pGid]) {
        activeNodes.add(pGid);
        pGid = groupingById[pGid].parent_id;
      }
      const selG = groupingById[focusId];
      if (selG && selG.parent_id) activeNodes.add(selG.parent_id);
      currentVisibleEdges.forEach((l, i) => {
        if (l.source === focusId || l.target === focusId) {
          activeEdgeIdx.add(i);
          activeNodes.add(l.source);
          activeNodes.add(l.target);
          const [c1] = splitKey(l.source), [c2] = splitKey(l.target);
          if (c1) activeNodes.add(c1);
          if (c2) activeNodes.add(c2);
        }
      });
    } else if (q) {
      svg.querySelectorAll(".node").forEach(el => {
        if ((el.getAttribute("data-hay") || "").includes(q)) activeNodes.add(el.getAttribute("data-id"));
      });
      currentVisibleEdges.forEach((l, i) => {
        if (activeNodes.has(l.source) && activeNodes.has(l.target)) activeEdgeIdx.add(i);
      });
    }

    const useDim = activeNodes.size > 0;
    svg.querySelectorAll(".node").forEach(el => {
      el.classList.toggle("dim", useDim && !activeNodes.has(el.getAttribute("data-id")));
    });
    svg.querySelectorAll(".edge").forEach(el => {
      const idx = Number(el.getAttribute("data-eidx"));
      const isAct = activeEdgeIdx.has(idx);
      el.classList.toggle("active", isAct);
      el.classList.toggle("dim", useDim && !isAct);
    });
  }

  function render() {
    syncLegend();
    const svg = canvasSvg;
    const PAD_X = 16, PAD_Y = 14, NODE_W = 208, NODE_H = 34, PILL_H = 26, ROW_GAP = 5, INDENT = 14;

    const roots = GROUPINGS.filter(g => g.depth === 1).sort(cmpName);
    const uncatFields = showUncat
      ? FIELDS.filter(f => !(entityGroupings[f.id]?.length) && linkedFieldIds.has(f.id) && fieldMatchesExplore(f)).sort(cmpName)
      : [];

    const columns = roots.map(r => ({ kind: "grouping", grouping: r }));
    if (uncatFields.length) columns.push({ kind: "uncat", fields: uncatFields });

    if (!columns.length) {
      baseW = 600;
      baseH = 120;
      svg.innerHTML = `<g id="stage"><text x="24" y="54" fill="#64748b" font-size="13">No grouping or auto-linked fields match the current filters.</text></g>`;
      applyTransform();
      return;
    }

    // Pass 1: local column layout
    const colLayouts = columns.map((col, colIdx) => {
      const nodes = [];
      const lines = [];
      let curY = PAD_Y;
      let maxRight = NODE_W;

      function pushNode(rec) {
        nodes.push(rec);
        if (rec.rx + rec.w > maxRight) maxRight = rec.rx + rec.w;
        return rec;
      }

      function pushCard(item, type, rx, w, spineX, parentCid) {
        const cy = curY + NODE_H / 2;
        lines.push({ x1: spineX, y1: cy, x2: rx, y2: cy });
        pushNode({
          id: `${parentCid}@@${item.id}`, entityId: item.id, parentCid, type, rx, y: curY, w, h: NODE_H, data: item, colIdx,
          label: fieldText(item),
          sublabel: exploreText(item.explore_id),
          exploreId: item.explore_id,
          hasFilters: (item.filters || []).length > 0,
        });
        curY += NODE_H + ROW_GAP;
        return cy;
      }

      function layoutGrouping(g, depth) {
        const rx = depth * INDENT;
        const w = Math.max(158, NODE_W - Math.min(depth * 7, 24));
        const kids = childGroupings[g.id] || [];
        const flds = (directFieldsByGrouping[g.id] || []).filter(fieldMatchesExplore).slice().sort(cmpName);
        const totalHidden = countSubtreeItems(g.id);
        const isRoot = g.depth === 1;
        const isExp = expanded.has(g.id);
        const node = pushNode({
          id: g.id, entityId: g.id, type: isRoot ? "grouping" : "subgrouping",
          rx, y: curY, w, h: PILL_H, data: g, colIdx,
          label: g.label,
          badge: !isExp && totalHidden > 0 ? `▸ +${totalHidden}` : (kids.length || flds.length ? "▾" : ""),
        });
        curY += PILL_H + ROW_GAP;
        if (!isExp) return node;

        const spineX = rx + 9;
        const fw = Math.max(168, NODE_W - Math.min((depth + 1) * 5, 20));
        let lastChildY = null;
        for (const f of flds) lastChildY = pushCard(f, f.category, rx + INDENT, fw, spineX, g.id);
        for (const ch of kids) {
          const cy = curY + PILL_H / 2;
          lines.push({ x1: spineX, y1: cy, x2: rx + INDENT, y2: cy });
          lastChildY = cy;
          layoutGrouping(ch, depth + 1);
        }
        if (lastChildY !== null) lines.push({ x1: spineX, y1: node.y + PILL_H, x2: spineX, y2: lastChildY });
        return node;
      }

      if (col.kind === "grouping") {
        layoutGrouping(col.grouping, 0);
      } else {
        const hdr = pushNode({
          id: "__uncat__", entityId: "__uncat__", type: "uncat", rx: 0, y: curY, w: NODE_W, h: PILL_H,
          data: { id: "__uncat__", label: "Uncategorized" }, colIdx,
          label: `Uncategorized (${col.fields.length})`, badge: "",
        });
        curY += PILL_H + ROW_GAP;
        let lastY = null;
        for (const f of col.fields) lastY = pushCard(f, f.category, INDENT, NODE_W - 6, 10, "__uncat__");
        if (lastY !== null) lines.push({ x1: 10, y1: hdr.y + PILL_H, x2: 10, y2: lastY });
      }
      return { nodes, lines, maxRight, height: curY + 32 };
    });

    // Resolve visible edges (node-to-node only; prefer same-column pairs when an entity appears in multiple groupings)
    const localById = {};
    const nodesByEntity = {};
    colLayouts.forEach(cl => cl.nodes.forEach(n => {
      localById[n.id] = n;
      (nodesByEntity[n.entityId] ||= []).push(n);
    }));

    const visibleEdges = [];
    const seenVis = new Set();
    function pushVisEdge(l, sKey, tKey) {
      if (!sKey || !tKey || sKey === tKey) return;
      const k = edgeKey(l.link_type, sKey, tKey);
      if (seenVis.has(k)) return;
      seenVis.add(k);
      visibleEdges.push({ ...l, source: sKey, target: tKey });
    }
    for (const l of ALL_RENDER_LINKS) {
      if (!enabledTypes.has(l.link_type)) continue;
      if (l.link_type === "cross_grouping") {
        if (localById[l.source] && localById[l.target]) pushVisEdge(l, l.source, l.target);
        continue;
      }
      const sList = nodesByEntity[l.source] || [];
      const tList = nodesByEntity[l.target] || [];
      if (!sList.length || !tList.length) continue;
      const sameColPairs = [];
      for (const sn of sList) {
        for (const tn of tList) {
          if (sn.colIdx === tn.colIdx) sameColPairs.push([sn.id, tn.id]);
        }
      }
      if (sameColPairs.length) {
        for (const [sk, tk] of sameColPairs) pushVisEdge(l, sk, tk);
      } else {
        pushVisEdge(l, sList[0].id, tList[0].id);
      }
    }

    const sameColLanes = new Map();
    const colLaneCounts = colLayouts.map((_, ci) => {
      const colEdges = visibleEdges
        .filter(l => localById[l.source].colIdx === ci && localById[l.target].colIdx === ci)
        .sort((e1, e2) => {
          const s1 = Math.abs(localById[e1.source].y - localById[e1.target].y);
          const s2 = Math.abs(localById[e2.source].y - localById[e2.target].y);
          return s1 - s2 || (localById[e1.source].y - localById[e2.source].y);
        });
      const laneIntervals = [];
      for (const e of colEdges) {
        const yMin = Math.min(localById[e.source].y, localById[e.target].y);
        const yMax = Math.max(localById[e.source].y, localById[e.target].y);
        let lane = laneIntervals.findIndex(iv => iv.every(([a, b]) => yMax <= a || yMin >= b));
        if (lane === -1) { lane = laneIntervals.length; laneIntervals.push([]); }
        laneIntervals[lane].push([yMin, yMax]);
        sameColLanes.set(e, lane);
      }
      return laneIntervals.length;
    });

    const placed = [];
    const placedById = {};
    const treeLines = [];
    let curColX = PAD_X;
    let maxH = 340;
    colLayouts.forEach((cl, ci) => {
      const colX = curColX;
      for (const n of cl.nodes) {
        const rec = { ...n, x: colX + n.rx };
        placed.push(rec);
        placedById[rec.id] = rec;
      }
      for (const ln of cl.lines) treeLines.push({ x1: colX + ln.x1, y1: ln.y1, x2: colX + ln.x2, y2: ln.y2 });
      if (cl.height > maxH) maxH = cl.height;
      curColX += cl.maxRight + (colLaneCounts[ci] ? Math.min(66, 26 + Math.min(colLaneCounts[ci], 5) * 9) : 28);
    });

    const totalW = Math.max(curColX + PAD_X + 24, 680);
    const totalH = Math.max(maxH, 360);
    currentVisibleEdges = visibleEdges;
    currentPlacedIds = new Set(Object.keys(placedById));

    const out = [
      `<defs>
        <filter id="card-shadow" x="-6%" y="-10%" width="112%" height="128%">
          <feDropShadow dx="0" dy="1.5" stdDeviation="1.8" flood-color="#0f172a" flood-opacity="0.07"/>
        </filter>
        <linearGradient id="grad-grouping" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#7c3aed"/><stop offset="100%" stop-color="#4f46e5"/>
        </linearGradient>
        <linearGradient id="grad-sub" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#f5f3ff"/><stop offset="100%" stop-color="#ede9fe"/>
        </linearGradient>
        <marker id="arrow-rest" markerUnits="userSpaceOnUse" markerWidth="7" markerHeight="7" refX="7" refY="3.5" orient="auto">
          <path d="M0,0.8 L6.5,3.5 L0,6.2 Z" fill="#94a3b8"/>
        </marker>
        <marker id="arrow-active" markerUnits="userSpaceOnUse" markerWidth="7" markerHeight="7" refX="7" refY="3.5" orient="auto">
          <path d="M0,0.8 L6.5,3.5 L0,6.2 Z" fill="#0284c7"/>
        </marker>
      </defs>`,
      `<g id="stage">`,
    ];

    for (const ln of treeLines) {
      out.push(`<line x1="${ln.x1}" y1="${ln.y1}" x2="${ln.x2}" y2="${ln.y2}" stroke="#cbd5e1" stroke-width="1.4" stroke-linecap="round" />`);
    }

    // Draw edges (grey by default; colorized on hover/select — zero floating text pills!)
    visibleEdges.forEach((l, idx) => {
      const a = placedById[l.source], b = placedById[l.target];
      const st = EDGE_STYLE[l.link_type] || { color: "#94a3b8", dash: "", label: l.link_type };
      let d;
      if (a.colIdx === b.colIdx) {
        const lane = sameColLanes.get(l) || 0;
        const x1 = a.x + a.w, y1 = a.y + a.h / 2;
        const x2 = b.x + b.w, y2 = b.y + b.h / 2;
        const bow = 14 + lane * 10 + Math.min(Math.abs(y2 - y1) * 0.05, 12);
        const cx = Math.max(x1, x2) + bow;
        d = `M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`;
      } else {
        const aLeft = a.x < b.x;
        const x1 = aLeft ? a.x + a.w : a.x, y1 = a.y + a.h / 2;
        const x2 = aLeft ? b.x : b.x + b.w, y2 = b.y + b.h / 2;
        const colSpan = Math.abs(b.colIdx - a.colIdx);
        const arcLift = colSpan > 1 ? -28 - (idx % 3) * 14 : 0;
        const dx = Math.max(32, Math.abs(x2 - x1) * 0.42) * (aLeft ? 1 : -1);
        d = `M ${x1} ${y1} C ${x1 + dx} ${y1 + arcLift}, ${x2 - dx} ${y2 + arcLift}, ${x2} ${y2}`;
      }
      const tip = `${st.label}: ${a.label} ${st.directed ? "→" : "↔"} ${b.label}`;
      out.push(
        `<path class="edge${st.directed ? " directed" : ""}" data-eidx="${idx}" style="--edge-color:${st.color}" d="${d}" fill="none"${st.dash ? ` stroke-dasharray="${st.dash}"` : ""}><title>${esc(tip)}</title></path>`
      );
    });

    for (const n of placed) {
      const isSel = selectedId === n.id;
      const hay = `${n.id} ${n.label} ${n.sublabel || ""} ${n.data.name || ""} ${n.data.label_short || ""} ${n.data.explore_id || ""} ${n.data.description || ""}`.toLowerCase();
      out.push(`<g class="node" data-id="${esc(n.id)}" data-type="${n.type}" data-hay="${esc(hay)}" filter="url(#card-shadow)">`);
      if (n.type === "grouping") {
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="13" fill="url(#grad-grouping)" stroke="${isSel ? "#1e1b4b" : "#6d28d9"}" stroke-width="${isSel ? 2.2 : 1}" />`);
        out.push(`<text x="${n.x + 11}" y="${n.y + 16.5}" font-size="11" font-weight="700" fill="#ffffff">${esc(trunc(n.label, 23))}</text>`);
        if (n.badge) out.push(`<text x="${n.x + n.w - 9}" y="${n.y + 16.5}" text-anchor="end" font-size="9.5" font-weight="600" fill="#e9d5ff">${esc(n.badge)}</text>`);
      } else if (n.type === "subgrouping") {
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="13" fill="url(#grad-sub)" stroke="${isSel ? "#4c1d95" : "#8b5cf6"}" stroke-width="${isSel ? 2.2 : 1.2}" />`);
        out.push(`<text x="${n.x + 10}" y="${n.y + 16.5}" font-size="10.5" font-weight="650" fill="#4c1d95">${esc(trunc(n.label, 21))}</text>`);
        if (n.badge) out.push(`<text x="${n.x + n.w - 8}" y="${n.y + 16.5}" text-anchor="end" font-size="9.5" font-weight="700" fill="#7c3aed">${esc(n.badge)}</text>`);
      } else if (n.type === "uncat") {
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="13" fill="#f1f5f9" stroke="#64748b" stroke-width="1.2" />`);
        out.push(`<text x="${n.x + 10}" y="${n.y + 16.5}" font-size="10.5" font-weight="700" fill="#334155">${esc(trunc(n.label, 23))}</text>`);
      } else {
        const fs = FIELD_STYLE[n.type] || FIELD_STYLE.dimension;
        const ec = exploreColors[n.exploreId] || { bg: "#f1f5f9", fg: "#475569" };
        const bd = isSel ? fs.accent : "#cbd5e1";
        out.push(`<title>${esc(`${n.data.label_short || n.data.name} (${n.data.name}) · ${n.exploreId}`)}</title>`);
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="6" fill="#ffffff" stroke="${bd}" stroke-width="${isSel ? 2 : 1}" />`);
        out.push(`<rect x="${n.x}" y="${n.y + 3}" width="3.4" height="${n.h - 6}" rx="1.7" fill="${fs.accent}" />`);
        out.push(`<rect x="${n.x + 8}" y="${n.y + 4}" width="13" height="12" rx="3" fill="${fs.bg}" />`);
        out.push(`<text x="${n.x + 14.5}" y="${n.y + 12.8}" text-anchor="middle" font-size="8" font-weight="700" fill="${fs.fg}">${fs.tag}</text>`);
        const lblFont = devView ? ` font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="9.2"` : ` font-size="10.2"`;
        out.push(`<text x="${n.x + 24.5}" y="${n.y + 13.3}"${lblFont} font-weight="650" fill="#0f172a">${esc(trunc(n.label, devView ? 25 : 22))}</text>`);
        const rightChip = n.hasFilters ? { text: "Filtered", bg: "#fff7ed", bd: "#fdba74", fg: "#9a3412", w: 38 } : null;
        const expText = trunc(n.sublabel || "", rightChip ? 22 : 28);
        const expW = Math.min(n.w - (rightChip ? rightChip.w + 16 : 16), Math.round(expText.length * (devView ? 4.9 : 5.1) + 9));
        const expFont = devView ? ` font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="8.2"` : ` font-size="8.5"`;
        out.push(`<rect x="${n.x + 8}" y="${n.y + 18.5}" width="${expW}" height="11.5" rx="3" fill="${ec.bg}" />`);
        out.push(`<text x="${n.x + 12.5}" y="${n.y + 26.8}"${expFont} font-weight="600" fill="${ec.fg}">${esc(expText)}</text>`);
        if (rightChip) {
          const fx = n.x + n.w - rightChip.w - 5;
          out.push(`<rect x="${fx}" y="${n.y + 18.5}" width="${rightChip.w}" height="11.5" rx="3" fill="${rightChip.bg}" stroke="${rightChip.bd}" stroke-width="0.7" />`);
          out.push(`<text x="${fx + rightChip.w / 2}" y="${n.y + 26.8}" text-anchor="middle" font-size="7.8" font-weight="600" fill="${rightChip.fg}">${rightChip.text}</text>`);
        }
      }
      out.push(`</g>`);
    }

    out.push(`</g>`);
    baseW = totalW;
    baseH = totalH;
    svg.innerHTML = out.join("");
    applyTransform();

    svg.querySelectorAll(".edge").forEach(el => {
      const idx = Number(el.getAttribute("data-eidx"));
      el.addEventListener("mouseenter", () => { hoveredEdgeIdx = idx; applyFocus(); });
      el.addEventListener("mouseleave", () => { hoveredEdgeIdx = null; applyFocus(); });
    });

    svg.querySelectorAll(".node").forEach(el => {
      const id = el.getAttribute("data-id");
      const typ = el.getAttribute("data-type");
      el.addEventListener("mouseenter", () => { hoveredId = id; applyFocus(); });
      el.addEventListener("mouseleave", () => { hoveredId = null; applyFocus(); });
      el.addEventListener("click", ev => {
        ev.stopPropagation();
        if (typ === "grouping" || typ === "subgrouping") {
          if (expanded.has(id)) expanded.delete(id); else expanded.add(id);
        }
        selectedId = selectedId === id && typ !== "grouping" && typ !== "subgrouping" ? null : id;
        render();
        if (selectedId && selectedId !== "__uncat__") renderDrawer(selectedId);
        else document.getElementById("drawer").classList.remove("open");
      });
    });

    applyFocus();
  }

  viewport.addEventListener("click", () => {
    if (!selectedId) return;
    selectedId = null;
    render();
    document.getElementById("drawer").classList.remove("open");
  });

  function linkRow(items) {
    const valid = items.filter(([, href]) => href);
    return valid.length
      ? `<div class="link-row">${valid.map(([lbl, href]) => `<a class="link-btn" href="${esc(href)}" target="_blank" rel="noopener">${esc(lbl)}</a>`).join('<span class="link-sep">·</span>')}</div>`
      : "";
  }

  function renderDrawer(nodeKey) {
    const drawer = document.getElementById("drawer");
    const [activeGid, id] = splitKey(nodeKey);
    const g = groupingById[id];
    const f = fieldById[id];
    const parts = [];
    if (g) {
      const nsList = (g.namespaces || []).filter(n => n !== "grouping");
      if ((g.path || []).length > 1) {
        parts.push(`<div class="crumb">${g.path.slice(0, -1).map(p => `<span>${esc(p)}</span>`).join('<span class="crumb-sep">›</span>')}<span class="crumb-sep">›</span><strong>${esc(g.label)}</strong></div>`);
      }
      parts.push(`<h2>${esc(g.label)}${nsList.length ? ` <span class="badge" style="vertical-align:middle">${esc(nsList.join(", "))}</span>` : ""}</h2>`);
      const expEntries = Object.entries(g.explores || {}).filter(([eid]) => !exploreFilter || eid === exploreFilter);
      const canonFieldsInG = {};
      for (const [oeid, oproj] of Object.entries(g.explores || {})) {
        for (const fn of (oproj.fields || [])) {
          const fObj = fieldById[`${oeid}::${fn}`];
          if (fObj) (canonFieldsInG[fObj.canonical_field] ||= []).push(fObj);
        }
      }
      const jumpKeyFor = fid => `${(entityGroupings[fid] || []).find(gid => sameBranch(gid, g.id)) || (entityGroupings[fid] || [])[0] || g.id}@@${fid}`;
      parts.push(`<h3>Explores (${expEntries.length})</h3>`);
      for (const [eid, proj] of expEntries) {
        const ec = exploreColors[eid] || { bg: "#f1f5f9", fg: "#334155" };
        const expStyle = `background:${ec.bg};color:${ec.fg}${devView ? "" : ";font-family:inherit"}`;
        parts.push(`<div class="exp-card"><div class="exp-hdr"><span class="exp-tag" style="${expStyle}" title="${esc(eid)}">${esc(exploreText(eid))}</span>${linkRow([["Open Query ↗", proj.explore_url], ["Dictionary", exploreById[eid]?.data_dictionary_url]])}</div>`);
        const projFields = (proj.fields || [])
          .map(fn => fieldById[`${eid}::${fn}`] || { id: `${eid}::${fn}`, name: fn, label_short: fn, category: "dimension", view: fn.split(".")[0], original_view: fn.split(".")[0] })
          .sort(cmpName);
        if (projFields.length) {
          parts.push(`<div class="exp-sec">Fields (${projFields.length})</div>`);
          for (const pf of projFields) {
            const fs = FIELD_STYLE[pf.category] || FIELD_STYLE.dimension;
            const aliasChip = pf.view !== pf.original_view ? `<span class="rel-x">from ${esc(pf.original_view)}</span>` : "";
            const lblMarkup = devView ? `<code class="f-lbl">${esc(pf.name)}</code>` : `<span class="f-lbl">${esc(fieldText(pf))}</span>`;
            parts.push(`<div class="f-row" data-jump="${esc(jumpKeyFor(pf.id))}" title="${esc(devView ? (pf.label_short || pf.name) : pf.name)}"><span class="f-main"><span class="tag-pill" style="background:${fs.bg};color:${fs.fg}">${fs.tag}</span>${lblMarkup}</span>${aliasChip}</div>`);
          }
        }
        const projQueries = (proj.explore_query_ids || []).map(qid => queryById[qid]).filter(Boolean).sort(cmpName);
        if (projQueries.length) {
          const qs = FIELD_STYLE.explore_query;
          parts.push(`<div class="exp-sec">Explore Queries (${projQueries.length})</div>`);
          for (const pq of projQueries) {
            parts.push(`<div class="f-row"><span class="f-main"><span class="tag-pill" style="background:${qs.bg};color:${qs.fg}">${qs.tag}</span><a class="link-btn" style="padding:0" href="${esc(pq.explore_url)}" target="_blank" rel="noopener">${esc(queryText(pq))} ↗</a></span><span class="rel-x">explore.query</span></div>`);
          }
        }
        if ((proj.missing_fields || []).length) {
          const missItems = proj.missing_fields.map(cf => {
            const srcs = (canonFieldsInG[cf] || []).slice().sort(cmpName);
            const mf = srcs[0];
            const disp = devView ? cf : (mf ? fieldText(mf) : cf);
            const fromExps = [...new Set(srcs.map(s => s.explore_id))];
            const fromText = fromExps.map(e => exploreText(e)).join(", ");
            const jumpAttr = mf ? ` data-jump="${esc(jumpKeyFor(mf.id))}"` : "";
            const lbl = devView ? `<code>${esc(disp)}</code>` : `<span>${esc(disp)}</span>`;
            const tip = `${cf}${fromExps.length ? ` (in ${fromExps.join(", ")})` : ""}`;
            return { disp, html: `<div class="miss-item"${jumpAttr} title="${esc(tip)}">${lbl}${fromText ? `<span class="miss-src">${esc(fromText)}</span>` : ""}</div>` };
          }).sort((a, b) => a.disp.localeCompare(b.disp, undefined, { sensitivity: "base" }));
          parts.push(`<div class="miss-row"><div class="miss-hdr">Missing vs other explores (${missItems.length})</div>${missItems.map(x => x.html).join("")}</div>`);
        }
        parts.push(`</div>`);
      }
    } else if (f) {
      parts.push(`<h2>${devView ? `<code style="font-size:12.5px">${esc(f.name)}</code>` : esc(fieldText(f))}</h2>`);
      parts.push(`<div class="meta-row"><span class="badge" style="${devView ? "" : "font-family:inherit"}" title="${esc(f.explore_id)}">${esc(exploreText(f.explore_id))}</span><span class="badge">${esc(f.category)}:${esc(f.field_type)}</span>${f.hidden ? '<span class="badge">hidden</span>' : ""}</div>`);
      parts.push(`<div class="muted">${devView ? esc(f.label_short || f.name) : `<code>${esc(f.name)}</code>`}${f.view !== f.original_view ? ` (from <code>${esc(f.original_view)}</code>)` : ""}</div>`);
      if (f.description) parts.push(`<p style="margin:5px 0">${esc(f.description)}</p>`);
      parts.push(`<h3>Looker Links</h3>` + linkRow([["Explore Field", f.explore_url], ["LookML IDE", f.lookml_link], ["Data Dictionary", f.data_dictionary_url]]));
      if ((f.filters || []).length) {
        parts.push(`<h3>Measure Filters</h3>` + f.filters.map(fl => {
          const flF = fieldById[`${f.explore_id}::${fl.field}`];
          const flLbl = !devView && flF ? esc(fieldText(flF)) : `<code>${esc(fl.field)}</code>`;
          return `<div class="list-item" style="background:#fff7ed;border-color:#fed7aa">${flLbl}: <strong>${esc(fl.condition)}</strong></div>`;
        }).join(""));
      }
      if ((f.source_links || []).length > 1) {
        parts.push(`<h3>Refinement Chain</h3>`);
        for (const sl of f.source_links) {
          parts.push(`<div class="list-item"><span class="badge">${esc(sl.kind)}</span> <a href="${esc(sl.lookml_link)}" target="_blank" rel="noopener">${esc(sl.file)}:${sl.line}</a></div>`);
        }
      }
      const leafGroupings = entityGroupings[id] || [];
      if (leafGroupings.length) {
        parts.push(`<h3>Groupings</h3><div class="meta-row">${leafGroupings.map(gid => `<span class="badge" style="background:#f5f3ff;color:#5b21b6;cursor:pointer" data-jump="${esc(`${gid}@@${id}`)}">${esc(gid)}</span>`).join("")}</div>`);
      }
      const directDeps = dagDepsBySource[id] || [];
      const directUsedBy = dagUsedByTarget[id] || [];
      if (directDeps.length || directUsedBy.length) {
        const sortFids = arr => arr.slice().sort((a, b) => cmpName(fieldById[a], fieldById[b]));
        function renderDagRow(fid, depth, arrow, isCycle) {
          const df = fieldById[fid];
          if (!df) return "";
          const fs = FIELD_STYLE[df.category] || FIELD_STYLE.dimension;
          const gids = entityGroupings[fid] || [];
          const jumpKey = gids.length
            ? `${gids.find(gid => gid === activeGid) || gids[0]}@@${fid}`
            : (currentPlacedIds.has(`__uncat__@@${fid}`) ? `__uncat__@@${fid}` : fid);
          const lbl = devView ? `<code class="f-lbl">${esc(df.name)}</code>` : `<span class="f-lbl">${esc(fieldText(df))}</span>`;
          const meta = isCycle
            ? "cycle"
            : (!devView && df.view !== f.view ? `${df.view} · ${df.field_type}` : df.field_type);
          return `<div class="f-row dag-row${gids.length ? "" : " unplaced"}" style="padding-left:${4 + depth * 12}px" data-jump="${esc(jumpKey)}" title="${esc(`${df.name} (${df.category}:${df.field_type})`)}"><span class="f-main"><span class="dag-arrow">${arrow}</span><span class="tag-pill" style="background:${fs.bg};color:${fs.fg}">${fs.tag}</span>${lbl}</span><span class="rel-x">${esc(meta)}</span></div>`;
        }
        function renderUsesTree(curId, depth, pathSet) {
          let html = "";
          for (const depId of sortFids(dagDepsBySource[curId] || [])) {
            const isCycle = pathSet.has(depId);
            html += renderDagRow(depId, depth, "→", isCycle);
            if (!isCycle && depth < 12) html += renderUsesTree(depId, depth + 1, new Set([...pathSet, depId]));
          }
          return html;
        }
        parts.push(`<h3>Field Dependencies</h3>`);
        if (directDeps.length) {
          parts.push(`<div class="exp-sec">Uses</div>` + renderUsesTree(id, 0, new Set([id])));
        }
        if (directUsedBy.length) {
          const usedSorted = sortFids(directUsedBy);
          parts.push(`<div class="exp-sec">Used by (${usedSorted.length})</div>` + usedSorted.map(uid => renderDagRow(uid, 0, "←", false)).join(""));
        }
      }
      const grouped = {};
      for (const l of LINKS) {
        if ((l.source !== id && l.target !== id) || !DRAWER_STYLE[l.link_type] || l.link_type === "grouping_peer" || l.link_type === "sql_depends_on") continue;
        (grouped[l.link_type] ||= []).push(l);
      }
      const otherGroupings = leafGroupings.filter(gid => gid !== activeGid);
      if (otherGroupings.length) {
        grouped.cross_grouping = otherGroupings.map(gid => ({ otherGid: gid, jumpKey: `${gid}@@${id}` }));
      }
      const groupKeys = Object.keys(DRAWER_STYLE).filter(k => grouped[k]?.length);
      if (groupKeys.length) {
        const total = groupKeys.reduce((acc, k) => acc + grouped[k].length, 0);
        parts.push(`<h3>Relationships (${total})</h3>`);
        for (const lt of groupKeys) {
          const st = DRAWER_STYLE[lt];
          parts.push(`<div class="rel-group"><div class="rel-hdr"><span class="rel-dot" style="background:${st.color}"></span>${esc(st.label)} (${grouped[lt].length})</div>`);
          for (const l of grouped[lt]) {
            if (lt === "cross_grouping") {
              parts.push(`<div class="rel-row" style="cursor:pointer" data-jump="${esc(l.jumpKey)}"><code>${esc(l.otherGid)}</code><span class="rel-x">jump →</span></div>`);
              continue;
            }
            const other = l.source === id ? l.target : l.source;
            const otherF = fieldById[other];
            const otherQ = queryById[other];
            if (otherQ) {
              parts.push(`<div class="rel-row"><a class="link-btn" style="padding:0" href="${esc(otherQ.explore_url)}" target="_blank" rel="noopener">${esc(queryText(otherQ))} ↗</a><span class="rel-x">explore.query</span></div>`);
            } else if (otherF) {
              const xExp = otherF.explore_id !== f.explore_id ? `<span class="rel-x">${esc(exploreText(otherF.explore_id))}</span>` : "";
              const fMarkup = devView ? `<code>${esc(otherF.name)}</code>` : `<span class="rel-lbl" title="${esc(otherF.name)}">${esc(fieldText(otherF))}</span>`;
              parts.push(`<div class="rel-row">${fMarkup}${xExp}</div>`);
            } else {
              parts.push(`<div class="rel-row"><code>${esc(other)}</code></div>`);
            }
          }
          parts.push(`</div>`);
        }
      }
    }
    drawer.innerHTML = parts.join("");
    drawer.classList.toggle("open", parts.length > 0);
    drawer.querySelectorAll("[data-jump]").forEach(el => {
      el.addEventListener("click", () => {
        const jumpKey = el.getAttribute("data-jump");
        if (!jumpKey) return;
        const [pGid] = splitKey(jumpKey);
        if (pGid && groupingById[pGid]) {
          let cur = groupingById[pGid];
          while (cur) { expanded.add(cur.id); cur = cur.parent_id ? groupingById[cur.parent_id] : null; }
        }
        selectedId = jumpKey;
        render();
        renderDrawer(jumpKey);
      });
    });
  }

  const modeUserBtn = document.getElementById("mode-user");
  const modeDevBtn = document.getElementById("mode-dev");
  function setDevView(next) {
    if (devView === next) return;
    devView = next;
    modeUserBtn.classList.toggle("active", !devView);
    modeUserBtn.setAttribute("aria-pressed", String(!devView));
    modeDevBtn.classList.toggle("active", devView);
    modeDevBtn.setAttribute("aria-pressed", String(devView));
    syncExploreFilter();
    render();
    if (selectedId && selectedId !== "__uncat__") renderDrawer(selectedId);
  }
  modeUserBtn.addEventListener("click", () => setDevView(false));
  modeDevBtn.addEventListener("click", () => setDevView(true));
  document.getElementById("search").addEventListener("input", e => { searchQuery = e.target.value; selectedId = null; applyFocus(); });
  expSel.addEventListener("change", e => { exploreFilter = e.target.value; render(); if (selectedId && selectedId !== "__uncat__") renderDrawer(selectedId); });
  document.getElementById("toggle-uncat").addEventListener("change", e => { showUncat = e.target.checked; render(); });
  document.getElementById("btn-l1").addEventListener("click", () => {
    expanded.clear();
    GROUPINGS.filter(g => g.depth === 1).forEach(g => expanded.add(g.id));
    render();
  });
  document.getElementById("btn-expand").addEventListener("click", () => {
    GROUPINGS.forEach(g => expanded.add(g.id));
    render();
  });
  document.getElementById("zoom-out").addEventListener("click", () => setZoom(zoom - 0.15));
  document.getElementById("zoom-in").addEventListener("click", () => setZoom(zoom + 0.15));
  zoomPctBtn.addEventListener("click", () => setZoom(1));
  document.getElementById("zoom-fit").addEventListener("click", fitBounds);
  let drag = null;
  let suppressClick = false;
  let pinch = null;
  viewport.addEventListener("pointerdown", e => {
    if (pinch || (e.pointerType === "mouse" && e.button !== 0)) return;
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, px: panX, py: panY, moved: false };
  });
  viewport.addEventListener("pointermove", e => {
    if (!drag || e.pointerId !== drag.id || pinch) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved) {
      if (Math.hypot(dx, dy) < 4) return;
      drag.moved = true;
      viewport.classList.add("panning");
      try { viewport.setPointerCapture(e.pointerId); } catch {}
    }
    panX = drag.px + dx;
    panY = drag.py + dy;
    applyTransform();
  });
  function endDrag(e) {
    if (!drag || e.pointerId !== drag.id) return;
    const wasDrag = drag.moved;
    drag = null;
    viewport.classList.remove("panning");
    if (wasDrag) {
      suppressClick = true;
      setTimeout(() => { suppressClick = false; }, 0);
    }
  }
  viewport.addEventListener("pointerup", endDrag);
  viewport.addEventListener("pointercancel", endDrag);
  viewport.addEventListener("click", e => {
    if (!suppressClick) return;
    suppressClick = false;
    e.stopPropagation();
    e.preventDefault();
  }, true);
  viewport.addEventListener("wheel", e => {
    e.preventDefault();
    const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * viewport.clientHeight : e.deltaY;
    const sens = (e.ctrlKey || e.metaKey) ? 0.01 : 0.002;
    const factor = Math.max(0.75, Math.min(1.35, Math.exp(-dy * sens)));
    setZoom(zoom * factor, e.clientX, e.clientY);
  }, { passive: false });
  let gestureZoom = 1;
  viewport.addEventListener("gesturestart", e => { e.preventDefault(); gestureZoom = zoom; });
  viewport.addEventListener("gesturechange", e => { e.preventDefault(); setZoom(gestureZoom * e.scale, e.clientX, e.clientY); });
  const touchPair = e => {
    const [a, b] = e.touches;
    return { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), mx: (a.clientX + b.clientX) / 2, my: (a.clientY + b.clientY) / 2 };
  };
  viewport.addEventListener("touchstart", e => {
    if (e.touches.length === 2) { drag = null; viewport.classList.remove("panning"); pinch = { ...touchPair(e), zoom, px: panX, py: panY }; }
  }, { passive: true });
  viewport.addEventListener("touchmove", e => {
    if (e.touches.length === 2 && pinch && pinch.d > 0) {
      e.preventDefault();
      const cur = touchPair(e);
      const rect = viewport.getBoundingClientRect();
      const ox0 = pinch.mx - rect.left, oy0 = pinch.my - rect.top;
      const wx = (ox0 - pinch.px) / pinch.zoom, wy = (oy0 - pinch.py) / pinch.zoom;
      zoom = Math.max(0.25, Math.min(3, pinch.zoom * (cur.d / pinch.d)));
      panX = (cur.mx - rect.left) - wx * zoom;
      panY = (cur.my - rect.top) - wy * zoom;
      applyTransform();
    }
  }, { passive: false });
  viewport.addEventListener("touchend", e => { if (e.touches.length < 2) pinch = null; }, { passive: true });

  render();
  requestAnimationFrame(fitBounds);
})();
</script>
</body>
</html>
"""


def render_links_html(
    result: LookmlLinksResult,
    *,
    base_url: str | None = None,
    nonce: str | None = None,
    show_brand: bool = True,
) -> str:
    """Render a zero-dependency scrollable HTML/SVG grouping map from a LookmlLinksResult."""
    safe_json = result.model_dump_json().replace("</", "<\\/")
    cleaned_base = base_url.strip().rstrip("/") if base_url else ""
    base_tag = (
        f'\n<base href="{_html_escape(cleaned_base + "/", quote=True)}" target="_blank" />'
        if cleaned_base.lower().startswith(("http://", "https://"))
        else ""
    )
    brand_html = '\n    <span class="brand"><span class="brand-dot"></span>LookML Grouping Map</span>' if show_brand else ""
    nonce_attr = f' nonce="{_html_escape(nonce, quote=True)}"' if nonce else ""
    return (
        _HTML_TEMPLATE.replace("__BASE_TAG__", base_tag, 1)
        .replace("__BRAND_HTML__", brand_html, 1)
        .replace("__NONCE_ATTR__", nonce_attr, 1)
        .replace("__LINKS_JSON__", safe_json, 1)
    )
