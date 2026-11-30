/* ============================================================================
   Release calendar (event logic unchanged; one header, ET by default)
   ============================================================================ */
const calState = { range: "next30", country: "all", key: false };
try { Object.assign(calState, JSON.parse(localStorage.getItem("econ-cal") || "{}")); } catch (e) {}
function startOfWeek(d) { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; }
function rangeBounds(r) {
  const now = new Date(), today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (r === "recent") return [new Date(today - 14 * DAY_MS), now];
  if (r === "week") { const s = startOfWeek(today); return [s, new Date(+s + 7 * DAY_MS)]; }
  if (r === "nextweek") { const s = new Date(+startOfWeek(today) + 7 * DAY_MS); return [s, new Date(+s + 7 * DAY_MS)]; }
  if (r === "all") return [today, new Date(+today + 400 * DAY_MS)];
  return [today, new Date(+today + 31 * DAY_MS)];
}
function filteredEvents() {
  const [lo, hi] = rangeBounds(calState.range);
  return calendar.events.filter(ev => {
    const t = evTime(ev);
    return t >= lo && t < hi && (calState.country === "all" || ev.country === calState.country) && (!calState.key || ev.importance >= 3);
  });
}
function eventRow(ev) {
  const t = evTime(ev), past = t <= new Date();
  const name = ev.primary ? `<button class="ev-btn" data-id="${ev.primary}">${esc(ev.name)}</button>` : `<span class="ev-name">${esc(ev.name)}</span>`;
  const also = ev.also && ev.also.length ? `<span class="ev-also">Also: ${ev.also.map(a => esc(a.name)).join(", ")}</span>` : "";
  let act = "–";
  if (ev.status === "released") act = `<span class="actual">${shortVal(ev.actual, ev)}</span>${dirGlyph(ev)}`;
  else if (ev.status === "pending" || (past && ev.status === "upcoming")) act = `<span class="due">Awaiting data</span>`;
  return `<tr class="${past ? "past" : ""}">
    <td class="num" style="text-align:left">${ev.when_utc ? fmtClock(t) : "All day"}</td><td><span class="chip">${ev.country}</span></td>
    <td class="evc">${name}${ev.period ? `<span class="ev-period">${esc(ev.period)}</span>` : ""}${also}</td>
    <td class="imp">${dots(ev.importance)}</td><td class="num act">${act}</td><td class="num prev">${shortVal(ev.previous, ev)}</td></tr>`;
}
function renderCalendar(scrollToday) {
  const box = $("#calview");
  if (!calendar) {
    box.innerHTML = `<div class="status"><strong>${calError ? "The calendar file didn’t load." : "Loading the calendar…"}</strong>
      ${calError ? "It’s created by the data update. Run “Update economic data” once, then reload this page." : ""}</div>`;
    return;
  }
  try { localStorage.setItem("econ-cal", JSON.stringify(calState)); } catch (e) {}
  const seg = (key, opts) => `<div class="seg" role="group">${opts.map(([v, l]) =>
    `<button type="button" data-k="${key}" data-v="${v}" aria-pressed="${calState[key] === v}">${l}</button>`).join("")}</div>`;
  const evs = filteredEvents();
  const now = new Date(), todayKey = dayKey(now);
  const days = {};
  evs.forEach(ev => (days[dayKey(evTime(ev))] ||= []).push(ev));
  const noCA = !calendar.events.some(e => e.country === "CA") && calState.country !== "US";
  let nowPlaced = false;
  const body = Object.keys(days).sort().map(k => {
    const first = evTime(days[k][0]);
    const rows = days[k].map(ev => {
      let pre = "";
      if (!nowPlaced && k === todayKey && evTime(ev) > now) { pre = `<tr class="nowline" aria-hidden="true"><td colspan="6"></td></tr>`; nowPlaced = true; }
      return pre + eventRow(ev);
    }).join("");
    return `<tr class="dayrow" ${k === todayKey ? 'id="cal-today"' : ""}><td colspan="6">${fmtDay(first, true)}${k === todayKey ? `<span class="today">Today</span>` : ""}</td></tr>${rows}`;
  }).join("");
  box.innerHTML = `<section class="panel">
    <div class="cal-controls">
      ${seg("range", [["recent", "Recent"], ["week", "This week"], ["nextweek", "Next week"], ["next30", "Next 30 days"], ["all", "All upcoming"]])}
      ${seg("country", [["all", "All"], ["US", "United States"], ["CA", "Canada"]])}
      <label class="check"><input type="checkbox" id="key-only" ${calState.key ? "checked" : ""}> Key releases only</label>
    </div>
    <div class="cal-info">Times in ${esc(tzLabel())} (switch at the top right). Select an event to see its history; the blue line marks now.
      ${noCA ? "Canadian release dates aren’t available right now." : calState.country !== "US" ? "Statistics Canada announces its release dates about two weeks ahead, so later Canadian dates fill in as they’re announced." : ""}</div>
    ${body ? `<table class="cal"><thead><tr><th class="c-t">Time</th><th class="c-c">Country</th><th>Event</th><th class="c-i">Importance</th>
      <th class="c-a num">Actual</th><th class="c-p num">Previous</th></tr></thead><tbody>${body}</tbody></table>`
      : `<div class="cal-empty">No releases in this period. Try a wider range or another country.</div>`}
  </section>`;
  box.querySelectorAll(".seg button").forEach(b => b.addEventListener("click", () => {
    calState[b.dataset.k] = b.dataset.v; renderCalendar();
  }));
  $("#key-only", box).addEventListener("change", e => { calState.key = e.target.checked; renderCalendar(); });
  if (scrollToday) { const t = $("#cal-today"); if (t) t.scrollIntoView({ block: "start" }); window.scrollBy(0, -60); }
}
