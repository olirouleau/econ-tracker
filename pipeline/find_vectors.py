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
import re
import os
import sys
import zipfile

import requests

WDS = "https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/{pid}/en"
SKIP = {"REF_DATE", "GEO", "DGUID", "UOM", "UOM_ID", "SCALAR_FACTOR", "SCALAR_ID", "VECTOR",
        "COORDINATE", "VALUE", "STATUS", "SYMBOL", "TERMINATED", "DECIMALS"}
MAX_ROWS = 60

# What we still need: (label, table, keywords that must all appear, options)
#   options: exact=[names] matches a series where one description part equals one of them;
#            geo=None searches every region and puts the region in the description.
CPI_PRODUCTS = ["All-items", "Food", "Shelter", "Household operations, furnishings and equipment",
                "Clothing and footwear", "Transportation", "Health and personal care",
                "Recreation, education and reading",
                "Alcoholic beverages, tobacco products and recreational cannabis",
                "Energy", "Gasoline", "All-items excluding food and energy", "Goods", "Services",
                "Rent", "Mortgage interest cost", "Electricity",
                "Food purchased from stores", "Food purchased from restaurants"]
SEARCHES = [
    # Phase 11: Growth
    ("CA GDP by expenditure (final domestic demand, business investment, household consumption)", "36-10-0104-01",
     ["chained (2017) dollars", "seasonally adjusted at annual rates"],
     {"exact": ["Final domestic demand", "Business gross fixed capital formation", "Household final consumption expenditure"]}),
    ("CA manufacturing sales and inventories", "16-10-0047-01", ["manufacturing [31-33]", "seasonally adjusted"], {}),
    ("CA industrial production (GDP basis)", "36-10-0434-01", ["industrial production", "chained (2017) dollars", "seasonally adjusted at annual rates"], {}),
    ("CA building permits", "34-10-0292-01", ["total residential and non-residential"], {}),
    ("CA merchandise trade", "12-10-0011-01", ["all countries", "seasonally adjusted"], {}),
    ("CA labour productivity", "36-10-0206-01", ["business sector", "labour productivity"], {}),
    ("CA BoC Business Outlook Survey", "boc", ["business outlook survey", "indicator"], {}),
    # Phase 11: Consumer
    ("CA household saving rate", "36-10-0112-01", ["saving rate"], {}),
    ("CA household debt to disposable income", "38-10-0235-01", ["disposable income"], {}),
    ("CA household net worth", "38-10-0235-01", ["net worth"], {}),
    ("CA household debt service ratio", "11-10-0065-01", ["debt service"], {}),
    ("CA new housing price index", "18-10-0205-01", ["total (house and land)"], {}),
    ("CA consumer credit (BoC)", "boc", ["consumer credit"], {}),
    ("CA residential mortgage credit (BoC)", "boc", ["residential mortgage credit"], {}),
]


_cache = {}


def download_table(table):
    if table in _cache:
        return zipfile.ZipFile(io.BytesIO(_cache[table][0])), _cache[table][1]
    pid = table.replace("-", "")[:8]
    r = requests.get(WDS.format(pid=pid), timeout=60, headers={"User-Agent": "econ-tracker/1.0"})
    r.raise_for_status()
    zip_url = r.json()["object"]
    z = requests.get(zip_url, timeout=600, headers={"User-Agent": "econ-tracker/1.0"})
    z.raise_for_status()
    _cache[table] = (z.content, pid)
    return zipfile.ZipFile(io.BytesIO(z.content)), pid


def search(table, keywords, geo="Canada", exact=None, regex=None):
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
            if exact is not None and not any(row[c] in exact for c in dims):
                continue
            if regex and not re.search(regex, desc):
                continue
            if not geo:
                desc = f"{row.get('GEO')} / {desc}"
            if len(examples) < 15:
                examples.setdefault(desc, row["VECTOR"])
            if not all(k.lower() in desc.lower() for k in keywords):
                continue
            v = row["VECTOR"]
            if v not in latest or row["REF_DATE"] > latest[v]["date"]:
                latest[v] = {"date": row["REF_DATE"], "value": row["VALUE"], "desc": desc,
                             "terminated": row.get("TERMINATED", "")}
    return dims, latest, examples


BOC_LIST = "https://www.bankofcanada.ca/valet/lists/series/json"
_boc_catalogue = None


def boc_search(label, keywords, limit=25):
    """Search the Bank of Canada Valet series catalogue by name, label and description."""
    global _boc_catalogue
    lines = [f"### {label} — Bank of Canada Valet", f"Keywords: {', '.join(keywords)}", ""]
    try:
        if _boc_catalogue is None:
            r = requests.get(BOC_LIST, timeout=60, headers={"User-Agent": "econ-tracker/1.0"})
            r.raise_for_status()
            _boc_catalogue = r.json().get("series", {})
        hits = []
        for name, info in _boc_catalogue.items():
            text = f"{name} {info.get('label', '')} {info.get('description', '')}".lower()
            if all(k.lower() in text for k in keywords):
                hits.append((name, info))
        if not hits:
            return "\n".join(lines + ["No match.", ""])
        lines += ["| Series | Label | Description | Latest | Value |", "|---|---|---|---|---|"]
        for name, info in sorted(hits)[:limit]:
            latest, value = "", ""
            try:   # latest observation shows whether the series is still published
                o = requests.get(f"https://www.bankofcanada.ca/valet/observations/{name}/json",
                                 params={"recent": 1}, timeout=30).json().get("observations", [])
                if o:
                    latest, value = o[-1].get("d", ""), (o[-1].get(name) or {}).get("v", "")
            except Exception:
                pass
            desc = (info.get("description") or "").replace("|", "/")[:140]
            lines.append(f"| {name} | {(info.get('label') or '').replace('|', '/')} | {desc} | {latest} | {value} |")
        if len(hits) > limit:
            lines.append(f"... {len(hits) - limit} more not shown")
    except Exception as e:
        lines.append(f"ERROR: {str(e)[:200]}")
    return "\n".join(lines + [""])


def run(label, table, keywords, options=None):
    if table == "boc":
        return boc_search(label, keywords)
    options = options or {}
    lines = [f"### {label} — table {table}", f"Keywords: {', '.join(keywords) or '(exact names)'}", ""]
    try:
        dims, found, examples = search(table, keywords, geo=options.get("geo", "Canada"),
                                       exact=options.get("exact"), regex=options.get("regex"))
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
    jobs = [("Custom search", sys.argv[1], sys.argv[2:], {})] if len(sys.argv) > 1 else SEARCHES
    report = "## StatCan vector lookup\n\n" + "\n".join(run(*j) for j in jobs)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report)


if __name__ == "__main__":
    main()
