"""Build data/calendar.json: recent and upcoming releases for the tracked indicators.

US dates come from FRED's official release schedule. Events FRED doesn't carry can be
listed in config/calendar_manual.yaml. Canadian schedules are added separately.
"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

import yaml

import schedules
import sources

ET = ZoneInfo("America/New_York")
LOOKBACK_DAYS = 14
LOOKAHEAD_DAYS = 120
ROOT = Path(__file__).resolve().parent.parent

# FRED release name (lower-case keyword) -> (usual time ET, importance 1-3)
US_RELEASE_RULES = [
    ("consumer price index", "08:30", 3),
    ("employment situation", "08:30", 3),
    ("gross domestic product", "08:30", 3),
    ("personal income", "08:30", 3),
    ("producer price index", "08:30", 2),
    ("retail", "08:30", 2),
    ("new residential construction", "08:30", 2),
    ("job openings", "10:00", 2),
    ("claims", "08:30", 2),
    ("surveys of consumers", "10:00", 1),
]
SKIP_RELEASES = ("h.15", "interest rate spreads", "selected interest rates")

# StatCan release title (exact, reference period removed) -> (calendar name, indicators, importance)
CA_RELEASES = [
    ("Labour Force Survey", "Labour Force Survey", ["ca_employment", "ca_unrate", "ca_wages"], 3),
    ("Consumer Price Index", "CPI", ["ca_cpi", "ca_cpi_trim", "ca_cpi_median"], 3),
    ("Gross domestic product, income and expenditure", "GDP (quarterly)", ["ca_gdp"], 3),
    ("Gross domestic product by industry", "GDP by industry (monthly)", ["ca_gdp_m"], 2),
    ("Retail trade", "Retail Trade", ["ca_retail"], 2),
    ("Industrial product and raw materials price indexes", "Industrial product prices", ["ca_ippi"], 1),
]
CA_SCHEDULE_FILE = ROOT / "data" / "ca_schedule.json"


def _rule(release_name):
    n = release_name.lower()
    for key, t, imp in US_RELEASE_RULES:
        if key in n:
            return t, imp
    return None, 1


def _utc(day, time_et):
    if not time_et:
        return None
    h, m = map(int, time_et.split(":"))
    local = datetime(*map(int, day.split("-")), h, m, tzinfo=ET)
    return local.astimezone(timezone.utc).isoformat(timespec="minutes").replace("+00:00", "Z")


def _add_months(iso, k):
    d = date.fromisoformat(iso)
    m = d.month - 1 + k
    return date(d.year + m // 12, m % 12 + 1, 1).isoformat()


def _period_label(iso, freq):
    d = date.fromisoformat(iso)
    if freq == "M":
        return d.strftime("%b %Y")
    if freq == "Q":
        return f"Q{(d.month - 1) // 3 + 1} {d.year}"
    if freq == "W":
        return f"week ending {d.strftime('%b %-d')}"
    return None


def _round(v, dec):
    return None if v is None else round(v, dec) + 0.0


def _refper_label(refper):
    """'third quarter 2026' -> 'Q3 2026'; 'November 2026' -> 'Nov 2026'."""
    if not refper:
        return None
    q = {"first": 1, "second": 2, "third": 3, "fourth": 4}
    m = __import__("re").match(r"(first|second|third|fourth) quarter (\d{4})", refper.lower())
    if m:
        return f"Q{q[m.group(1)]} {m.group(2)}"
    try:
        return datetime.strptime(refper, "%B %Y").strftime("%b %Y")
    except ValueError:
        return refper


def build_events(group, dates, cards, series, today, periods=None):
    """group: dict(country, name, time_et, importance, indicators[list of ids], source_url).
    periods: optional {date: label} from the publisher's own schedule."""
    ids = [i for i in group["indicators"] if i in cards]
    if not ids:
        return []
    if cards[ids[0]]["freq"] == "D":
        return _rate_decision_events(group, dates, ids, cards, series, today, periods or {})
    events = _period_events(group, dates, ids, cards, series, today)
    pts, dec = series.get(ids[0], []), cards[ids[0]].get("decimals", 1)
    for ev in events:
        expected = (periods or {}).get(ev["date"])
        if not expected:
            continue
        if ev["status"] == "released" and ev.get("period") != expected:
            # The publisher says this release covers `expected`, but our data doesn't have it yet.
            ev.update(status="pending", actual=None, previous=_round(pts[-1][1], dec) if pts else None)
        if ev["status"] != "released":
            ev["period"] = expected
    return events


def _rate_decision_events(group, dates, ids, cards, series, today, periods):
    """For policy rates: 'previous' is the rate before the decision, 'actual' the rate after."""
    pts, dec = series.get(ids[0], []), cards[ids[0]].get("decimals", 2)
    out = []
    for d in dates:
        ev = _base_event(group, d, ids, cards)
        before = [v for t, v in pts if t < d]
        after = [v for t, v in pts if t >= d]
        prev = before[-1] if before else None
        if d <= today.isoformat() and after:
            ev.update(status="released", actual=_round(after[0], dec), previous=_round(prev, dec))
        elif d <= today.isoformat():
            ev.update(status="pending", actual=None, previous=_round(pts[-1][1], dec) if pts else None)
        else:
            nxt = d == min([x for x in dates if x > today.isoformat()] or [d])
            ev.update(status="upcoming", actual=None, previous=_round(pts[-1][1], dec) if pts and nxt else None)
        ev["period"] = periods.get(d)
        out.append(ev)
    return out


def _period_events(group, dates, ids, cards, series, today):
    primary = cards[ids[0]]
    pts = series.get(ids[0], [])
    dec, freq = primary.get("decimals", 1), primary["freq"]
    dates = sorted(set(dates))
    lu = (primary.get("last_updated") or "")[:10]

    past = [d for d in dates if d <= today.isoformat()]
    future = [d for d in dates if d > today.isoformat()]
    gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(dates, dates[1:])]
    one_per_period = freq == "M" and (not gaps or median(gaps) >= 25)

    events = []
    # Past events: newest one whose data is in gets the latest value, the one before it the value before, etc.
    released_rank = 0
    for d in sorted(past, reverse=True):
        ev = _base_event(group, d, ids, cards)
        data_in = (lu and lu >= d) or (not lu and released_rank == 0 and pts) or released_rank > 0
        if data_in and released_rank > 0 and freq == "M" and not one_per_period:
            # several releases per period (e.g. preliminary + final): only the latest one is mapped
            ev.update(status="released", actual=None, previous=None, period=None)
        elif data_in and len(pts) > released_rank:
            k = released_rank
            ev.update(status="released",
                      actual=_round(pts[-1 - k][1], dec),
                      previous=_round(pts[-2 - k][1], dec) if len(pts) > k + 1 else None,
                      period=_period_label(pts[-1 - k][0], freq))
            released_rank += 1
        else:
            ev.update(status="pending", actual=None,
                      previous=_round(pts[-1][1], dec) if pts else None,
                      period=_period_label(_add_months(pts[-1][0], 1), freq) if pts and one_per_period else None)
        events.append(ev)
    # Upcoming events
    for j, d in enumerate(future):
        ev = _base_event(group, d, ids, cards)
        period = None
        if pts and one_per_period:
            pending = sum(1 for e in events if e["status"] == "pending")
            period = _period_label(_add_months(pts[-1][0], j + 1 + pending), freq)
        ev.update(status="upcoming", actual=None,
                  previous=_round(pts[-1][1], dec) if pts and j == 0 else None, period=period)
        events.append(ev)
    return events


def _base_event(group, d, ids, cards):
    primary = cards[ids[0]]
    return {
        "id": f"{group['country']}-{ids[0]}-{d}",
        "date": d, "time_et": group.get("time_et"), "when_utc": _utc(d, group.get("time_et")),
        "country": group["country"], "name": group["name"], "importance": group["importance"],
        "primary": ids[0], "units": primary["units"], "decimals": primary.get("decimals", 1),
        "also": [{"id": i, "name": cards[i]["name"], "value": cards[i]["value"],
                  "units": cards[i]["units"], "decimals": cards[i].get("decimals", 1)} for i in ids[1:]],
        "source_url": group.get("source_url"),
    }


def us_groups(cfg):
    """Group FRED indicators by the release they're published in."""
    groups = {}
    for ind in cfg["indicators"]:
        # Daily series (policy rate, yields) are updated every business day, so FRED's
        # release dates for them aren't events. FOMC meetings come from the Fed's calendar.
        if ind["source"] != "fred" or not ind.get("series") or ind["freq"] == "D" or not ind.get("release"):
            continue
        try:
            rel = sources.fred_series_release(ind["series"])
        except Exception as e:
            print(f"  calendar: no release for {ind['id']}: {e}")
            continue
        name = rel["name"].lower()
        if any(s in name for s in SKIP_RELEASES):
            continue
        g = groups.setdefault(rel["id"], {"country": "US", "release_id": rel["id"], "fred_name": rel["name"],
                                          "name": ind.get("release") or rel["name"], "indicators": [],
                                          "source_url": rel.get("link")})
        g["indicators"].append(ind["id"])
        g["time_et"], g["importance"] = _rule(rel["name"])
    return list(groups.values())


def manual_events(cards, series, today):
    path = ROOT / "config" / "calendar_manual.yaml"
    if not path.exists():
        return []
    items = (yaml.safe_load(path.read_text()) or {}).get("events") or []
    out = []
    lo = (today - timedelta(days=LOOKBACK_DAYS)).isoformat()
    for e in items:
        d = str(e["date"])
        if d < lo:
            continue
        g = {"country": e["country"], "name": e["name"], "time_et": e.get("time_et"),
             "importance": e.get("importance", 2), "indicators": e.get("indicators", [])}
        evs = build_events(g, [d], cards, series, today)
        if not evs:  # an event with no linked indicator still shows up
            evs = [{"id": f"{e['country']}-{e['name']}-{d}", "date": d, "time_et": g["time_et"],
                    "when_utc": _utc(d, g["time_et"]), "country": e["country"], "name": e["name"],
                    "importance": g["importance"], "primary": None, "also": [],
                    "status": "upcoming" if d > today.isoformat() else "released",
                    "actual": None, "previous": None, "period": None}]
        out += evs
    return out


def _load_json(path, default):
    try:
        import json
        return json.loads(path.read_text())
    except Exception:
        return default


def canada_events(cards, series, today, errors):
    """StatCan publishes ~2 weeks ahead, so every schedule seen is kept (pruned after 45 days)
    in data/ca_schedule.json; that way recent releases stay on the calendar."""
    import json
    known = {(e["date"], e["title"]): e for e in _load_json(CA_SCHEDULE_FILE, {}).get("entries", [])}
    try:
        for e in schedules.statcan_schedule():
            known[(e["date"], e["title"])] = e
    except Exception as ex:
        errors.append({"source": "Statistics Canada schedule", "error": str(ex)[:200]})
    cutoff = (today - timedelta(days=45)).isoformat()
    entries = sorted((e for e in known.values() if e["date"] >= cutoff), key=lambda e: (e["date"], e["title"]))
    CA_SCHEDULE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CA_SCHEDULE_FILE.write_text(json.dumps({"entries": entries}, indent=1))

    events = []
    for title, name, ids, imp in CA_RELEASES:
        hits = [e for e in entries if e["title"].lower() == title.lower()]
        if not hits:
            continue
        g = {"country": "CA", "name": name, "time_et": "08:30", "importance": imp, "indicators": ids,
             "source_url": schedules.STATCAN_URL}
        periods = {e["date"]: _refper_label(e["refper"]) for e in hits}
        events += build_events(g, list(periods), cards, series, today, periods)
    return events


CB_SCHEDULE_FILE = ROOT / "data" / "cb_schedule.json"
# Known decision dates used only until the first successful read is saved.
CB_SEED = {"boc": [{"date": "2026-12-09", "mpr": False}], "fomc": ["2026-12-09"]}


def _cached_schedule(key, fetch, errors, label):
    """Fresh schedule when the page can be read (saved for later); otherwise the last saved one."""
    import json
    cache = _load_json(CB_SCHEDULE_FILE, {}) or {}
    try:
        fresh = fetch()
        cache[key] = fresh
        cache[key + "_checked"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        CB_SCHEDULE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CB_SCHEDULE_FILE.write_text(json.dumps(cache, indent=1))
        return fresh
    except Exception as ex:
        saved = cache.get(key) or CB_SEED[key]
        errors.append({"source": label, "error": f"{str(ex)[:150]}; using the schedule saved "
                                                 f"{cache.get(key + '_checked', 'in the code')}"})
        return saved


def central_bank_events(cards, series, today, errors, start, end):
    events = []
    try:
        boc_all = _cached_schedule("boc", schedules.boc_rate_dates, errors, "Bank of Canada schedule")
        boc = [b for b in boc_all if start <= b["date"] <= end]
        g = {"country": "CA", "name": "BoC rate decision", "time_et": "09:45", "importance": 3,
             "indicators": ["ca_policy"], "source_url": schedules.BOC_URL}
        events += build_events(g, [b["date"] for b in boc], cards, series, today,
                               {b["date"]: "with Monetary Policy Report" for b in boc if b["mpr"]})
    except Exception as ex:
        errors.append({"source": "Bank of Canada schedule", "error": str(ex)[:200]})
    try:
        fomc_all = _cached_schedule("fomc", schedules.fomc_dates, errors, "Federal Reserve calendar")
        fomc = [d for d in fomc_all if start <= d <= end]
        g = {"country": "US", "name": "FOMC rate decision", "time_et": "14:00", "importance": 3,
             "indicators": ["us_policy"], "source_url": schedules.FED_URL}
        events += build_events(g, fomc, cards, series, today)
    except Exception as ex:
        errors.append({"source": "Federal Reserve calendar", "error": str(ex)[:200]})
    return events


def build(cfg, latest, series, today=None):
    today = today or datetime.now(ET).date()
    start = (today - timedelta(days=LOOKBACK_DAYS)).isoformat()
    end = (today + timedelta(days=LOOKAHEAD_DAYS)).isoformat()
    cards = {c["id"]: c for c in latest["cards"]}
    events, errors = [], []
    for g in us_groups(cfg):
        try:
            dates = sources.fred_release_dates(g["release_id"], start, end)
            events += build_events(g, dates, cards, series, today)
            print(f"  calendar: {g['name']:<28} {len(dates)} dates")
        except Exception as e:
            errors.append({"source": g["name"], "error": sources._redact(e)[:200]})
    try:
        events += canada_events(cards, series, today, errors)
    except Exception as e:
        errors.append({"source": "Canadian calendar", "error": str(e)[:200]})
    events += central_bank_events(cards, series, today, errors, start, end)
    try:
        events += manual_events(cards, series, today)
    except Exception as e:
        errors.append({"source": "calendar_manual.yaml", "error": str(e)[:200]})
    # The same event can come from two sources (e.g. FOMC from FRED and from the Fed): keep the first.
    seen, unique = set(), []
    for e in events:
        key = (e["country"], e.get("primary") or e["name"], e["date"])
        if key not in seen:
            seen.add(key)
            unique.append(e)
    events = unique
    for e in errors:
        print(f"  calendar warning: {e['source']}: {e['error']}")
    events.sort(key=lambda e: (e["date"], e.get("time_et") or "99:99", -e["importance"], e["name"]))
    return {"today": today.isoformat(), "events": events, "errors": errors}
