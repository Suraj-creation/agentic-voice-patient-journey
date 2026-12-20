"""Small BM25-style lexical scorer used alongside embeddings (works with any embedding provider)."""

import math
import re
from collections import Counter

_STOP = frozenset(
    "a an and are as at be but by can could did do does for from get give had has have how i if in "
    "into is it its me my of on or our please should so tell than that the their them there these "
    "this to up us was we were what when where which who whom why will with would you your about "
    "any need want know like also just much many some am happen happens "
    "explain show able required needed bring".split()
)

_SYNONYMS = {
    "timing": "hour",
    "timings": "hour",
    "opening": "hour",
    "opens": "hour",
    "closing": "hour",
    "closes": "hour",
    "close": "hour",
    "visiting": "visit",
    "visitors": "visit",
    "register": "registration",
    "registering": "registration",
    "paperwork": "document",
    "papers": "document",
    "id": "identification",
    "elevator": "lift",
    "elevators": "lift",
    "chemist": "pharmacy",
    "dispensary": "pharmacy",
    "laboratory": "lab",
    "park": "parking",
    "cancel": "cancellation",
    "cancelled": "cancellation",
    "reimburse": "reimbursement",
    "deliver": "delivery",
    "complaint": "complain",
    "complaints": "complain",
    "grievance": "complain",
    "pay": "payment",
    "paying": "payment",
    "paid": "payment",
    "labs": "lab",
    "open": "hour",
    "visitor": "visit",
    "located": "location",
    "locate": "location",
    "prep": "prepare",
    "preparation": "prepare",
    "preparing": "prepare",
    "fasting": "fast",
    "doctors": "doctor",
    "consultation": "consult",
    "consultations": "consult",
    "teleconsult": "consult",
    "fees": "fee",
    "charges": "fee",
    "charge": "fee",
    "cost": "fee",
    "price": "fee",
    "bills": "bill",
    "billing": "bill",
    "insured": "insurance",
    "cashless": "insurance",
    "tpa": "insurance",
    "medicine": "medication",
    "medicines": "medication",
    "drug": "medication",
    "drugs": "medication",
    "tablet": "medication",
    "tablets": "medication",
}


def _stem(tok: str) -> str:
    tok = _SYNONYMS.get(tok, tok)
    if len(tok) > 5 and tok.endswith("ing"):
        tok = tok[:-3]
    elif len(tok) > 4 and tok.endswith("ies"):
        tok = tok[:-3] + "y"
    elif len(tok) > 4 and tok.endswith("ed"):
        tok = tok[:-2]
    elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        tok = tok[:-1]
    return tok


def tokenize(text: str) -> list[str]:
    out = []
    normalized = re.sub(r"\bwi[\s-]?fi\b", "wifi", text.lower())
    for raw in re.findall(r"[a-z0-9]+", normalized):
        if raw in _STOP or len(raw) < 2:
            continue
        out.append(_stem(raw))
    return out


# Project common patient phrases onto the vocabulary of the approved section headings.
# Only the expanded text is searched. Facts and times always come from the indexed content.
_SECTION_QUERIES = [
    (
        r"\b(?:upi|cheques?|debit cards?|credit cards?|net banking|payment methods?)\b",
        "payment methods",
    ),
    (
        r"\b(?:cashless|insurance)\b.*\b(?:documents?|bring|paperwork|planned admission)\b|"
        r"\b(?:bring|documents?|paperwork)\b.*\bcashless\b",
        "cashless process for planned admissions",
    ),
    (
        r"\b(?:who|others?)\b.*\b(?:access|see|read|view)\b.*\b(?:records?|information|data)\b",
        "who can see your information",
    ),
    (
        r"\b(?:how long|turnaround|when|how soon)\b.*\b(?:lab|blood|test|scan|report)\b.*"
        r"\b(?:reports?|results?|take|ready)\b",
        "report turnaround",
    ),
    (
        r"\b(?:when|timings?|hours?)\b.*\b(?:blood|urine|samples?|collection)\b",
        "sample collection hours",
    ),
    (
        r"\b(?:file|make|submit|raise|register)\b.*\b(?:grievance|complaint|feedback)\b",
        "give feedback or complain",
    ),
    (
        r"\b(?:pharmacy|chemist|dispensary)\b.*\b(?:open|close|timings?|hours?)\b",
        "pharmacy location and hours",
    ),
    (r"\b(?:parking|park my (?:car|bike))\b", "parking"),
    (r"\bwi[ -]?fi\b", "wifi"),
]
_SECTION_PATTERNS = [(re.compile(pattern, re.I), hint) for pattern, hint in _SECTION_QUERIES]


def section_hint(query: str) -> str | None:
    return next((hint for pattern, hint in _SECTION_PATTERNS if pattern.search(query)), None)


K1 = 1.2
B = 0.75
# A chunk that carries roughly half of the query's idf mass already counts as a full match.
LEXICAL_SCALE = 1.6


def lexical_scores(query: str, documents: list[str]) -> list[float]:
    """Return one score per document in [0, 1]: idf-weighted share of the query that matches.

    BM25 term weights, normalised by the best attainable score for the query. Query terms
    absent from the whole corpus count at maximum idf, so off-topic words dilute the score
    instead of being ignored.
    """
    q_terms = set(tokenize(query))
    n = len(documents)
    if not q_terms or n == 0:
        return [0.0] * n
    docs = [Counter(tokenize(d)) for d in documents]
    lengths = [sum(d.values()) or 1 for d in docs]
    avg_len = sum(lengths) / n
    df = {t: sum(1 for d in docs if t in d) for t in q_terms}
    idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in q_terms}
    ceiling = sum(idf[t] * (K1 + 1) for t in q_terms)
    scores = []
    for d, length in zip(docs, lengths, strict=True):
        s = 0.0
        matched = 0
        for t in q_terms:
            tf = d.get(t, 0)
            if tf:
                matched += 1
                s += idf[t] * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / avg_len))
        # Matching one rare word out of many is weak evidence: scale by the share of terms hit.
        coverage = math.sqrt(matched / len(q_terms))
        scores.append(min(1.0, s / ceiling * LEXICAL_SCALE * coverage))
    return scores
