"""Build data/breakdowns/<key>.json from config/breakdowns.yaml.

Each file holds, per component: latest y/y, prior y/y, latest m/m (optional),
plus the y/y history (last 10 years) so the dashboard can chart it.
"""
from datetime import date
from pathlib import Path

import yaml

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


def build_one(key, spec, fetch, years):
    groups, series, errors, notes = [], {}, [], set()
    for g in spec.get("groups", []):
        items = []
        for c in g.get("items") or []:
            if not c.get("series"):
                continue
            ind = {"id": c["id"], "source": c["source"], "series": c["series"], "freq": "M",
                   "table": c.get("table")}
            try:
                raw, _ = fetch(ind, years)
            except Exception as e:
                errors.append({"id": c["id"], "error": str(e)[:200]})
                print(f"  FAIL breakdown {c['id']}: {e}")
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
