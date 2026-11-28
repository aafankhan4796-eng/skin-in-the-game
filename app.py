"""Insider Radar: spot cluster buys (several insiders buying the same stock) from SEC Form 4 filings."""

import datetime as dt
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from radar import clusters, db, edgar, form4

st.set_page_config(page_title="Insider Radar", page_icon="📡", layout="centered")
DB_PATH = Path(__file__).parent / "data" / "insider.db"

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, button, input { font-family: 'Inter', sans-serif; }
#MainMenu, footer, [data-testid="stToolbar"] { visibility: hidden; }
.block-container { padding-top: 2.2rem; max-width: 900px; }
.ir-title { font-size: 2.2rem; font-weight: 700; letter-spacing: -0.02em; line-height: 1.2; }
.ir-title span { color: #1F4E79; }
.ir-sub { color: #5B6675; margin: 0.25rem 0 1rem; }
.ir-stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 0.4rem 0 1rem; }
.ir-stat { background: #F3F5F8; border-radius: 10px; padding: 10px 12px; }
.ir-stat .k { font-size: 0.72rem; color: #5B6675; text-transform: uppercase; letter-spacing: 0.04em; }
.ir-stat .v { font-size: 1.25rem; font-weight: 600; color: #1B2430; }
.ir-card { border: 1px solid #E3E7ED; border-left: 5px solid #1F4E79; border-radius: 12px; padding: 12px 16px; margin: 10px 0; }
.ir-card .h { display: flex; justify-content: space-between; align-items: baseline; }
.ir-card .t { font-weight: 700; font-size: 1.05rem; } .ir-card .s { font-weight: 700; color: #1E7B4F; }
.ir-card .m { color: #5B6675; font-size: 0.85rem; margin: 2px 0 6px; } .ir-card .b { font-size: 0.88rem; }
.ir-tag { display: inline-block; background: #E8F1EB; color: #1E7B4F; border-radius: 20px; padding: 1px 8px; font-size: 0.75rem; margin-left: 6px; }
.ir-note { font-size: 0.8rem; color: #7A8594; }
@media (max-width: 640px) { .ir-stats { grid-template-columns: repeat(2, 1fr); } }
</style>
""", unsafe_allow_html=True)


def secret(name):
    try:
        return st.secrets.get(name)
    except Exception:
        return None


def money(x: float) -> str:
    for d, u in ((1e9, "bn"), (1e6, "m"), (1e3, "k")):
        if abs(x) >= d:
            return f"${x / d:,.1f}{u}"
    return f"${x:,.0f}"


def stats_html(items):
    return '<div class="ir-stats">' + "".join(
        f'<div class="ir-stat"><div class="k">{k}</div><div class="v">{v}</div></div>' for k, v in items) + "</div>"


@st.cache_data(ttl=600, show_spinner=False)
def load_db(mtime: float):
    con = db.connect(DB_PATH)
    since = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    out = db.trades(con, since=since), db.stats(con)
    con.close()
    return out


@st.cache_data(ttl=3600, show_spinner=False)
def lookup(ticker: str, days: int = 180, limit: int = 40):
    client = edgar.Client(secret("SEC_USER_AGENT"))
    cik, name = edgar.ticker_to_cik(client, ticker)
    if not cik:
        raise ValueError(f"{ticker} isn't in SEC's ticker list (US-listed companies only).")
    subs = client.get(edgar.SUBMISSIONS_URL.format(cik=cik.zfill(10))).json()
    rows = []
    since = dt.date.today() - dt.timedelta(days=days)
    for doc in edgar.recent_form4_docs(subs, cik, since, limit):
        r = client.get(doc["url"])
        if r is None:
            continue
        xml = form4.extract_xml(r.text)
        if xml:
            rows += form4.parse_form4(xml, doc["accession"], doc["filed"])
    return name, pd.DataFrame(rows)


st.markdown('<div class="ir-title">📡 Insider <span>Radar</span></div>', unsafe_allow_html=True)
st.markdown('<p class="ir-sub">Spots <b>cluster buys</b>: several company insiders buying their own stock on the open '
            'market within a few weeks, taken straight from SEC Form 4 filings.</p>', unsafe_allow_html=True)

tab_radar, tab_lookup, tab_how = st.tabs(["Cluster radar", "Ticker lookup", "How it works"])

with tab_radar:
    trades, info = load_db(DB_PATH.stat().st_mtime if DB_PATH.exists() else 0)
    if trades.empty:
        st.info("The database is empty. It fills automatically once the daily GitHub Action has run "
                "(Actions → Ingest Form 4 filings → Run workflow). The ticker lookup works in the meantime.")
    else:
        with st.expander("Filters", expanded=False):
            c1, c2, c3 = st.columns(3)
            window = c1.select_slider("Window (days)", [7, 14, 21, 30, 60], value=30)
            min_ins = c2.slider("Min. insiders", 2, 6, 3)
            min_val = c3.select_slider("Min. total bought", [0, 50_000, 100_000, 250_000, 500_000, 1_000_000],
                                       value=100_000, format_func=money)
            exclude = st.checkbox("Ignore funds that are only 10% owners", value=True)
        res = clusters.find_clusters(trades, window_days=window, min_insiders=min_ins, min_value=min_val,
                                     exclude_funds=exclude)
        buys = trades[trades["code"] == "P"]
        st.markdown(stats_html([
            ("Clusters found", len(res)), ("Insider buys", f"{len(buys.drop_duplicates(['accession', 'tx_index'])):,}"),
            ("Filings scanned", f"{info['filings']:,}"), ("Data up to", info["last_filed"] or "—"),
        ]), unsafe_allow_html=True)
        if res.empty:
            st.write("No clusters match these filters. Try a longer window or fewer insiders.")
        else:
            top = res.head(12).copy()
            top["label"] = top["ticker"]
            top["text"] = top["insiders"].astype(str) + " insiders"
            fig = px.bar(top[::-1], x="total_value", y="label", orientation="h", color="insiders", text="text",
                         color_continuous_scale=["#9DB9D5", "#1F4E79"], labels={"total_value": "Bought ($)", "label": ""},
                         hover_data={"company": True, "insiders": True, "score": True, "label": False, "text": False})
            fig.update_traces(textposition="inside", insidetextanchor="end", textfont_color="white")
            fig.update_layout(height=60 + 30 * len(top), margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="white",
                              coloraxis_showscale=False)
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
            for _, r in res.head(25).iterrows():
                tag = '<span class="ir-tag">C-suite buying</span>' if r["csuite"] else ""
                inc = f" · median stake +{r['median_increase']:.0%}" if r["median_increase"] else ""
                st.markdown(
                    f'<div class="ir-card"><div class="h"><div class="t">{r["ticker"]} · {r["company"].title()}{tag}</div>'
                    f'<div class="s">score {r["score"]:.0f}</div></div>'
                    f'<div class="m">{r["insiders"]} insiders · {money(r["total_value"])} bought · '
                    f'{r["first_buy"]} → {r["last_buy"]}{inc}</div><div class="b">{r["buyers"]}</div></div>',
                    unsafe_allow_html=True)
            st.download_button("Download clusters (.csv)", res.to_csv(index=False), "insider_clusters.csv")

with tab_lookup:
    with st.form("lookup"):
        c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
        t = c1.text_input("US stock ticker", placeholder="e.g. AAPL, KO, PFE").strip().upper()
        go = c2.form_submit_button("Look up", type="primary", use_container_width=True)
    if go and t:
        try:
            with st.spinner(f"Reading {t}'s Form 4 filings from the last 6 months..."):
                name, df = lookup(t)
        except ValueError as e:
            st.error(str(e))
            st.stop()
        except Exception as e:
            st.error(f"Couldn't reach SEC EDGAR ({type(e).__name__}). Check SEC_USER_AGENT in the app's secrets.")
            st.stop()
        st.markdown(f"#### {name.title()} · {t}")
        if df.empty:
            st.write("No open-market insider purchases or sales in the last 6 months (grants and option exercises are ignored).")
        else:
            s = clusters.summarise_company(df)
            st.markdown(stats_html([("Insider buys", s["buys"]), ("Bought", money(s["buy_value"])),
                                    ("Insider sells", s["sells"]), ("Sold", money(s["sell_value"]))]),
                        unsafe_allow_html=True)
            c = clusters.find_clusters(df, as_of=dt.date.today().isoformat(), window_days=30, min_insiders=2, min_value=0)
            if not c.empty:
                st.success(f"Cluster: {c.iloc[0]['insiders']} insiders bought {money(c.iloc[0]['total_value'])} "
                           f"in the last 30 days.")
            view = df.drop_duplicates(["accession", "tx_index", "owner_cik"]).sort_values("trade_date", ascending=False)
            view = view.assign(Type=view["code"].map(form4.CODES), Insider=view["owner_name"].str.title(),
                               Value=view["value"].map(money), Price=view["price"].map(lambda x: f"${x:,.2f}"),
                               Shares=view["shares"].map(lambda x: f"{x:,.0f}"))
            st.dataframe(view[["trade_date", "Type", "Insider", "role", "Shares", "Price", "Value"]]
                         .rename(columns={"trade_date": "Date", "role": "Role"}), hide_index=True, use_container_width=True)

with tab_how:
    st.markdown("""
**Where the data comes from.** Company insiders (officers, directors and 10% owners) must report trades in their
company's stock to the SEC on **Form 4**, usually within two business days. This app reads those filings directly
from SEC EDGAR.

**What counts.** Only open-market **purchases (code P)** and **sales (code S)**. Option exercises, stock grants,
tax withholding and gifts are ignored, because they say little about what an insider thinks the stock is worth.

**What a cluster is.** At least *N* different insiders buying the same company's stock within the chosen window.
Joint filings (e.g. a fund and its general partner) count as one buyer, and funds that are only 10% owners are
left out by default.

**The score** (higher = stronger signal, all rules visible in `radar/clusters.py`):
- 10 points per insider (up to 6)
- 5 × log₁₀ of the dollars bought (so $1m adds 30)
- +15 if a CEO, CFO, COO, president or chair is buying
- +10 if the median buyer grew their stake by 10% or more

**Pipeline.** A GitHub Action runs every weekday morning: it reads SEC's daily index, downloads each new Form 4,
parses the XML and stores the trades in a SQLite database that this app reads.

*Educational project, not investment advice. Insider buying is one signal among many and often does not
predict short-term returns.*
""")
    st.markdown('<p class="ir-note">Built with Python, SQLite and Streamlit · data: SEC EDGAR</p>', unsafe_allow_html=True)
