// ProofScope viewer. Reads window.PROOFSCOPE_DATA (written by `proofscope site`).
// No dependencies; every string from the data is inserted as text, never as HTML.
"use strict";

(function () {
  const D = window.PROOFSCOPE_DATA;
  if (!D) {
    document.body.textContent = "data.js is missing or failed to load.";
    return;
  }
  const N = D.ids.length;
  const SVG = "http://www.w3.org/2000/svg";

  // ---- adjacency (CSR, both directions) ----------------------------------
  const E = D.edges.length / 2;
  const outDeg = new Int32Array(N), inDeg = new Int32Array(N);
  for (let k = 0; k < E; k++) { outDeg[D.edges[2 * k]]++; inDeg[D.edges[2 * k + 1]]++; }
  const outOff = new Int32Array(N + 1), inOff = new Int32Array(N + 1);
  for (let i = 0; i < N; i++) { outOff[i + 1] = outOff[i] + outDeg[i]; inOff[i + 1] = inOff[i] + inDeg[i]; }
  const outAdj = new Int32Array(E), inAdj = new Int32Array(E);
  { const po = outOff.slice(0, N), pi = inOff.slice(0, N);
    for (let k = 0; k < E; k++) { const u = D.edges[2 * k], v = D.edges[2 * k + 1]; outAdj[po[u]++] = v; inAdj[pi[v]++] = u; } }
  const succ = (v) => outAdj.subarray(outOff[v], outOff[v + 1]);
  const pred = (v) => inAdj.subarray(inOff[v], inOff[v + 1]);

  const byId = new Map(D.ids.map((id, i) => [id, i]));
  const kindOf = (i) => D.kinds[D.kind[i]];
  const moduleOf = (i) => (D.module[i] >= 0 ? D.modules[D.module[i]] : null);
  const fileOf = (i) => (D.file[i] >= 0 ? D.files[D.file[i]] : null);
  const attrsOf = (i) => D.attrs[String(i)] || {};
  const inCycle = new Map();
  D.cycles.forEach((c, k) => c.members.forEach((m) => inCycle.set(m, k)));

  const members = new Map(); // module name -> declaration indices (source index)
  for (let i = 0; i < N; i++) {
    const m = moduleOf(i);
    if (m !== null && m !== D.ids[i]) { if (!members.has(m)) members.set(m, []); members.get(m).push(i); }
  }

  // ---- small DOM helpers ---------------------------------------------------
  function el(tag, props, ...children) {
    const node = document.createElement(tag);
    if (props) for (const [k, v] of Object.entries(props)) {
      if (k === "class") node.className = v;
      else if (k === "on") for (const [ev, fn] of Object.entries(v)) node.addEventListener(ev, fn);
      else node.setAttribute(k, v);
    }
    for (const c of children) if (c !== null && c !== undefined) node.append(c instanceof Node ? c : String(c));
    return node;
  }
  function svg(tag, attrs) {
    const node = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    return node;
  }
  const fmt = (x) => Number(x).toLocaleString("en-US");
  function nodeLink(i) {
    return el("span", { class: "linkish", tabindex: "0", on: { click: () => select(i), keydown: (e) => { if (e.key === "Enter") select(i); } } }, D.ids[i]);
  }

  function sourceUrl(i) {
    const tpl = D.meta.source_url, file = fileOf(i);
    if (!tpl || !file || !/^https:\/\//.test(tpl)) return null;
    return tpl.replace("{file}", encodeURI(file)).replace("{line}", String(D.line[i] || 1));
  }

  // ---- reachability --------------------------------------------------------
  function bfs(start, next, maxDepth) {
    const dist = new Map([[start, 0]]);
    const queue = [start];
    for (let h = 0; h < queue.length; h++) {
      const v = queue[h], d = dist.get(v);
      if (maxDepth !== undefined && d >= maxDepth) continue;
      for (const w of next(v)) if (!dist.has(w)) { dist.set(w, d + 1); queue.push(w); }
    }
    dist.delete(start);
    return dist;
  }
  function axiomsOf(i) {
    let mask = BigInt("0x" + D.axiomMask[i]);
    const out = [];
    for (let k = 0; mask > 0n; k++, mask >>= 1n) if (mask & 1n) out.push(D.axioms[k]);
    return out;
  }

  // ---- search ----------------------------------------------------------------
  const query = document.getElementById("query");
  const results = document.getElementById("results");
  const kindFilter = document.getElementById("kind-filter");
  D.kinds.forEach((k, code) => kindFilter.append(el("option", { value: String(code) }, k)));
  const lower = D.ids.map((s) => s.toLowerCase());
  function search() {
    const q = query.value.trim().toLowerCase();
    const kf = kindFilter.value === "" ? -1 : Number(kindFilter.value);
    results.replaceChildren();
    if (!q && kf < 0) return;
    const exact = [], prefix = [], inner = [];
    for (let i = 0; i < N && exact.length + prefix.length < 200; i++) {
      if (kf >= 0 && D.kind[i] !== kf) continue;
      const s = lower[i];
      if (!q) { prefix.push(i); continue; }
      if (s === q) exact.push(i);
      else if (s.startsWith(q) || s.endsWith("." + q) || s.includes("." + q)) prefix.push(i);
      else if (inner.length < 200 && s.includes(q)) inner.push(i);
    }
    const ordered = exact.concat(prefix.sort((a, b) => D.ids[a].length - D.ids[b].length), inner).slice(0, 100);
    for (const i of ordered) {
      results.append(el("li", { tabindex: "0", on: { click: () => select(i), keydown: (e) => { if (e.key === "Enter") select(i); } } },
        D.ids[i], el("span", { class: "kind" }, kindOf(i))));
    }
    if (!ordered.length) results.append(el("li", { class: "muted" }, "No matches"));
  }
  query.addEventListener("input", search);
  kindFilter.addEventListener("change", search);

  // ---- neighbourhood drawing ------------------------------------------------
  const graphEl = document.getElementById("graph");
  const depthSel = document.getElementById("depth");
  const capSel = document.getElementById("cap");
  let current = -1;

  function draw(focus) {
    const depth = Number(depthSel.value), cap = Number(capSel.value);
    const deps = bfs(focus, succ, depth), users = bfs(focus, pred, depth);
    const columns = new Map([[0, [focus]]]);
    const more = new Map();
    function place(dist, sign) {
      const byCol = new Map();
      for (const [v, d] of dist) { if (!byCol.has(d)) byCol.set(d, []); byCol.get(d).push(v); }
      for (const [d, vs] of byCol) {
        vs.sort((a, b) => D.ids[a].localeCompare(D.ids[b]));
        columns.set(sign * d, vs.slice(0, cap));
        if (vs.length > cap) more.set(sign * d, vs.length - cap);
      }
    }
    place(deps, -1);
    place(users, 1);
    const cols = [...columns.keys()].sort((a, b) => a - b);
    const colW = 250, rowH = 26, padX = 20, padY = 30, boxW = 220;
    const maxRows = Math.max(...cols.map((c) => columns.get(c).length + (more.has(c) ? 1 : 0)));
    const width = padX * 2 + cols.length * colW, height = padY * 2 + maxRows * rowH;
    graphEl.replaceChildren();
    graphEl.setAttribute("viewBox", `0 0 ${width} ${height}`);
    graphEl.style.minHeight = Math.min(height, 2000) + "px";
    const pos = new Map();
    cols.forEach((c, ci) => {
      const vs = columns.get(c), total = vs.length + (more.has(c) ? 1 : 0);
      const top = padY + (maxRows - total) * rowH / 2;
      vs.forEach((v, r) => { if (!pos.has(v)) pos.set(v, [padX + ci * colW, top + r * rowH, c]); });
      if (more.has(c)) {
        const t = svg("text", { x: padX + ci * colW + 8, y: top + vs.length * rowH + 16, class: "more" });
        t.textContent = `+ ${fmt(more.get(c))} more`;
        graphEl.append(t);
      }
    });
    const edgeLayer = svg("g");
    graphEl.append(edgeLayer);
    for (const [u, [x1, y1, cu]] of pos) {
      for (const w of succ(u)) {
        const p = pos.get(w);
        if (!p) continue;
        const [x2, y2, cw] = p;
        if (cw !== cu - 1) continue; // only draw edges between neighbouring columns
        const sx = x2 + boxW, sy = y2 + 10, ex = x1, ey = y1 + 10, mx = (sx + ex) / 2;
        edgeLayer.append(svg("path", { d: `M${sx},${sy} C${mx},${sy} ${mx},${ey} ${ex},${ey}`, class: "edge " + (cu <= 0 ? "dep" : "user") }));
      }
    }
    for (const [v, [x, y]] of pos) {
      const g = svg("g", { class: "node" + (v === focus ? " focus" : "") + (kindOf(v) === "axiom" ? " axiom" : ""), transform: `translate(${x},${y})`, tabindex: "0" });
      g.append(svg("rect", { width: boxW, height: 20 }));
      const t = svg("text", { x: 6, y: 14 });
      const label = D.ids[v];
      t.textContent = label.length > 34 ? "…" + label.slice(-33) : label;
      const title = svg("title"); title.textContent = `${label} (${kindOf(v)})`;
      g.append(t, title);
      g.addEventListener("click", () => select(v));
      g.addEventListener("keydown", (e) => { if (e.key === "Enter") select(v); });
      graphEl.append(g);
    }
    document.getElementById("empty").hidden = true;
  }
  depthSel.addEventListener("change", () => current >= 0 && draw(current));
  capSel.addEventListener("change", () => current >= 0 && draw(current));

  // ---- details panel ----------------------------------------------------------
  const details = document.getElementById("details");
  function row(dl, label, value) { dl.append(el("dt", null, label), el("dd", null, value)); }
  function pills(list) {
    const box = el("div");
    for (const i of list) box.append(el("span", { class: "pill", tabindex: "0", title: kindOf(i), on: { click: () => select(i) } }, D.ids[i]));
    return box;
  }
  function renderDetails(i) {
    details.replaceChildren();
    details.append(el("h2", null, D.ids[i]), el("div", { class: "muted" }, kindOf(i)));
    const dl = el("dl");
    const mod = moduleOf(i);
    if (mod !== null && mod !== D.ids[i]) row(dl, "Module", byId.has(mod) ? nodeLink(byId.get(mod)) : mod);
    const url = sourceUrl(i);
    if (url) row(dl, "Source", el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, `${fileOf(i)}:${D.line[i] || 1}`));
    else if (fileOf(i)) row(dl, "Source", `${fileOf(i)}:${D.line[i] || 1}`);
    row(dl, "Depends on", `${fmt(succ(i).length)} directly`);
    row(dl, "Used by", `${fmt(pred(i).length)} directly`);
    if (D.reachCount) {
      row(dl, "All dependencies", fmt(D.reachCount[i]));
      row(dl, "All dependents", fmt(D.usedByCount[i]));
    } else {
      const btn = el("button", { on: { click: () => { btn.replaceWith(`${fmt(bfs(i, succ).size)} dependencies, ${fmt(bfs(i, pred).size)} dependents`); } } }, "Count transitively");
      row(dl, "Transitive", btn);
    }
    row(dl, "Chain length", `${fmt(D.depth[i])} (longest path to a leaf)`);
    for (const [k, v] of Object.entries(attrsOf(i))) row(dl, k, typeof v === "string" ? v : JSON.stringify(v));
    details.append(dl);
    if (inCycle.has(i)) {
      const c = D.cycles[inCycle.get(i)];
      details.append(el("p", { class: c.expected ? "muted" : "warn" }, `In a${c.expected ? "n expected" : ""} dependency cycle of ${fmt(c.members.length)} node(s).`), pills(c.witness));
    }
    const ax = axiomsOf(i);
    details.append(el("h3", null, `Axioms (${ax.length})`));
    if (D.axioms.length === 0) details.append(el("p", { class: "muted" }, "This graph has no axiom nodes."));
    else details.append(ax.length ? pills(ax) : el("p", { class: "muted" }, "None reachable."));
    const own = members.get(D.ids[i]);
    if (own && own.length) {
      details.append(el("h3", null, `Declarations here (${fmt(own.length)})`));
      const list = el("ol", { class: "list" });
      own.slice().sort((a, b) => (D.line[a] || 0) - (D.line[b] || 0)).slice(0, 500).forEach((d) => list.append(el("li", null, nodeLink(d))));
      details.append(list);
    }
    const direct = [...succ(i)].sort((a, b) => D.ids[a].localeCompare(D.ids[b]));
    if (direct.length) { details.append(el("h3", null, "Direct dependencies")); const l = el("ol", { class: "list" }); direct.slice(0, 500).forEach((d) => l.append(el("li", null, nodeLink(d)))); details.append(l); }
    const back = [...pred(i)].sort((a, b) => D.ids[a].localeCompare(D.ids[b]));
    if (back.length) { details.append(el("h3", null, "Direct dependents")); const l = el("ol", { class: "list" }); back.slice(0, 500).forEach((d) => l.append(el("li", null, nodeLink(d)))); details.append(l); }
  }

  function select(i, push = true) {
    current = i;
    showTab("explore");
    draw(i);
    renderDetails(i);
    if (push) history.replaceState(null, "", "#node=" + encodeURIComponent(D.ids[i]));
  }

  // ---- other tabs ---------------------------------------------------------------
  function showTab(name) {
    for (const b of document.querySelectorAll(".tabs button")) b.setAttribute("aria-selected", String(b.dataset.tab === name));
    for (const s of document.querySelectorAll(".tab")) s.hidden = s.id !== "tab-" + name;
  }
  for (const b of document.querySelectorAll(".tabs button")) b.addEventListener("click", () => showTab(b.dataset.tab));

  // Axioms tab.
  (function () {
    const body = document.getElementById("axioms-body");
    const note = document.getElementById("axioms-note");
    const counts = D.axioms.map(() => 0);
    for (let i = 0; i < N; i++) {
      let mask = BigInt("0x" + D.axiomMask[i]);
      for (let k = 0; mask > 0n; k++, mask >>= 1n) if (mask & 1n && D.axioms[k] !== i) counts[k]++;
    }
    note.textContent = D.axioms.length
      ? (D.meta.granularity === "module"
        ? "Module graph: a module counts when it imports, directly or transitively, a module that declares the axiom. This is an upper bound on what its declarations use."
        : "Declaration graph: a node counts when its type or proof uses the axiom, directly or transitively.")
      : "This graph has no axiom nodes.";
    D.axioms.map((a, k) => [a, counts[k]]).sort((x, y) => y[1] - x[1]).forEach(([a, c]) => {
      body.append(el("tr", null, el("td", null, nodeLink(a)), el("td", { class: "num" }, fmt(c))));
    });
  })();

  // Cycles tab.
  (function () {
    const list = document.getElementById("cycles-list");
    const unexpected = D.cycles.filter((c) => !c.expected).length;
    const expected = D.cycles.length - unexpected;
    document.getElementById("cycles-note").textContent = !D.cycles.length
      ? "No cycles: the graph is acyclic."
      : `${fmt(unexpected)} unexpected and ${fmt(expected)} expected cycle(s). Expected ones are an inductive type with its constructors, or recursion among unsafe constants. Each entry shows one shortest cycle.`;
    D.cycles.slice().sort((a, b) => Number(a.expected) - Number(b.expected)).slice(0, 500).forEach((c) => {
      const li = el("li", null, `${c.expected ? "expected" : "unexpected"}, ${fmt(c.members.length)} node(s): `);
      c.witness.forEach((v, k) => { if (k) li.append(" → "); li.append(nodeLink(v)); });
      li.append(" → ", nodeLink(c.witness[0]));
      list.append(li);
    });
  })();

  // Statistics tab.
  (function () {
    const counts = D.kinds.map(() => 0);
    for (let i = 0; i < N; i++) counts[D.kind[i]]++;
    const body = document.getElementById("kinds-body");
    D.kinds.map((k, c) => [k, counts[c]]).sort((a, b) => b[1] - a[1]).forEach(([k, c]) => body.append(el("tr", null, el("td", null, k), el("td", { class: "num" }, fmt(c)))));
    const top = (score, target) => {
      const idx = Array.from({ length: N }, (_, i) => i).sort((a, b) => score(b) - score(a)).slice(0, 25);
      const ol = document.getElementById(target);
      idx.forEach((i) => ol.append(el("li", null, nodeLink(i), el("span", { class: "muted" }, ` ${fmt(score(i))}`))));
    };
    top((i) => (D.usedByCount ? D.usedByCount[i] : inDeg[i]), "top-used");
    top((i) => D.depth[i], "top-deep");
    const meta = document.getElementById("meta");
    const shown = Object.assign({ nodes: N, edges: E }, D.meta);
    for (const [k, v] of Object.entries(shown)) meta.append(el("dt", null, k), el("dd", null, typeof v === "string" ? v : JSON.stringify(v)));
    document.getElementById("library").textContent = `${D.meta.library || ""} · ${fmt(N)} nodes · ${fmt(E)} edges`;
  })();

  // Deep link.
  const m = /#node=(.+)$/.exec(location.hash);
  if (m && byId.has(decodeURIComponent(m[1]))) select(byId.get(decodeURIComponent(m[1])), false);
})();
