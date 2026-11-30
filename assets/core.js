/* ============================================================================
   Constants and shared helpers (data access unchanged; presentation only)
   ============================================================================ */
const COUNTRIES = [["US", "United States"], ["CA", "Canada"]];
// Pillar names (short); replaced by the taxonomy's order once data loads.
let THEMES = ["Inflation", "Growth", "Labour", "Consumer", "Policy", "Markets"];
// Monitor order: what drives Fed/BoC reaction functions first.
const MONITOR_THEMES = ["Inflation", "Labour", "Growth", "Consumer", "Policy", "Markets"];
// Rows pair comparable indicators across countries; anything not listed is appended automatically.
const PAIRS = {
  "Inflation": [["us_cpi", "ca_cpi"], ["us_core_cpi", "ca_cpi_trim"], ["us_pce", "ca_cpi_median"], ["us_core_pce", null], ["us_ppi", "ca_ippi"]],
  "Labour": [["us_payrolls", "ca_employment"], ["us_unrate", "ca_unrate"], ["us_ahe", "ca_wages"], ["us_claims", null], ["us_jolts", null], ["us_sahm", "ca_sahm"]],
  "Growth": [["us_gdp", "ca_gdp"], [null, "ca_gdp_m"]],
  "Consumer": [["us_retail", "ca_retail"], ["us_housing", "ca_housing"], ["us_sentiment", null]],
  "Policy": [["us_policy", "ca_policy"]],
  "Markets": [["us_2y", "ca_2y"], ["us_10y", "ca_10y"], ["us_curve", "ca_curve"]],
};
const RATES = { US: ["us_policy", "us_2y", "us_10y", "us_curve"], CA: ["ca_policy", "ca_2y", "ca_10y", "ca_curve"] };
const RATE_LABEL = { policy: { US: "Fed funds (upper)", CA: "BoC overnight" }, "2y": "2-year", "10y": "10-year", curve: "2s10s" };
const SIGNAL_CLASS = { green: "good", amber: "watch", red: "stress" };
const SIGNAL_WORD = { green: "Healthy", amber: "Watch", red: "Under stress" };
const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const DAY_MS = 864e5;
const seriesCache = {};
let cards = [], latestData = null, order = [];
const ui = { tz: "ET", country: "both", filter: "" };   // country: US | CA | both (Compare)
try { Object.assign(ui, JSON.parse(localStorage.getItem("econ-ui") || "{}"), { filter: "" }); } catch (e) {}
const saveUI = () => { try { localStorage.setItem("econ-ui", JSON.stringify({ tz: ui.tz, country: ui.country })); } catch (e) {} };

const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const byId = id => cards.find(c => c.id === id);

function parseISO(s) { const [y, m, d] = s.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d || 1)); }
function fmtDate(iso, freq, short) {
  const d = parseISO(iso), y = d.getUTCFullYear(), m = d.getUTCMonth();
  if (freq === "Q") return short ? `Q${Math.floor(m / 3) + 1}` : `Q${Math.floor(m / 3) + 1} ${y}`;
  if (freq === "M") return short ? MONTHS[m] : `${MONTHS[m]} ${y}`;
  return short ? `${MONTHS[m]} ${d.getUTCDate()}` : `${MONTHS[m]} ${d.getUTCDate()}, ${y}`;
}
// Period label for the monitor: the year appears only when it isn't the current one.
function fmtPeriod(c) {
  const d = parseISO(c.date), thisYear = new Date().getFullYear(), y = d.getUTCFullYear();
  const yy = y !== thisYear ? ` ’${String(y).slice(2)}` : "";
  if (c.freq === "Q") return `Q${Math.floor(d.getUTCMonth() / 3) + 1}${yy}`;
  if (c.freq === "M") return MONTHS[d.getUTCMonth()] + yy;
  return `${MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`;
}
function fmtNum(v, dec, withSign) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  const r = Number(Number(v).toFixed(dec)) || 0;   // avoids "−0.0"
  const s = r.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  return (withSign && r > 0 ? "+" : "") + s.replace("-", "−");
}

/* ---------- one formatting system for every number (see section 5 of the spec) ---------- */
function kind(c) {
  if (/_curve$/.test(c.id)) return "curve";
  if (c.units === "pp" && (c.freq === "D" || c.freq === "W")) return "curve";   // market spreads: shown in bp
  if ((c.freq === "D" || c.freq === "W") && c.units === "%") return "rate";
  if (/^\$(bn|tn)/.test(c.units)) return "money";
  if (/^% (of |\dm ann)/.test(c.units)) return "pctof";                       // "% of GDP", "% of components", "% 3m ann."
  if (/^\$\//.test(c.units)) return "price";
  if (c.units === "claims") return "claims";
  if (/^k/.test(c.units)) return /m\/m/.test(c.units) ? "kchg" : "klevel";
  if (/m\/m|q\/q/.test(c.units)) return "growth";
  if (c.units === "% y/y") return "yoy";
  if (c.units === "%") return "pct";
  if (c.units === "pp") return "pp";
  return "level";
}
function fmtVal(c, v = c.value) {
  if (v === null || v === undefined) return "–";
  const d = c.decimals ?? 1;
  switch (kind(c)) {
    case "rate": return fmtNum(v, 2) + "%";
    case "curve": return fmtNum(v * 100, 0, /curve|5s30s/.test(c.id)) + " bp";   // only curves can invert, so only they get a sign
    case "claims": return fmtNum(v / 1000, 0) + "k";
    case "kchg": return fmtNum(v, d, true) + "k";
    case "klevel": return fmtNum(v, d) + "k";
    case "growth": return fmtNum(v, d, true) + "%";
    case "yoy": case "pct": case "pctof": return fmtNum(v, d) + "%";
    case "pp": return fmtNum(v, d) + " pp";
    case "money": return (v < 0 ? "−" : "") + "$" + fmtNum(Math.abs(v), d) + c.units.slice(1, 3);
    case "price": return "$" + fmtNum(v, d);
    default: return fmtNum(v, d);
  }
}
function fmtChg(c, x = c.change) {
  if (x === null || x === undefined) return "–";
  const d = c.decimals ?? 1;
  switch (kind(c)) {
    case "rate": case "curve": return fmtNum(x * 100, 0, true) + " bp";
    case "claims": return fmtNum(x / 1000, 0, true) + "k";
    case "kchg": case "klevel": return fmtNum(x, d, true) + "k";
    case "growth": case "yoy": case "pct": case "pctof": case "pp": return fmtNum(x, Math.max(d, 1), true) + " pp";
    case "money": return (x > 0 ? "+" : x < 0 ? "−" : "") + "$" + fmtNum(Math.abs(x), d) + c.units.slice(1, 3);
    case "price": return (x > 0 ? "+" : x < 0 ? "−" : "") + "$" + fmtNum(Math.abs(x), d);
    default: return fmtNum(x, d, true);
  }
}
function unitTag(c) {
  if (c.projection) return `for ${c.projection.year}`;
  switch (kind(c)) {
    case "rate": case "curve": return "";
    case "claims": return "weekly";
    case "kchg": return "m/m";
    case "klevel": return c.units.replace(/^k,?\s*/, "");      // "k SAAR" -> "SAAR", "k contracts" -> "contracts"
    case "growth": return c.units.replace(/^%\s*/, "");
    case "yoy": return "y/y";
    case "pct": return "rate";
    case "pp": return "";
    case "pctof": return c.units.slice(2);                   // e.g. "of GDP"
    case "money": return c.units.slice(3).trim();          // e.g. "SAAR"
    case "price": return "per " + c.units.slice(2);         // e.g. "per bbl"
    default: return c.units === "x" ? "times covered" : /^k contracts/.test(c.units) ? "contracts" : c.units;
  }
}
// Chart scale so axes match the formatting above (curve in bp, claims in thousands).
const chartScale = c => kind(c) === "curve" ? 100 : kind(c) === "claims" ? 0.001 : 1;
// Target level already used by a rule ("…of the 2.0% target"), drawn as a reference line.
function ruleTarget(c) { const m = /the ([\d.]+)% target/.exec(c.signal_rule || ""); return m ? Number(m[1]) : null; }

/* ---------- signal glyphs: shape AND colour, never colour alone ---------- */
function glyph(sig, size = 10) {
  const s = size, h = s / 2;
  if (sig === "green") return `<svg width="${s}" height="${s}" viewBox="0 0 10 10" aria-hidden="true"><circle cx="5" cy="5" r="4.2" fill="var(--good)"/></svg>`;
  if (sig === "amber") return `<svg width="${s}" height="${s}" viewBox="0 0 10 10" aria-hidden="true"><path d="M5 .6 9.4 5 5 9.4.6 5z" fill="var(--watch)"/></svg>`;
  if (sig === "red") return `<svg width="${s}" height="${s}" viewBox="0 0 10 10" aria-hidden="true"><path d="M5 .8 9.6 9.2H.4z" fill="var(--stress)"/></svg>`;
  return `<svg width="${s}" height="${s}" viewBox="0 0 10 10" aria-hidden="true"><circle cx="5" cy="5" r="3.4" fill="none" stroke="var(--none)" stroke-width="1.4"/></svg>`;
}
const sigWord = s => SIGNAL_WORD[s] || "Context only";

/* ---------- time: ET by default, local on request ---------- */
const tzOpt = () => ui.tz === "ET" ? { timeZone: "America/New_York" } : {};
const tzLabel = () => ui.tz === "ET" ? "ET" : (new Intl.DateTimeFormat(undefined, { timeZoneName: "short" }).formatToParts(new Date()).find(p => p.type === "timeZoneName") || {}).value || "local";
function fmtClock(d) { return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", ...tzOpt() }); }
function fmtDay(d, long) { return d.toLocaleDateString("en-US", long ? { weekday: "long", month: "long", day: "numeric", ...tzOpt() } : { weekday: "short", month: "short", day: "numeric", ...tzOpt() }); }
function dayKey(d) { return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", ...tzOpt() }).format(d); }
function ago(ms) {
  const m = Math.round(ms / 6e4);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 48 ? `${h} h ago` : `${Math.round(h / 24)} days ago`;
}
function until(ms) {
  const m = Math.round(ms / 6e4);
  if (m < 60) return `in ${Math.max(m, 0)} min`;
  const h = Math.floor(m / 60);
  if (h < 36) return `in ${h} h ${m % 60} min`;
  return `in ${Math.round(h / 24)} days`;
}

/* ============================================================================
   Calendar-derived presentation state (no new data: read from calendar.json)
   ============================================================================ */
let calendar = null, calError = null;
function evTime(ev) { return ev.when_utc ? new Date(ev.when_utc) : parseLocalDate(ev.date); }
function parseLocalDate(iso) { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); }
const evIds = ev => [ev.primary, ...(ev.also || []).map(a => a.id)].filter(Boolean);
// Indicators printed in the last 24 h get the "new" marker; due-but-missing prints get "awaiting".
function freshness() {
  const out = { new: {}, wait: {}, next: {} };
  if (!calendar) return out;
  const now = Date.now();
  for (const ev of calendar.events) {
    const t = evTime(ev).getTime();
    for (const id of evIds(ev)) {
      if (ev.status === "released" && t <= now && now - t < DAY_MS) out.new[id] = ev;
      if (ev.status === "pending" || (ev.status === "upcoming" && t <= now)) out.wait[id] = ev;
      if (t > now && (!out.next[id] || t < evTime(out.next[id]).getTime())) out.next[id] = ev;
    }
  }
  return out;
}
function shortVal(v, ev) {
  if (v === null || v === undefined) return "–";
  const c = ev.primary && byId(ev.primary);
  if (c) return fmtVal(c, v);
  const u = ev.units || "", n = fmtNum(v, ev.decimals ?? 1, /m\/m|q\/q/.test(u));
  return u.startsWith("%") ? n + "%" : u.startsWith("k") ? n + "k" : n;
}
function dots(n) {
  const word = ["", "Low", "Medium", "High"][n] || "Low";
  return `<span class="dots" role="img" aria-label="${word} importance" title="${word} importance">${[1, 2, 3].map(i => i <= n ? "●" : `<span class="off">●</span>`).join("")}</span>`;
}
function dirGlyph(ev) {
  if (ev.status !== "released" || ev.actual === null || ev.previous === null || ev.actual === undefined || ev.previous === undefined) return "";
  return ev.actual > ev.previous ? `<span class="dir" aria-label="up from previous">▲</span>` : ev.actual < ev.previous ? `<span class="dir" aria-label="down from previous">▼</span>` : `<span class="dir" aria-label="unchanged">=</span>`;
}
function nextDecision(cid) {
  if (!calendar) return null;
  const now = new Date();
  return calendar.events.filter(e => e.primary === cid && evTime(e) > now).sort((a, b) => evTime(a) - evTime(b))[0] || null;
}

/* ---------- taxonomy (from latest.json; drives pillars, subcategories, cycle roles, tools) ---------- */
let taxonomy = null;
const pillarById = id => taxonomy && taxonomy.pillars.find(p => p.id === id);
const pillarByName = name => taxonomy && taxonomy.pillars.find(p => p.name === name);
const shownCountries = () => ui.country === "both" ? COUNTRIES : COUNTRIES.filter(([c]) => c === ui.country);
const countryName = code => (COUNTRIES.find(c => c[0] === code) || [code, code])[1];

const ICONS = {
  trend: '<path d="M2 12l4-4 3 2.5L14 4.5"/><path d="M10.5 4.5H14V8"/>',
  bars: '<path d="M3 13V9M6.5 13V6M10 13V8M13.5 13V3.5"/>',
  people: '<circle cx="6" cy="5.5" r="2.2"/><path d="M2 13c.4-2.4 2-3.6 4-3.6s3.6 1.2 4 3.6"/><circle cx="11.3" cy="6" r="1.7"/><path d="M11 9.6c1.6.1 2.6 1.1 3 3.1"/>',
  cart: '<path d="M1.8 2.5h2l1.6 7.5h7l1.4-5.5H4.6"/><circle cx="6.5" cy="13" r="1"/><circle cx="11.5" cy="13" r="1"/>',
  bank: '<path d="M2 6.2L8 2.5l6 3.7"/><path d="M3.5 7v5M6.5 7v5M9.5 7v5M12.5 7v5M2 13.5h12"/>',
  candles: '<path d="M4 2.5v11M8 3.5v10M12 2v12"/><rect x="2.8" y="5" width="2.4" height="5"/><rect x="6.8" y="7" width="2.4" height="4"/><rect x="10.8" y="4" width="2.4" height="5"/>',
  leading: '<path d="M2.5 4l5 4-5 4zM8.5 4l5 4-5 4z"/>',
  coincident: '<path d="M1.5 8h3l1.5-4 2.5 8 2-5.5 1 1.5h3"/>',
  lagging: '<path d="M2.6 5.5A6 6 0 1 1 2 8"/><path d="M2.3 2.5v3h3"/><path d="M8 5v3.2l2 1.3"/>',
  monitor: '<rect x="2" y="3" width="12" height="8.5" rx="1"/><path d="M5.5 14h5M8 11.5V14"/>',
  calendar: '<rect x="2" y="3" width="12" height="11" rx="1"/><path d="M2 6.5h12M5 1.8v2.4M11 1.8v2.4"/>',
  heatmap: '<rect x="2" y="2" width="5" height="5"/><rect x="9" y="2" width="5" height="5"/><rect x="2" y="9" width="5" height="5"/><rect x="9" y="9" width="5" height="5"/>',
  surprises: '<path d="M8 1.8l1.6 3.6 3.9.4-2.9 2.6.8 3.9L8 10.3l-3.4 2 .8-3.9L2.5 5.8l3.9-.4z"/>',
  chart: '<path d="M2 2v12h12"/><path d="M4.5 10l3-3.5 2.5 2 3.5-4.5"/>',
  divergence: '<path d="M8 14V8M8 8L3 2.5M8 8l5-5.5"/><path d="M3 5.5V2.5h3M13 5.5V2.5h-3"/>',
  nowcasting: '<circle cx="8" cy="8" r="5.8"/><path d="M8 4.5V8l2.5 1.5"/>',
  cycles: '<path d="M13.5 8A5.5 5.5 0 1 1 8 2.5"/><path d="M8 .8v3.4l2-1.7z"/>',
  chev: '<path d="M6 3.5L10.5 8 6 12.5"/>',
};
const icon = (name, size = 16) => `<svg class="ic" width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
