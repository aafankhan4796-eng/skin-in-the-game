import datetime as dt
from pathlib import Path

import pandas as pd
import pytest

from radar import clusters, db, edgar, form4

FIX = Path(__file__).parent / "fixtures"


def read(name):
    return (FIX / name).read_text()


# ---------------------------------------------------------------- form4

def test_parse_keeps_only_priced_open_market_trades():
    rows = form4.parse_form4(read("form4_purchase.xml"), "acc-1", "2026-11-20")
    assert len(rows) == 1  # F (tax withholding) dropped, P without a price dropped
    r = rows[0]
    assert r["ticker"] == "EXMP" and r["issuer_cik"] == "12345" and r["owner_cik"] == "1111111"
    assert r["code"] == "P" and r["shares"] == 10_000 and r["price"] == 25.5 and r["value"] == 255_000
    assert r["owned_after"] == 60_000 and r["direct"] is True and r["joint"] is False
    assert r["role"] == "Chief Executive Officer, Director"


def test_extract_xml_from_full_submission():
    xml = form4.extract_xml(read("submission.txt"))
    assert xml.startswith("<?xml") or xml.startswith("<ownershipDocument")
    assert form4.parse_form4(xml)[0]["value"] == 255_000


def test_extract_xml_passthrough_and_missing():
    assert form4.extract_xml(read("form4_purchase.xml")).lstrip().startswith("<")
    assert form4.extract_xml("<html>no form here</html>") is None


def test_joint_filing_marks_every_owner():
    xml = read("form4_purchase.xml").replace("</reportingOwner>", """</reportingOwner>
    <reportingOwner><reportingOwnerId><rptOwnerCik>0002222222</rptOwnerCik><rptOwnerName>DOE FAMILY TRUST</rptOwnerName>
    </reportingOwnerId><reportingOwnerRelationship><isTenPercentOwner>1</isTenPercentOwner></reportingOwnerRelationship>
    </reportingOwner>""", 1)
    rows = form4.parse_form4(xml, "acc-2")
    assert len(rows) == 2 and all(r["joint"] for r in rows)
    assert {r["role"] for r in rows} == {"Chief Executive Officer, Director", "10% owner"}


@pytest.mark.parametrize("role,expected", [("Chief Financial Officer", True), ("CEO, Director", True),
                                           ("Director", False), ("VP Sales", False), ("Chairman", True)])
def test_csuite(role, expected):
    assert form4.is_csuite(role) is expected


# ---------------------------------------------------------------- edgar

def test_daily_index_parsing_dedupes_and_filters():
    rows = edgar.parse_daily_index(read("form.20261120.idx"))
    assert [r["accession"] for r in rows] == ["0001111111-26-000123", "0000067890-26-000777"]
    assert rows[0]["filed"] == "2026-11-20" and rows[0]["path"].startswith("edgar/data/")


def test_index_url_quarter():
    assert edgar.index_url(dt.date(2026, 11, 20)).endswith("/2026/QTR4/form.20261120.idx")
    assert "/QTR1/" in edgar.index_url(dt.date(2027, 3, 31))


def test_business_days_skip_weekends():
    days = edgar.business_days(dt.date(2026, 11, 23), 3)  # Monday
    assert days == [dt.date(2026, 11, 19), dt.date(2026, 11, 20), dt.date(2026, 11, 23)]


def test_client_requires_contact_email(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(ValueError):
        edgar.Client("no email here")
    assert edgar.Client("Jane Doe jane@example.com").s.headers["User-Agent"].endswith("example.com")


def test_recent_form4_docs_builds_raw_xml_urls():
    subs = {"filings": {"recent": {
        "form": ["4", "8-K", "4", "4"],
        "accessionNumber": ["0001-26-000003", "x", "0001-26-000002", "0001-26-000001"],
        "filingDate": ["2026-11-20", "2026-11-10", "2026-10-01", "2026-01-05"],
        "primaryDocument": ["xslF345X05/wk-form4_3.xml", "a.htm", "form4.xml", "old.xml"]}}}
    docs = list(edgar.recent_form4_docs(subs, "12345", since=dt.date(2026, 6, 1)))
    assert [d["accession"] for d in docs] == ["0001-26-000003", "0001-26-000002"]
    assert docs[0]["url"] == "https://www.sec.gov/Archives/edgar/data/12345/000126000003/wk-form4_3.xml"


def test_ticker_lookup():
    data = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}
    c = edgar.Client("Jane Doe jane@example.com")
    assert edgar.ticker_to_cik(c, "aapl", data) == ("320193", "Apple Inc.")
    assert edgar.ticker_to_cik(c, "ZZZZ", data) == (None, None)


# ---------------------------------------------------------------- db

def test_db_roundtrip_and_seen():
    con = db.connect(":memory:")
    rows = form4.parse_form4(read("form4_purchase.xml"), "acc-1", "2026-11-20")
    db.save_filing(con, "acc-1", "2026-11-20", rows)
    db.save_filing(con, "acc-empty", "2026-11-20", [])
    db.save_filing(con, "acc-1", "2026-11-20", rows)  # re-run is idempotent
    assert db.seen(con, "acc-1") and db.seen(con, "acc-empty") and not db.seen(con, "acc-x")
    t = db.trades(con)
    assert len(t) == 1 and t.iloc[0]["value"] == 255_000
    s = db.stats(con)
    assert s["filings"] == 2 and s["purchases"] == 1


# ---------------------------------------------------------------- clusters

def trade(owner, cik="1", date="2026-11-18", value=100_000, code="P", role="Director", acc=None,
          joint=False, shares=1000, after=5000, ticker="EXMP"):
    return {"accession": acc or f"acc-{owner}-{date}", "tx_index": 0, "owner_cik": owner, "issuer_cik": cik,
            "ticker": ticker, "issuer_name": "EXAMPLE CORP", "owner_name": f"OWNER {owner}", "role": role,
            "trade_date": date, "code": code, "shares": shares, "price": value / shares, "value": value,
            "owned_after": after, "joint": joint}


def test_cluster_found_with_three_insiders():
    df = pd.DataFrame([trade("a", role="Chief Executive Officer"), trade("b", date="2026-11-10"),
                       trade("c", date="2026-11-15"), trade("d", code="S"),
                       trade("x", cik="2", ticker="OTHR")])
    res = clusters.find_clusters(df, as_of="2026-11-20", window_days=14, min_insiders=3, min_value=0)
    assert len(res) == 1
    r = res.iloc[0]
    assert r["ticker"] == "EXMP" and r["insiders"] == 3 and r["total_value"] == 300_000 and r["csuite"]
    assert r["first_buy"] == "2026-11-10" and r["median_increase"] == pytest.approx(0.25)


def test_window_excludes_old_buys():
    df = pd.DataFrame([trade("a"), trade("b", date="2026-10-01"), trade("c", date="2026-11-19")])
    assert clusters.find_clusters(df, as_of="2026-11-20", window_days=14, min_insiders=3, min_value=0).empty


def test_joint_filing_counts_as_one_buyer_and_value_once():
    df = pd.DataFrame([trade("a", acc="j1", joint=True, role="Director"),
                       trade("b", acc="j1", joint=True, role="Director"), trade("c")])
    res = clusters.find_clusters(df, as_of="2026-11-20", min_insiders=2, min_value=0)
    assert res.iloc[0]["insiders"] == 2 and res.iloc[0]["total_value"] == 200_000


def test_funds_excluded_by_default():
    df = pd.DataFrame([trade("a"), trade("b"), trade("f", role="10% owner")])
    assert clusters.find_clusters(df, as_of="2026-11-20", min_insiders=3, min_value=0).empty
    assert len(clusters.find_clusters(df, as_of="2026-11-20", min_insiders=3, min_value=0, exclude_funds=False)) == 1


def test_min_value_filter_and_empty_input():
    df = pd.DataFrame([trade("a", value=10_000), trade("b", value=10_000)])
    assert clusters.find_clusters(df, as_of="2026-11-20", min_insiders=2, min_value=100_000).empty
    assert clusters.find_clusters(df.iloc[0:0], min_insiders=2).empty


def test_score_rewards_breadth_size_seniority():
    base = clusters.score(3, 300_000, False, 0.05)
    assert clusters.score(4, 300_000, False, 0.05) > base
    assert clusters.score(3, 3_000_000, False, 0.05) > base
    assert clusters.score(3, 300_000, True, 0.05) == base + 15
    assert clusters.score(3, 300_000, False, 0.2) == base + 10


def test_summarise_company():
    df = pd.DataFrame([trade("a"), trade("b"), trade("c", code="S", value=50_000)])
    s = clusters.summarise_company(df)
    assert s == {"buys": 2, "sells": 1, "buy_value": 200_000, "sell_value": 50_000, "buyers": 2}


# ---------------------------------------------------------------- ingest (end to end, offline)

class FakeResp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


def test_ingest_end_to_end(monkeypatch, tmp_path):
    import ingest
    pages = {"form.20261120.idx": read("form.20261120.idx"), "0001111111-26-000123.txt": read("submission.txt"),
             "0000067890-26-000777.txt": "<SEC-DOCUMENT>no xml</SEC-DOCUMENT>"}

    def fake_get(self, url, retries=3):
        for k, v in pages.items():
            if url.endswith(k):
                return FakeResp(v)
        return None  # other days: 404

    monkeypatch.setenv("SEC_USER_AGENT", "Jane Doe jane@example.com")
    monkeypatch.setattr(edgar.Client, "get", fake_get)
    path = tmp_path / "t.db"
    s1 = ingest.run(days=2, db_path=str(path), end=dt.date(2026, 11, 20))
    assert s1["new_filings"] == 2 and s1["trades_kept"] == 1 and s1["errors"] == 0
    s2 = ingest.run(days=2, db_path=str(path), end=dt.date(2026, 11, 20))
    assert s2["new_filings"] == 0 and s2["already_had"] == 2  # incremental: nothing fetched twice


def test_holiday_index_403_is_skipped(monkeypatch, tmp_path):
    """SEC returns 403 (not 404) for a day with no index, e.g. US holidays. The run must carry on."""
    import ingest
    import requests

    def fake_get(self, url, retries=3):
        if url.endswith("form.20261111.idx"):
            r = requests.Response(); r.status_code = 403
            raise requests.HTTPError("403 Forbidden", response=r)
        if url.endswith("form.20261112.idx"):
            return FakeResp(read("form.20261120.idx"))
        if url.endswith("0001111111-26-000123.txt"):
            return FakeResp(read("submission.txt"))
        return FakeResp("no xml here")

    monkeypatch.setenv("SEC_USER_AGENT", "Jane Doe jane@example.com")
    monkeypatch.setattr(edgar.Client, "get", fake_get)
    s = ingest.run(days=2, db_path=str(tmp_path / "t.db"), end=dt.date(2026, 11, 12))
    assert s["new_filings"] == 2 and s["trades_kept"] == 1


def test_typo_dates_and_values_are_ignored():
    """Real Form 4s contain typos: a trade dated next month or 20 years ago, or a $100bn 'purchase'."""
    df = pd.DataFrame([trade("a"), trade("b"), trade("c"),
                       trade("future", date="2026-12-24", cik="9"),   # would drag the window into December
                       trade("old", date="2006-11-18"),
                       trade("typo", value=103_885_700_000)])
    df["filed"] = "2026-11-20"
    df.loc[df["owner_cik"] == "future", "filed"] = "2026-11-25"
    res = clusters.find_clusters(df, min_insiders=3, min_value=0)  # no as_of: must not anchor on the bad date
    assert len(res) == 1 and res.iloc[0]["insiders"] == 3 and res.iloc[0]["total_value"] == 300_000
    clean = clusters.clean_trades(df, pd.Timestamp("2026-11-28"))
    assert set(clean["owner_cik"]) == {"a", "b", "c"}
