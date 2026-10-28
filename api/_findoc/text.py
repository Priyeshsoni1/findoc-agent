"""Text helpers shared by ingestion, retrieval and evaluation."""
from __future__ import annotations

import re

_TOKEN = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)*")
STOPWORDS = frozenset(
    """a an the and or of in on for to by with from at as is was were be been are
    did does do what which who how why when where this that these those its it
    their his her our your my me we you they them than then there into about
    over under between during per vs versus give gave report reported""".split()
)


def contextual_header(company: str, fiscal_year: int | str, section: str, page: int) -> str:
    """The header prepended to every chunk before embedding and indexing.

    Body text in annual reports says "the Company" and rarely restates the
    year, so without this header a chunk about Helios Power's 2024 risks is
    indistinguishable from Kestrel Motors' 2023 risks.
    """
    return f"[{company} | FY{fiscal_year} | {section} | page {page}]"


def tokenize(text: str) -> list[str]:
    text = text.lower().replace("'s ", " ").replace("’s ", " ")
    toks = []
    for t in _TOKEN.findall(text):
        t = t.replace(",", "")
        if t in STOPWORDS:
            continue
        # Treat "fy2024" and "2024" as the same year token.
        if t.startswith("fy") and t[2:].isdigit():
            toks.append(t[2:])
            continue
        toks.append(_stem(t))
    return toks


def _stem(t: str) -> str:
    # Tiny suffix stripper; good enough for BM25 on English financial prose.
    for suf in ("ings", "ing", "ies", "es", "s", "ed"):
        if len(t) > len(suf) + 3 and t.endswith(suf) and not t[-len(suf) - 1].isdigit():
            return t[: -len(suf)] + ("y" if suf == "ies" else "")
    return t


NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?")


def numbers_in(text: str) -> set[str]:
    out = set()
    for m in NUMBER.findall(text):
        n = m.replace(",", "").rstrip("%")
        if len(n) >= 2 or "." in n:
            out.add(n)
    return out
