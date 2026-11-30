/* ============================================================================
   Views and routing
     #/                 overview (home)          #/p/<pillar>   pillar page
     #/cycle[/<role>]   business cycle           #monitor       live data monitor
     #calendar          release calendar         #<indicator>   detail drawer over the current view
   ============================================================================ */
let view = "home", pageRoute = { name: "home" };

function parseRoute(h) {
  if (h === "calendar") return { name: "calendar" };
  if (h === "monitor") return { name: "monitor" };
  const m = /^\/p\/([\w-]+)/.exec(h);
  if (m) return { name: "pillar", arg: m[1] };
  const c = /^\/cycle(?:\/([\w-]+))?/.exec(h);
  if (c) return { name: "cycle", arg: c[1] || "" };
  return { name: "home" };
}
const routeHash = r => r.name === "calendar" ? "#calendar" : r.name === "monitor" ? "#monitor"
  : r.name === "pillar" ? `#/p/${r.arg}` : r.name === "cycle" ? `#/cycle${r.arg ? "/" + r.arg : ""}` : "#/";

function renderCurrent() {
  if (!latestData) return;
  if (view === "monitor") renderMonitor();
  else if (view === "calendar") renderCalendar();
  else renderPage(pageRoute);
}
function setView(r, scroll = true) {
  const v = ["calendar", "monitor"].includes(r.name) ? r.name : "page";
  view = v === "page" ? r.name : v;
  pageRoute = r;
  $("#app").hidden = v !== "monitor";
  $("#calview").hidden = v !== "calendar";
  $("#page").hidden = v !== "page";
  const navKey = v === "page" ? "home" : v;
  document.querySelectorAll("nav.views a").forEach(a =>
    a.dataset.view === navKey ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  const p = r.name === "pillar" && pillarById(r.arg);
  document.title = v === "calendar" ? "Release calendar, US & Canada" : v === "monitor" ? "Live data monitor, US & Canada"
    : p ? `${p.long}, US & Canada` : r.name === "cycle" ? "Business cycle, US & Canada" : "US & Canada macro";
  if (v === "calendar") renderCalendar(true);
  else if (v === "monitor") renderMonitor();
  else renderPage(r);
  if (scroll) window.scrollTo(0, 0);
}
function route() {
  const h = decodeURIComponent(location.hash.slice(1));
  if (h && cards.some(c => c.id === h)) { openDetail(h); return; }   // detail opens over the current view
  setView(parseRoute(h));
  if ($("#detail").open) $("#detail").close();
}
window.addEventListener("hashchange", route);
$("#detail").addEventListener("close", () => {
  const back = view === "calendar" ? "#calendar" : view === "monitor" ? "#monitor" : routeHash(pageRoute);
  if (location.hash !== back) history.replaceState(null, "", back);
  detailSetRange = null;
});
$("#detail").addEventListener("click", e => { if (e.target.id === "detail") e.target.close(); });
function go(v) {
  if ($("#detail").open) $("#detail").close();
  location.hash = v === "calendar" ? "calendar" : v === "monitor" ? "monitor" : "/";
}

/* country switch (US | Canada | Compare): applies to every view, remembered */
function setCountry(c) {
  ui.country = c; saveUI();
  document.querySelectorAll("[data-country]").forEach(b => b.setAttribute("aria-pressed", b.dataset.country === c));
  renderCurrent();
}
document.querySelectorAll("[data-country]").forEach(b => b.addEventListener("click", () => setCountry(b.dataset.country)));
document.querySelectorAll("[data-country]").forEach(b => b.setAttribute("aria-pressed", b.dataset.country === ui.country));
document.querySelectorAll("[data-tz]").forEach(b => b.addEventListener("click", () => {
  ui.tz = b.dataset.tz; saveUI(); renderHeader(); renderCurrent();
}));

/* keyboard: H / M / C views, U / A / B country, / filter, J K step, 1–4 ranges, Esc close (native) */
document.addEventListener("keydown", e => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const typing = /input|textarea|select/i.test(document.activeElement?.tagName || "");
  if (typing) return;
  const open = $("#detail").open, k = e.key.toLowerCase();
  if (open && (k === "j" || k === "k")) { e.preventDefault(); step(k === "j" ? 1 : -1); return; }
  if (open && ["1", "2", "3", "4"].includes(k) && detailSetRange) { detailSetRange(["2Y", "5Y", "10Y", "All"][+k - 1]); return; }
  if (open) return;
  if (k === "h") { go("home"); return; }
  if (k === "m") { go("monitor"); return; }
  if (k === "c") { go("calendar"); return; }
  if (k === "u") { setCountry("US"); return; }
  if (k === "a") { setCountry("CA"); return; }
  if (k === "b") { setCountry("both"); return; }
  if (k === "/") {
    e.preventDefault();
    if (view === "monitor") $("#filter")?.focus();
    else { go("monitor"); setTimeout(() => $("#filter")?.focus(), 50); }
  }
});

/* ============================================================================
   Load data (unchanged sources) and keep relative times fresh
   ============================================================================ */
fetch(`data/calendar.json?v=${Date.now()}`)
  .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
  .then(c => { calendar = c; if (latestData) renderCurrent(); })
  .catch(e => { calError = e; if (latestData) renderCurrent(); });

fetch(`data/latest.json?v=${Date.now()}`)
  .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
  .then(d => {
    render(d);
    // Old bookmarks: an empty hash used to mean the monitor; it now opens the overview.
    route();
  })
  .catch(err => {
    $("#page").innerHTML = `<div class="status"><strong>The data file didn’t load (${esc(err.message)}).</strong>
      Open this page from its GitHub Pages address rather than as a file on your computer, and check that data/latest.json exists in the repository.</div>`;
  });

setInterval(() => {   // countdowns, "x min ago" and NEW markers age without a reload
  renderHeader();
  if (latestData && !$("#detail").open && document.activeElement?.id !== "filter" && view !== "calendar") renderCurrent();
}, 60000);
