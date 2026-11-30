"""Build data/breakdowns/<key>.json from config/breakdowns.yaml.

Three kinds of breakdown (spec "metric"):
  yoy     (default) each component's y/y % change, prior y/y, optional m/m. Charted as y/y.
  change  each component's change in level vs the prior month (e.g. jobs added),
          its 3-month average and y/y % growth. Charted as monthly changes.
  level   each component's value (e.g. an unemployment rate), change vs prior month and
          vs a year earlier. Charted as the level.
  contrib the series already are contributions in percentage points (e.g. BEA's
          contributions to GDP growth): latest, previous, 4-period average. Charted as is.
  growth  component levels: approximate contribution to the % change of `total`,
          plus the component's own m/m and y/y growth. Charted as m/m %.
"""
from datetime import date
from statistics import mean
from pathlib import Path

import yaml

import sources
import transforms as T

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "breakdowns.yaml"
HISTORY_YEARS = 10


def load_config():
    if not CONFIG.exists():
        return {}
    return yaml.safe_load(CONFIG.read_text()) or {}


def components(spec):
    return [c for g in spec.get("groups", []) for c in (g.get("items") or []) if c.get("series")]


def _r(v, d=1):
    return None if v is None else round(v, d) + 0.0


def _year_ago(points):
    """Value from about a year before the last point (same month), if present."""
    last = date.fromisoformat(points[-1][0])
    target = last.replace(year=last.year - 1).isoformat()
    return next((v for d, v in points if d == target), None)


def _item_change(c, raw, dec):
    diff = T.apply_transform(raw, "diff", "M")
    yoy = T.apply_transform(raw, "yoy", "M")
    if len(diff) < 3:
        return None, None
    item = {"id": c["id"], "name": c["name"], "date": diff[-1][0],
            "change": _r(diff[-1][1], dec), "change_prior": _r(diff[-2][1], dec),
            "avg3": _r(mean(v for _, v in diff[-3:]), dec),
            "yoy": _r(yoy[-1][1]) if yoy and yoy[-1][0] == diff[-1][0] else None}
    return item, [[d, round(v, 2)] for d, v in diff]


def _item_level(c, raw, dec):
    if len(raw) < 2:
        return None, None
    ya = _year_ago(raw)
    item = {"id": c["id"], "name": c["name"], "date": raw[-1][0], "value": _r(raw[-1][1], dec),
            "change": _r(raw[-1][1] - raw[-2][1], dec),
            "change_yoy": _r(raw[-1][1] - ya, dec) if ya is not None else None}
    return item, [[d, round(v, 3)] for d, v in raw]


def _item_contrib(c, raw, dec):
    if len(raw) < 2:
        return None, None
    item = {"id": c["id"], "name": c["name"], "date": raw[-1][0], "value": _r(raw[-1][1], dec),
            "prior": _r(raw[-2][1], dec), "avg4": _r(mean(v for _, v in raw[-4:]), dec)}
    return item, [[d, round(v, 3)] for d, v in raw]


def _item_growth(c, raw, dec, total):
    """Contribution of a component to the total's % change: its level change / total's prior level."""
    tot = dict(total)
    mom = T.apply_transform(raw, "mom", "M")
    yoy = T.apply_transform(raw, "yoy", "M")
    if len(raw) < 2 or not mom:
        return None, None
    (d0, v0), (d1, v1) = raw[-2], raw[-1]
    contrib = (v1 - v0) / tot[d0] * 100 if tot.get(d0) else None
    item = {"id": c["id"], "name": c["name"], "date": d1, "contrib": _r(contrib, 3),
            "mom": _r(mom[-1][1], 2), "yoy": _r(yoy[-1][1]) if yoy and yoy[-1][0] == d1 else None}
    return item, [[d, round(v, 3)] for d, v in mom]


def build_one(key, spec, fetch, years):
    groups, series, errors, notes = [], {}, [], set()
    metric, dec = spec.get("metric", "yoy"), spec.get("decimals", 1)
    freq = spec.get("freq", "M")
    total = None
    if metric == "growth":
        t = spec["total"]
        total, _ = fetch({"id": f"{key}_total", "source": t["source"], "series": t["series"],
                          "freq": freq, "table": t.get("table")}, years)
    for g in spec.get("groups", []):
        items = []
        for c in g.get("items") or []:
            if not c.get("series"):
                continue
            ind = {"id": c["id"], "source": c["source"], "series": c["series"], "freq": freq,
                   "table": c.get("table")}
            try:
                raw, _ = fetch(ind, years)
            except Exception as e:
                errors.append({"id": c["id"], "error": sources._redact(e)[:200]})
                print(f"  FAIL breakdown {c['id']}: {sources._redact(e)}")
                continue
            if metric in ("change", "level", "contrib", "growth"):
                if metric == "growth":
                    item, hist = _item_growth(c, raw, dec, total)
                else:
                    item, hist = {"change": _item_change, "level": _item_level, "contrib": _item_contrib}[metric](c, raw, dec)
                if not item:
                    errors.append({"id": c["id"], "error": "not enough history"})
                    continue
                items.append(item)
                cutoff = f"{int(item['date'][:4]) - HISTORY_YEARS}{item['date'][4:]}"
                series[c["id"]] = [p for p in hist if p[0] >= cutoff]
                continue
            est = set()
            yoy = T.apply_transform(raw, "yoy", "M", est)
            notes |= est
            if not yoy:
                errors.append({"id": c["id"], "error": "not enough history"})
                continue
            mom = T.apply_transform(raw, "mom", "M") if spec.get("mom") else []
            mom_latest = mom[-1][1] if mom and mom[-1][0] == yoy[-1][0] else None
            items.append({
                "id": c["id"], "name": c["name"], "date": yoy[-1][0],
                "yoy": _r(yoy[-1][1]), "yoy_prior": _r(yoy[-2][1]) if len(yoy) > 1 else None,
                "mom": _r(mom_latest),
            })
            cutoff = date.fromisoformat(yoy[-1][0]).replace(year=date.fromisoformat(yoy[-1][0]).year - HISTORY_YEARS).isoformat()
            series[c["id"]] = [[d, round(v, 2)] for d, v in yoy if d >= cutoff]
        if items:
            groups.append({"name": g["name"], "items": items})
    if not groups:
        return None
    note = None
    if notes:
        months = ", ".join(date.fromisoformat(d).strftime("%b %Y") for d in sorted(notes))
        note = (f"Some components have no value for {months}; year-over-year figures that "
                f"depend on it use an estimate from the neighbouring months.")
    latest = max(i["date"] for g in groups for i in g["items"])
    return {"key": key, "title": spec.get("title"), "show_on": spec.get("show_on", []),
            "metric": metric, "units": spec.get("units"), "decimals": dec, "freq": freq,
            "source_note": spec.get("source_note"), "mom": bool(spec.get("mom")),
            "date": latest, "note": note, "groups": groups, "series": series, "errors": errors}


def build_all(fetch, years=HISTORY_YEARS + 2):
    out = {}
    for key, spec in load_config().items():
        if not components(spec):
            continue
        print(f"Building breakdown {key}...")
        b = build_one(key, spec, fetch, years)
        if b:
            out[key] = b
    return out


def breadth_series(b, groups, threshold, min_share=0.8):
    """Monthly share (%) of the components in `groups` whose y/y rate exceeds `threshold`.
    A month counts only if at least `min_share` of the components have data for it."""
    items = [i["id"] for g in b["groups"] if g["name"] in groups for i in g["items"]]
    if not items:
        raise RuntimeError(f"no components in groups {groups}")
    hist = {i: dict(map(tuple, b["series"].get(i, []))) for i in items}
    dates = sorted({d for h in hist.values() for d in h})
    out = []
    for d in dates:
        vals = [h[d] for h in hist.values() if d in h]
        if len(vals) >= min_share * len(items):
            out.append((d, 100 * sum(v > threshold for v in vals) / len(vals)))
    return out, len(items)
