# Skin in the Game 🎯

**When insiders bet their own money.** Live app: https://aafan-skin-in-the-game.streamlit.app

Spots **cluster buys**: several company insiders (officers and directors) buying their own company's stock on the open market within a few weeks. All data comes straight from SEC Form 4 filings.

Insiders sell for many reasons, such as taxes, a house or diversification. They usually buy for one: they think the shares are cheap. Several insiders buying at the same time is a stronger signal than one.

## What it does

- **Cluster radar:** ranks companies by a transparent score, using the number of insiders buying, dollars bought, whether the CEO/CFO/chair is buying, and how much buyers grew their stakes.
- **Ticker lookup:** reads any US company's Form 4 filings from the last 6 months live from EDGAR and shows every insider purchase and sale.
- **Daily pipeline:** a GitHub Action reads SEC's daily index every weekday, downloads each new Form 4, parses the XML and stores the trades in SQLite (`data/insider.db`), which the app reads.

## How it works

```
SEC daily index ──► Form 4 filings ──► XML parser ──► SQLite ──► cluster detection ──► Streamlit
 (form.YYYYMMDD.idx)   (~1,500 a day)    radar/form4.py   radar/db.py   radar/clusters.py      app.py
```

Rules that keep the signal clean:

- Only open-market **purchases (P)** and **sales (S)** count. Grants, option exercises, tax withholding and gifts are ignored.
- **Joint filings** (e.g. a fund and its general partner) count as one buyer, and their dollars are counted once.
- Holders that are **only 10% owners** (usually funds) are left out by default.
- Each filing is fetched **once**. Runs are incremental, and the index's duplicate listings (one per filer) are removed by accession number.
- Requests stay under SEC's 10-per-second limit, with retries on 429/503.

**Score** (🔥 Strong 100+, Notable 85–99, Watch below 85) = 10 per insider (max 6) + 5 × log₁₀(dollars bought) + 15 if C-suite is buying + 10 if the median buyer grew their stake by 10% or more.

## Run it

```bash
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name your@email.com"   # the SEC requires a contact
python ingest.py --days 5                            # fill the database
streamlit run app.py
```

To get daily updates on GitHub, add `SEC_USER_AGENT` as a repository secret, then run **Actions → Ingest Form 4 filings → Run workflow** once (30 days backfills about a month of data).

## Tests

```bash
pytest -q
```

26 offline tests cover Form 4 parsing (codes, missing prices, joint filings, roles), the daily-index parser, raw-XML URL building, SQLite storage, cluster detection (windows, fund and joint-filing handling, value filters), scoring, an end-to-end ingest run with a fake SEC, and skipping holiday indexes that SEC answers with 403, and ignoring typo dates and impossible values found in real filings.

## Project layout

```
app.py                       Streamlit app
ingest.py                    CLI used by the GitHub Action
radar/edgar.py               SEC client, daily index, per-ticker filings
radar/form4.py               Form 4 XML parser
radar/db.py                  SQLite schema and queries
radar/clusters.py            cluster detection and scoring
.github/workflows/ingest.yml daily pipeline
tests/                       pytest suite with fixtures
```

Educational project, not investment advice. Built by Aafan Khan.
