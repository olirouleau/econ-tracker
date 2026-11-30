"""Thin clients for the three official data sources.

Every fetch function returns (points, meta):
  points = [(iso_date_str, float), ...] sorted oldest -> newest
  meta   = dict with whatever descriptive info the source gives us
"""
import os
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
def _fred_key():
    key = os.environ.get("FRED_API_KEY")
    if not key:
        raise RuntimeError("FRED_API_KEY environment variable is not set")
    return key


def fred_series(series_id, start_date):
    params = {"series_id": series_id, "api_key": _fred_key(), "file_type": "json",
              "observation_start": start_date}
    r = _session.get(FRED_BASE + "series/observations", params=params, timeout=TIMEOUT)
    r.raise_for_status()
    points = [(o["date"], float(o["value"])) for o in r.json()["observations"]
              if o["value"] not in (".", "")]
    meta = fred_info(series_id)
    meta["url"] = f"https://fred.stlouisfed.org/series/{series_id}"
    return points, meta


def fred_info(series_id):
    params = {"series_id": series_id, "api_key": _fred_key(), "file_type": "json"}
    r = _session.get(FRED_BASE + "series", params=params, timeout=TIMEOUT)
    r.raise_for_status()
    s = r.json()["seriess"][0]
    return {"title": s.get("title"), "source_units": s.get("units"),
            "frequency": s.get("frequency"), "last_updated": s.get("last_updated")}


# ----------------------------- Statistics Canada ---------------------------
def statcan_series(vector_id, latest_n):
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
