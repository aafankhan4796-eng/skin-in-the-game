"""Ingest Form 4 filings from SEC EDGAR into data/insider.db.

    python ingest.py --days 2          # last 2 business days (what the daily GitHub Action runs)
    python ingest.py --days 30         # backfill a month (~1-2 hours at SEC's rate limit)

Needs SEC_USER_AGENT="Your Name your@email.com" in the environment.
"""

import argparse
import datetime as dt
import sys
import time

from radar import db, edgar, form4


def run(days: int, db_path: str, end: dt.date, max_filings: int = 0) -> dict:
    client = edgar.Client()
    con = db.connect(db_path)
    done = new = kept = errors = 0
    t0 = time.time()
    for day in edgar.business_days(end, days):
        try:
            filings = edgar.daily_filings(client, day)
        except Exception as e:  # a bad day is skipped, not fatal; it is retried on the next run
            errors += 1
            print(f"{day}: index unavailable ({type(e).__name__}: {e}), skipped", flush=True)
            continue
        print(f"{day}: {len(filings)} Form 4 filings", flush=True)
        for f in filings:
            if db.seen(con, f["accession"]):
                done += 1
                continue
            try:
                text = edgar.filing_text(client, f["path"])
                xml = form4.extract_xml(text or "")
                rows = form4.parse_form4(xml, f["accession"], f["filed"]) if xml else []
                db.save_filing(con, f["accession"], f["filed"], rows)
                new += 1
                kept += len(rows)
            except Exception as e:  # one bad filing must not stop the run
                errors += 1
                print(f"  skip {f['accession']}: {type(e).__name__}: {e}", file=sys.stderr)
            if new % 200 == 0:
                con.commit()
            if max_filings and new >= max_filings:
                break
        con.commit()
    summary = {"new_filings": new, "already_had": done, "trades_kept": kept, "errors": errors,
               "minutes": round((time.time() - t0) / 60, 1), **db.stats(con)}
    con.close()
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--db", default="data/insider.db")
    ap.add_argument("--end", default=None, help="last day to fetch, YYYY-MM-DD (default: yesterday)")
    ap.add_argument("--max-filings", type=int, default=0)
    a = ap.parse_args()
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.today() - dt.timedelta(days=1)
    print(run(a.days, a.db, end, a.max_filings))
