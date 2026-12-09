"""Zero-dependency self-contained HTML/SVG viewer for `LookmlLinksResult`."""

from __future__ import annotations

from lkr.parse.links import LookmlLinksResult

__all__ = ["render_links_html"]

_HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>LookML Concept &amp; Link Map</title>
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
    border-bottom: 1px solid var(--border); z-index: 3;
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
  input[type="text"]:focus, select:focus {
    border-color: #7c3aed; box-shadow: 0 0 0 2px rgba(124, 58, 237, .12);
  }
  button {
    padding: 3px 7px; border: 1px solid #cbd5e1; border-radius: 5px; background: #fff;
    color: var(--text); font-size: 11px; font-weight: 500; cursor: pointer;
  }
  button:hover { background: #f8fafc; border-color: #94a3b8; }
  .legend-bar {
    display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 4px 10px;
    background: #fafbfe; font-size: 10.5px;
  }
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
  #viewport {
    flex: 1; overflow: auto; position: relative;
    background: radial-gradient(#d5dce6 1px, transparent 1px) 0 0 / 18px 18px var(--bg);
  }
  #canvas { display: block; }
  aside {
    width: 295px; max-width: 36vw; background: var(--panel); border-left: 1px solid var(--border);
    box-shadow: -3px 0 14px rgba(15, 23, 42, .05); overflow: auto; padding: 10px 12px;
    font-size: 11px; display: none;
  }
  aside.open { display: block; }
  aside h2 { margin: 0 0 5px; font-size: 14px; font-weight: 700; color: #0f172a; word-break: break-word; }
  aside h3 {
    margin: 9px 0 4px; font-size: 9.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .05em; color: var(--muted);
  }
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
  .rel-row code { font-size: 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rel-x { font-size: 9px; color: var(--muted); white-space: nowrap; flex: none; }
  .muted { color: var(--muted); }
  .node { cursor: pointer; transition: opacity .12s; }
  .node.dim { opacity: .42; }
  /* Edges stay subtle grey at rest; light up in their semantic color on hover or selection */
  .edge {
    stroke: #cbd5e1; stroke-width: 1.25; opacity: .5;
    cursor: pointer; transition: stroke .12s, stroke-width .12s, opacity .12s;
  }
  .edge.dim { opacity: .15; }
  .edge.active, .edge:hover {
    stroke: var(--edge-color); stroke-width: 2.1; opacity: .95;
  }
</style>
</head>
<body>
<header>
  <div class="toolbar">
    <span class="brand"><span class="brand-dot"></span>LookML Concept Map</span>
    <input id="search" type="text" placeholder="Search concepts, fields, queries..." size="24" />
    <select id="explore-filter" title="Filter by explore"><option value="">All explores</option></select>
    <button id="btn-l1" type="button">L1 only</button>
    <button id="btn-expand" type="button">Expand all</button>
    <label class="chip-toggle"><input id="toggle-uncat" type="checkbox" /> Uncategorized</label>
  </div>
  <div class="legend-bar" id="legend-bar">
    <span class="legend-title">Links:</span>
  </div>
</header>
<main>
  <div id="viewport"><svg id="canvas" xmlns="http://www.w3.org/2000/svg"></svg></div>
  <aside id="drawer"></aside>
</main>
<script id="links-data" type="application/json">__LINKS_JSON__</script>
<script>
(() => {
  const DATA = JSON.parse(document.getElementById("links-data").textContent);
  const E = DATA.entities || {};
  const CONCEPTS = E.concepts || [];
  const EXPLORES = E.explores || [];
  const QUERIES = E.explore_queries || [];
  const FIELDS = E.fields || [];
  const LINKS = DATA.links || [];

  const EDGE_STYLE = {
    filtered_measure:   { color: "#ea580c", bg: "#fff7ed", fg: "#9a3412", dash: "5,3", label: "Filtered Measure" },
    similar_measure:    { color: "#2563eb", bg: "#eff6ff", fg: "#1e40af", dash: "5,3", label: "Similar Measure" },
    equivalent_measure: { color: "#0d9488", bg: "#f0fdfa", fg: "#115e59", dash: "",    label: "Equivalent Measure" },
    date_measure:       { color: "#7c3aed", bg: "#f5f3ff", fg: "#5b21b6", dash: "2,3", label: "Date Measure" },
    used_in_query:      { color: "#4f46e5", bg: "#eef2ff", fg: "#3730a3", dash: "3,2", label: "Used in Query" },
    cross_concept:      { color: "#db2777", bg: "#fdf2f8", fg: "#9d174d", dash: "5,2", label: "Cross-Concept" },
    dimension_group:    { color: "#64748b", bg: "#f8fafc", fg: "#334155", dash: "3,3", label: "Dimension Group" },
    concept_peer:       { color: "#d97706", bg: "#fffbeb", fg: "#92400e", dash: "4,4", label: "Concept Peer" },
  };
  const DEFAULT_ON = new Set(["filtered_measure", "similar_measure", "equivalent_measure", "date_measure", "used_in_query", "cross_concept"]);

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

  const conceptById = Object.fromEntries(CONCEPTS.map(c => [c.id, c]));
  const fieldById = Object.fromEntries(FIELDS.map(f => [f.id, f]));
  const queryById = Object.fromEntries(QUERIES.map(q => [q.id, q]));
  const exploreById = Object.fromEntries(EXPLORES.map(e => [e.id, e]));

  const displayName = x => (x.label_short || x.label || x.name || x.id || "");
  const cmpName = (a, b) =>
    displayName(a).localeCompare(displayName(b), undefined, { sensitivity: "base" }) ||
    (a.explore_id || "").localeCompare(b.explore_id || "") ||
    (a.id || "").localeCompare(b.id || "");

  const childConcepts = {};
  for (const c of CONCEPTS) {
    if (c.parent_id) (childConcepts[c.parent_id] ||= []).push(c);
  }
  for (const k of Object.keys(childConcepts)) childConcepts[k].sort(cmpName);

  function sameBranch(a, b) {
    return a === b || a.startsWith(b + ":") || b.startsWith(a + ":");
  }

  // Place each tagged field & explore.query once under its primary concept; distinct-branch concepts become Cross-Concept links
  const directFieldsByConcept = {};
  const fieldPrimaryConcept = {};
  const directQueriesByConcept = {};
  const placedQueryPrimary = {};
  const crossConceptLinks = [];
  const queryConceptCands = {};

  for (const l of LINKS) {
    if (l.link_type !== "concept_link" || !conceptById[l.target]) continue;
    if (fieldById[l.source]) {
      if (!fieldPrimaryConcept[l.source]) {
        fieldPrimaryConcept[l.source] = l.target;
        (directFieldsByConcept[l.target] ||= []).push(fieldById[l.source]);
      } else if (!sameBranch(fieldPrimaryConcept[l.source], l.target)) {
        crossConceptLinks.push({
          source: l.source, target: l.target, link_type: "cross_concept", scope: "cross_explore", reason: l.reason,
        });
      }
    } else if (queryById[l.source]) {
      (queryConceptCands[l.source] ||= []).push(l.target);
    }
  }
  for (const k of Object.keys(directFieldsByConcept)) {
    directFieldsByConcept[k].sort(cmpName);
  }

  for (const [qid, cids] of Object.entries(queryConceptCands)) {
    const ordered = [...new Set(cids)].sort((a, b) => (conceptById[a].depth - conceptById[b].depth) || a.localeCompare(b));
    const primary = ordered[0];
    placedQueryPrimary[qid] = primary;
    (directQueriesByConcept[primary] ||= []).push(queryById[qid]);
    for (const other of ordered.slice(1)) {
      if (!sameBranch(primary, other)) {
        crossConceptLinks.push({
          source: qid, target: other, link_type: "cross_concept", scope: "same_explore", reason: "explore_query_spans_concepts",
        });
      }
    }
  }
  for (const k of Object.keys(directQueriesByConcept)) {
    directQueriesByConcept[k].sort(cmpName);
  }

  const ALL_RENDER_LINKS = [...LINKS, ...crossConceptLinks];
  const linkedFieldIds = new Set();
  const typeCounts = {};
  for (const l of ALL_RENDER_LINKS) {
    if (EDGE_STYLE[l.link_type]) {
      linkedFieldIds.add(l.source);
      linkedFieldIds.add(l.target);
      typeCounts[l.link_type] = (typeCounts[l.link_type] || 0) + 1;
    }
  }

  // State: L1 root concepts open by default; sub-concepts (depth >= 2) expand on click
  const expanded = new Set(CONCEPTS.filter(c => c.depth === 1).map(c => c.id));
  const enabledTypes = new Set(Object.keys(EDGE_STYLE).filter(t => DEFAULT_ON.has(t)));
  let selectedId = null;
  let hoveredId = null;
  let hoveredEdgeIdx = null;
  let searchQuery = "";
  let exploreFilter = "";
  let showUncat = false;

  const expSel = document.getElementById("explore-filter");
  for (const ex of EXPLORES) {
    const opt = document.createElement("option");
    opt.value = ex.id;
    opt.textContent = ex.id;
    expSel.appendChild(opt);
  }

  const legendBar = document.getElementById("legend-bar");
  for (const [t, st] of Object.entries(EDGE_STYLE)) {
    if (!typeCounts[t]) continue;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `legend-pill${enabledTypes.has(t) ? "" : " off"}`;
    btn.dataset.lt = t;
    btn.style.setProperty("--pill-color", st.color);
    btn.style.setProperty("--pill-bg", st.bg);
    btn.style.setProperty("--pill-fg", st.fg);
    btn.innerHTML =
      `<svg width="13" height="6" aria-hidden="true"><line x1="1" y1="3" x2="12" y2="3" stroke="${st.color}" stroke-width="2" stroke-linecap="round"${st.dash ? ` stroke-dasharray="${st.dash}"` : ""}/></svg>` +
      `<span>${st.label}</span><span class="legend-count">${typeCounts[t]}</span>`;
    btn.addEventListener("click", () => {
      if (enabledTypes.has(t)) enabledTypes.delete(t); else enabledTypes.add(t);
      btn.classList.toggle("off", !enabledTypes.has(t));
      render();
    });
    legendBar.appendChild(btn);
  }

  function fieldMatchesExplore(f) { return !exploreFilter || f.explore_id === exploreFilter; }
  function countSubtreeItems(cid) {
    let n = (directFieldsByConcept[cid] || []).filter(fieldMatchesExplore).length
      + (directQueriesByConcept[cid] || []).filter(fieldMatchesExplore).length;
    for (const ch of (childConcepts[cid] || [])) n += 1 + countSubtreeItems(ch.id);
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
    const svg = document.getElementById("canvas");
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
      const selF = fieldById[focusId] || queryById[focusId];
      if (selF) for (const cid of (selF.concepts || [])) activeNodes.add(cid);
      const selC = conceptById[focusId];
      if (selC && selC.parent_id) activeNodes.add(selC.parent_id);
      currentVisibleEdges.forEach((l, i) => {
        if (l.source === focusId || l.target === focusId) {
          activeEdgeIdx.add(i);
          activeNodes.add(l.source);
          activeNodes.add(l.target);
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
    const svg = document.getElementById("canvas");
    const PAD_X = 16, PAD_Y = 14, NODE_W = 208, NODE_H = 34, PILL_H = 26, ROW_GAP = 5, INDENT = 14;

    const roots = CONCEPTS.filter(c => c.depth === 1).sort(cmpName);
    const uncatFields = showUncat
      ? FIELDS.filter(f => !fieldPrimaryConcept[f.id] && linkedFieldIds.has(f.id) && fieldMatchesExplore(f)).sort(cmpName)
      : [];

    const columns = roots.map(r => ({ kind: "concept", concept: r }));
    if (uncatFields.length) columns.push({ kind: "uncat", fields: uncatFields });

    if (!columns.length) {
      svg.setAttribute("width", "600");
      svg.setAttribute("height", "120");
      svg.innerHTML = `<text x="24" y="54" fill="#64748b" font-size="13">No concept or auto-linked fields match the current filters.</text>`;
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

      function pushCard(item, type, rx, w, spineX) {
        const cy = curY + NODE_H / 2;
        lines.push({ x1: spineX, y1: cy, x2: rx, y2: cy });
        pushNode({
          id: item.id, type, rx, y: curY, w, h: NODE_H, data: item, colIdx,
          label: item.label_short || item.label || item.name,
          sublabel: item.explore_id,
          hasFilters: type === "explore_query" ? Object.keys(item.filters || {}).length > 0 : (item.filters || []).length > 0,
        });
        curY += NODE_H + ROW_GAP;
        return cy;
      }

      function layoutConcept(c, depth) {
        const rx = depth * INDENT;
        const w = Math.max(158, NODE_W - Math.min(depth * 7, 24));
        const kids = childConcepts[c.id] || [];
        const flds = (directFieldsByConcept[c.id] || []).filter(fieldMatchesExplore);
        const qrys = (directQueriesByConcept[c.id] || []).filter(fieldMatchesExplore);
        const totalHidden = countSubtreeItems(c.id);
        const isRoot = c.depth === 1;
        const isExp = expanded.has(c.id);
        const node = pushNode({
          id: c.id, type: isRoot ? "concept" : "subconcept",
          rx, y: curY, w, h: PILL_H, data: c, colIdx,
          label: c.label,
          badge: !isExp && totalHidden > 0 ? `▸ +${totalHidden}` : (kids.length || flds.length || qrys.length ? "▾" : ""),
        });
        curY += PILL_H + ROW_GAP;
        if (!isExp) return node;

        const spineX = rx + 9;
        const fw = Math.max(168, NODE_W - Math.min((depth + 1) * 5, 20));
        let lastChildY = null;
        for (const f of flds) lastChildY = pushCard(f, f.category, rx + INDENT, fw, spineX);
        for (const qItem of qrys) lastChildY = pushCard(qItem, "explore_query", rx + INDENT, fw, spineX);
        for (const ch of kids) {
          const cy = curY + PILL_H / 2;
          lines.push({ x1: spineX, y1: cy, x2: rx + INDENT, y2: cy });
          lastChildY = cy;
          layoutConcept(ch, depth + 1);
        }
        if (lastChildY !== null) lines.push({ x1: spineX, y1: node.y + PILL_H, x2: spineX, y2: lastChildY });
        return node;
      }

      if (col.kind === "concept") {
        layoutConcept(col.concept, 0);
      } else {
        const hdr = pushNode({
          id: "__uncat__", type: "uncat", rx: 0, y: curY, w: NODE_W, h: PILL_H,
          data: { id: "__uncat__", label: "Uncategorized" }, colIdx,
          label: `Uncategorized (${col.fields.length})`, badge: "",
        });
        curY += PILL_H + ROW_GAP;
        let lastY = null;
        for (const f of col.fields) lastY = pushCard(f, f.category, INDENT, NODE_W - 6, 10);
        if (lastY !== null) lines.push({ x1: 10, y1: hdr.y + PILL_H, x2: 10, y2: lastY });
      }
      return { nodes, lines, maxRight, height: curY + 32 };
    });

    // Resolve visible edges & assign nested same-column arc lanes once to size compact gutters
    const localById = {};
    colLayouts.forEach(cl => cl.nodes.forEach(n => { localById[n.id] = n; }));
    function resolveVisibleTarget(id) {
      if (localById[id]) return id;
      let cur = conceptById[id];
      while (cur && cur.parent_id) {
        if (localById[cur.parent_id]) return cur.parent_id;
        cur = conceptById[cur.parent_id];
      }
      return null;
    }

    const visibleEdges = [];
    const seenVis = new Set();
    for (const l of ALL_RENDER_LINKS) {
      if (!enabledTypes.has(l.link_type)) continue;
      const s = localById[l.source] ? l.source : null;
      const t = l.link_type === "cross_concept" ? resolveVisibleTarget(l.target) : (localById[l.target] ? l.target : null);
      if (!s || !t || s === t) continue;
      const k = `${s}|${t}|${l.link_type}`;
      if (seenVis.has(k)) continue;
      seenVis.add(k);
      visibleEdges.push({ ...l, source: s, target: t });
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
        <linearGradient id="grad-concept" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#7c3aed"/><stop offset="100%" stop-color="#4f46e5"/>
        </linearGradient>
        <linearGradient id="grad-sub" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#f5f3ff"/><stop offset="100%" stop-color="#ede9fe"/>
        </linearGradient>
      </defs>`,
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
        const left = a.x < b.x ? a : b;
        const right = a.x < b.x ? b : a;
        const x1 = left.x + left.w, y1 = left.y + left.h / 2;
        const x2 = right.x, y2 = right.y + right.h / 2;
        const colSpan = Math.abs(right.colIdx - left.colIdx);
        const arcLift = colSpan > 1 ? -28 - (idx % 3) * 14 : 0;
        const dx = Math.max(32, (x2 - x1) * 0.42);
        d = `M ${x1} ${y1} C ${x1 + dx} ${y1 + arcLift}, ${x2 - dx} ${y2 + arcLift}, ${x2} ${y2}`;
      }
      const tip = `${st.label}: ${a.label} ↔ ${b.label}`;
      out.push(
        `<path class="edge" data-eidx="${idx}" style="--edge-color:${st.color}" d="${d}" fill="none"${st.dash ? ` stroke-dasharray="${st.dash}"` : ""}><title>${esc(tip)}</title></path>`
      );
    });

    const FIELD_STYLE = {
      measure:       { accent: "#16a34a", bg: "#dcfce7", fg: "#166534", tag: "M" },
      dimension:     { accent: "#d97706", bg: "#fef3c7", fg: "#92400e", tag: "D" },
      filter:        { accent: "#0284c7", bg: "#e0f2fe", fg: "#075985", tag: "F" },
      parameter:     { accent: "#7c3aed", bg: "#f3e8ff", fg: "#5b21b6", tag: "P" },
      explore_query: { accent: "#4f46e5", bg: "#eef2ff", fg: "#3730a3", tag: "Q" },
    };

    for (const n of placed) {
      const isSel = selectedId === n.id;
      const hay = `${n.id} ${n.label} ${n.sublabel || ""} ${n.data.description || ""}`.toLowerCase();
      out.push(`<g class="node" data-id="${esc(n.id)}" data-type="${n.type}" data-hay="${esc(hay)}" filter="url(#card-shadow)">`);
      if (n.type === "concept") {
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="13" fill="url(#grad-concept)" stroke="${isSel ? "#1e1b4b" : "#6d28d9"}" stroke-width="${isSel ? 2.2 : 1}" />`);
        out.push(`<text x="${n.x + 11}" y="${n.y + 16.5}" font-size="11" font-weight="700" fill="#ffffff">${esc(trunc(n.label, 23))}</text>`);
        if (n.badge) out.push(`<text x="${n.x + n.w - 9}" y="${n.y + 16.5}" text-anchor="end" font-size="9.5" font-weight="600" fill="#e9d5ff">${esc(n.badge)}</text>`);
      } else if (n.type === "subconcept") {
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="13" fill="url(#grad-sub)" stroke="${isSel ? "#4c1d95" : "#8b5cf6"}" stroke-width="${isSel ? 2.2 : 1.2}" />`);
        out.push(`<text x="${n.x + 10}" y="${n.y + 16.5}" font-size="10.5" font-weight="650" fill="#4c1d95">${esc(trunc(n.label, 21))}</text>`);
        if (n.badge) out.push(`<text x="${n.x + n.w - 8}" y="${n.y + 16.5}" text-anchor="end" font-size="9.5" font-weight="700" fill="#7c3aed">${esc(n.badge)}</text>`);
      } else if (n.type === "uncat") {
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="13" fill="#f1f5f9" stroke="#64748b" stroke-width="1.2" />`);
        out.push(`<text x="${n.x + 10}" y="${n.y + 16.5}" font-size="10.5" font-weight="700" fill="#334155">${esc(trunc(n.label, 23))}</text>`);
      } else {
        const fs = FIELD_STYLE[n.type] || FIELD_STYLE.dimension;
        const ec = exploreColors[n.sublabel] || { bg: "#f1f5f9", fg: "#475569" };
        const fill = n.type === "explore_query" ? "#fafaff" : "#ffffff";
        const bd = isSel ? fs.accent : (n.type === "explore_query" ? "#c7d2fe" : "#cbd5e1");
        out.push(`<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="6" fill="${fill}" stroke="${bd}" stroke-width="${isSel ? 2 : 1}" />`);
        out.push(`<rect x="${n.x}" y="${n.y + 3}" width="3.4" height="${n.h - 6}" rx="1.7" fill="${fs.accent}" />`);
        out.push(`<rect x="${n.x + 8}" y="${n.y + 4}" width="13" height="12" rx="3" fill="${fs.bg}" />`);
        out.push(`<text x="${n.x + 14.5}" y="${n.y + 12.8}" text-anchor="middle" font-size="8" font-weight="700" fill="${fs.fg}">${fs.tag}</text>`);
        out.push(`<text x="${n.x + 24.5}" y="${n.y + 13.3}" font-size="10.2" font-weight="650" fill="#0f172a">${esc(trunc(n.label, 22))}</text>`);
        const rightChip = n.type === "explore_query" ? { text: "explore.query", bg: "#eef2ff", bd: "#a5b4fc", fg: "#3730a3", w: 60 }
          : n.hasFilters ? { text: "Filtered", bg: "#fff7ed", bd: "#fdba74", fg: "#9a3412", w: 38 } : null;
        const expText = trunc(n.sublabel || "", rightChip ? (rightChip.w > 50 ? 18 : 22) : 28);
        const expW = Math.min(n.w - (rightChip ? rightChip.w + 16 : 16), Math.round(expText.length * 4.9 + 9));
        out.push(`<rect x="${n.x + 8}" y="${n.y + 18.5}" width="${expW}" height="11.5" rx="3" fill="${ec.bg}" />`);
        out.push(`<text x="${n.x + 12.5}" y="${n.y + 26.8}" font-size="8.2" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-weight="600" fill="${ec.fg}">${esc(expText)}</text>`);
        if (rightChip) {
          const fx = n.x + n.w - rightChip.w - 5;
          out.push(`<rect x="${fx}" y="${n.y + 18.5}" width="${rightChip.w}" height="11.5" rx="3" fill="${rightChip.bg}" stroke="${rightChip.bd}" stroke-width="0.7" />`);
          out.push(`<text x="${fx + rightChip.w / 2}" y="${n.y + 26.8}" text-anchor="middle" font-size="7.8" font-weight="600" fill="${rightChip.fg}">${rightChip.text}</text>`);
        }
      }
      out.push(`</g>`);
    }

    svg.setAttribute("width", String(totalW));
    svg.setAttribute("height", String(totalH));
    svg.setAttribute("viewBox", `0 0 ${totalW} ${totalH}`);
    svg.innerHTML = out.join("");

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
        if (typ === "concept" || typ === "subconcept") {
          if (expanded.has(id)) expanded.delete(id); else expanded.add(id);
        }
        selectedId = selectedId === id && typ !== "concept" && typ !== "subconcept" ? null : id;
        render();
        if (selectedId && selectedId !== "__uncat__") renderDrawer(selectedId);
        else document.getElementById("drawer").classList.remove("open");
      });
    });

    applyFocus();
  }

  document.getElementById("viewport").addEventListener("click", () => {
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

  function renderDrawer(id) {
    const drawer = document.getElementById("drawer");
    const c = conceptById[id];
    const f = fieldById[id];
    const qObj = queryById[id];
    const parts = [];
    if (c) {
      parts.push(`<h2>${esc(c.label)}</h2>`);
      parts.push(`<div class="meta-row"><span class="badge">${esc(c.id)}</span><span class="badge">depth ${c.depth}</span><span class="badge">${esc(c.namespaces.join(", "))}</span></div>`);
      if (c.parent_id) parts.push(`<div class="muted">Parent: <code>${esc(c.parent_id)}</code></div>`);
      parts.push(`<h3>Explores (${Object.keys(c.explores || {}).length})</h3>`);
      for (const [eid, proj] of Object.entries(c.explores || {})) {
        parts.push(`<div class="list-item"><strong><code>${esc(eid)}</code></strong>${linkRow([["Open Mini-Explore", proj.explore_url], ["Data Dictionary", exploreById[eid]?.data_dictionary_url]])}`);
        parts.push(`<div class="muted">Fields (${proj.fields.length}): ${proj.fields.map(x => `<code>${esc(x)}</code>`).join(", ")}</div>`);
        if (Object.keys(proj.aliased_fields || {}).length) parts.push(`<div class="muted">Aliased: ${Object.entries(proj.aliased_fields).map(([k, v]) => `<code>${esc(k)} → ${esc(v)}</code>`).join(", ")}</div>`);
        if ((proj.missing_fields || []).length) parts.push(`<div style="color:#b91c1c">Missing vs other explores: ${proj.missing_fields.map(x => `<code>${esc(x)}</code>`).join(", ")}</div>`);
        if ((proj.explore_query_ids || []).length) {
          parts.push(linkRow(proj.explore_query_ids.map(qid => [queryById[qid]?.label, queryById[qid]?.explore_url])));
        }
        parts.push(`</div>`);
      }
    } else if (f) {
      parts.push(`<h2>${esc(f.label_short || f.name)}</h2>`);
      parts.push(`<div class="meta-row"><span class="badge">${esc(f.explore_id)}</span><span class="badge">${esc(f.category)}:${esc(f.field_type)}</span>${f.hidden ? '<span class="badge">hidden</span>' : ""}</div>`);
      parts.push(`<div class="muted"><code>${esc(f.name)}</code>${f.view !== f.original_view ? ` (from <code>${esc(f.original_view)}</code>)` : ""}</div>`);
      if (f.description) parts.push(`<p style="margin:5px 0">${esc(f.description)}</p>`);
      parts.push(`<h3>Looker Links</h3>` + linkRow([["Explore Field", f.explore_url], ["LookML IDE", f.lookml_link], ["Data Dictionary", f.data_dictionary_url]]));
      if ((f.filters || []).length) {
        parts.push(`<h3>Measure Filters</h3>` + f.filters.map(fl => `<div class="list-item" style="background:#fff7ed;border-color:#fed7aa"><code>${esc(fl.field)}</code>: <strong>${esc(fl.condition)}</strong></div>`).join(""));
      }
      if ((f.source_links || []).length > 1) {
        parts.push(`<h3>Refinement Chain</h3>`);
        for (const sl of f.source_links) {
          parts.push(`<div class="list-item"><span class="badge">${esc(sl.kind)}</span> <a href="${esc(sl.lookml_link)}" target="_blank" rel="noopener">${esc(sl.file)}:${sl.line}</a></div>`);
        }
      }
      const leafConcepts = LINKS.filter(l => l.link_type === "concept_link" && l.source === id).map(l => l.target);
      if (leafConcepts.length) {
        parts.push(`<h3>Concepts</h3><div class="meta-row">${leafConcepts.map(cid => `<span class="badge" style="background:#f5f3ff;color:#5b21b6">${esc(cid)}</span>`).join("")}</div>`);
      }
      const grouped = {};
      for (const l of ALL_RENDER_LINKS) {
        if ((l.source !== id && l.target !== id) || !EDGE_STYLE[l.link_type] || l.link_type === "concept_peer") continue;
        (grouped[l.link_type] ||= []).push(l);
      }
      const groupKeys = Object.keys(EDGE_STYLE).filter(k => grouped[k]?.length);
      if (groupKeys.length) {
        const total = groupKeys.reduce((acc, k) => acc + grouped[k].length, 0);
        parts.push(`<h3>Relationships (${total})</h3>`);
        for (const lt of groupKeys) {
          const st = EDGE_STYLE[lt];
          parts.push(`<div class="rel-group"><div class="rel-hdr"><span class="rel-dot" style="background:${st.color}"></span>${esc(st.label)} (${grouped[lt].length})</div>`);
          for (const l of grouped[lt]) {
            const other = l.source === id ? l.target : l.source;
            const otherF = fieldById[other];
            const otherQ = queryById[other];
            if (otherQ) {
              parts.push(`<div class="rel-row"><a class="link-btn" style="padding:0" href="${esc(otherQ.explore_url)}" target="_blank" rel="noopener">${esc(otherQ.label)} ↗</a><span class="rel-x">explore.query</span></div>`);
            } else if (otherF) {
              const xExp = otherF.explore_id !== f.explore_id ? `<span class="rel-x">${esc(otherF.explore_id)}</span>` : "";
              parts.push(`<div class="rel-row"><code>${esc(otherF.name)}</code>${xExp}</div>`);
            } else {
              parts.push(`<div class="rel-row"><code>${esc(other)}</code></div>`);
            }
          }
          parts.push(`</div>`);
        }
      }
    } else if (qObj) {
      parts.push(`<h2>${esc(qObj.label || qObj.name)}</h2>`);
      parts.push(`<div class="meta-row"><span class="badge">${esc(qObj.explore_id)}</span><span class="badge" style="background:#eef2ff;color:#3730a3">explore.query</span>${qObj.limit ? `<span class="badge">limit ${esc(qObj.limit)}</span>` : ""}</div>`);
      if (qObj.description) parts.push(`<p style="margin:5px 0">${esc(qObj.description)}</p>`);
      parts.push(`<h3>Looker Links</h3>` + linkRow([["Run Explore Query", qObj.explore_url], ["LookML IDE", qObj.lookml_link]]));
      if ((qObj.dimensions || []).length) parts.push(`<h3>Dimensions</h3><div class="list-item">${qObj.dimensions.map(x => `<code>${esc(x)}</code>`).join(", ")}</div>`);
      if ((qObj.measures || []).length) parts.push(`<h3>Measures</h3><div class="list-item">${qObj.measures.map(x => `<code>${esc(x)}</code>`).join(", ")}</div>`);
      if ((qObj.pivots || []).length) parts.push(`<h3>Pivots</h3><div class="list-item">${qObj.pivots.map(x => `<code>${esc(x)}</code>`).join(", ")}</div>`);
      if (Object.keys(qObj.filters || {}).length) {
        parts.push(`<h3>Query Filters</h3>` + Object.entries(qObj.filters).map(([k, v]) => `<div class="list-item" style="background:#fff7ed;border-color:#fed7aa"><code>${esc(k)}</code>: <strong>${esc(v)}</strong></div>`).join(""));
      }
    }
    drawer.innerHTML = parts.join("");
    drawer.classList.toggle("open", parts.length > 0);
  }

  document.getElementById("search").addEventListener("input", e => { searchQuery = e.target.value; selectedId = null; applyFocus(); });
  expSel.addEventListener("change", e => { exploreFilter = e.target.value; render(); });
  document.getElementById("toggle-uncat").addEventListener("change", e => { showUncat = e.target.checked; render(); });
  document.getElementById("btn-l1").addEventListener("click", () => {
    expanded.clear();
    CONCEPTS.filter(c => c.depth === 1).forEach(c => expanded.add(c.id));
    render();
  });
  document.getElementById("btn-expand").addEventListener("click", () => {
    CONCEPTS.forEach(c => expanded.add(c.id));
    render();
  });

  render();
})();
</script>
</body>
</html>
"""


def render_links_html(result: LookmlLinksResult) -> str:
    """Render a zero-dependency scrollable HTML/SVG concept map from a LookmlLinksResult."""
    safe_json = result.model_dump_json().replace("</", "<\\/")
    return _HTML_TEMPLATE.replace("__LINKS_JSON__", safe_json, 1)
