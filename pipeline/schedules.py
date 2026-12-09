"""Readers for schedules that are only published as web pages.

  statcan_schedule()  -> [{"date", "title", "refper"}]  next ~2 weeks of StatCan releases
  boc_rate_dates()    -> [{"date", "mpr"}]               Bank of Canada rate announcements
  fomc_dates()        -> ["YYYY-MM-DD"]                  FOMC decision days (last day of each meeting)
"""
import html
import re
from datetime import date

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; econ-tracker personal dashboard; reads public release schedules)",
      "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-CA,en;q=0.8"}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}
MONTH_ABBR = {k[:3]: v for k, v in MONTHS.items()}


def _get(url, attempts=3):
    """A few spaced-out tries: these pages sometimes refuse one request and serve the next."""
    import time
    for k in range(attempts):
        r = requests.get(url, headers=UA, timeout=45)
        if r.status_code == 200:
            return r.text
        if k < attempts - 1:
            time.sleep(10 * (k + 1))
    r.raise_for_status()
    return r.text


def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _month(name):
    n = name.strip().lower()
    return MONTHS.get(n) or MONTH_ABBR.get(n[:3])


# ------------------------------ Statistics Canada ---------------------------
STATCAN_URL = "https://www150.statcan.gc.ca/n1/dai-quo/cal2-eng.htm"


def parse_statcan(page, today=None):
    """The schedule lists days as 'December 4' without a year; each gets the year that puts it
    closest to today (the page only covers the next couple of weeks)."""
    text = html.unescape(page).replace("\xa0", " ")
    today = today or date.today()

    def dated(mon, day):
        options = []
        for y in (today.year - 1, today.year, today.year + 1):
            try:
                options.append(date(y, mon, day))
            except ValueError:
                pass
        return min(options, key=lambda d: abs((d - today).days)).isoformat()

    out, current = [], None
    token = re.compile(
        r'<h3[^>]*class="hd1"[^>]*>(?P<day>.*?)</h3>'
        r'|<div class="rtitle">(?P<title>.*?)</div>', re.S)
    for m in token.finditer(text):
        if m.group("day"):
            d = re.match(r"([A-Za-z]+) (\d{1,2})", _clean(m.group("day")))
            if d and _month(d.group(1)):
                current = dated(_month(d.group(1)), int(d.group(2)))
            continue
        if not current:
            continue
        raw = m.group("title")
        ref = re.search(r'<span class="refper">(.*?)</span>', raw, re.S)
        refper = _clean(ref.group(1)) if ref else None
        title = _clean(re.sub(r'<span class="refper">.*?</span>', "", raw, flags=re.S)).rstrip(", ")
        out.append({"date": current, "title": title, "refper": refper})
    if not out:
        raise RuntimeError("StatCan schedule: no releases found")
    return out


def statcan_schedule():
    return parse_statcan(_get(STATCAN_URL))


# ------------------------------- Bank of Canada -----------------------------
BOC_URL = "https://www.bankofcanada.ca/core-functions/monetary-policy/key-interest-rate/"


def parse_boc(page):
    out = []
    parts = re.split(r"Schedule for (\d{4})", page)
    # parts = [before, year1, chunk1, year2, chunk2, ...]
    for year, chunk in zip(parts[1::2], parts[2::2]):
        chunk = chunk.split("</table>")[0]
        for row in re.findall(r"<tr>(.*?)</tr>", chunk, re.S):
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            if len(cells) < 2 or "interest rate announcement" not in _clean(cells[1]).lower():
                continue
            d = re.match(r"([A-Za-z]+) (\d{1,2})", _clean(cells[0]))
            if d and _month(d.group(1)):
                out.append({"date": date(int(year), _month(d.group(1)), int(d.group(2))).isoformat(),
                            "mpr": "monetary policy report" in _clean(cells[1]).lower()})
    if not out:
        raise RuntimeError("BoC schedule: no announcement dates found")
    return sorted({o["date"]: o for o in out}.values(), key=lambda o: o["date"])


def boc_rate_dates():
    return parse_boc(_get(BOC_URL))


# ------------------------------- Federal Reserve ----------------------------
FED_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"


def parse_fomc(page):
    out = []
    blocks = re.split(r"(\d{4}) FOMC Meetings", page)
    for year, chunk in zip(blocks[1::2], blocks[2::2]):
        months = re.findall(r'fomc-meeting__month[^>]*>(.*?)</div>', chunk, re.S)
        days = re.findall(r'fomc-meeting__date[^>]*>(.*?)</div>', chunk, re.S)
        for mtxt, dtxt in zip(months, days):
            mtxt, dtxt = _clean(mtxt), _clean(dtxt)
            if "notation" in dtxt.lower() or "unscheduled" in dtxt.lower():
                continue
            mon_names = re.findall(r"[A-Za-z]+", mtxt)
            nums = re.findall(r"\d{1,2}", dtxt)
            if not mon_names or not nums or not _month(mon_names[-1]):
                continue
            mon, day = _month(mon_names[-1]), int(nums[-1])   # decision on the meeting's last day
            yr = int(year) + (1 if len(mon_names) > 1 and _month(mon_names[0]) == 12 and mon == 1 else 0)
            out.append(date(yr, mon, day).isoformat())
    if not out:
        raise RuntimeError("Fed calendar: no meeting dates found")
    return sorted(set(out))


def fomc_dates():
    return parse_fomc(_get(FED_URL))
