"""Build data/calendar.json: recent and upcoming releases for the tracked indicators.

US dates come from FRED's official release schedule. Events FRED doesn't carry can be
listed in config/calendar_manual.yaml. Canadian schedules are added separately.
"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

import yaml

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
    ("fomc", "14:00", 3),
    ("producer price index", "08:30", 2),
    ("retail", "08:30", 2),
    ("new residential construction", "08:30", 2),
    ("job openings", "10:00", 2),
    ("claims", "08:30", 2),
    ("surveys of consumers", "10:00", 1),
]
SKIP_RELEASES = ("h.15", "interest rate spreads", "selected interest rates")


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


def build_events(group, dates, cards, series, today):
    """group: dict(country, name, time_et, importance, indicators[list of ids], source_url)."""
    ids = [i for i in group["indicators"] if i in cards]
    if not ids:
        return []
    primary = cards[ids[0]]
    pts = series.get(ids[0], [])
    dec, freq = primary.get("decimals", 1), primary["freq"]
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
        if ind["source"] != "fred" or not ind.get("series"):
            continue
        try:
            rel = sources.fred_series_release(ind["series"])
        except Exception as e:
            print(f"  calendar: no release for {ind['id']}: {e}")
            continue
        name = rel["name"].lower()
        if any(s in name for s in SKIP_RELEASES):
            continue
        if ind["freq"] == "D" and "fomc" not in name:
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
            errors.append({"source": g["name"], "error": str(e)[:200]})
    try:
        events += manual_events(cards, series, today)
    except Exception as e:
        errors.append({"source": "calendar_manual.yaml", "error": str(e)[:200]})
    events.sort(key=lambda e: (e["date"], e.get("time_et") or "99:99", -e["importance"], e["name"]))
    return {"today": today.isoformat(), "events": events, "errors": errors}
