from _findoc.answer import citations_for, extractive_answer, verify

CHUNKS = [
    {"id": "a", "doc_id": "d", "company": "Helios Power", "fiscal_year": 2024, "section": "Financial statements",
     "page": 4, "kind": "table", "header": "[Helios Power | FY2024 | Financial statements | page 4]",
     "text": "Consolidated statement of income\nUSD millions | FY2024 | FY2023\nRevenue | 5,406 | 4,812\nNet income | 612 | 540",
     "bbox": [0, 0, 1, 1],
     "rows": [{"cells": ["Revenue", "5,406", "4,812"], "bbox": [0, 0, 1, 0.5]},
              {"cells": ["Net income", "612", "540"], "bbox": [0, 0.5, 1, 1]}]},
]


def test_supported_claim():
    v = verify("Helios Power net income was USD 612 million in FY2024 [S1].", CHUNKS)
    assert v["faithfulness"] == 1.0


def test_wrong_number_is_flagged():
    v = verify("Helios Power net income was USD 700 million in FY2024 [S1].", CHUNKS)
    assert v["faithfulness"] == 0.0
    assert "700" in v["claims"][0]["reason"]


def test_uncited_claim_is_flagged():
    v = verify("Net income was 612 million.", CHUNKS)
    assert v["claims"][0]["reason"] == "no citation"


def test_row_highlight_targets_cited_row():
    cites = citations_for("Net income was USD 612 million [S1].", CHUNKS)
    assert cites[0]["highlight_rows"] == [1]


def test_extractive_fallback_cites_sources():
    text = extractive_answer("What was net income?", CHUNKS)
    assert "[S1]" in text and "612" in text
