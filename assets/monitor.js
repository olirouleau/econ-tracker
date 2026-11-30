/* ============================================================================
   Monitor view
   ============================================================================ */
function trendSpan(c) {
  const n = (c.spark || []).length;
  return c.freq === "M" ? `Last ${n} months` : c.freq === "Q" ? `Last ${n} quarters` : c.freq === "W" ? `Last ${n} weeks` : "About the last year (weekly samples)";
}
function sparkSVG(c) {
  const sc = chartScale(c);
  const pts = (c.spark || []).filter(p => p[1] !== null).map(p => [p[0], p[1] * sc]);
  if (pts.length < 2) return "";
  const W = 92, H = 20, pad = 2, vals = pts.map(p => p[1]);
  const tgt = ruleTarget(c);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (tgt !== null) { lo = Math.min(lo, tgt); hi = Math.max(hi, tgt); }
  const span = hi - lo || 1;
  const yv = v => H - pad - (v - lo) / span * (H - 2 * pad);
  const xy = pts.map((p, i) => [pad + i * (W - 2 * pad) / (pts.length - 1), yv(p[1])]);
  const last = xy[xy.length - 1];
  const ref = tgt !== null ? `<line x1="0" x2="${W}" y1="${yv(tgt).toFixed(1)}" y2="${yv(tgt).toFixed(1)}" stroke="var(--good)" stroke-width="0.8" stroke-dasharray="2 2"/>`
    : lo < 0 && hi > 0 ? `<line x1="0" x2="${W}" y1="${yv(0).toFixed(1)}" y2="${yv(0).toFixed(1)}" stroke="var(--faint)" stroke-width="0.8"/>` : "";
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" aria-hidden="true">${ref}
    <polyline fill="none" stroke="var(--muted)" stroke-width="1.2" stroke-linejoin="round" points="${xy.map(p => p.map(n => n.toFixed(1)).join(",")).join(" ")}"/>
    <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="2" fill="var(--ink)"/></svg>`;
}

function cellHTML(c, fr, country) {
  if (!c) return `<div class="cell void" data-c="${country}" aria-hidden="true"></div>`;
  const isNew = fr.new[c.id], wait = fr.wait[c.id], nxt = fr.next[c.id];
  const tag = isNew ? `<span class="tag">NEW</span>` : wait ? `<span class="tag wait">DUE</span>` : "";
  const perTitle = [`Period: ${fmtDate(c.date, c.freq)}`, wait ? `${wait.name}${wait.period ? " (" + wait.period + ")" : ""} is due; data not in yet` : "",
    nxt ? `Next release: ${fmtDay(evTime(nxt))} ${nxt.when_utc ? fmtClock(evTime(nxt)) + " " + tzLabel() : ""}` : ""].filter(Boolean).join(". ");
  const tip = `${c.name}. ${sigWord(c.signal)}. ${c.signal_rule || ""} Units: ${c.units}.`;
  const label = `${c.name}: ${fmtVal(c)} (${c.units}), ${fmtDate(c.date, c.freq)}, change ${fmtChg(c)} vs ${fmtDate(c.prior_date || c.date, c.freq, true)}, a year ago ${fmtVal(c, c.year_ago_value)}. ${sigWord(c.signal)}.`;
  return `<button class="cell${isNew ? " new" : ""}" data-id="${c.id}" data-c="${country}" title="${esc(tip)}" aria-label="${esc(label)}">
    <span class="nm" data-cc="${country}">${esc(c.name)}<span class="u">${esc(unitTag(c))}</span>${tag}</span>
    <span class="per${wait ? " lag" : ""} num" title="${esc(perTitle)}">${fmtPeriod(c)}</span>
    <span class="val num">${fmtVal(c)}</span>
    <span class="chg num" title="Change vs ${esc(fmtDate(c.prior_date || c.date, c.freq))}">${fmtChg(c)}</span>
    <span class="ya num" title="A year earlier">${fmtVal(c, c.year_ago_value)}</span>
    <span class="sp" title="${esc(trendSpan(c))}">${sparkSVG(c)}</span>
    <span title="${esc(sigWord(c.signal))}">${glyph(c.signal)}</span>
  </button>`;
}

function rowsFor(theme) {
  const listed = new Set((PAIRS[theme] || []).flat().filter(Boolean));
  const rows = (PAIRS[theme] || []).map(([u, c]) => [u && byId(u), c && byId(c)]).filter(([u, c]) => u || c);
  // Anything new in the config that isn't in PAIRS still appears.
  const extra = { US: [], CA: [] };
  cards.filter(c => c.category === theme && !listed.has(c.id)).forEach(c => extra[c.country].push(c));
  for (let i = 0; i < Math.max(extra.US.length, extra.CA.length); i++) rows.push([extra.US[i] || null, extra.CA[i] || null]);
  return rows;
}

function ratesHTML() {
  return shownCountries().map(([code, name]) => {
    const [pol, y2, y10, crv] = RATES[code].map(byId);
    const tile = (c, label) => c ? `<button class="tile" data-id="${c.id}" aria-label="${esc(label)} ${fmtVal(c)}, ${fmtChg(c)} on the day, as of ${fmtDate(c.date, c.freq)}">
        <span class="lbl">${esc(label)}</span><span class="big num" style="text-align:left">${fmtVal(c)}</span>
        <span class="sub"><b>${fmtChg(c)}</b> &nbsp;${fmtDate(c.date, "D", true)}</span></button>` : `<div class="tile"></div>`;
    const ev = nextDecision(RATES[code][0]);
    const meet = ev ? `<div class="meet"><span class="lbl">Next ${code === "US" ? "FOMC" : "BoC"} decision</span>
        <span class="when">${fmtDay(evTime(ev))}, ${fmtClock(evTime(ev))} ${tzLabel()}</span>
        <span class="count">${until(evTime(ev) - Date.now())}${ev.period ? ` · ${esc(ev.period)}` : ""}</span></div>`
      : `<div class="meet"><span class="lbl">Next ${code === "US" ? "FOMC" : "BoC"} decision</span><span class="muted">${calendar ? "Not scheduled in the calendar" : "Loading…"}</span></div>`;
    return `<div class="rate-row"><div class="ctry">${code}</div>
      ${tile(pol, RATE_LABEL.policy[code])}${tile(y2, RATE_LABEL["2y"])}${tile(y10, RATE_LABEL["10y"])}${tile(crv, RATE_LABEL.curve)}${meet}</div>`;
  }).join("");
}

function releasesHTML() {
  if (!calendar) return `<div class="rel-grid"><section class="panel"><div class="panel-h"><h2>Latest releases</h2></div>
    <div class="empty">${calError ? "The calendar file didn’t load." : "Loading…"}</div></section><section class="panel"><div class="panel-h"><h2>Next up</h2></div><div class="empty">…</div></section></div>`;
  const now = new Date();
  const inScope = e => ui.country === "both" || e.country === ui.country;
  const recent = calendar.events.filter(e => inScope(e) && evTime(e) <= now && now - evTime(e) < 7 * DAY_MS).sort((a, b) => evTime(b) - evTime(a)).slice(0, 6);
  const next = calendar.events.filter(e => inScope(e) && evTime(e) > now).slice(0, 6);
  const when = ev => {
    const t = evTime(ev), wd = t.toLocaleDateString("en-US", { weekday: "short", ...tzOpt() });
    const md = t.toLocaleDateString("en-US", { month: "short", day: "numeric", ...tzOpt() });
    return `<span class="wd">${wd}, </span>${md}${ev.when_utc ? ", " + fmtClock(t) : ""}`;
  };
  const rec = recent.map(ev => {
    const act = ev.status === "released" ? `<span class="act num">${shortVal(ev.actual, ev)}${dirGlyph(ev)}</span>` : `<span class="due num">awaiting</span>`;
    return `<li><button class="ev" ${ev.primary ? `data-id="${ev.primary}"` : ""} aria-label="${esc(ev.name)} ${esc(ev.period || "")}, ${ev.status === "released" ? "actual " + shortVal(ev.actual, ev) : "awaiting data"}, previous ${shortVal(ev.previous, ev)}">
      <span class="t">${when(ev)}</span><span class="chip">${ev.country}</span>
      <span class="nm">${esc(ev.name)}${ev.period ? `<small>${esc(ev.period)}</small>` : ""}</span>
      ${act}<span class="prev num" title="Previous">${shortVal(ev.previous, ev)}</span></button></li>`;
  }).join("");
  const nxt = next.map(ev => `<li><button class="ev next" ${ev.primary ? `data-id="${ev.primary}"` : ""}>
      <span class="t">${when(ev)}</span><span class="chip">${ev.country}</span>
      <span class="nm">${esc(ev.name)}${ev.period ? `<small>${esc(ev.period)}</small>` : ""}</span>
      <span class="rel num">${until(evTime(ev) - now)}</span>${dots(ev.importance)}</button></li>`).join("");
  return `<div class="rel-grid">
    <section class="panel"><div class="panel-h"><h2>Latest releases</h2><span class="hint">Actual ▲▼ vs previous, last 7 days</span></div>
      <ol class="evlist">${rec || `<li class="empty">No releases in the last 7 days.</li>`}</ol></section>
    <section class="panel"><div class="panel-h"><h2>Next up</h2><a href="#calendar">Full calendar</a></div>
      <ol class="evlist">${nxt || `<li class="empty">Nothing scheduled.</li>`}</ol></section></div>`;
}

function healthHTML() {
  const rows = shownCountries().map(([code, name]) => {
    const h = (latestData.health || {})[code] || {}, ts = h.themes || {};
    const themes = THEMES.map(t => {
      const items = cards.filter(c => c.country === code && c.category === t && c.signal);
      if (!items.length) return "";
      return `<span class="htheme"><span class="tl">${t}</span><b class="ts num">${ts[t] ?? "–"}</b>
        <span class="glyphs">${items.map(c => `<button class="gbtn" data-id="${c.id}" title="${esc(c.name)}: ${sigWord(c.signal)}" aria-label="${esc(c.name)}: ${sigWord(c.signal)}">${glyph(c.signal, 11)}</button>`).join("")}</span></span>`;
    }).join("");
    return `<div class="hrow"><div class="ctry">${code}</div>
      <div class="hscore num" style="text-align:left" title="${h.green ?? 0} healthy, ${h.amber ?? 0} to watch, ${h.red ?? 0} under stress">${h.score ?? "–"}<small>/100</small></div>
      <div class="hthemes">${themes}<span class="hcounts">${h.green ?? 0} healthy, ${h.amber ?? 0} watch, ${h.red ?? 0} stress</span></div></div>`;
  }).join("");
  return `<section class="panel"><div class="panel-h"><h2>Health score</h2><span class="hint">Pillar scores out of 100; each scored pillar counts equally</span></div>
    <div class="health">${rows}</div></section>
    <div class="legend"><span>${glyph("green")} Healthy</span><span>${glyph("amber")} Watch</span><span>${glyph("red")} Under stress</span><span>${glyph(null)} Context only</span>
      <span><span class="tag" style="color:var(--accent);font-weight:700;font-size:10px">NEW</span> released in the last 24 h</span>
      <span><span style="color:var(--watch);font-weight:700;font-size:10px">DUE</span> release due, data not in yet</span>
      <span class="muted">Dashed line on sparklines: the rule’s target</span>
      <span class="keys">Select any row for its history <kbd>/</kbd> filter <kbd>J</kbd><kbd>K</kbd> step <kbd>U</kbd><kbd>A</kbd><kbd>B</kbd> country <kbd>Esc</kbd> close</span></div>`;
}

function monitorHTML() {
  const fr = freshness();
  const head = COUNTRIES.map(([code, name]) => `<div class="blk" data-c="${code}"><span>${name}</span><span class="num">Period</span><span class="num">Latest</span>
    <span class="num">Change</span><span class="num ya">Yr ago</span><span class="sp">Trend</span><span title="Signal">Sig.</span></div>`).join("");
  order = [];
  const body = MONITOR_THEMES.map(t => {
    const rows = rowsFor(t);
    rows.forEach(([u, c]) => { if (u) order.push(u.id); });
    rows.forEach(([u, c]) => { if (c) order.push(c.id); });
    const ts = (latestData.health || {});
    const scores = COUNTRIES.map(([code]) => ts[code] && ts[code].themes && ts[code].themes[t] !== undefined ? `${code} <span class="ts">${ts[code].themes[t]}</span>` : "").filter(Boolean).join("&nbsp;&nbsp;");
    return `<div class="mtheme" data-theme="${esc(t)}">${t}<span>${scores}</span></div>` +
      rows.map(([u, c]) => `<div class="mrow${u ? " has-US" : ""}${c ? " has-CA" : ""}" data-names="${esc([u && u.name, c && c.name, t].filter(Boolean).join(" ").toLowerCase())}">${cellHTML(u, fr, "US")}${cellHTML(c, fr, "CA")}</div>`).join("");
  }).join("");
  return `<section class="panel monitor-panel ${ui.country !== "both" ? "only-" + ui.country : ""}" id="monitor">
    <div class="mon-tools"><h2>Live data monitor</h2>
      <input class="filter" id="filter" type="search" placeholder="Filter indicators  ( / )" aria-label="Filter indicators" value="${esc(ui.filter)}">
      <span class="muted" style="margin-left:auto;font-size:12px">Changes: rates and curves in bp, rates of change in pp</span></div>
    <div class="mgrid"><div class="mhead">${head}</div>${body}</div></section>`;
}

function applyFilter() {
  const q = ui.filter.trim().toLowerCase();
  document.querySelectorAll("#monitor .mrow").forEach(r => { r.hidden = q && !r.dataset.names.includes(q); });
  document.querySelectorAll("#monitor .mtheme").forEach(h => {
    let n = h.nextElementSibling, any = false;
    while (n && n.classList.contains("mrow")) { if (!n.hidden) any = true; n = n.nextElementSibling; }
    h.hidden = !any;
  });
}

function renderMonitor() {
  if (!latestData) return;
  $("#app").innerHTML = `<section class="panel rates" aria-label="Rates">${ratesHTML()}</section>
    <div id="releases">${releasesHTML()}</div>${healthHTML()}${monitorHTML()}`;
  const f = $("#filter");
  f.addEventListener("input", () => { ui.filter = f.value; applyFilter(); });
  f.addEventListener("keydown", e => { if (e.key === "Escape") { f.value = ""; ui.filter = ""; applyFilter(); f.blur(); } });
  applyFilter();
}

function renderHeader() {
  const el = $("#updated");
  if (!latestData || !latestData.generated_at) { el.textContent = ""; return; }
  const g = new Date(latestData.generated_at), age = Date.now() - g;
  const wd = new Date().getDay(), stale = age > (wd === 0 || wd === 1 ? 3.2 : 1.1) * DAY_MS;
  el.className = "asof" + (stale ? " stale" : "");
  el.innerHTML = `Data checked <b>${fmtDay(g)} ${fmtClock(g)} ${tzLabel()}</b> (${ago(age)})${stale ? ", older than one trading day" : ""}`;
  document.querySelectorAll("[data-tz]").forEach(b => b.setAttribute("aria-pressed", b.dataset.tz === ui.tz));
}

function render(data) {
  latestData = data;
  taxonomy = data.taxonomy || null;
  if (taxonomy) THEMES = taxonomy.pillars.map(p => p.name);
  cards = data.cards.map(c => ({ ...c, decimals: c.decimals ?? 1 }));
  breakdownMap = data.breakdowns || {};
  $("#banner").innerHTML = data.errors && data.errors.length
    ? `<div class="banner">Not refreshed in the last run: ${data.errors.map(e => esc(e.id)).join(", ")}. Showing the last good data where available.</div>` : "";
  renderHeader();
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-id]");
  if (b && b.dataset.id) { e.preventDefault(); location.hash = b.dataset.id; }
});
