"""Thin clients for the three official data sources.

Every fetch function returns (points, meta):
  points = [(iso_date_str, float), ...] sorted oldest -> newest
  meta   = dict with whatever descriptive info the source gives us
"""
import csv
import io
import os
import zipfile

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

FRED_BASE = "https://api.stlouisfed.org/fred/"
STATCAN_BASE = "https://www150.statcan.gc.ca/t1/wds/rest/"
BOC_BASE = "https://www.bankofcanada.ca/valet/"

_session = requests.Session()
_session.headers["User-Agent"] = "econ-tracker/1.0 (personal dashboard)"
_retry = Retry(total=4, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504],
               allowed_methods=["GET", "POST"])
_session.mount("https://", HTTPAdapter(max_retries=_retry))
TIMEOUT = 45


# ------------------------------- FRED --------------------------------------
def _redact(text):
    """Never let the API key appear in an error message (they end up in logs and data files)."""
    import re
    key = os.environ.get("FRED_API_KEY")
    text = re.sub(r"api_key=[^&\s'\"]+", "api_key=***", str(text))
    return text.replace(key, "***") if key else text


_fred_last_call = [0.0]
_fred_cache = {}
FRED_MIN_INTERVAL = 0.6   # seconds between calls: stays under FRED's limit of about 120 requests a minute


def _fred_get(endpoint, params):
    """GET a FRED endpoint, paced to FRED's rate limit and cached within a run (several
    indicators can share one series). Errors carry FRED's own message, never the URL or key."""
    import time
    key = (endpoint, tuple(sorted(params.items())))
    if key in _fred_cache:
        return _fred_cache[key]
    wait = FRED_MIN_INTERVAL - (time.monotonic() - _fred_last_call[0])
    if wait > 0:
        time.sleep(wait)
    _fred_last_call[0] = time.monotonic()
    result = _fred_get_uncached(endpoint, params)
    _fred_cache[key] = result
    return result


def _fred_get_uncached(endpoint, params):
    params = dict(params, api_key=_fred_key(), file_type="json")
    try:
        r = _session.get(FRED_BASE + endpoint, params=params, timeout=TIMEOUT)
    except Exception as e:
        raise RuntimeError(f"FRED {endpoint}: request failed ({_redact(type(e).__name__)})") from None
    if r.status_code != 200:
        try:
            msg = r.json().get("error_message", "")
        except Exception:
            msg = ""
        raise RuntimeError(_redact(f"FRED {endpoint} for {params.get('series_id') or params.get('release_id')}: "
                                   f"HTTP {r.status_code} {msg}".strip()))
    return r.json()


def _fred_key():
    key = os.environ.get("FRED_API_KEY")
    if not key:
        raise RuntimeError("FRED_API_KEY environment variable is not set")
    return key


def fred_series(series_id, start_date):
    j = _fred_get("series/observations", {"series_id": series_id, "observation_start": start_date})
    points = [(o["date"], float(o["value"])) for o in j["observations"]
              if o["value"] not in (".", "")]
    meta = fred_info(series_id)
    meta["url"] = f"https://fred.stlouisfed.org/series/{series_id}"
    return points, meta


def fred_search(text, limit=5):
    """Search FRED for series matching `text` (most popular first)."""
    j = _fred_get("series/search", {"search_text": text, "limit": limit,
                                    "order_by": "popularity", "sort_order": "desc"})
    return [{"id": s["id"], "title": s["title"], "sa": s.get("seasonal_adjustment_short"),
             "freq": s.get("frequency_short"), "end": s.get("observation_end")} for s in j.get("seriess", [])]


def fred_info(series_id):
    s = _fred_get("series", {"series_id": series_id})["seriess"][0]
    return {"title": s.get("title"), "source_units": s.get("units"),
            "frequency": s.get("frequency"), "last_updated": s.get("last_updated")}


def fred_series_release(series_id):
    """The FRED release (e.g. 'Consumer Price Index') a series is published in."""
    rel = _fred_get("series/release", {"series_id": series_id})["releases"][0]
    return {"id": rel["id"], "name": rel["name"], "link": rel.get("link")}


def fred_release_dates(release_id, start, end):
    """Past and scheduled release dates between start and end (ISO dates)."""
    j = _fred_get("release/dates", {"release_id": release_id, "realtime_start": start, "realtime_end": end,
                                    "sort_order": "asc", "include_release_dates_with_no_data": "true",
                                    "limit": 1000})
    return sorted({d["date"] for d in j.get("release_dates", [])})


def fred_sep(series_id):
    """Fed Summary of Economic Projections: the median path from the latest SEP and the one before.
    FRED dates each value by projection year; each SEP meeting is a new vintage."""
    vint = _fred_get("series/vintagedates", {"series_id": series_id, "sort_order": "desc", "limit": 2}).get("vintage_dates", [])
    if not vint:
        raise RuntimeError(f"no SEP vintages for {series_id}")

    def path(v):
        obs = _fred_get("series/observations", {"series_id": series_id, "realtime_start": v, "realtime_end": v})["observations"]
        return [(o["date"], float(o["value"])) for o in obs if o["value"] not in (".", "")]

    latest = path(vint[0])
    previous = path(vint[1]) if len(vint) > 1 else []
    meta = fred_info(series_id)
    meta["url"] = f"https://fred.stlouisfed.org/series/{series_id}"
    meta["projection"] = {"latest_date": vint[0], "previous_date": vint[1] if len(vint) > 1 else None,
                          "latest": latest, "previous": previous}
    return latest, meta


# ------------------------------- CFTC positioning ---------------------------
CFTC_TFF = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"   # Traders in Financial Futures, futures only
CFTC_FIELDS = {"lev_net": ("lev_money_positions_long", "lev_money_positions_short"),
               "am_net": ("asset_mgr_positions_long", "asset_mgr_positions_short"),
               "dealer_net": ("dealer_positions_long_all", "dealer_positions_short_all")}
_cftc_cache = {}


def cftc_series(code, field, start, hint=None):
    """Weekly net position (long minus short, contracts) for one CFTC contract code.
    Contract names change over time, codes don't, so contracts are selected by code."""
    if code not in _cftc_cache:
        cols = sorted({c for pair in CFTC_FIELDS.values() for c in pair} |
                      {"report_date_as_yyyy_mm_dd", "market_and_exchange_names", "open_interest_all"})
        r = _session.get(CFTC_TFF, timeout=TIMEOUT, params={
            "$select": ",".join(cols), "$order": "report_date_as_yyyy_mm_dd", "$limit": 5000,
            "$where": f"cftc_contract_market_code = '{code}' AND report_date_as_yyyy_mm_dd >= '{start}T00:00:00'"})
        r.raise_for_status()
        _cftc_cache[code] = r.json()
    rows = _cftc_cache[code]
    if not rows:
        names = ""
        if hint:   # help fix a wrong code: list the contracts whose names match the hint
            q = _session.get(CFTC_TFF, timeout=TIMEOUT, params={
                "$select": "market_and_exchange_names,cftc_contract_market_code",
                "$group": "market_and_exchange_names,cftc_contract_market_code",
                "$where": f"upper(market_and_exchange_names) like '%{hint.upper()}%'", "$limit": 20})
            names = "; ".join(f"{x.get('market_and_exchange_names')} = {x.get('cftc_contract_market_code')}" for x in q.json())
        raise RuntimeError(f"no CFTC rows for code {code}" + (f". Contracts matching '{hint}': {names}" if names else ""))
    long_col, short_col = CFTC_FIELDS[field]
    points = [(x["report_date_as_yyyy_mm_dd"][:10], float(x.get(long_col) or 0) - float(x.get(short_col) or 0)) for x in rows]
    meta = {"title": f"CFTC Traders in Financial Futures: {rows[-1].get('market_and_exchange_names')}",
            "url": "https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm", "last_updated": points[-1][0]}
    return points, meta


# ------------------------------- Treasury auctions --------------------------
UST_AUCTIONS = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query"
_ust_cache = {}


def ust_auction(term, field, start):
    """One value per auction of a nominal note or bond (reopenings included; TIPS and FRNs excluded).
    field: btc (bid-to-cover), indirect / direct / dealer (% of competitive accepted), high_yield."""
    if term not in _ust_cache:
        r = _session.get(UST_AUCTIONS, timeout=TIMEOUT, params={
            "fields": "auction_date,security_type,original_security_term,high_yield,bid_to_cover_ratio,comp_accepted,"
                      "indirect_bidder_accepted,direct_bidder_accepted,primary_dealer_accepted,inflation_index_security,floating_rate",
            "filter": f"original_security_term:eq:{term},auction_date:gte:{start}", "sort": "auction_date", "page[size]": 10000})
        r.raise_for_status()
        rows = [x for x in r.json().get("data", [])
                if x.get("security_type") in ("Note", "Bond") and x.get("inflation_index_security") != "Yes"
                and x.get("floating_rate") != "Yes" and x.get("bid_to_cover_ratio") not in (None, "", "null")]
        _ust_cache[term] = rows
    rows = _ust_cache[term]
    if not rows:
        raise RuntimeError(f"no completed nominal auctions found for {term}")

    def val(x):
        if field == "btc":
            return float(x["bid_to_cover_ratio"])
        if field == "high_yield":
            return float(x["high_yield"])
        comp = float(x.get("comp_accepted") or 0)
        col = {"indirect": "indirect_bidder_accepted", "direct": "direct_bidder_accepted", "dealer": "primary_dealer_accepted"}[field]
        return float(x.get(col) or 0) / comp * 100 if comp else None

    pts = {}
    for x in rows:
        v = val(x)
        if v is not None:
            pts[x["auction_date"]] = v      # one auction per date
    points = sorted(pts.items())
    meta = {"title": f"US Treasury auctions: {term} (nominal, incl. reopenings)",
            "url": "https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/", "last_updated": points[-1][0]}
    return points, meta


# ----------------------------- Statistics Canada ---------------------------
def statcan_series(vector_id, latest_n, table=None):
    """Fetch one StatCan vector; fall back to the full-table CSV if the API refuses."""
    try:
        return _statcan_wds(vector_id, latest_n)
    except Exception as first_error:
        if not table:
            raise
        try:
            return statcan_from_table_csv(vector_id, table)
        except Exception as second_error:
            raise RuntimeError(f"WDS: {first_error} | table CSV: {second_error}")


_table_cache = {}


def statcan_from_table_csv(vector_id, table):
    pid = table.replace("-", "")[:8]
    if pid not in _table_cache:
        r = _session.get(f"{STATCAN_BASE}getFullTableDownloadCSV/{pid}/en", timeout=TIMEOUT)
        r.raise_for_status()
        z = _session.get(r.json()["object"], timeout=600)
        z.raise_for_status()
        _table_cache[pid] = z.content
    zf = zipfile.ZipFile(io.BytesIO(_table_cache[pid]))
    name = next(n for n in zf.namelist() if n.startswith(pid) and "MetaData" not in n)
    target, points = f"v{int(vector_id)}", []
    with zf.open(name) as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            if row.get("VECTOR") == target and row.get("VALUE") not in (None, ""):
                ref = row["REF_DATE"]
                ref = ref + "-01" if len(ref) == 7 else ref + "-01-01" if len(ref) == 4 else ref[:10]
                points.append((ref, float(row["VALUE"])))
    if not points:
        raise RuntimeError(f"{target} not found in table {table}")
    points.sort()
    meta = {"title": f"Statistics Canada, table {table} ({target})", "product_id": pid,
            "last_updated": None,
            "url": f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={pid}01"}
    return points, meta


def _statcan_wds(vector_id, latest_n):
    # WDS sometimes answers 409 Conflict (e.g. while a table is being refreshed on
    # release day); retry with shorter histories before giving up.
    for n in dict.fromkeys([int(latest_n), 120, 40]):
        body = [{"vectorId": int(vector_id), "latestN": n}]
        r = _session.post(STATCAN_BASE + "getDataFromVectorsAndLatestNPeriods", json=body, timeout=TIMEOUT)
        if r.status_code != 409:
            break
    r.raise_for_status()
    item = r.json()[0]
    if item.get("status") != "SUCCESS":
        raise RuntimeError(f"StatCan returned status {item.get('status')} for v{vector_id}")
    obj = item["object"]
    points, release_times = [], []
    for dp in obj.get("vectorDataPoint", []):
        if dp.get("value") is None:
            continue
        points.append((dp["refPer"][:10], float(dp["value"])))
        if dp.get("releaseTime"):
            release_times.append(dp["releaseTime"])
    points.sort()
    pid = obj.get("productId")
    meta = {"last_updated": max(release_times) if release_times else None,
            "product_id": pid,
            "url": f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={pid}01" if pid else None}
    meta.update(statcan_info(vector_id))
    return points, meta


def statcan_info(vector_id):
    body = [{"vectorId": int(vector_id)}]
    r = _session.post(STATCAN_BASE + "getSeriesInfoFromVector", json=body, timeout=TIMEOUT)
    r.raise_for_status()
    item = r.json()[0]
    if item.get("status") != "SUCCESS":
        return {"title": None}
    obj = item["object"]
    return {"title": obj.get("SeriesTitleEn"), "frequency": obj.get("frequencyCode"),
            "product_id": obj.get("productId")}


# ------------------------------ Bank of Canada -----------------------------
def boc_series(name, start_date):
    r = _session.get(f"{BOC_BASE}observations/{name}/json", params={"start_date": start_date}, timeout=TIMEOUT)
    r.raise_for_status()
    j = r.json()
    points = []
    for o in j.get("observations", []):
        v = (o.get(name) or {}).get("v")
        if v not in (None, ""):
            points.append((o["d"], float(v)))
    points.sort()
    detail = (j.get("seriesDetail") or {}).get(name, {})
    meta = {"title": detail.get("label") or detail.get("description"),
            "last_updated": points[-1][0] if points else None,
            "url": f"https://www.bankofcanada.ca/valet/observations/{name}/json"}
    return points, meta
