/* ============================================================================
   Home, pillar and business-cycle views (Phase 8)
   All content comes from latest.json cards + taxonomy; nothing is computed here
   beyond grouping and ordering.
   ============================================================================ */

const cardsFor = (pred) => cards.filter(pred);
const inCountry = (c, code) => c.country === code;

// Pair US and CA indicators for side-by-side rows: known pairs first, the rest by order.
function pairRows(usList, caList) {
  const rows = [], usedU = new Set(), usedC = new Set();
  const known = Object.values(PAIRS).flat();
  for (const [u, c] of known) {
    const U = usList.find(x => x.id === u), C = caList.find(x => x.id === c);
    if (U || C) {
      if ((U && !usedU.has(U.id)) || (C && !usedC.has(C.id))) {
        rows.push([U && !usedU.has(U.id) ? U : null, C && !usedC.has(C.id) ? C : null]);
        if (U) usedU.add(U.id); if (C) usedC.add(C.id);
      }
    }
  }
  const restU = usList.filter(x => !usedU.has(x.id)), restC = caList.filter(x => !usedC.has(x.id));
  for (let i = 0; i < Math.max(restU.length, restC.length); i++) rows.push([restU[i] || null, restC[i] || null]);
  return rows.filter(([u, c]) => u || c);
}

// Generic table in the monitor's visual language. groups: [{title, extra, rows: [[us, ca]]}]
function pairedTable(groups, title, tools = "") {
  const fr = freshness();
  const head = COUNTRIES.map(([code, name]) => `<div class="blk" data-c="${code}"><span>${name}</span><span class="num">Period</span><span class="num">Latest</span>
    <span class="num">Change</span><span class="num ya">Yr ago</span><span class="sp">Trend</span><span title="Signal">Sig.</span></div>`).join("");
  order = [];
  groups.forEach(g => g.rows.forEach(([u]) => { if (u && (ui.country !== "CA")) order.push(u.id); }));
  groups.forEach(g => g.rows.forEach(([, c]) => { if (c && (ui.country !== "US")) order.push(c.id); }));
  const body = groups.map(g => `<div class="mtheme">${esc(g.title)}${g.extra ? `<span>${g.extra}</span>` : ""}</div>` +
    g.rows.map(([u, c]) => `<div class="mrow${u ? " has-US" : ""}${c ? " has-CA" : ""}" data-names="">${cellHTML(u, fr, "US")}${cellHTML(c, fr, "CA")}</div>`).join("")).join("");
  return `<section class="panel monitor-panel ${ui.country !== "both" ? "only-" + ui.country : ""}">
    <div class="mon-tools"><h2>${title}</h2>${tools}</div>
    <div class="mgrid"><div class="mhead">${head}</div>${body}</div></section>`;
}

const scoreOf = (code, pillarName) => (((latestData.health || {})[code] || {}).themes || {})[pillarName];

/* ---------------------------------- home ---------------------------------- */
function keyLines(p, code, n) {
  // First indicator of each live subcategory, in taxonomy order, up to n lines.
  const out = [];
  for (const sc of p.subcategories) {
    const c = cards.find(x => x.pillar === p.id && x.subcategory === sc.id && x.country === code);
    if (c) out.push(c);
    if (out.length >= n) break;
  }
  return out.map(c => `<span class="kl"><span class="kn" title="${esc(c.name)}">${esc(c.name)}</span><b class="num">${fmtVal(c)}</b><span class="num muted">${fmtChg(c)}</span></span>`).join("");
}
function pillarCard(p) {
  const live = new Set(cards.filter(c => c.pillar === p.id).map(c => c.subcategory)).size;
  const cols = shownCountries().map(([code]) => {
    const items = cards.filter(c => c.pillar === p.id && c.country === code);
    const sc = scoreOf(code, p.name);
    const scored = items.some(c => c.signal);
    return `<div class="pc-col">
      ${ui.country === "both" ? `<span class="pc-ctry">${code}</span>` : ""}
      <div class="pc-score">${scored ? `<b class="num">${sc ?? "–"}</b><small>/100</small>` : `<span class="muted" title="No health rules in this pillar yet">Context only</span>`}
        <span class="glyphs">${items.map(c => `<span title="${esc(c.name)}: ${sigWord(c.signal)}">${glyph(c.signal, 9)}</span>`).join("")}</span></div>
      <div class="pc-lines">${keyLines(p, code, ui.country === "both" ? 2 : 3)}</div></div>`;
  }).join("");
  return `<a class="pcard" href="#/p/${p.id}" aria-label="${esc(p.long)}">
    <div class="pc-h">${icon(p.icon)}<span class="pc-name">${esc(p.name)}</span><span class="pc-cov">${live}/${p.subcategories.length} live</span>${icon("chev", 14)}</div>
    <div class="pc-body${ui.country === "both" ? " two" : ""}">${cols}</div></a>`;
}
function cycleCard(role) {
  const cols = shownCountries().map(([code]) => {
    const items = cards.filter(c => c.cycle === role.id && c.country === code);
    return `<span class="cy-col">${ui.country === "both" ? `<span class="pc-ctry">${code}</span>` : ""}
      <span class="glyphs">${items.map(c => `<span title="${esc(c.name)}: ${sigWord(c.signal)}">${glyph(c.signal, 9)}</span>`).join("") || `<span class="muted">none yet</span>`}</span>
      <span class="muted">${items.length} indicator${items.length === 1 ? "" : "s"}</span></span>`;
  }).join("");
  return `<a class="ccard" href="#/cycle/${role.id}">
    <span class="cc-ic cc-${role.id}">${icon(role.id, 18)}</span>
    <span class="cc-name">${esc(role.name)}</span><span class="cc-blurb">${esc(role.blurb)}</span>
    <span class="cc-cols">${cols}</span></a>`;
}
function toolTile(t) {
  const live = { monitor: "#monitor", calendar: "#calendar" }[t.id];
  return live ? `<a class="tool" href="${live}">${icon(t.id)}<span>${esc(t.name)}</span></a>`
    : `<span class="tool off" aria-disabled="true" title="Planned for Phase ${t.phase}">${icon(t.id)}<span>${esc(t.name)}</span><span class="soon">Phase ${t.phase}</span></span>`;
}
function homeHTML() {
  if (!taxonomy) return `<div class="status"><strong>The new structure hasn’t been published yet.</strong>
    Run “Update economic data” once so the data includes the pillar taxonomy. The <a href="#monitor">Live data monitor</a> and <a href="#calendar">calendar</a> work meanwhile.</div>`;
  return `<section class="panel rates" aria-label="Rates">${ratesHTML()}</section>
    <div id="releases">${releasesHTML()}</div>
    <section class="sect"><h2 class="sect-h">Economic fundamentals${shownCountries().map(([code]) => {
      const h = (latestData.health || {})[code] || {};
      return `<span class="sect-score" title="${h.green ?? 0} healthy, ${h.amber ?? 0} watch, ${h.red ?? 0} under stress"><span class="pc-ctry">${code}</span>Health <b class="num">${h.score ?? "–"}</b>/100</span>`;
    }).join("")}<a class="sect-more" href="#monitor">All indicators</a></h2>
      <div class="pgrid">${taxonomy.pillars.map(pillarCard).join("")}</div></section>
    <section class="sect"><h2 class="sect-h">Business cycle intelligence</h2>
      <div class="cgrid">${(taxonomy.cycle_roles || []).map(cycleCard).join("")}</div></section>
    <section class="sect"><h2 class="sect-h">Research & analytics</h2>
      <div class="tgrid">${(taxonomy.tools || []).map(toolTile).join("")}</div></section>`;
}

/* --------------------------------- pillar --------------------------------- */
function pillarHTML(pid) {
  const p = pillarById(pid);
  if (!p) return `<div class="status"><strong>Unknown pillar.</strong> <a href="#/">Back to overview</a></div>`;
  const groups = [], planned = [];
  for (const sc of p.subcategories) {
    const us = cards.filter(c => c.pillar === p.id && c.subcategory === sc.id && c.country === "US");
    const ca = cards.filter(c => c.pillar === p.id && c.subcategory === sc.id && c.country === "CA");
    if (us.length || ca.length) groups.push({ title: sc.name, rows: pairRows(us, ca), id: sc.id });
    else planned.push(sc);
  }
  const scores = shownCountries().map(([code]) => {
    const sc = scoreOf(code, p.name), scored = cards.some(c => c.pillar === p.id && c.country === code && c.signal);
    return `<span class="ph-score"><span class="pc-ctry">${code}</span>${scored ? `<b class="num">${sc ?? "–"}</b><small>/100</small>` : `<span class="muted">context only</span>`}</span>`;
  }).join("");
  const byPhase = {};
  planned.forEach(sc => (byPhase[sc.phase] ||= []).push(sc));
  const plannedHTML = planned.length ? `<section class="panel planned"><div class="panel-h"><h2>Planned subcategories</h2><span class="hint">${planned.length} of ${p.subcategories.length}</span></div>
    <div class="pl-body">${Object.keys(byPhase).sort((a, b) => a - b).map(ph => `<div class="pl-row"><span class="pl-ph">Phase ${ph}</span>
      <span class="pl-list">${byPhase[ph].map(sc => `<span class="pl-item"${sc.note ? ` title="${esc(sc.note)}"` : ""}>${esc(sc.name)}${sc.note ? " *" : ""}</span>`).join("")}</span></div>`).join("")}
      ${planned.some(sc => sc.note) ? `<p class="note" style="margin:8px 0 0">* ${esc(planned.find(sc => sc.note).note)}</p>` : ""}</div></section>` : "";
  const jump = groups.length > 1 ? `<span class="jump">${groups.map(g => `<a href="#/p/${p.id}" data-jump="${g.id}">${esc(g.title)}</a>`).join("")}</span>` : "";
  return `<div class="ph">
      <a class="back" href="#/">${icon("chev", 12)}Overview</a>
      <h2 class="ph-title">${icon(p.icon, 20)}${esc(p.long)}</h2>
      <p class="ph-blurb">${esc(p.blurb)}</p>
      <div class="ph-scores">${scores}<span class="muted">${groups.length} of ${p.subcategories.length} subcategories live</span></div>
    </div>
    ${groups.length ? pairedTable(groups.map(g => ({ ...g, title: g.title })), "By subcategory", jump) : `<div class="status">No indicators in this pillar yet.</div>`}
    ${plannedHTML}`;
}

/* ------------------------------- business cycle ------------------------------- */
function cycleHTML(roleId) {
  const roles = taxonomy ? taxonomy.cycle_roles : [];
  const pick = roles.find(r => r.id === roleId);
  const list = pick ? [pick] : roles;
  const groups = list.map(r => {
    const us = cards.filter(c => c.cycle === r.id && c.country === "US");
    const ca = cards.filter(c => c.cycle === r.id && c.country === "CA");
    return { title: `${r.name}: ${r.blurb}`, rows: pairRows(us, ca) };
  }).filter(g => g.rows.length);
  const tabs = `<span class="seg">${[{ id: "", name: "All" }, ...roles].map(r => `<a class="segl" href="#/cycle${r.id ? "/" + r.id : ""}" aria-current="${(roleId || "") === r.id ? "page" : "false"}">${esc(r.name)}</a>`).join("")}</span>`;
  return `<div class="ph">
      <a class="back" href="#/">${icon("chev", 12)}Overview</a>
      <h2 class="ph-title">${icon(pick ? pick.id : "coincident", 20)}Business cycle${pick ? ": " + esc(pick.name) : ""}</h2>
      <p class="ph-blurb">Every indicator tagged by how it moves relative to the cycle. Composite indexes, diffusion and recession probabilities arrive in Phase 12.</p>
    </div>
    ${groups.length ? pairedTable(groups, "Indicators by cycle role", tabs) : `<div class="status">No indicators with this role yet.</div>`}`;
}

/* --------------------------------- render --------------------------------- */
function renderPage(route) {
  const box = $("#page");
  if (!latestData) return;
  if (route.name === "home") box.innerHTML = homeHTML();
  else if (route.name === "pillar") box.innerHTML = pillarHTML(route.arg);
  else if (route.name === "cycle") box.innerHTML = taxonomy ? cycleHTML(route.arg) : homeHTML();
  box.querySelectorAll("[data-jump]").forEach(a => a.addEventListener("click", e => {
    e.preventDefault();
    const t = [...box.querySelectorAll(".mtheme")].find(h => h.textContent.startsWith(a.textContent));
    if (t) window.scrollTo({ top: t.getBoundingClientRect().top + scrollY - 90 });
  }));
}
