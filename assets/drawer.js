/* ============================================================================
   Detail drawer (data loading unchanged)
   ============================================================================ */
async function loadSeries(id) {
  if (!seriesCache[id]) {
    const r = await fetch(`data/series/${id}.json?v=${Date.now()}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    seriesCache[id] = (await r.json()).points;
  }
  return seriesCache[id];
}

const breakdownCache = {};
let breakdownMap = {};
async function loadBreakdown(key) {
  if (!breakdownCache[key]) {
    const r = await fetch(`data/breakdowns/${key}.json?v=${Date.now()}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    breakdownCache[key] = await r.json();
  }
  return breakdownCache[key];
}
const LONG_GROUP = 12, SHOW_TOP = 8;
async function renderBreakdown(key, c, setCompare) {
  const b = await loadBreakdown(key);
  const box = $("#d-bd");
  if (!box) return;
  const metric = b.metric || "yoy", dec = b.decimals ?? 1, u = b.units || "";
  const bf = b.freq || "M", when = fmtDate(b.date, bf);
  const pd = parseISO(b.date); pd.setUTCMonth(pd.getUTCMonth() - (bf === "Q" ? 3 : 1));
  const prevMon = fmtDate(pd.toISOString().slice(0, 10), bf, true);
  const sign = (v, d = 1) => v === null || v === undefined ? "–" : fmtNum(v, d, true);
  const pct = v => v === null || v === undefined ? "–" : fmtNum(v, 1) + "%";
  const amt = v => v === null || v === undefined ? "–" : sign(v, dec) + (u === "k" ? "k" : "");
  const pp = (a, z) => a === null || a === undefined || z === null || z === undefined ? "–" : sign(a - z) + " pp";
  const views = {
    yoy: {
      bar: i => i.yoy, hl: /y\/y/.test(c.units) ? c.value : null, hlName: c.name,
      cols: [["y/y", i => pct(i.yoy)], [`vs ${prevMon}`, i => pp(i.yoy, i.yoy_prior)]]
        .concat(b.mom ? [["m/m", i => i.mom === null ? "–" : sign(i.mom) + "%"]] : []),
      intro: hl => `Year-over-year change by component, ${when}. ` + (hl !== null ? `The amber line marks ${esc(c.name)} at ${fmtNum(hl, 1)}%; solid bars are running hotter than it, faded bars cooler. ` : ""),
      label: i => i.name,
    },
    change: {
      bar: i => i.change, hl: null,
      cols: [["Change", i => amt(i.change)], ["3-mo avg", i => amt(i.avg3)], ["y/y", i => i.yoy === null ? "–" : sign(i.yoy) + "%"]],
      intro: () => `Change from ${prevMon} to ${when}, ${u === "k" ? "in thousands" : u}. Bars to the right added jobs, bars to the left lost them; the 3-month average smooths out monthly noise. `,
      label: i => `${i.name} (monthly change)`,
    },
    contrib: {
      bar: i => i.value, hl: null,
      cols: [[fmtDate(b.date, bf, true) + " (pp)", i => sign(i.value, dec)], [prevMon, i => sign(i.prior, dec)],
             ["4-qtr avg", i => sign(i.avg4, dec)]],
      intro: () => `Contribution of each part of the economy to real GDP growth in ${when}, in percentage points at an annual rate. Bars to the right added to growth, bars to the left subtracted. Imports count as a subtraction. `,
      label: i => `${i.name} (contribution)`,
    },
    growth: {
      bar: i => i.contrib, hl: null,
      cols: [["Contrib. (pp)", i => i.contrib === null ? "–" : sign(i.contrib, 2)],
             ["m/m", i => i.mom === null ? "–" : sign(i.mom, 1) + "%"],
             ["y/y", i => i.yoy === null ? "–" : sign(i.yoy, 1) + "%"]],
      intro: () => `Approximate contribution of each industry to the change in real GDP from ${prevMon} to ${when}, in percentage points. Bars to the right added to growth. `,
      label: i => `${i.name} (m/m %)`,
    },
    level: {
      bar: i => i.value, hl: c.value, hlName: "National",
      cols: [[u === "%" ? "Rate" : "Value", i => fmtNum(i.value, dec) + (u === "%" ? "%" : "")],
             [`vs ${prevMon}`, i => i.change === null ? "–" : sign(i.change, dec) + " pp"],
             ["12-mo chg", i => i.change_yoy === null ? "–" : sign(i.change_yoy, dec) + " pp"]],
      intro: hl => `${when}. The amber line marks the national rate of ${fmtNum(hl, dec)}${u === "%" ? "%" : ""}; solid bars are above it. `,
      label: i => i.name,
    },
  };
  const V = views[metric] || views.yoy;
  const headline = V.hl;
  // Each group gets its own scale, so one outlier (e.g. gasoline) doesn't flatten the rest.
  const scaleFor = items => {
    const vals = items.map(V.bar).concat(headline ?? []).filter(v => v !== null && v !== undefined);
    const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), span = hi - lo || 1;
    return v => ((v - lo) / span * 100).toFixed(2) + "%";
  };
  const bar = (v, pos) => {
    if (v === null || v === undefined) return `<span class="bd-bar"></span>`;
    const a = Math.min(v, 0), z = Math.max(v, 0);
    const solid = headline !== null ? v > headline : v > 0;
    return `<span class="bd-bar"><span class="axis0" style="left:${pos(0)}"></span>
      <span class="fill ${solid ? "above" : ""}" style="left:${pos(a)};width:calc(${pos(z)} - ${pos(a)})"></span>
      ${headline !== null ? `<span class="hl" style="left:${pos(headline)}"></span>` : ""}</span>`;
  };
  const wide = V.cols.length > 2 ? " mom" : "";
  const rowHTML = (i, pos, hidden) => `
    <button type="button" class="bd-row${wide}" data-cmp="${i.id}" aria-pressed="false" ${hidden ? "hidden data-more" : ""}
      aria-label="${esc(i.name)}: ${V.cols.map(([h, f]) => `${h} ${f(i)}`).join(", ")}. Compare on chart">
      <span class="bd-name" title="${esc(i.name)}">${esc(i.name)}</span>${bar(V.bar(i), pos)}
      ${V.cols.map(([, f], k) => `<span class="${k ? "bd-sub" : "bd-val"}">${f(i)}</span>`).join("")}
    </button>`;
  box.innerHTML = `<section class="bd" aria-label="${esc(b.title)}">
    <h4>${esc(b.title)}</h4>
    <p class="bd-intro">${V.intro(headline)}Select a row to compare it on the chart.</p>
    ${b.groups.map((g, gi) => {
      const pos = scaleFor(g.items);
      const sorted = g.items.slice().sort((p, q) => (V.bar(q) ?? -1e9) - (V.bar(p) ?? -1e9));
      const long = sorted.length > LONG_GROUP;
      const mark = headline !== null ? `<span class="bd-mark"><span style="left:${pos(headline)}">${esc(V.hlName || "")} ${fmtNum(headline, metric === "level" ? dec : 1)}${u === "%" || metric === "yoy" ? "%" : ""}</span></span>` : "<span></span>";
      return `<div class="bd-group"><h5>${esc(g.name)}${long ? ` <span class="muted" style="font-weight:400">(${sorted.length})</span>` : ""}</h5>
        <div class="bd-row bd-head${wide}" aria-hidden="true"><span></span>${mark}
          ${V.cols.map(([h], k) => `<span class="${k ? "bd-sub" : "bd-val"}">${h}</span>`).join("")}</div>
        ${sorted.map((i, k) => rowHTML(i, pos, long && k >= SHOW_TOP)).join("")}
        ${long ? `<button type="button" class="ibtn bd-more" data-group="${gi}">Show all ${sorted.length}</button>` : ""}</div>`;
    }).join("")}
    ${b.note ? `<p class="note">${esc(b.note)}</p>` : ""}
    <p class="note">${esc(b.source_note || "")}</p>
  </section>`;
  box.querySelectorAll(".bd-row[data-cmp]").forEach(r => r.addEventListener("click", () => {
    const item = b.groups.flatMap(g => g.items).find(i => i.id === r.dataset.cmp);
    setCompare({ id: item.id, name: V.label(item), points: b.series[item.id] || [] });
  }));
  box.querySelectorAll(".bd-more").forEach(btn => btn.addEventListener("click", () => {
    const grp = btn.closest(".bd-group"), open = btn.dataset.open === "1";
    grp.querySelectorAll("[data-more]").forEach(r => { r.hidden = open; });
    btn.dataset.open = open ? "0" : "1";
    btn.textContent = open ? `Show all ${grp.querySelectorAll(".bd-row[data-cmp]").length}` : `Show top ${SHOW_TOP}`;
  }));
}

function projectionHTML(c) {
  const p = c.projection, prev = Object.fromEntries(p.previous);
  const rows = p.latest.map(([d, v]) => {
    const pv = prev[d], ch = pv === undefined ? null : v - pv;
    return `<tr${+d.slice(0, 4) === p.year ? ' class="cur"' : ""}><td>${d.slice(0, 4)}</td><td class="num"><b>${fmtNum(v, 2)}%</b></td>
      <td class="num">${pv === undefined ? "–" : fmtNum(pv, 2) + "%"}</td><td class="num">${ch === null ? "–" : fmtNum(ch * 100, 0, true) + " bp"}</td></tr>`;
  }).join("");
  return `<section class="bd"><h4>Projection path</h4>
    <p class="bd-intro">FOMC median from the ${fmtDate(p.latest_date, "D")} Summary of Economic Projections, against the previous one (${fmtDate(p.previous_date, "D")}).
      The chart shows both paths: the previous SEP is the blue line.</p>
    <table class="proj"><thead><tr><th>Year-end</th><th class="num">Latest SEP</th><th class="num">Previous SEP</th><th class="num">Change</th></tr></thead>
      <tbody>${rows}</tbody></table></section>`;
}

function defaultRange(freq) { return freq === "D" || freq === "W" ? "2Y" : "10Y"; }

function drawChart(el, pts, c, range, cmp) {
  const years = { "2Y": 2, "5Y": 5, "10Y": 10 }[range];
  let data = pts, cdata = cmp ? cmp.points : null;
  if (years) {
    const end = parseISO(pts[pts.length - 1][0]);
    const start = new Date(end); start.setUTCFullYear(end.getUTCFullYear() - years);
    data = pts.filter(p => parseISO(p[0]) >= start);
    if (cdata) cdata = cdata.filter(p => parseISO(p[0]) >= start);
  }
  if (cdata && data.length) {   // keep the comparison inside the headline's time span
    const a = data[0][0], z = data[data.length - 1][0];
    cdata = cdata.filter(p => p[0] >= a && p[0] <= z);
  }
  if (data.length < 2) { el.innerHTML = `<p class="note">Not enough history to chart.</p>`; return; }
  const sc = chartScale(c);                       // display units only (bp, thousands)
  const tgt = ruleTarget(c);
  const W = el.clientWidth || 700, H = el.clientWidth < 500 ? 200 : 220;
  const m = { l: 46, r: 10, t: 10, b: 22 };
  const xs = data.map(p => parseISO(p[0]).getTime());
  const ys = data.map(p => p[1] * sc).concat(cdata ? cdata.map(p => p[1]) : []).concat(tgt !== null ? [tgt] : []);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const padY = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1; lo -= padY; hi += padY;
  const x = t => m.l + (t - xs[0]) / (xs[xs.length - 1] - xs[0]) * (W - m.l - m.r);
  const y = v => m.t + (hi - v) / (hi - lo) * (H - m.t - m.b);
  const step = niceStep((hi - lo) / 5), ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(+v.toFixed(10));
  const dec = step < 1 ? (step < 0.1 ? 2 : 1) : 0;
  const y0 = new Date(xs[0]).getUTCFullYear(), y1 = new Date(xs[xs.length - 1]).getUTCFullYear();
  const every = Math.max(1, Math.ceil((y1 - y0 + 1) / (W < 500 ? 4 : 8)));
  const startsJan1 = new Date(xs[0]).getUTCMonth() === 0 && new Date(xs[0]).getUTCDate() === 1;
  const xt = []; for (let yr = startsJan1 ? y0 : y0 + 1; yr <= y1; yr += every) xt.push(yr);
  const path = data.map((p, i) => `${i ? "L" : "M"}${x(xs[i]).toFixed(1)},${y(p[1] * sc).toFixed(1)}`).join("");
  const unitNote = kind(c) === "curve" ? "bp" : kind(c) === "claims" ? "thousands" : "";
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(c.name)} history chart">
    ${ticks.map(v => `<line class="grid" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/>
      <text class="axis" x="${m.l - 7}" y="${y(v) + 4}" text-anchor="end">${fmtNum(v, dec)}</text>`).join("")}
    ${lo < 0 && hi > 0 ? `<line class="zero" x1="${m.l}" x2="${W - m.r}" y1="${y(0)}" y2="${y(0)}"/>` : ""}
    ${tgt !== null ? `<line class="target" x1="${m.l}" x2="${W - m.r}" y1="${y(tgt)}" y2="${y(tgt)}"/>
      <text class="tlabel" x="${m.l + 4}" y="${y(tgt) - 4}" text-anchor="start">${fmtNum(tgt, 1)}% target</text>` : ""}
    ${unitNote ? `<text class="axis" x="${m.l - 7}" y="${m.t - 1}" text-anchor="end">${unitNote}</text>` : ""}
    ${xt.map(yr => { const t = Date.UTC(yr, 0, 1); return `<text class="axis" x="${x(t)}" y="${H - 5}" text-anchor="middle">${yr}</text>`; }).join("")}
    <path class="series" d="${path}"/>
    ${cdata && cdata.length > 1 ? `<path class="cmp" d="${cdata.map((p, i) => `${i ? "L" : "M"}${x(parseISO(p[0]).getTime()).toFixed(1)},${y(p[1]).toFixed(1)}`).join("")}"/>` : ""}
    <line class="cross" y1="${m.t}" y2="${H - m.b}" x1="0" x2="0" visibility="hidden"/>
    <circle class="hov" r="3.5" cx="0" cy="0" fill="var(--line)" visibility="hidden"/>
    <rect x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H}" fill="transparent"/>
  </svg><div class="tip"></div>`;
  const svg = $("svg", el), tip = $(".tip", el), cross = $(".cross", el), dot = $(".hov", el);
  const move = ev => {
    const r = svg.getBoundingClientRect(), px = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
    const t = xs[0] + (px * W / r.width - m.l) / (W - m.l - m.r) * (xs[xs.length - 1] - xs[0]);
    let i = 0, best = Infinity; xs.forEach((v, k) => { const dd = Math.abs(v - t); if (dd < best) { best = dd; i = k; } });
    const cx = x(xs[i]), cy = y(data[i][1] * sc);
    cross.setAttribute("x1", cx); cross.setAttribute("x2", cx);
    dot.setAttribute("cx", cx); dot.setAttribute("cy", cy);
    dot.setAttribute("visibility", "visible"); cross.setAttribute("visibility", "visible");
    tip.style.display = "block"; tip.style.left = Math.min(Math.max(cx * r.width / W, 70), r.width - 70) + "px";
    const cv = cdata ? cdata.find(p => p[0] === data[i][0]) : null;
    tip.textContent = `${fmtDate(data[i][0], c.freq)}: ${fmtVal(c, data[i][1])}` + (cv ? `; ${cmp.name} ${fmtNum(cv[1], 1)}` : "");
  };
  svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerleave", () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); });
}
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}

let detailRange = null, detailSetRange = null;
async function openDetail(id) {
  const c = byId(id), dlg = $("#detail");
  if (!c) return;
  const country = COUNTRIES.find(k => k[0] === c.country)[1];
  const fr = freshness(), isNew = fr.new[c.id], wait = fr.wait[c.id], nxt = fr.next[c.id];
  const idx = order.indexOf(id);
  dlg.innerHTML = `<div class="d-inner">
    <div class="d-nav"><span class="crumb">${country} · ${esc(c.category)}</span><span class="sp"></span>
      <button class="ibtn" type="button" data-step="-1" aria-label="Previous indicator" title="Previous (K)">‹ K</button>
      <button class="ibtn" type="button" data-step="1" aria-label="Next indicator" title="Next (J)">J ›</button>
      <button class="ibtn close" type="button" title="Close (Esc)">Close</button></div>
    <h3 class="d-title" id="d-title">${esc(c.name)}${isNew ? `<span class="tag">NEW, released ${fmtDay(evTime(isNew))} ${fmtClock(evTime(isNew))} ${tzLabel()}</span>` : ""}${wait ? `<span class="tag wait">DUE: ${esc(wait.name)}${wait.period ? " " + esc(wait.period) : ""}, data not in yet</span>` : ""}</h3>
    <div class="d-main">
      <div class="d-value">${fmtVal(c)}<small>${c.projection ? `FOMC median for end-${c.projection.year}, SEP of ${fmtDate(c.date, "D")}`
        : `${kind(c) === "curve" ? "bp (published in pp)" : kind(c) === "claims" ? "thousands (published as claims)" : esc(c.units)}, ${fmtDate(c.date, c.freq)}`}</small></div>
      <dl class="stats">
        <div><dt>Previous (${fmtDate(c.prior_date || c.date, c.freq, true)})</dt><dd>${fmtVal(c, c.prior_value)}</dd></div>
        <div><dt>Change</dt><dd>${fmtChg(c)}</dd></div>
        <div><dt>A year earlier</dt><dd>${fmtVal(c, c.year_ago_value)}</dd></div>
        <div id="d-hilo"></div>
        ${nxt ? `<div><dt>Next release</dt><dd>${fmtDay(evTime(nxt))}${nxt.when_utc ? ", " + fmtClock(evTime(nxt)) + " " + tzLabel() : ""}</dd></div>` : ""}
      </dl></div>
    <div class="signal-box">${glyph(c.signal, 12)}<span><b>${sigWord(c.signal)}.</b> ${esc(c.signal_rule || "")}${kind(c) === "curve" ? " Thresholds are in percentage points (0.25 pp = 25 bp)." : kind(c) === "claims" ? " Thresholds are in claims (5000 = 5k)." : ""}</span></div>
    <div class="chart-bar"><span class="ranges" role="group" aria-label="Chart range">${["2Y", "5Y", "10Y", "All"].map((r, k) =>
      `<button type="button" data-range="${r}">${r}<kbd>${k + 1}</kbd></button>`).join(" ")}</span></div>
    <div class="chart" id="d-chart"><div class="chart-legend" id="d-legend"></div><div id="d-plot"><p class="note">Loading history…</p></div></div>
    ${c.note ? `<p class="note">${esc(c.note)}</p>` : ""}
    ${c.projection ? projectionHTML(c) : ""}
    <div id="d-bd"></div>
    <div class="src">Source: ${c.source_url ? `<a href="${esc(c.source_url)}" target="_blank" rel="noopener">${esc(c.source_title || c.source)}</a>` : esc(c.source_title || c.source)}${c.release ? `. Release: ${esc(c.release)}` : ""}.</div>
  </div>`;
  if (!dlg.open) dlg.showModal();
  dlg.scrollTop = 0;
  $(".close", dlg).addEventListener("click", () => dlg.close());
  dlg.querySelectorAll("[data-step]").forEach(b => b.addEventListener("click", () => step(+b.dataset.step)));
  dlg.querySelectorAll("[data-step]").forEach(b => { if (idx < 0) b.disabled = true; });
  try {
    const pts = await loadSeries(id);
    const last10 = pts.filter(p => parseISO(p[0]) >= new Date(parseISO(c.date).getTime() - 10 * 365.25 * 864e5)).map(p => p[1]);
    $("#d-hilo").innerHTML = `<dt>${c.projection ? "Range of path" : "10-year range"}</dt><dd>${fmtVal(c, Math.min(...last10))} to ${fmtVal(c, Math.max(...last10))}</dd>`;
    const plot = $("#d-plot");
    let range = c.projection ? "All" : defaultRange(c.freq), cmp = null;
    if (c.projection && c.projection.previous.length > 1)   // a dot plot is read against the previous SEP
      cmp = { id: "prev-sep", name: `Previous SEP (${fmtDate(c.projection.previous_date, "D")})`, points: c.projection.previous };
    const redraw = () => {
      dlg.querySelectorAll("[data-range]").forEach(b => b.setAttribute("aria-pressed", b.dataset.range === range));
      $("#d-legend").innerHTML = cmp ? `<span><i></i>${esc(c.name)}</span><span><i class="cmp"></i>${esc(cmp.name)}</span>
        <button type="button" id="cmp-clear">Remove comparison</button>` : "";
      if (cmp) $("#cmp-clear").addEventListener("click", () => setCompare(null));
      drawChart(plot, pts, c, range, cmp);
    };
    const setCompare = next => {
      cmp = next && (!cmp || cmp.id !== next.id) ? next : null;
      dlg.querySelectorAll(".bd-row[data-cmp]").forEach(r => r.setAttribute("aria-pressed", !!cmp && r.dataset.cmp === cmp.id));
      redraw();
    };
    detailSetRange = r => { range = r; redraw(); };
    dlg.querySelectorAll("[data-range]").forEach(b => b.addEventListener("click", () => detailSetRange(b.dataset.range)));
    redraw();
    const bdKey = breakdownMap[c.id];
    if (bdKey) renderBreakdown(bdKey, c, setCompare).catch(e => {
      $("#d-bd").innerHTML = `<p class="note">The component breakdown couldn’t be loaded (${esc(e.message)}).</p>`;
    });
  } catch (e) {
    $("#d-plot").innerHTML = `<p class="note">History for this indicator couldn’t be loaded (${esc(e.message)}). The latest values above are still current.</p>`;
  }
}
function step(dir) {
  const cur = decodeURIComponent(location.hash.slice(1)), i = order.indexOf(cur);
  if (i < 0) return;
  const next = order[(i + dir + order.length) % order.length];
  history.replaceState(null, "", "#" + next);
  openDetail(next);
}
