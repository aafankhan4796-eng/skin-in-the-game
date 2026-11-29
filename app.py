"""Skin in the Game: spot cluster buys (several insiders buying their own company's stock) from SEC Form 4 filings."""

import datetime as dt
import html
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from radar import clusters, db, edgar, form4

st.set_page_config(page_title="Skin in the Game", page_icon="🎯", layout="centered")
DB_PATH = Path(__file__).parent / "data" / "insider.db"

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500;700&display=swap');
html, body, [class*="css"], .stMarkdown, button, input { font-family: 'Inter', sans-serif; }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stHeader"] { visibility: hidden; height: 0; }
.stApp { background: radial-gradient(1200px 500px at 10% -10%, rgba(34,197,94,.10), transparent 60%),
                     radial-gradient(900px 400px at 100% 0%, rgba(56,189,248,.08), transparent 60%), #07090D; }
.block-container { padding-top: 1.6rem; max-width: 940px; }
.sg-kicker { font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .18em; color: #22C55E;
             text-transform: uppercase; display: flex; align-items: center; gap: 8px; }
.sg-dot { width: 8px; height: 8px; border-radius: 50%; background: #22C55E; box-shadow: 0 0 12px #22C55E;
          animation: pulse 1.8s infinite; }
@keyframes pulse { 0%,100% { opacity: 1 } 50% { opacity: .35 } }
.sg-title { font-family: 'Space Grotesk', sans-serif; font-size: 3rem; font-weight: 700; line-height: 1.02;
            letter-spacing: -.035em; margin: .35rem 0 .2rem; color: #F2F5F8; }
.sg-title em { font-style: normal; background: linear-gradient(90deg, #22C55E, #A3E635);
               -webkit-background-clip: text; background-clip: text; color: transparent; }
.sg-sub { color: #8B97A6; font-size: 1.02rem; margin-bottom: 1.1rem; max-width: 640px; }
.sg-stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: .4rem 0 1.1rem; }
.sg-stat { background: rgba(255,255,255,.035); border: 1px solid rgba(255,255,255,.07); border-radius: 14px; padding: 12px 14px; }
.sg-stat .k { font-size: .68rem; color: #7D8896; text-transform: uppercase; letter-spacing: .1em; }
.sg-stat .v { font-family: 'JetBrains Mono', monospace; font-size: 1.35rem; font-weight: 700; color: #F2F5F8; margin-top: 2px; }
.sg-hero { position: relative; border-radius: 18px; padding: 18px 20px; margin: 4px 0 14px; overflow: hidden;
           background: linear-gradient(135deg, rgba(34,197,94,.16), rgba(34,197,94,.03) 55%, rgba(56,189,248,.06));
           border: 1px solid rgba(34,197,94,.35); box-shadow: 0 0 40px rgba(34,197,94,.08); }
.sg-hero .lbl { font-family: 'JetBrains Mono', monospace; font-size: .7rem; letter-spacing: .14em; color: #86EFAC; }
.sg-hero .tk { font-family: 'Space Grotesk', sans-serif; font-size: 2.2rem; font-weight: 700; color: #fff; line-height: 1.1; }
.sg-hero .co { color: #B6C2CF; font-size: .95rem; }
.sg-hero .nums { display: flex; gap: 26px; margin-top: 10px; flex-wrap: wrap; }
.sg-hero .nums div { font-family: 'JetBrains Mono', monospace; font-size: 1.15rem; color: #F2F5F8; font-weight: 700; }
.sg-hero .nums span { display: block; font-family: 'Inter'; font-size: .68rem; color: #86EFAC; letter-spacing: .08em;
                      text-transform: uppercase; font-weight: 500; }
.sg-card { background: rgba(255,255,255,.03); border: 1px solid rgba(255,255,255,.07); border-radius: 14px;
           padding: 13px 16px; margin: 9px 0; transition: border-color .2s, transform .2s; }
.sg-card:hover { border-color: rgba(34,197,94,.45); transform: translateY(-1px); }
.sg-card .h { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.sg-card .t { font-family: 'Space Grotesk', sans-serif; font-weight: 700; font-size: 1.12rem; color: #F2F5F8; }
.sg-card .t small { font-family: 'Inter'; font-weight: 400; color: #8B97A6; font-size: .88rem; margin-left: 6px; }
.sg-card .m { color: #8B97A6; font-size: .84rem; margin: 4px 0 7px; font-family: 'JetBrains Mono', monospace; }
.sg-card .b { font-size: .86rem; color: #C5CED8; }
.sg-score { font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: .85rem; padding: 3px 10px;
            border-radius: 999px; white-space: nowrap; }
.sg-s1 { background: rgba(34,197,94,.15); color: #4ADE80; border: 1px solid rgba(34,197,94,.4); }
.sg-s2 { background: rgba(250,204,21,.12); color: #FACC15; border: 1px solid rgba(250,204,21,.35); }
.sg-s3 { background: rgba(148,163,184,.1); color: #A9B4C2; border: 1px solid rgba(148,163,184,.3); }
.sg-tag { display: inline-block; font-size: .7rem; padding: 2px 8px; border-radius: 999px; margin-left: 6px;
          background: rgba(56,189,248,.12); color: #7DD3FC; border: 1px solid rgba(56,189,248,.3); vertical-align: 2px; }
.sg-note { font-size: .78rem; color: #6B7684; }
.stTabs [data-baseweb="tab-list"] { gap: 6px; border-bottom: 1px solid rgba(255,255,255,.08); }
.stTabs [data-baseweb="tab"] { font-family: 'Space Grotesk', sans-serif; font-weight: 600; color: #8B97A6; }
.stTabs [aria-selected="true"] { color: #F2F5F8 !important; }
@media (max-width: 640px) { .sg-stats { grid-template-columns: repeat(2, 1fr); } .sg-title { font-size: 2.3rem; } }
</style>
""", unsafe_allow_html=True)


def secret(name):
    try:
        return st.secrets.get(name)
    except Exception:
        return None


def money(x: float) -> str:
    for d, u in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= d:
            return f"${x / d:,.1f}{u}"
    return f"${x:,.0f}"


def esc(s) -> str:
    return html.escape(str(s))


def tier(score: float) -> tuple[str, str]:
    if score >= 100:
        return "sg-s1", "🔥 STRONG"
    if score >= 85:
        return "sg-s2", "NOTABLE"
    return "sg-s3", "WATCH"


def stats_html(items):
    return '<div class="sg-stats">' + "".join(
        f'<div class="sg-stat"><div class="k">{k}</div><div class="v">{v}</div></div>' for k, v in items) + "</div>"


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


def dark(fig, height):
    fig.update_layout(height=height, margin=dict(l=6, r=6, t=6, b=6), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#A9B4C2", family="Inter"),
                      xaxis=dict(gridcolor="rgba(255,255,255,.06)", zeroline=False),
                      yaxis=dict(gridcolor="rgba(0,0,0,0)"), coloraxis_showscale=False)
    return fig


st.markdown('<div class="sg-kicker"><span class="sg-dot"></span>Live from SEC Form 4 filings</div>'
            '<div class="sg-title">Skin in the <em>Game</em></div>'
            '<div class="sg-sub">When insiders bet their own money. This app flags <b>cluster buys</b>, where several '
            'executives and directors buy their company\'s stock on the open market within weeks of each other.</div>',
            unsafe_allow_html=True)

tab_radar, tab_lookup, tab_how = st.tabs(["🎯  Cluster buys", "🔎  Ticker lookup", "⚙️  How it works"])

with tab_radar:
    trades, info = load_db(DB_PATH.stat().st_mtime if DB_PATH.exists() else 0)
    if trades.empty:
        st.info("Warming up: the database fills after the first daily data run on GitHub. "
                "The ticker lookup works in the meantime.")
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
            ("Clusters", len(res)), ("Insider buys", f"{len(buys.drop_duplicates(['accession', 'tx_index'])):,}"),
            ("Filings read", f"{info['filings']:,}"), ("Data to", (info["last_filed"] or "—")[5:] or "—"),
        ]), unsafe_allow_html=True)
        if res.empty:
            st.write("No clusters match these filters. Try a longer window or fewer insiders.")
        else:
            top1 = res.iloc[0]
            cls, lab = tier(top1["score"])
            st.markdown(
                f'<div class="sg-hero"><div class="lbl">#1 SIGNAL RIGHT NOW · {lab}</div>'
                f'<div class="tk">{esc(top1["ticker"])}</div><div class="co">{esc(top1["company"].title())}</div>'
                f'<div class="nums"><div><span>Insiders buying</span>{top1["insiders"]}</div>'
                f'<div><span>Bought</span>{money(top1["total_value"])}</div>'
                f'<div><span>Score</span>{top1["score"]:.0f}</div>'
                f'<div><span>Window</span>{top1["first_buy"][5:]} → {top1["last_buy"][5:]}</div></div></div>',
                unsafe_allow_html=True)
            top = res.head(10).copy()
            fig = px.bar(top[::-1], x="total_value", y="ticker", orientation="h", color="score",
                         color_continuous_scale=["#16A34A", "#22C55E", "#A3E635"], text="insiders",
                         labels={"total_value": "Bought ($)", "ticker": ""},
                         hover_data={"company": True, "insiders": True, "score": True})
            fig.update_traces(texttemplate="%{text} insiders", textposition="inside", insidetextanchor="end",
                              textfont_color="#07090D", marker_line_width=0)
            st.plotly_chart(dark(fig, 60 + 30 * len(top)), use_container_width=True, config={"displayModeBar": False})
            for _, r in res.head(25).iterrows():
                cls, lab = tier(r["score"])
                tag = '<span class="sg-tag">C-SUITE</span>' if r["csuite"] else ""
                inc = f" · stake +{r['median_increase']:.0%}" if r["median_increase"] else ""
                st.markdown(
                    f'<div class="sg-card"><div class="h"><div class="t">{esc(r["ticker"])}'
                    f'<small>{esc(r["company"].title())}</small>{tag}</div>'
                    f'<span class="sg-score {cls}">{lab} · {r["score"]:.0f}</span></div>'
                    f'<div class="m">{r["insiders"]} insiders · {money(r["total_value"])} · '
                    f'{r["first_buy"]} → {r["last_buy"]}{inc}</div><div class="b">{esc(r["buyers"])}</div></div>',
                    unsafe_allow_html=True)
            st.download_button("Download clusters (.csv)", res.to_csv(index=False), "skin_in_the_game_clusters.csv")

with tab_lookup:
    with st.form("lookup"):
        c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
        t = c1.text_input("US stock ticker", placeholder="e.g. AAPL, KO, PFE").strip().upper()
        go = c2.form_submit_button("Scan", type="primary", use_container_width=True)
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
        st.markdown(f'<div class="sg-title" style="font-size:2rem">{esc(t)} '
                    f'<span style="font-size:1rem;color:#8B97A6;font-family:Inter">{esc(name.title())}</span></div>',
                    unsafe_allow_html=True)
        if df.empty:
            st.write("No open-market insider purchases or sales in the last 6 months (grants and option exercises are ignored).")
        else:
            s = clusters.summarise_company(df)
            st.markdown(stats_html([("Insider buys", s["buys"]), ("Bought", money(s["buy_value"])),
                                    ("Insider sells", s["sells"]), ("Sold", money(s["sell_value"]))]),
                        unsafe_allow_html=True)
            c = clusters.find_clusters(df, as_of=dt.date.today().isoformat(), window_days=30, min_insiders=2, min_value=0)
            if not c.empty:
                st.success(f"🔥 Cluster: {c.iloc[0]['insiders']} insiders bought {money(c.iloc[0]['total_value'])} "
                           f"in the last 30 days.")
            view = df.drop_duplicates(["accession", "tx_index", "owner_cik"]).sort_values("trade_date", ascending=False)
            view = view.assign(Type=view["code"].map({"P": "🟢 Buy", "S": "🔴 Sell"}), Insider=view["owner_name"].str.title(),
                               Value=view["value"].map(money), Price=view["price"].map(lambda x: f"${x:,.2f}"),
                               Shares=view["shares"].map(lambda x: f"{x:,.0f}"))
            st.dataframe(view[["trade_date", "Type", "Insider", "role", "Shares", "Price", "Value"]]
                         .rename(columns={"trade_date": "Date", "role": "Role"}), hide_index=True, use_container_width=True)

with tab_how:
    st.markdown("""
**Why it works.** Insiders sell for lots of reasons, like taxes, a house or diversifying. They mostly buy for one:
they think the stock is cheap. When **several** of them buy around the same time, that's a much stronger signal
than one person buying.

**Where the data comes from.** Officers, directors and 10% owners must report trades in their company's stock on
SEC **Form 4**, usually within two business days. Everything here is read straight from SEC EDGAR.

**What counts.** Only open-market **buys (code P)** and **sells (code S)**. Option exercises, stock grants, tax
withholding and gifts are ignored. Joint filings (e.g. a fund and its manager) count as one buyer, and funds that
are only 10% owners are left out by default.

**The score** (all rules are in `radar/clusters.py`):
- 10 points per insider (up to 6)
- 5 × log₁₀ of the dollars bought ($1M adds 30)
- +15 if a CEO, CFO, COO, president or chair is buying
- +10 if the typical buyer grew their stake by 10% or more

🔥 **Strong** = 100+ · **Notable** = 85–99 · **Watch** = below 85

**Pipeline.** Every weekday morning a GitHub Action reads SEC's daily index, downloads each new Form 4, parses the
XML and stores the trades in SQLite. This app reads that database.

*Educational project, not investment advice. Insider buying is one signal among many and often doesn't predict
short-term returns.*
""")
    st.markdown('<p class="sg-note">Python · SQLite · GitHub Actions · Streamlit · data: SEC EDGAR</p>',
                unsafe_allow_html=True)
