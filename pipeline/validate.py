"""Check that every series ID points at the data we think it does.

Prints a table of: our name | source | ID | the source's own title | latest date & value.
In GitHub Actions the table also appears on the run's summary page.
"""
import os

from build import load_config, fetch_raw

rows = ["| Indicator | Source | ID | Source's title | Latest | Value | Flag |",
        "|---|---|---|---|---|---|---|"]
cfg = load_config()
for ind in cfg["indicators"]:
    if ind["source"] == "derived":
        continue
    if not ind.get("series"):
        rows.append(f"| {ind['name']} ({ind['country']}) | {ind['source']} | — | not mapped yet (table {ind.get('table', '?')}) | | | TODO |")
        continue
    try:
        raw, meta = fetch_raw(ind, 2)
        last = raw[-1] if raw else ("-", "-")
        flag = "check" if ind.get("verify") else ""
        rows.append(f"| {ind['name']} ({ind['country']}) | {ind['source']} | {ind['series']} | "
                    f"{(meta.get('title') or '?').replace('|', '/')} | {last[0]} | {last[1]} | {flag} |")
    except Exception as e:
        rows.append(f"| {ind['name']} ({ind['country']}) | {ind['source']} | {ind['series']} | ERROR: {str(e)[:120]} | | | FIX |")

table = "\n".join(rows)
print(table)
summary = os.environ.get("GITHUB_STEP_SUMMARY")
if summary:
    with open(summary, "a") as f:
        f.write("## Series validation\n\n" + table + "\n")
