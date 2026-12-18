"use strict";
/* OmniPro 220 bench assistant. All facts come from /api/knowledge (verified server-side);
   this file only draws them. No third-party scripts, no network beyond this origin. */

const $ = (s, r = document) => r.querySelector(s);
const SVGNS = "http://www.w3.org/2000/svg";
const DOC_TITLES = { "owner-manual": "Owner's Manual", "quick-start-guide": "Quick Start Guide", "selection-chart": "Selection Chart" };
const EXAMPLES = [
  "What's the duty cycle for MIG welding at 200A on 240V?",
  "I'm getting porosity in my flux-cored welds. What should I check?",
  "What polarity setup do I need for TIG welding? Which socket does the ground clamp go in?",
  "Which socket does the ground clamp go in?",
  "Duty cycle for TIG at 150A on 240V",
  "What wire speed and voltage for 1/8\" steel?",
  "Can I TIG weld aluminum with this?",
  "My bead looks tall and ropey. What's wrong?",
  "Which process should I use?",
  "Show me the wiring schematic",
];
let K = null, PAGES = [], mode = "reference", claudeOK = false, busy = false;
const history = [];

function h(tag, attrs, ...kids) {
  const el = tag === "svg" || (attrs && attrs.svg) ? document.createElementNS(SVGNS, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "svg" || v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "text") el.textContent = v;
    else if (k === "html") el.innerHTML = v;            // only ever fed md(), which escapes first
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null) el.append(kid);
  return el;
}
const s = (tag, attrs, ...kids) => h(tag, { ...attrs, svg: 1 }, ...kids);
const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* Minimal markdown: escape everything, then bold/italic, lists, paragraphs, and manual page links. */
function md(src) {
  const inline = (t) => esc(t)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/(Owner(?:&#39;)?s Manual|Quick Start Guide|Selection Chart),?\s*p(?:age|\.)?\s*(\d{1,2})/gi, (m, d, p) => {
      const doc = /quick/i.test(d) ? "quick-start-guide" : /chart/i.test(d) ? "selection-chart" : "owner-manual";
      return `<a href="#" data-doc="${doc}" data-page="${p}">${m}</a>`;
    });
  const out = []; let list = null;
  const close = () => { if (list) { out.push(`</${list}>`); list = null; } };
  for (const line of String(src).split("\n")) {
    const ul = /^\s*[-•]\s+(.*)/.exec(line), ol = /^\s*\d+[.)]\s+(.*)/.exec(line);
    if (ul || ol) {
      const want = ul ? "ul" : "ol";
      if (list !== want) { close(); out.push(`<${want}>`); list = want; }
      out.push(`<li>${inline((ul || ol)[1])}</li>`);
    } else { close(); if (line.trim()) out.push(/^#{1,4}\s/.test(line) ? `<h3>${inline(line.replace(/^#+\s/, ""))}</h3>` : `<p>${inline(line)}</p>`); }
  }
  close();
  return out.join("");
}

const api = async (path, body) => {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const data = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, data };
};
const pageUrl = (doc, page) => `/pages/${encodeURIComponent(doc)}/${page}.png`;
const pageLabel = (doc, page) => `${DOC_TITLES[doc] || doc} p.${page}`;
const srcLinks = (cites) => h("div", { class: "src" }, "Source: ", ...cites.flatMap((c, i) => [i ? ", " : "",
  h("button", { class: "link", type: "button", text: pageLabel(c.doc, c.page) + (c.label ? ` (${c.label})` : ""), onclick: () => openViewer(c.doc, c.page) })]));

/* ------------------------------------------------------------------ artifacts */
function dutyWidget(init = {}) {
  const st = { process: init.process || "mig", volts: init.volts || "240", amps: init.amps };
  const root = h("div", { class: "card" }, h("h4", { text: "DUTY CYCLE CALCULATOR" }));
  const proc = h("select", { "aria-label": "Process" }, ...Object.entries(K.duty).map(([k, v]) => h("option", { value: k, text: v.label })));
  const volts = h("select", { "aria-label": "Input voltage" }, h("option", { value: "120", text: "120 V input" }), h("option", { value: "240", text: "240 V input" }));
  const range = h("input", { type: "range", step: "1", "aria-label": "Welding current in amps" });
  const num = h("input", { type: "number", step: "1", style: "width:84px", "aria-label": "Amps" });
  const out = h("div");
  proc.value = st.process; volts.value = st.volts;
  root.append(h("div", { class: "row" }, h("label", {}, "Process", proc), h("label", {}, "Input", volts), h("label", {}, "Amps", num)), range, out,
    h("div", { class: "duty-links" }));
  const clock = (pct) => {
    const r = 46, c = 2 * Math.PI * r;
    return s("svg", { viewBox: "0 0 120 120", width: 120, height: 120, role: "img", "aria-label": pct == null ? "No rating" : `${pct}% of ten minutes welding` },
      s("circle", { cx: 60, cy: 60, r, fill: "none", stroke: "#353a41", "stroke-width": 14 }),
      pct != null ? s("circle", { cx: 60, cy: 60, r, fill: "none", stroke: "#f26a1b", "stroke-width": 14, "stroke-dasharray": `${c * pct / 100} ${c}`, transform: "rotate(-90 60 60)" }) : null,
      s("text", { x: 60, y: 57, "text-anchor": "middle", fill: "#e8e6e1", "font-size": 12, text: "10 min" }),
      s("text", { x: 60, y: 73, "text-anchor": "middle", fill: "#a2a7ae", "font-size": 10, text: "window" }));
  };
  let revision = 0;
  async function draw(resetAmps) {
    const ticket = ++revision;
    $(".duty-links", root).replaceChildren(srcLinks(K.duty_sources[proc.value]));
    const spec = K.duty[proc.value][volts.value];
    range.min = num.min = spec.range[0]; range.max = num.max = spec.range[1];
    if (resetAmps || st.amps == null) st.amps = spec.points[0][1];
    range.value = num.value = st.amps;
    out.textContent = "Checking rating…";
    const response = await api(`/api/duty?process=${proc.value}&volts=${volts.value}&amps=${encodeURIComponent(st.amps)}`).catch(() => ({ok:false}));
    if (ticket !== revision) return;
    if (!response.ok) { out.textContent = "Rating unavailable. Check the manual."; return; }
    const d = response.data;
    out.replaceChildren(
      h("div", { class: "duty-out" }, clock(d.duty),
        h("div", { class: "duty-big" }, d.duty == null ? "—" : d.duty + "%",
          h("small", { text: d.duty == null ? "no published rating" : `${d.weld_min} min welding, ${d.rest_min} min resting` }))),
      d.note ? h("div", { class: "note", text: d.note }) : "",
      h("table", { class: "pts" }, h("tr", {}, h("th", { text: "Rated duty" }), h("th", { text: "Current" }), h("th", { text: "Weld / rest per 10 min" })),
        ...d.points.map(([p, a]) => h("tr", { class: d.exact && a === d.amps ? "hit" : "" }, h("td", { text: p + "%" }), h("td", { text: a + " A" }), h("td", { text: `${p / 10} / ${10 - p / 10} min` })))),
      h("div", { class: "src", text: `Output range on ${volts.value} V: ${d.range[0]}–${d.range[1]} A. Values between rated points are not published and are not interpolated.` }));
  }
  proc.onchange = volts.onchange = () => draw(true);
  range.oninput = () => { st.amps = +range.value; draw(); };
  num.oninput = () => {
    ++revision;
    if (!num.value || !num.validity.valid) {
      out.textContent = "Use a whole number from " + num.min + " to " + num.max + " A.";
      return;
    }
    st.amps = Number(num.value);
    draw();
  };
  draw();
  return root;
}

function polarityWidget(init = "mig", locked = false) {
  const root = h("div", { class: "card" }, h("h4", { text: "CABLE AND SOCKET LAYOUT" }));
  const tabs = h("div", { class: "pol-tabs" }), body = h("div");
  root.append(tabs, body);
  const draw = (key) => {
    const p = K.polarity[key];
    [...tabs.children].forEach((b) => b.setAttribute("aria-pressed", b.dataset.k === key));
    const cable = (x, color, label, sign) => [
      s("path", { d: `M${x} 92 C ${x} 150, ${x + (sign > 0 ? 40 : -40)} 150, ${x + (sign > 0 ? 40 : -40)} 205`, fill: "none", stroke: color, "stroke-width": 7, "stroke-linecap": "round" }),
      s("rect", { x: x + (sign > 0 ? 40 : -40) - 78, y: 205, width: 156, height: 36, rx: 5, fill: "#25292e", stroke: color, "stroke-width": 2 }),
      s("text", { x: x + (sign > 0 ? 40 : -40), y: 228, "text-anchor": "middle", fill: "#e8e6e1", "font-size": 13, "font-weight": 600, text: label })];
    const socket = (x, color, glyph, name) => [
      s("circle", { cx: x, cy: 70, r: 22, fill: "#15171a", stroke: color, "stroke-width": 4 }),
      s("text", { x, y: 78, "text-anchor": "middle", fill: color, "font-size": 24, "font-weight": 700, text: glyph }),
      s("text", { x, y: 34, "text-anchor": "middle", fill: "#a2a7ae", "font-size": 11, text: name })];
    body.replaceChildren(
      s("svg", { viewBox: "0 0 420 250", width: "100%", role: "img", "aria-label": `${p.label}: ${p.negative} in the negative socket, ${p.positive} in the positive socket` },
        s("rect", { x: 60, y: 10, width: 300, height: 100, rx: 8, fill: "#2b2f35", stroke: "#4a5059" }),
        s("text", { x: 210, y: 100, "text-anchor": "middle", fill: "#6d737c", "font-size": 10, text: "WELDER FRONT PANEL" }),
        ...cable(140, "#3b82c4", p.negative, -1), ...cable(280, "#e5484d", p.positive, 1),
        ...socket(140, "#3b82c4", "–", "NEGATIVE SOCKET"), ...socket(280, "#e5484d", "+", "POSITIVE SOCKET")),
      h("ul", { class: "pol-list" },
        h("li", {}, h("span", { class: "dot", style: "background:#e5484d" }), h("strong", { text: "Positive (+): " }), p.positive),
        h("li", {}, h("span", { class: "dot", style: "background:#3b82c4" }), h("strong", { text: "Negative (–): " }), p.negative),
        h("li", {}, h("strong", { text: p.mode + ". " }), p.gas + " " + p.note)),
      h("div", { class: "src", text: "Schematic drawing of the two output sockets, not to scale. Socket positions on the machine: see the manual figure." }),
      srcLinks(p.cites));
  };
  for (const [k, v] of Object.entries(K.polarity)) {
    if (locked && k !== init) continue;
    tabs.append(h("button", { type: "button", "data-k": k, text: v.label.split(" — ")[0].split(" (")[0], onclick: () => draw(k) }));
  }
  draw(init);
  return root;
}

function troubleWidget(id, wire) {
  const root = h("div", { class: "card" }, h("h4", { text: "TROUBLESHOOTING CHECKLIST" }));
  const sel = h("select", { "aria-label": "Symptom" }, ...K.trouble.map((t) => h("option", { value: t.id, text: t.title + (t.family === "wire" ? " (wire)" : "") })));
  const wsel = h("select", { "aria-label": "Wire type" }, h("option", { value: "", text: "MIG or flux-cored" }), h("option", { value: "mig", text: "MIG (gas)" }), h("option", { value: "flux", text: "Flux-cored (no gas)" }));
  const body = h("div");
  sel.value = id || K.trouble[0].id; wsel.value = wire || "";
  const draw = () => {
    const t = K.trouble.find((x) => x.id === sel.value);
    wsel.parentElement.hidden = t.family !== "wire";
    const items = t.items.filter((i) => !(wsel.value === "flux" && i[2] === "mig"));
    const done = h("div", { class: "src" });
    const upd = () => { const n = body.querySelectorAll("input:checked").length; done.textContent = `${n} of ${items.length} checked` + (n === items.length ? ". Still happening? Call Harbor Freight technical support: 1-800-444-3353." : ""); };
    body.replaceChildren(
      h("ul", { class: "checks" }, ...items.map(([cause, fix, scope], i) => {
        const cb = h("input", { type: "checkbox", id: `c-${t.id}-${i}-${Math.random().toString(36).slice(2, 7)}` });
        const li = h("li", {}, cb, h("label", { class: "c-body", for: cb.id }, h("span", { class: "c-cause", text: cause }), scope === "mig" ? h("span", { class: "badge", text: "MIG only" }) : null, h("div", { class: "c-fix", text: fix })));
        cb.onchange = () => { li.classList.toggle("done", cb.checked); upd(); };
        return li;
      })),
      t.note ? h("div", { class: "note", text: t.note }) : "", done,
      h("div", { class: "note", text: K.trouble_safety }), srcLinks(t.cites));
    upd();
  };
  sel.onchange = wsel.onchange = draw;
  root.append(h("div", { class: "row" }, h("label", {}, "Symptom", sel), h("label", {}, "Wire", wsel)), body);
  draw();
  return root;
}

function processWidget() {
  const F = [["No gas bottle", (p) => p.gas.startsWith("No gas")], ["Beginner", (p) => p.skill === "Low"], ["Outdoors / windy", (p) => p.traits.some((t) => /outdoor/i.test(t))],
    ["Rusty or dirty steel", (p) => p.traits.some((t) => /rusty/i.test(t))], ["Aluminum", (p) => p.materials.some((m) => /alumin/i.test(m))], ["Cleanest finish", (p) => /clean/i.test(p.finish)]];
  const on = new Set(), root = h("div", { class: "card" }, h("h4", { text: "PROCESS PICKER" })), grid = h("div", { class: "procs" });
  const draw = () => grid.replaceChildren(...K.processes.map((p) => {
    const ok = [...on].every((i) => F[i][1](p));
    return h("div", { class: "proc " + (on.size ? (ok ? "in" : "out") : "") }, h("b", { text: p.name }), h("dl", {},
      h("dt", { text: "Skill" }), h("dd", { text: p.skill }), h("dt", { text: "Gas" }), h("dd", { text: p.gas }), h("dt", { text: "Materials" }), h("dd", { text: p.materials.join(", ") }),
      h("dt", { text: "Thickness" }), h("dd", { text: p.thickness }), h("dt", { text: "Finish" }), h("dd", { text: p.finish }), h("dt", { text: "Good for" }), h("dd", { text: p.traits.join("; ") })),
      h("button", { type: "button", class: "link", text: "Cable setup", onclick: () => showTab("polarity", p.id) }));
  }));
  root.append(h("div", { class: "filters" }, ...F.map(([label], i) => h("button", { type: "button", "aria-pressed": "false", text: label, onclick: (e) => { on.has(i) ? on.delete(i) : on.add(i); e.target.setAttribute("aria-pressed", on.has(i)); draw(); } }))),
    grid, h("div", { class: "note", text: K.process_note }), srcLinks([K.process_cite]));
  draw();
  return root;
}

function beadWidget(family) {
  const b = K.bead[family] || K.bead.wire;
  return h("div", { class: "card" }, h("h4", { text: `${family === "stick" ? "STICK" : "WIRE"} BEAD DIAGNOSIS` }),
    h("table", { class: "pts" }, h("tr", {}, h("th", { text: "Bead says" }), h("th", { text: "To correct" })), ...b.rows.map(([a, f]) => h("tr", {}, h("td", { text: a }), h("td", { text: f })))),
    srcLinks([b.cite]));
}

function pageFigure(a) {
  const label = pageLabel(a.doc, a.page);
  return h("figure", { class: "fig" },
    h("button", { type: "button", "aria-label": `Open ${label} in the zoom viewer`, onclick: () => openViewer(a.doc, a.page) },
      h("img", { src: pageUrl(a.doc, a.page), alt: `${label}${a.caption ? ": " + a.caption : ""}`, loading: "lazy" })),
    h("figcaption", {}, h("span", { text: a.caption || "Manual page" }), h("span", { text: label + " · click to zoom" })));
}

function artifact(a) {
  try {
    if (a.type === "page") return pageFigure(a);
    if (a.type === "duty") return dutyWidget(a);
    if (a.type === "polarity") return polarityWidget(a.process, true);
    if (a.type === "trouble") return troubleWidget(a.id, a.wire);
    if (a.type === "process") return processWidget();
    if (a.type === "bead") return beadWidget(a.family);
  } catch (e) { console.error(e); }
  return null;
}

/* ------------------------------------------------------------------ chat */
function addUser(text) { $("#welcome")?.remove(); $("#log").append(h("div", { class: "msg user", text })); scroll(); }
function addBot(r) {
  const el = h("div", { class: "msg bot" });
  const tag = r.mode === "claude" ? ["claude", "CLAUDE AGENT"] : r.mode === "error" ? ["err", "NOT ANSWERED"] : ["ref", "OFFLINE REFERENCE · not an AI response"];
  el.append(h("span", { class: "tag " + tag[0], text: tag[1] }));
  if (r.title) el.append(h("h3", { text: r.title }));
  el.append(h("div", { html: md(r.text || "") }));
  for (const a of r.artifacts || []) { const n = artifact(a); if (n) el.append(n); }
  if ((r.options || []).length) el.append(h("div", { class: "options" }, ...r.options.map((o) => h("button", { type: "button", text: o.label, onclick: () => ask(o.prompt, o.mode) }))));
  if ((r.cites || []).length) el.append(h("div", { class: "cites" }, ...r.cites.map((c) => h("button", { type: "button", class: "chip", text: pageLabel(c.doc, c.page) + (c.label ? " · " + c.label : ""), onclick: () => openViewer(c.doc, c.page) }))));
  if ((r.tools_used || []).length) el.append(h("div", { class: "src", text: "Manual tools used: " + [...new Set(r.tools_used)].join(", ") }));
  el.addEventListener("click", (e) => { const a = e.target.closest("a[data-doc]"); if (a) { e.preventDefault(); openViewer(a.dataset.doc, +a.dataset.page); } });
  const log = $("#log");
  log.append(el);
  log.scrollTop += el.getBoundingClientRect().top - log.getBoundingClientRect().top - 16;
}
const scroll = () => { const l = $("#log"); l.scrollTop = l.scrollHeight; };

async function ask(question, forceMode) {
  question = (question || "").trim();
  if (!question || busy) return;
  const use = forceMode || mode;
  busy = true; $("#send").disabled = true;
  addUser(question);
  const wait = h("div", { class: "msg bot thinking", text: use === "claude" ? "Claude is reading the manual…" : "Looking it up…" });
  $("#log").append(wait); scroll();
  try {
    const { ok, data } = await api(use === "claude" ? "/api/chat" : "/api/reference", { question, history: use === "claude" ? history.slice(-8).map(t => ({...t, text: t.text.slice(0,1500)})) : [] });
    wait.remove();
    if (ok) { addBot(data); if (use === "claude") history.push({ role: "user", text: question }, { role: "assistant", text: (data.title ? data.title + ". " : "") + (data.text || "") }); }
    else addBot({ mode: "error", title: "Claude did not answer", text: (data.message || "The request failed.") + "\n\nNothing has been substituted for the model's answer.",
      options: use === "claude" ? [{ label: "Look this up in offline reference instead", prompt: question, mode: "reference" }] : [] });
  } catch (e) {
    wait.remove(); addBot({ mode: "error", title: "Can't reach the local server", text: "Is `python run.py` still running?" });
  }
  busy = false; $("#send").disabled = false; $("#q").focus();
}

function setMode(m) {
  mode = m === "claude" && claudeOK ? "claude" : "reference";
  $("#mode-claude").setAttribute("aria-pressed", mode === "claude");
  $("#mode-ref").setAttribute("aria-pressed", mode === "reference");
  const b = $("#banner"); b.hidden = mode === "claude";
  b.replaceChildren(h("strong", { text: "OFFLINE REFERENCE MODE" }), " — deterministic lookups from hand-verified manual data. No model is called and nothing here is an AI response. " +
    (claudeOK ? "Switch to Claude agent for reasoning across pages." : "Add ANTHROPIC_API_KEY to .env and restart to enable the Claude agent."));
}

/* ------------------------------------------------------------------ workbench tabs */
function showTab(name, arg) {
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === name));
  const body = $("#tab-body");
  if (name === "duty") body.replaceChildren(dutyWidget());
  else if (name === "polarity") body.replaceChildren(polarityWidget(arg || "mig"));
  else if (name === "trouble") body.replaceChildren(troubleWidget(), beadWidget("wire"), beadWidget("stick"));
  else if (name === "process") body.replaceChildren(processWidget());
  else body.replaceChildren(manualTab());
}
function manualTab() {
  let requestId = 0;
  const hits = h("ul", { class: "hits" }), input = h("input", { type: "search", placeholder: "Search the manual text…", "aria-label": "Search the manual" });
  const form = h("form", { class: "search", onsubmit: async (e) => {
    e.preventDefault();
    const id = ++requestId;
    hits.textContent = "Searching…";
    const { data, ok } = await api("/api/search?q=" + encodeURIComponent(input.value)).catch(() => ({ok:false}));
    if (id !== requestId) return;
    if (!ok) { hits.textContent = "Search unavailable. Open a manual page below."; return; }
    hits.replaceChildren(...(data.length ? data : []).map((x) => h("li", {}, h("button", { type: "button", class: "link", text: pageLabel(x.doc, x.page), onclick: () => openViewer(x.doc, x.page) }), " — " + x.snippet)));
    if (!data.length) hits.append(h("li", { text: "No matching pages." }));
  } }, input, h("button", { type: "submit", text: "Search" }));
  const figs = h("div", { class: "filters" }, ...Object.values(K.figures).map((f) => h("button", { type: "button", text: f.title, onclick: () => openViewer(f.cite.doc, f.cite.page) })));
  const thumbs = h("div", { class: "thumbs" }, ...PAGES.map((p) => h("button", { type: "button", "aria-label": pageLabel(p.doc, p.page), onclick: () => openViewer(p.doc, p.page) },
    h("img", { src: pageUrl(p.doc, p.page), alt: "", loading: "lazy" }), h("span", { text: (p.doc === "owner-manual" ? "p." : p.doc === "quick-start-guide" ? "QS " : "Chart ") + p.page }))));
  return h("div", {}, form, hits, h("h4", { class: "src", text: "Key figures" }), figs, h("h4", { class: "src", text: "All pages" }), thumbs);
}

/* ------------------------------------------------------------------ zoom viewer */
const V = { i: 0, z: 1, x: 0, y: 0, fit: 1, last: null };
function openViewer(doc, page) {
  const i = PAGES.findIndex((p) => p.doc === doc && p.page === +page);
  if (i < 0) return;
  V.last = document.activeElement; V.i = i; $("#viewer").hidden = false; loadPage(); $("#v-close").focus();
}
function loadPage() {
  const p = PAGES[V.i], img = $("#v-img");
  $("#v-title").textContent = `${pageLabel(p.doc, p.page)}  (${V.i + 1}/${PAGES.length})`;
  img.alt = pageLabel(p.doc, p.page); img.src = pageUrl(p.doc, p.page); img.width = p.width; img.height = p.height;
  fit();
}
function fit() {
  const st = $("#v-stage"), p = PAGES[V.i];
  V.fit = Math.min(st.clientWidth / p.width, st.clientHeight / p.height) || 1;
  V.z = V.fit; V.x = (st.clientWidth - p.width * V.z) / 2; V.y = (st.clientHeight - p.height * V.z) / 2; apply();
}
function apply() { $("#v-img").style.transform = `translate(${V.x}px,${V.y}px) scale(${V.z})`; $("#v-zoom").textContent = Math.round(V.z / V.fit * 100) + "%"; }
function zoom(f, cx, cy) {
  const st = $("#v-stage"); cx ??= st.clientWidth / 2; cy ??= st.clientHeight / 2;
  const nz = Math.min(V.fit * 8, Math.max(V.fit * 0.5, V.z * f));
  V.x = cx - (cx - V.x) * nz / V.z; V.y = cy - (cy - V.y) * nz / V.z; V.z = nz; apply();
}
function closeViewer() { $("#viewer").hidden = true; V.last && V.last.focus && V.last.focus(); }
function step(d) { V.i = (V.i + d + PAGES.length) % PAGES.length; loadPage(); }
function wireViewer() {
  const st = $("#v-stage"); let drag = null;
  st.addEventListener("wheel", (e) => { e.preventDefault(); const r = st.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top); }, { passive: false });
  st.addEventListener("pointerdown", (e) => { drag = { x: e.clientX - V.x, y: e.clientY - V.y }; st.classList.add("drag"); st.setPointerCapture(e.pointerId); });
  st.addEventListener("pointermove", (e) => { if (drag) { V.x = e.clientX - drag.x; V.y = e.clientY - drag.y; apply(); } });
  st.addEventListener("pointerup", () => { drag = null; st.classList.remove("drag"); });
  st.addEventListener("dblclick", (e) => { const r = st.getBoundingClientRect(); zoom(2, e.clientX - r.left, e.clientY - r.top); });
  $("#v-in").onclick = () => zoom(1.3); $("#v-out").onclick = () => zoom(1 / 1.3); $("#v-fit").onclick = fit;
  $("#v-prev").onclick = () => step(-1); $("#v-next").onclick = () => step(1); $("#v-close").onclick = closeViewer;
  document.addEventListener("keydown", (e) => {
    if ($("#viewer").hidden) return;
    if (e.key === "Escape") closeViewer(); else if (e.key === "ArrowLeft") step(-1); else if (e.key === "ArrowRight") step(1);
    else if (e.key === "+" || e.key === "=") zoom(1.3); else if (e.key === "-") zoom(1 / 1.3);
  });
  window.addEventListener("resize", () => { if (!$("#viewer").hidden) fit(); });
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  const [st, k, pg] = await Promise.all([api("/api/status"), api("/api/knowledge"), api("/api/pages")]);
  K = k.data; PAGES = pg.data; claudeOK = !!st.data.claude_available;
  $("#status").replaceChildren("Claude: ", h("b", { class: claudeOK ? "" : "off", text: claudeOK ? "key found" : "no key" }),
    ` · ${st.data.pages} pages indexed · citations `, h("b", { class: st.data.knowledge_verified ? "" : "off", text: st.data.knowledge_verified ? "checked" : `${st.data.knowledge_failures} unverified` }));
  $("#mode-claude").disabled = !claudeOK;
  $("#mode-claude").title = claudeOK ? "Answers come from Claude via the Agent SDK, using manual-only tools" : "Needs ANTHROPIC_API_KEY in .env";
  $("#mode-claude").onclick = () => setMode("claude"); $("#mode-ref").onclick = () => setMode("reference");
  setMode(claudeOK ? "claude" : "reference");
  $("#examples").append(...EXAMPLES.map((t) => h("button", { type: "button", text: t, onclick: () => ask(t) })));
  $("#form").addEventListener("submit", (e) => { e.preventDefault(); if (busy) return; const q = $("#q"); ask(q.value); q.value = ""; });
  $("#q").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#form").requestSubmit(); } });
  document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));
  wireViewer(); showTab("duty");
  const shortcuts = [
    ["01", "Check a duty cycle", "MIG  /  200 A  /  240 V", 0],
    ["02", "Diagnose pinholes", "Gasless flux-cored wire", 1],
    ["03", "Connect the torch", "TIG socket diagram", 2]
  ];
  $("#log").append(h("section", { id:"welcome" },
    h("div", {class:"intro"},
      h("div", {}, h("div", {class:"eyebrow",text:"VULCAN   /   ITEM 57812"}),
        h("h1", {text:"What are you setting up?"}),
        h("p", {text:"Ask a question or pick a task. Open a source page to compare the answer with your machine."})),
      h("img", {src:"/product/product.webp",alt:"Vulcan OmniPro 220 welder"})),
    h("div", {class:"quick"}, ...shortcuts.map(([n,title,detail,i]) =>
      h("button",{type:"button",onclick:()=>ask(EXAMPLES[i])},h("span",{text:n}),h("strong",{text:title}),h("small",{text:detail}))))));
}
boot().catch((e) => { $("#status").textContent = "Failed to start: " + e.message; });
