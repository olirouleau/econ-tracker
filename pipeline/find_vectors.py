"""Find Statistics Canada vector IDs.

Downloads each table's full CSV from StatCan and lists the series (vectors) whose
description contains all the keywords, with the latest date and value.
Results go to the GitHub Actions run summary (and the log).

Usage:
  python pipeline/find_vectors.py                       # runs the built-in list below
  python pipeline/find_vectors.py 20-10-0008-01 "retail trade" "seasonally adjusted"
"""
import csv
import io
import os
import sys
import zipfile

import requests

WDS = "https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/{pid}/en"
SKIP = {"REF_DATE", "GEO", "DGUID", "UOM", "UOM_ID", "SCALAR_FACTOR", "SCALAR_ID", "VECTOR",
        "COORDINATE", "VALUE", "STATUS", "SYMBOL", "TERMINATED", "DECIMALS"}
MAX_ROWS = 40

# What we still need: (label, table, keywords that must all appear)
SEARCHES = [
    ("CA real GDP, quarterly", "36-10-0104-01", ["gross domestic product at market prices", "chained"]),
    ("CA real GDP, monthly", "36-10-0434-01", ["all industries", "chained", "seasonally adjusted"]),
    ("CA retail sales", "20-10-0008-01", ["retail trade", "seasonally adjusted"]),
    ("CA housing starts", "34-10-0158-01", ["total"]),
    ("CA average hourly wages", "14-10-0063-01", ["average hourly wage rate", "total employees"]),
    ("CA IPPI", "18-10-0266-01", ["total"]),
]


def download_table(table):
    pid = table.replace("-", "")[:8]
    r = requests.get(WDS.format(pid=pid), timeout=60, headers={"User-Agent": "econ-tracker/1.0"})
    r.raise_for_status()
    zip_url = r.json()["object"]
    z = requests.get(zip_url, timeout=600, headers={"User-Agent": "econ-tracker/1.0"})
    z.raise_for_status()
    return zipfile.ZipFile(io.BytesIO(z.content)), pid


def search(table, keywords, geo="Canada"):
    zf, pid = download_table(table)
    name = next(n for n in zf.namelist() if n.startswith(pid) and "MetaData" not in n)
    latest, examples = {}, {}
    with zf.open(name) as f:
        reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        dims = [c for c in reader.fieldnames if c not in SKIP]
        for row in reader:
            if geo and row.get("GEO") != geo:
                continue
            desc = " / ".join(row[c] for c in dims)
            if len(examples) < 15:
                examples.setdefault(desc, row["VECTOR"])
            if not all(k.lower() in desc.lower() for k in keywords):
                continue
            v = row["VECTOR"]
            if v not in latest or row["REF_DATE"] > latest[v]["date"]:
                latest[v] = {"date": row["REF_DATE"], "value": row["VALUE"], "desc": desc,
                             "terminated": row.get("TERMINATED", "")}
    return dims, latest, examples


def run(label, table, keywords):
    lines = [f"### {label} — table {table}", f"Keywords: {', '.join(keywords)}", ""]
    try:
        dims, found, examples = search(table, keywords)
    except Exception as e:
        return "\n".join(lines + [f"ERROR: {str(e)[:200]}", ""])
    if not found:
        lines += ["No match. Sample series in this table:", "", "| Vector | Description |", "|---|---|"]
        lines += [f"| {v} | {d} |" for d, v in examples.items()]
        return "\n".join(lines + [""])
    lines += [f"Columns: {' / '.join(dims)}", "",
              "| Vector | Description | Latest | Value | Terminated |", "|---|---|---|---|---|"]
    rows = sorted(found.items(), key=lambda kv: kv[1]["desc"])[:MAX_ROWS]
    lines += [f"| {v} | {i['desc']} | {i['date']} | {i['value']} | {i['terminated']} |" for v, i in rows]
    if len(found) > MAX_ROWS:
        lines.append(f"... {len(found) - MAX_ROWS} more not shown")
    return "\n".join(lines + [""])


def main():
    jobs = [("Custom search", sys.argv[1], sys.argv[2:])] if len(sys.argv) > 1 else SEARCHES
    report = "## StatCan vector lookup\n\n" + "\n".join(run(*j) for j in jobs)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report)


if __name__ == "__main__":
    main()
