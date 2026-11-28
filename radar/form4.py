"""Parse SEC Form 4 ownership documents (the XML inside each filing) into flat trade rows."""

import re
import xml.etree.ElementTree as ET
from typing import Optional

# Transaction codes we keep. P = open-market purchase, S = open-market sale.
# (A = grant, M = option exercise, F = tax withholding, G = gift... are noise for this purpose.)
CODES = {"P": "Purchase", "S": "Sale"}

_XML_BLOCK = re.compile(r"<XML>\s*(.*?)\s*</XML>", re.S | re.I)


def extract_xml(text: str) -> Optional[str]:
    """Pull the <ownershipDocument> XML out of a full .txt submission (or return the input if it is XML)."""
    if "<ownershipDocument" in text and "<XML>" not in text.upper():
        return text[text.index("<"):] if not text.lstrip().startswith("<") else text.strip()
    for block in _XML_BLOCK.findall(text):
        if "<ownershipDocument" in block:
            return block[block.index("<"):]
    return None


def _text(node, path: str) -> Optional[str]:
    """Text of `path`, looking through the <value> wrapper SEC uses for most fields."""
    if node is None:
        return None
    el = node.find(path)
    if el is None:
        return None
    v = el.find("value")
    t = (v.text if v is not None else el.text) or ""
    t = t.strip()
    return t or None


def _num(node, path: str) -> Optional[float]:
    t = _text(node, path)
    try:
        return float(t.replace(",", "")) if t else None
    except ValueError:
        return None


def _flag(node, path: str) -> bool:
    return (_text(node, path) or "").lower() in ("1", "true", "yes")


def role_label(is_director: bool, is_officer: bool, title: Optional[str], is_ten_pct: bool) -> str:
    parts = []
    if is_officer:
        parts.append(title or "Officer")
    if is_director:
        parts.append("Director")
    if is_ten_pct:
        parts.append("10% owner")
    return ", ".join(parts) or "Other"


CSUITE = re.compile(r"\b(ceo|cfo|coo|president|chief|chair(man|woman|person)?)\b", re.I)


def is_csuite(role: str) -> bool:
    return bool(CSUITE.search(role or ""))


def parse_form4(xml: str, accession: str = "", filed: str = "") -> list[dict]:
    """All open-market purchases/sales in one Form 4, one row per reporting owner x transaction."""
    root = ET.fromstring(xml)
    if root.tag != "ownershipDocument":
        root = root.find(".//ownershipDocument")
        if root is None:
            return []
    issuer = root.find("issuer")
    issuer_cik = (_text(issuer, "issuerCik") or "").lstrip("0")
    ticker = (_text(issuer, "issuerTradingSymbol") or "").upper()
    issuer_name = _text(issuer, "issuerName") or ""

    owners = []
    for ro in root.findall("reportingOwner"):
        rel = ro.find("reportingOwnerRelationship")
        d, o, ten = _flag(rel, "isDirector"), _flag(rel, "isOfficer"), _flag(rel, "isTenPercentOwner")
        title = _text(rel, "officerTitle")
        owners.append({
            "owner_cik": (_text(ro, "reportingOwnerId/rptOwnerCik") or "").lstrip("0"),
            "owner_name": _text(ro, "reportingOwnerId/rptOwnerName") or "",
            "role": role_label(d, o, title, ten),
        })
    if not owners:
        return []

    rows = []
    for i, tx in enumerate(root.findall("nonDerivativeTable/nonDerivativeTransaction")):
        code = _text(tx, "transactionCoding/transactionCode")
        if code not in CODES:
            continue
        shares = _num(tx, "transactionAmounts/transactionShares")
        price = _num(tx, "transactionAmounts/transactionPricePerShare")
        after = _num(tx, "postTransactionAmounts/sharesOwnedFollowingTransaction")
        if not shares or not price:
            continue
        for ow in owners:  # joint filings list several owners for the same trade
            rows.append({
                "accession": accession, "tx_index": i, "joint": len(owners) > 1, "filed": filed,
                "issuer_cik": issuer_cik, "ticker": ticker, "issuer_name": issuer_name,
                **ow,
                "trade_date": (_text(tx, "transactionDate") or "")[:10],
                "code": code,
                "shares": shares, "price": price, "value": round(shares * price, 2),
                "owned_after": after,
                "direct": (_text(tx, "ownershipNature/directOrIndirectOwnership") or "D") == "D",
            })
    return rows
