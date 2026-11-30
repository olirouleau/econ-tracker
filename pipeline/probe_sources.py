"""Diagnostic for Phase 9b: show how each new source publishes its data,
so the readers can be written against the real structure. Output goes to the
run summary. Safe to run any time; it changes nothing."""
import json
import os

import requests

import sources

UA = {"User-Agent": "econ-tracker/1.0 (personal dashboard; diagnostic)"}
out = ["## Phase 9b source probe", ""]


def section(title):
    out.append(f"### {title}\n")


def code(text):
    out.append("```\n" + str(text)[:3500].replace("```", "'''") + "\n```")


def get_json(url, **params):
    r = requests.get(url, params=params or None, headers=UA, timeout=60)
    return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else r.text[:800])


# 1. Fed Summary of Economic Projections on FRED -------------------------------
section("1. Fed dot plot (FRED SEP series)")
for sid in ["FEDTARMD", "FEDTARMDLR", "PCECTPIMD", "JCXFEMD", "UNRATEMD", "GDPC1MD"]:
    try:
        info = sources._fred_get("series", {"series_id": sid})["seriess"][0]
        obs = sources._fred_get("series/observations", {"series_id": sid})["observations"]
        vint = sources._fred_get("series/vintagedates", {"series_id": sid, "sort_order": "desc", "limit": 4})
        out.append(f"**{sid}**: {info.get('title')} | freq {info.get('frequency')} | units {info.get('units')} | "
                   f"obs {info.get('observation_start')}..{info.get('observation_end')} | updated {info.get('last_updated')}")
        code("latest vintage observations: " + json.dumps([(o['date'], o['value']) for o in obs[-8:]]) +
             "\nrecent vintage dates (SEP meetings): " + json.dumps(vint.get("vintage_dates", [])))
    except Exception as e:
        out.append(f"**{sid}**: ERROR {sources._redact(e)[:200]}")

# 2. CFTC Traders in Financial Futures -----------------------------------------
section("2. CFTC positioning (publicreporting.cftc.gov)")
try:
    st, cat = get_json("https://publicreporting.cftc.gov/api/catalog/v1", q="Traders in Financial Futures", limit=10)
    rows = [(r["resource"]["id"], r["resource"]["name"]) for r in cat.get("results", [])] if isinstance(cat, dict) else cat
    out.append(f"Catalog search status {st}:"); code(json.dumps(rows, indent=1))
    ids = [i for i, n in rows if "futures only" in n.lower() and "financial" in n.lower()] if isinstance(rows, list) else []
    for ds in (ids or ["gpe5-46if"])[:1]:
        for kw in ["SOFR", "2-YEAR", "10-YEAR", "ULTRA", "BOND"]:
            st, data = get_json(f"https://publicreporting.cftc.gov/resource/{ds}.json",
                                **{"$limit": 3, "$order": "report_date_as_yyyy_mm_dd DESC",
                                   "$where": f"upper(market_and_exchange_names) like '%{kw}%'"})
            if isinstance(data, list) and data:
                out.append(f"Dataset {ds}, markets matching '{kw}' (status {st}):")
                code("\n".join(sorted({d.get('market_and_exchange_names', '?') + ' | code ' + str(d.get('cftc_contract_market_code')) for d in data})))
                if kw == "SOFR":
                    out.append("Columns of one row:"); code(json.dumps(sorted(data[0].keys())))
                    keep = {k: v for k, v in data[0].items() if any(t in k for t in ("report_date", "lev_money", "asset_mgr", "dealer", "open_interest_all"))}
                    code(json.dumps(keep, indent=1))
            else:
                out.append(f"Dataset {ds}, '{kw}': status {st}, {str(data)[:200]}")
except Exception as e:
    out.append(f"ERROR {str(e)[:300]}")

# 3. US Treasury auctions -------------------------------------------------------
section("3. Treasury auctions (fiscaldata.treasury.gov)")
try:
    st, data = get_json("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query",
                        **{"sort": "-auction_date", "page[size]": 4, "filter": "security_term:eq:10-Year"})
    out.append(f"Status {st}. Fields:")
    if isinstance(data, dict) and data.get("data"):
        code(json.dumps(sorted(data["data"][0].keys())))
        keep = [{k: d.get(k) for k in ("auction_date", "security_type", "security_term", "high_yield", "bid_to_cover_ratio",
                                       "indirect_bidder_accepted", "direct_bidder_accepted", "primary_dealer_accepted",
                                       "total_accepted", "offering_amt", "reopening")} for d in data["data"]]
        code(json.dumps(keep, indent=1))
        st2, terms = get_json("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query",
                              **{"sort": "-auction_date", "page[size]": 200, "fields": "security_term,security_type"})
        if isinstance(terms, dict):
            code("Terms seen recently: " + json.dumps(sorted({f"{d['security_type']} {d['security_term']}" for d in terms.get('data', [])})))
    else:
        code(str(data)[:800])
except Exception as e:
    out.append(f"ERROR {str(e)[:300]}")

# 4. Canadian government finance tables (Statistics Canada) ---------------------
section("4. Canadian fiscal tables (Statistics Canada cube list)")
try:
    st, cubes = get_json("https://www150.statcan.gc.ca/t1/wds/rest/getAllCubesListLite")
    hits = []
    for c in cubes if isinstance(cubes, list) else []:
        t = (c.get("cubeTitleEn") or "").lower()
        if any(k in t for k in ("government finance", "fiscal", "budgetary", "government debt", "financial flows and balance sheet of government",
                                "statement of operations", "public sector debt")):
            hits.append(f"{c.get('productId')} | {c.get('cubeTitleEn')} | {c.get('cubeEndDate', '')[:10]} | archived={c.get('archived')}")
    out.append(f"Status {st}, {len(hits)} matching tables:"); code("\n".join(hits[:40]))
except Exception as e:
    out.append(f"ERROR {str(e)[:300]}")

# 5. Bank of Canada MPR projection data -----------------------------------------
section("5. Bank of Canada MPR data (Valet groups)")
try:
    st, groups = get_json("https://www.bankofcanada.ca/valet/lists/groups/json")
    g = groups.get("groups", {}) if isinstance(groups, dict) else {}
    hits = sorted((k, v.get("label", "")) for k, v in g.items()
                  if any(t in (k + " " + v.get("label", "") + " " + v.get("description", "")).lower() for t in ("mpr", "monetary policy report", "projection")))
    out.append(f"Status {st}, {len(hits)} matching groups (most recent last):"); code("\n".join(f"{k} | {l}" for k, l in hits[-40:]))
    proj = [k for k, l in hits if "projection" in (k + l).lower()]
    if proj:
        st, det = get_json(f"https://www.bankofcanada.ca/valet/groups/{proj[-1]}/json")
        out.append(f"Example group {proj[-1]}:"); code(json.dumps(det, indent=1)[:2500])
except Exception as e:
    out.append(f"ERROR {str(e)[:300]}")

report = "\n".join(out)
print(report)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write(report)
