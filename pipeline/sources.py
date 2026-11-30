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


def _fred_get(endpoint, params):
    """GET a FRED endpoint; errors carry FRED's own message but never the URL or key."""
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
