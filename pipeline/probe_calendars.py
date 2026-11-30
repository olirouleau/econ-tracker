"""Diagnostic: show how the Canadian (and Fed) release schedules are published,
so we can write reliable readers for them. Output goes to the run summary."""
import html
import os
import re

import requests

URLS = [
    ("StatCan release schedule", "https://www150.statcan.gc.ca/n1/dai-quo/cal2-eng.htm"),
    ("BoC key interest rate", "https://www.bankofcanada.ca/core-functions/monetary-policy/key-interest-rate/"),
    ("BoC upcoming events", "https://www.bankofcanada.ca/press/upcoming-events/"),
    ("Fed FOMC calendar", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"),
]
KEYWORDS = ["labour force", "consumer price index", "gross domestic product", "retail trade",
            "industrial product", "interest rate announcement", "policy interest rate",
            "rate announcement", "fomc", "december", "january"]
UA = {"User-Agent": "Mozilla/5.0 (econ-tracker diagnostic)"}


def text_lines(raw):
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|li|tr|div|h\d|dd|dt|td|th)>", "\n", raw)
    txt = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return [re.sub(r"\s+", " ", l).strip() for l in txt.splitlines() if l.strip()]


out = ["## Calendar source probe", ""]
for label, url in URLS:
    out.append(f"### {label}\n{url}\n")
    try:
        r = requests.get(url, headers=UA, timeout=45)
        out.append(f"Status {r.status_code}, {len(r.text)} chars, type {r.headers.get('content-type')}\n")
        raw = r.text
        feeds = sorted(set(re.findall(r'(?:href|src)="([^"]*(?:\.json|\.ics|rss|\.xml|/api/|wp-json)[^"]*)"', raw, re.I)))[:15]
        if feeds:
            out.append("Feed-like links:\n```\n" + "\n".join(feeds) + "\n```")
        lines = text_lines(raw)
        hits = [l for l in lines if any(k in l.lower() for k in KEYWORDS) and len(l) < 300][:30]
        out.append("Matching text lines:\n```\n" + "\n".join(hits or ["(none)"]) + "\n```")
        first = next((m.start() for k in KEYWORDS[:8] for m in [re.search(re.escape(k), raw, re.I)] if m), None)
        if first is not None:
            snippet = raw[max(0, first - 700): first + 900]
            out.append("Raw HTML around first match:\n```html\n" + snippet.replace("```", "'''") + "\n```")
    except Exception as e:
        out.append(f"ERROR: {e}")
    out.append("")

report = "\n".join(out)
print(report)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write(report)
