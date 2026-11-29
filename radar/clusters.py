"""Find cluster buys: several different insiders buying the same company's stock on the open market within a short window.

Why it matters: insiders sell for many reasons (taxes, a house, diversification) but usually buy for one,
they think the shares are cheap. Several insiders buying around the same time is a stronger signal than one.
"""

import math
from typing import Optional

import pandas as pd

from .form4 import is_csuite

MAX_TRADE_VALUE = 1e9  # larger single trades in Form 4s are almost always typos (wrong price or share count)


def _buyer_ids(df: pd.DataFrame) -> pd.Series:
    """Joint filings (e.g. a fund and its general partner) are one buyer, not several."""
    first_owner = df.groupby("accession")["owner_cik"].transform("min")
    return df["owner_cik"].where(~df["joint"].astype(bool), first_owner)


def score(insiders: int, value: float, csuite: bool, median_increase: Optional[float]) -> float:
    """Transparent score (higher = stronger): breadth of buying matters most, then size, seniority and conviction."""
    s = 10 * min(insiders, 6) + 5 * math.log10(max(value, 1))
    s += 15 if csuite else 0
    s += 10 if (median_increase or 0) >= 0.10 else 0
    return round(s, 1)


def clean_trades(df: pd.DataFrame, today: Optional[pd.Timestamp] = None) -> pd.DataFrame:
    """Drop rows that real filings get wrong: trade dates in the future or long before the filing, and absurd values."""
    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
    today = today or pd.Timestamp.today().normalize()
    ok = df["trade_date"].notna() & (df["trade_date"] <= today) & (df["value"] <= MAX_TRADE_VALUE)
    if "filed" in df:
        filed = pd.to_datetime(df["filed"], errors="coerce")
        # a trade is reported within days of happening; allow late filers, reject obvious year typos
        ok &= filed.isna() | ((df["trade_date"] <= filed + pd.Timedelta(days=1)) &
                              (df["trade_date"] >= filed - pd.Timedelta(days=365)))
    return df[ok]


def find_clusters(trades: pd.DataFrame, as_of: Optional[str] = None, window_days: int = 14,
                  min_insiders: int = 3, min_value: float = 100_000, exclude_funds: bool = True) -> pd.DataFrame:
    cols = ["ticker", "company", "insiders", "total_value", "csuite", "median_increase", "first_buy",
            "last_buy", "score", "buyers", "issuer_cik"]
    df = trades[trades["code"] == "P"].copy()
    if exclude_funds:  # holders that are only "10% owner" are usually funds, not people inside the company
        df = df[df["role"] != "10% owner"]
    df = clean_trades(df, pd.Timestamp(as_of) if as_of else None)
    if df.empty:
        return pd.DataFrame(columns=cols)
    end = pd.Timestamp(as_of) if as_of else df["trade_date"].max()
    df = df[(df["trade_date"] > end - pd.Timedelta(days=window_days)) & (df["trade_date"] <= end)]
    if df.empty:
        return pd.DataFrame(columns=cols)
    df["buyer"] = _buyer_ids(df)
    prior = df["owned_after"] - df["shares"]
    df["increase"] = (df["shares"] / prior).where(prior > 0)

    out = []
    for cik, g in df.groupby("issuer_cik"):
        n = g["buyer"].nunique()
        value = g.drop_duplicates(["accession", "tx_index"])["value"].sum()
        if n < min_insiders or value < min_value:
            continue
        per_buyer = (g.sort_values("value", ascending=False).drop_duplicates("buyer")
                     .apply(lambda r: f"{r['owner_name'].title()} ({r['role']})", axis=1))
        cs = any(is_csuite(r) for r in g["role"])
        med = g["increase"].median()
        med = None if pd.isna(med) else float(med)
        last = g.sort_values("trade_date").iloc[-1]
        out.append({
            "ticker": last["ticker"] or "—", "company": last["issuer_name"], "insiders": n,
            "total_value": round(value), "csuite": cs, "median_increase": med,
            "first_buy": g["trade_date"].min().date().isoformat(), "last_buy": g["trade_date"].max().date().isoformat(),
            "score": score(n, value, cs, med), "buyers": "; ".join(per_buyer), "issuer_cik": cik,
        })
    res = pd.DataFrame(out, columns=cols)
    return res.sort_values(["score", "total_value"], ascending=False).reset_index(drop=True)


def summarise_company(trades: pd.DataFrame) -> dict:
    """Headline numbers for one company's recent insider activity (ticker lookup)."""
    p, s = trades[trades["code"] == "P"], trades[trades["code"] == "S"]
    return {
        "buys": len(p.drop_duplicates(["accession", "tx_index"])),
        "sells": len(s.drop_duplicates(["accession", "tx_index"])),
        "buy_value": float(p.drop_duplicates(["accession", "tx_index"])["value"].sum()),
        "sell_value": float(s.drop_duplicates(["accession", "tx_index"])["value"].sum()),
        "buyers": int(p["owner_cik"].nunique()),
    }
