"""Check that every series ID points at the data we think it does.

Prints a table of: our name | source | ID | the source's own title | latest date & value.
In GitHub Actions the table also appears on the run's summary page.
"""
import os

import sources
from build import load_config, fetch_raw

def suggestions(item):
    """For a FRED series that failed, list likely replacements from a FRED search."""
    if item.get("source") != "fred":
        return []
    try:
        hits = sources.fred_search(item.get("search") or item["name"])
    except Exception as e:
        return [f"| ↳ search failed | | | {sources._redact(e)[:100]} | | | |"]
    return [f"| ↳ suggestion | fred | {h['id']} | {h['title'].replace('|', '/')} ({h['sa']}, {h['freq']}) | {h['end']} | | |"
            for h in hits] or ["| ↳ no suggestions | | | | | | |"]


rows = ["| Indicator | Source | ID | Source's title | Latest | Value | Flag |",
        "|---|---|---|---|---|---|---|"]
cfg = load_config()
for ind in cfg["indicators"]:
    if ind["source"] == "derived":
        continue
    if ind["source"] == "breadth":
        rows.append(f"| {ind['name']} ({ind['country']}) | breadth | {ind['series']} | calculated during the update from the "
                    f"{ind['series']} breakdown (groups: {', '.join(ind['groups'])}) | | | |")
        continue
    if not ind.get("series"):
        rows.append(f"| {ind['name']} ({ind['country']}) | {ind['source']} | — | not mapped yet (table {ind.get('table', '?')}) | | | TODO |")
        continue
    try:
        raw, meta = fetch_raw(ind, 2)
        last = raw[-1] if raw else ("-", "-")
        if meta.get("projection"):   # SEP: show the latest SEP date, not the last projection year
            last = (f"SEP {meta['projection']['latest_date']}", f"path {', '.join(str(v) for _, v in raw)}")
        flag = "check" if ind.get("verify") else ""
        units = f" [{meta['source_units']}]" if meta.get("source_units") else ""
        rows.append(f"| {ind['name']} ({ind['country']}) | {ind['source']} | {ind['series']} | "
                    f"{(meta.get('title') or '?').replace('|', '/')}{units} | {last[0]} | {last[1]} | {flag} |")
    except Exception as e:
        rows.append(f"| {ind['name']} ({ind['country']}) | {ind['source']} | {ind['series']} | ERROR: {sources._redact(e)[:120]} | | | FIX |")
        rows += suggestions(ind)

# Breakdown components (config/breakdowns.yaml)
try:
    import breakdowns
    for key, spec in breakdowns.load_config().items():
        for c in breakdowns.components(spec):
            ind = {"id": c["id"], "source": c["source"], "series": c["series"], "freq": "M", "table": c.get("table")}
            try:
                raw, meta = fetch_raw(ind, 2)
                last = raw[-1] if raw else ("-", "-")
                rows.append(f"| {c['name']} ({key}) | {c['source']} | {c['series']} | "
                            f"{(meta.get('title') or '?').replace('|', '/')} | {last[0]} | {last[1]} | |")
            except Exception as e:
                rows.append(f"| {c['name']} ({key}) | {c['source']} | {c['series']} | ERROR: {sources._redact(e)[:120]} | | | FIX |")
                rows += suggestions(c)
except Exception as e:
    rows.append(f"| breakdowns | | | ERROR: {sources._redact(e)[:120]} | | | FIX |")

table = "\n".join(rows)
print(table)
summary = os.environ.get("GITHUB_STEP_SUMMARY")
if summary:
    with open(summary, "a") as f:
        f.write("## Series validation\n\n" + table + "\n")
