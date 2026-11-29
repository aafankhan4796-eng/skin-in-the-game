"""Fetch Form 4 filings from SEC EDGAR: the daily form index (market-wide) and a company's own filings (per ticker).

The SEC asks every client to identify itself with a User-Agent that contains a name and an email address,
and to stay under 10 requests a second. Set SEC_USER_AGENT (env var, Streamlit secret or GitHub secret).
"""

import datetime as dt
import os
import re
import time
from typing import Iterator, Optional

import requests

ARCHIVES = "https://www.sec.gov/Archives/"
DAILY_INDEX = ARCHIVES + "edgar/daily-index/{y}/QTR{q}/form.{d}.idx"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
MIN_INTERVAL = 0.12  # seconds between requests (~8/s, under SEC's 10/s limit)

_INDEX_LINE = re.compile(r"^(\S+)\s+(.*?)\s+(\d+)\s+(\d{8})\s+(edgar/\S+)\s*$")


class Client:
    def __init__(self, user_agent: Optional[str] = None, session=None):
        ua = user_agent or os.getenv("SEC_USER_AGENT")
        if not ua or "@" not in ua:
            raise ValueError("Set SEC_USER_AGENT to 'Your Name your@email.com' (the SEC requires a contact).")
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})
        self._last = 0.0

    def get(self, url: str, retries: int = 3) -> Optional[requests.Response]:
        for attempt in range(retries):
            wait = MIN_INTERVAL - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            r = self.s.get(url, timeout=30)
            if r.status_code == 404:
                return None
            if r.status_code in (429, 503):
                time.sleep(2 ** attempt * 5)
                continue
            r.raise_for_status()
            return r
        return None


def index_url(day: dt.date) -> str:
    return DAILY_INDEX.format(y=day.year, q=(day.month - 1) // 3 + 1, d=day.strftime("%Y%m%d"))


def parse_daily_index(text: str, forms=("4",)) -> list[dict]:
    """Form 4 entries from a daily form index, de-duplicated by accession number.

    Each filing is listed once per filer (the insider and the company), under different folders."""
    seen, out = set(), []
    for line in text.splitlines():
        m = _INDEX_LINE.match(line)
        if not m or m.group(1) not in forms:
            continue
        path = m.group(5)
        acc = path.rsplit("/", 1)[-1].replace(".txt", "")
        if acc in seen:
            continue
        seen.add(acc)
        d = m.group(4)
        out.append({"form": m.group(1), "name": m.group(2).strip(), "cik": m.group(3),
                    "filed": f"{d[:4]}-{d[4:6]}-{d[6:]}", "path": path, "accession": acc})
    return out


def business_days(end: dt.date, n: int) -> list[dt.date]:
    days, d = [], end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= dt.timedelta(days=1)
    return sorted(days)


def daily_filings(client: Client, day: dt.date) -> list[dict]:
    """Form 4s filed on `day`. Holidays have no index, and SEC answers a missing file with 403, not 404."""
    try:
        r = client.get(index_url(day))
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code in (403, 404):
            return []
        raise
    return parse_daily_index(r.text) if r is not None else []


def filing_text(client: Client, path: str) -> Optional[str]:
    r = client.get(ARCHIVES + path)
    return r.text if r is not None else None


# ---------------------------------------------------------------- per-ticker lookup

def ticker_to_cik(client: Client, ticker: str, tickers_json: Optional[dict] = None):
    data = tickers_json if tickers_json is not None else client.get(TICKERS_URL).json()
    t = ticker.strip().upper()
    for row in data.values():
        if str(row.get("ticker", "")).upper() == t:
            return str(row["cik_str"]), row.get("title", t)
    return None, None


def recent_form4_docs(submissions: dict, cik: str, since: dt.date, limit: int = 60) -> Iterator[dict]:
    """Raw-XML URLs for the company's recent Form 4s (the primaryDocument path points at the styled HTML)."""
    rec = submissions.get("filings", {}).get("recent", {})
    n = 0
    for i, form in enumerate(rec.get("form", [])):
        if form != "4":
            continue
        filed = rec["filingDate"][i]
        if filed < since.isoformat():
            break  # newest first
        acc = rec["accessionNumber"][i]
        doc = rec["primaryDocument"][i].split("/")[-1]  # drop the xslF345X05/ rendering prefix
        yield {"accession": acc, "filed": filed,
               "url": f"{ARCHIVES}edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"}
        n += 1
        if n >= limit:
            break
