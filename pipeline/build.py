"""Fetch every mapped indicator and write the dashboard data files.

Outputs:
  data/latest.json          -> overview: one card per indicator + health score per country
  data/series/<id>.json     -> full display history per indicator (for drill-downs and charts)

Run locally:   FRED_API_KEY=xxxx python pipeline/build.py
"""
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from statistics import mean

import yaml

import sources
import transforms as T

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "indicators.yaml"
DATA = ROOT / "data"


KNOWN_FIELDS = {"id", "subcategory", "cycle", "country", "name", "source", "series", "freq", "transform", "units",
                "decimals", "release", "signal", "formula", "inputs", "table", "verify", "scale", "search",
                "field", "horizon", "groups", "threshold"}


def load_taxonomy():
    with open(ROOT / "config" / "taxonomy.yaml") as f:
        return yaml.safe_load(f)


def load_config():
    """Merge config/settings.yaml with every file in config/indicators/ (one per pillar).
    Each indicator gets `pillar` (id) and `category` (the pillar's short name, used for scoring).
    Falls back to the old single config/indicators.yaml if the folder doesn't exist."""
    folder = ROOT / "config" / "indicators"
    if not folder.is_dir():
        with open(CONFIG) as f:
            return yaml.safe_load(f)
    tax = load_taxonomy()
    pillars = {p["id"]: p for p in tax["pillars"]}
    roles = {r["id"] for r in tax.get("cycle_roles", [])}
    settings_file = ROOT / "config" / "settings.yaml"
    cfg = yaml.safe_load(settings_file.read_text()) if settings_file.exists() else {}
    cfg = cfg or {}
    cfg["indicators"] = []
    seen = set()
    for path in sorted(folder.glob("*.yaml")):
        data = yaml.safe_load(path.read_text()) or {}
        pid = data.get("pillar")
        if pid not in pillars:
            raise ValueError(f"{path.name}: unknown pillar '{pid}'")
        subs = {sc["id"] for sc in pillars[pid]["subcategories"]}
        for ind in data.get("indicators") or []:
            if ind["id"] in seen:
                raise ValueError(f"{path.name}: duplicate indicator id {ind['id']}")
            seen.add(ind["id"])
            stray = set(ind) - KNOWN_FIELDS
            if stray:   # usually an unquoted comma in a name, which YAML splits into a new key
                print(f"  warning: {ind['id']} has unexpected fields {sorted(stray)}; check for an unquoted comma")
            if ind.get("subcategory") not in subs:
                print(f"  warning: {ind['id']} has unknown subcategory {ind.get('subcategory')!r} for pillar {pid}")
            if ind.get("cycle") and ind["cycle"] not in roles:
                print(f"  warning: {ind['id']} has unknown cycle role {ind['cycle']!r}")
            ind["pillar"], ind["category"] = pid, pillars[pid]["name"]
            cfg["indicators"].append(ind)
    cfg["taxonomy"] = tax
    return cfg


def fetch_raw(ind, history_years):
    start = date.today().replace(year=date.today().year - history_years, month=1, day=1).isoformat()
    src, sid = ind["source"], ind["series"]
    if src == "fred":
        return sources.fred_series(sid, start)
    if src == "statcan":
        n = history_years * T.PERIODS_PER_YEAR.get(ind["freq"], 12) + 13
        return sources.statcan_series(sid, n, ind.get("table"))
    if src == "boc":
        return sources.boc_series(sid, start)
    if src == "fred_sep":
        return sources.fred_sep(sid)
    if src == "cftc":
        return sources.cftc_series(sid, ind["field"], start, ind.get("search"))
    if src == "ust_auction":
        return sources.ust_auction(sid, ind["field"], start)
    raise ValueError(f"Unknown source {src}")


def projection_fields(ind, meta, dec):
    """For SEP series: the card shows the median for one projection year (this year + horizon),
    compared with the same year in the previous SEP; the full paths travel with the card."""
    proj = meta.get("projection")
    if not proj:
        return {}
    year = date.today().year + int(ind.get("horizon", 0))
    key = f"{year}-01-01"
    latest, previous = dict(proj["latest"]), dict(proj["previous"])
    if key not in latest and proj["latest"]:   # e.g. early in a year, before the first SEP that includes it
        key = proj["latest"][0][0]; year = int(key[:4])
    v, pv = latest.get(key), previous.get(key)
    r = lambda x: None if x is None else round(x, dec) + 0.0
    return {"value": r(v), "prior_value": r(pv), "change": r(v - pv) if v is not None and pv is not None else None,
            "date": proj["latest_date"], "prior_date": proj["previous_date"], "year_ago_value": None,
            "projection": {"year": year, "latest_date": proj["latest_date"], "previous_date": proj["previous_date"],
                           "latest": [[d, x] for d, x in proj["latest"]], "previous": [[d, x] for d, x in proj["previous"]]}}


def build(cfg, fetch=fetch_raw, bds=None):
    years = cfg.get("defaults", {}).get("history_years", 15)
    display, metas, errors, skipped = {}, {}, [], []

    # 1) direct series
    for ind in cfg["indicators"]:
        if ind["source"] == "derived":
            continue
        if not ind.get("series"):
            skipped.append(ind["id"])
            continue
        try:
            if ind["source"] == "breadth":   # computed from a breakdown built earlier in this run
                import breakdowns as B
                if not bds or ind["series"] not in bds:
                    raise RuntimeError(f"breakdown {ind['series']} not available")
                raw, n = B.breadth_series(bds[ind["series"]], ind["groups"], ind["threshold"])
                meta = {"title": f"Share of {n} CPI components above {ind['threshold']}% y/y (calculated)"}
            else:
                raw, meta = fetch(ind, years)
            if ind.get("scale"):   # unit conversion only, e.g. 0.001 turns $ millions into $ billions
                raw = [(d, v * ind["scale"]) for d, v in raw]
            estimated = set()
            display[ind["id"]] = T.apply_transform(raw, ind.get("transform"), ind["freq"], estimated)
            if estimated:
                months = ", ".join(date.fromisoformat(d).strftime("%b %Y") for d in sorted(estimated))
                meta["note"] = (f"The source has no value for {months}, so year-over-year figures "
                                f"that compare against it use an estimate from the neighbouring months.")
            metas[ind["id"]] = meta
            print(f"  ok   {ind['id']:<16} {len(raw)} obs, latest {raw[-1][0] if raw else '-'}")
        except Exception as e:  # one bad series must not kill the run
            errors.append({"id": ind["id"], "error": sources._redact(e)[:300]})
            print(f"  FAIL {ind['id']:<16} {sources._redact(e)}")

    # 2) derived series
    for ind in cfg["indicators"]:
        if ind["source"] != "derived":
            continue
        missing = [i for i in ind["inputs"] if i not in display]
        if missing:
            errors.append({"id": ind["id"], "error": f"missing inputs {missing}"})
            continue
        display[ind["id"]] = T.derive(ind["formula"], [display[i] for i in ind["inputs"]])
        metas[ind["id"]] = {"title": f"Derived: {ind['formula']} of {', '.join(ind['inputs'])}"}

    # 3) cards, signals, health scores
    cards, by_country = [], {}
    for ind in cfg["indicators"]:
        pts = display.get(ind["id"])
        if not pts:
            continue
        dec = ind.get("decimals", 1)
        rule = ind.get("signal")
        signal = T.compute_signal(pts, rule, display)
        rule_text = T.describe_rule(rule, ind["freq"])
        if rule and rule["type"] == "real":
            d = display.get(rule["deflator"])
            gap = T.real_gap(pts, d)
            if gap is not None:
                infl = T.value_at_or_before(d, pts[-1][0])[1]
                rule_text += (f" Right now: {pts[-1][1]:.1f}% minus {infl:.1f}% inflation = "
                              f"{gap:+.1f} points.")
        if rule and rule.get("smooth"):
            n = rule["smooth"]
            rule_text += f" Current {n}-period average: {mean(v for _, v in pts[-n:]):+.2f}."
        meta = metas.get(ind["id"], {})
        proj = projection_fields(ind, meta, dec)
        cards.append({
            "id": ind["id"], "country": ind["country"], "category": ind["category"],
            "pillar": ind.get("pillar"), "subcategory": ind.get("subcategory"), "cycle": ind.get("cycle"),
            "name": ind["name"], "units": ind["units"], "freq": ind["freq"],
            "release": ind.get("release"), "signal": signal,
            "source": ind["source"], "source_url": meta.get("url"),
            "source_title": meta.get("title"), "last_updated": meta.get("last_updated"),
            "decimals": dec, "note": meta.get("note"),
            "signal_rule": rule_text,
            **T.summarize(pts, ind["freq"], dec),
            **proj,
        })
        by_country.setdefault(ind["country"], []).append((ind["category"], signal))

    health = {c: T.themed_health(pairs) for c, pairs in by_country.items()}

    series_out = {i: [[d, round(v, 4)] for d, v in pts] for i, pts in display.items()}
    latest = {"health": health, "cards": cards, "errors": errors, "unmapped": skipped,
              "taxonomy": cfg.get("taxonomy")}
    return latest, series_out


def write_if_changed(path, payload, stamp_key=None):
    """Only rewrite files whose content changed, so the bot doesn't commit noise."""
    if path.exists():
        old = json.loads(path.read_text())
        if stamp_key:
            old.pop(stamp_key, None)
        if old == payload:
            return False
    out = dict(payload)
    if stamp_key:
        out[stamp_key] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.write_text(json.dumps(out, indent=1))
    return True


def main():
    cfg = load_config()
    print("Fetching indicators...")
    bds = {}
    try:   # breakdowns first: some indicators (inflation breadth) are calculated from them
        import breakdowns
        bds = breakdowns.build_all(fetch_raw)
    except Exception as e:  # breakdowns must never block the data update
        print(f"  Breakdowns failed: {e}")
    latest, series = build(cfg, bds=bds)
    latest["breakdowns"] = {card: key for key, b in bds.items() for card in b["show_on"]}
    (DATA / "series").mkdir(parents=True, exist_ok=True)
    (DATA / "breakdowns").mkdir(parents=True, exist_ok=True)
    changed = write_if_changed(DATA / "latest.json", latest, stamp_key="generated_at")
    for sid, pts in series.items():
        changed |= write_if_changed(DATA / "series" / f"{sid}.json", {"id": sid, "points": pts})
    for key, b in bds.items():
        changed |= write_if_changed(DATA / "breakdowns" / f"{key}.json", b)
        print(f"  breakdown {key}: {sum(len(g['items']) for g in b['groups'])} components, {len(b['errors'])} errors")
    try:
        import econ_calendar
        print("Building calendar...")
        cal = econ_calendar.build(cfg, latest, {k: [tuple(p) for p in v] for k, v in series.items()})
        changed |= write_if_changed(DATA / "calendar.json", cal, stamp_key="generated_at")
        print(f"  {len(cal['events'])} calendar events, {len(cal['errors'])} calendar errors")
    except Exception as e:  # the calendar must never block the data update
        print(f"  Calendar failed: {e}")
    print(f"\n{len(latest['cards'])} cards built, {len(latest['errors'])} errors, "
          f"{len(latest['unmapped'])} unmapped. Files changed: {changed}")
    print("Health:", latest["health"])
    attempted = len(latest["cards"]) + len(latest["errors"])
    if attempted and len(latest["errors"]) > attempted / 2:
        sys.exit("More than half the indicators failed - check the log above.")


if __name__ == "__main__":
    main()
