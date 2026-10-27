"""Build the bundled SAMPLE corpus and its golden question set.

The companies below are fictional. The sample exists so the deployed demo
works with zero setup and so the evaluation harness has something to run on.
For the real project, ingest public filings with `ingestion/ingest.py`.

Output:
  api/_data/sample_corpus.json   documents + chunks (with page bounding boxes)
  eval/golden_set.jsonl          questions with the chunk ids that answer them

Like real annual reports, most body text says "the Company" instead of the
company name and never repeats the fiscal year. That is exactly why
contextual chunk headers matter, and the ablation measures it.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE_W, PAGE_H = 612, 792
MARGIN = 54

COMPANIES = {
    "Helios Power": {
        "ticker": "HLPW",
        "sector": "Utilities · Renewables",
        "kind": "industrial",
        "fin": {
            2022: dict(rev=4210, cogs=2694, opex=842, net=388, eps=2.61, assets=21400, liab=13950, cash=1120, debt=8410, capex=2650),
            2023: dict(rev=4812, cogs=3031, opex=916, net=540, eps=3.62, assets=23650, liab=15120, cash=1380, debt=9020, capex=3100),
            2024: dict(rev=5406, cogs=3352, opex=987, net=612, eps=4.09, assets=26180, liab=16540, cash=1515, debt=9640, capex=3450),
        },
        "segments": {
            2022: {"Wind generation": 1850, "Solar generation": 1310, "Grid services": 760, "Storage": 290},
            2023: {"Wind generation": 1985, "Solar generation": 1620, "Grid services": 812, "Storage": 395},
            2024: {"Wind generation": 2040, "Solar generation": 2005, "Grid services": 846, "Storage": 515},
        },
        "business": "The Company develops, owns and operates utility-scale wind and solar farms and sells power under long-term purchase agreements. It also provides grid balancing services to regional transmission operators and is building a battery storage fleet co-located with its solar sites.",
        "drivers": {
            2023: "Revenue growth was driven primarily by 1.4 GW of new solar capacity reaching commercial operation and higher contracted prices on renewed purchase agreements. Wind output was broadly flat as below-average wind speeds in the second half offset new turbines.",
            2024: "Revenue growth reflected a full year of the solar capacity added in the prior year, a further 1.1 GW of solar commissioning, and storage revenue growing 30% as two large battery projects entered service. Solar generation is now nearly equal to wind as a share of revenue.",
        },
        "risks": [
            "Curtailment risk: transmission congestion in the western region forced curtailment of output during peak solar hours, and further curtailment could reduce realised generation revenue.",
            "Interest rate risk: the Company finances projects with long-dated debt, and higher rates increase the cost of capital for the development pipeline.",
            "Supply chain risk: module and turbine procurement depends on a small number of suppliers, and trade restrictions on solar components could delay commissioning schedules.",
        ],
        "outlook": {
            2023: "For the coming year the Company expects capital expenditure of approximately USD 3.4 billion, focused on solar and storage, and targets 1.0 to 1.2 GW of new capacity.",
            2024: "For the coming year the Company expects capital expenditure of approximately USD 3.8 billion, with storage rising to roughly one third of spend, and targets adjusted EPS growth of 8% to 10%.",
        },
    },
    "Aurelia Bank": {
        "ticker": "AURB",
        "sector": "Financials · Banking",
        "kind": "bank",
        "fin": {
            2022: dict(nii=6120, nonii=2310, prov=480, nonie=4950, net=2210, eps=5.12, assets=182000, deposits=148500, loans=121300, cet1=12.1),
            2023: dict(nii=6890, nonii=2405, prov=760, nonie=5210, net=2470, eps=5.78, assets=190400, deposits=151200, loans=126800, cet1=12.4),
            2024: dict(nii=6710, nonii=2690, prov=910, nonie=5330, net=2380, eps=5.61, assets=197900, deposits=156900, loans=130200, cet1=12.9),
        },
        "segments": {
            2022: {"Retail banking": 4380, "Commercial banking": 2510, "Wealth management": 1040, "Markets": 500},
            2023: {"Retail banking": 4820, "Commercial banking": 2760, "Wealth management": 1110, "Markets": 605},
            2024: {"Retail banking": 4650, "Commercial banking": 2880, "Wealth management": 1270, "Markets": 600},
        },
        "business": "The Company is a regional commercial bank offering deposit accounts, mortgages and consumer credit to households, lending and treasury services to mid-sized businesses, and advisory-led wealth management to high net worth clients.",
        "drivers": {
            2023: "Net interest income rose as loan yields repriced faster than deposit costs following policy rate increases. The provision for credit losses increased as the Company built reserves against commercial real estate exposure.",
            2024: "Net interest income declined modestly as deposit costs caught up with asset yields and customers moved balances into higher-yielding term deposits. Fee income from wealth management grew on higher assets under management, partly offsetting the margin pressure.",
        },
        "risks": [
            "Credit risk: the commercial real estate portfolio, particularly office loans maturing over the next two years, could see higher defaults if valuations fall further.",
            "Funding risk: competition for deposits has increased funding costs, and a faster shift to term deposits would compress net interest margin.",
            "Regulatory risk: proposed changes to capital rules could require the Company to hold more CET1 capital, limiting buybacks.",
        ],
        "outlook": {
            2023: "Management expects net interest income to be flat to slightly lower in the coming year and plans to keep the CET1 ratio above 12.5% while resuming share repurchases.",
            2024: "Management expects net interest income to stabilise in the second half of the coming year, non-interest expense growth below 3%, and a share repurchase programme of up to USD 1.0 billion.",
        },
    },
    "Kestrel Motors": {
        "ticker": "KSTM",
        "sector": "Consumer · Automotive",
        "kind": "industrial",
        "fin": {
            2022: dict(rev=9820, cogs=8150, opex=1460, net=95, eps=0.31, assets=14200, liab=8100, cash=2900, debt=3050, capex=1250, units=152000),
            2023: dict(rev=12640, cogs=10240, opex=1690, net=520, eps=1.68, assets=16950, liab=9380, cash=3410, debt=3200, capex=1580, units=191000),
            2024: dict(rev=13980, cogs=11460, opex=1810, net=455, eps=1.47, assets=18800, liab=10620, cash=3020, debt=3900, capex=1920, units=214000),
        },
        "segments": {
            2022: {"Passenger EVs": 7420, "Commercial vans": 1610, "Battery packs": 520, "Software & services": 270},
            2023: {"Passenger EVs": 9510, "Commercial vans": 2150, "Battery packs": 610, "Software & services": 370},
            2024: {"Passenger EVs": 10120, "Commercial vans": 2610, "Battery packs": 735, "Software & services": 515},
        },
        "business": "The Company designs and manufactures battery electric passenger vehicles and commercial delivery vans, sells battery packs to third-party fleet converters, and earns recurring revenue from connected-vehicle software subscriptions.",
        "drivers": {
            2023: "Revenue growth was driven by a 26% increase in vehicle deliveries following the ramp of the second assembly plant. Gross margin improved as battery cell costs declined.",
            2024: "Revenue grew on higher van volumes and software subscriptions, but price reductions on the passenger lineup in response to competition lowered average selling prices and compressed gross margin.",
        },
        "risks": [
            "Pricing risk: intensifying competition in electric vehicles has led to price cuts across the industry, and further reductions would pressure margins.",
            "Battery supply risk: the Company sources most cells from two suppliers under fixed-volume contracts, and a disruption would halt production lines.",
            "Recall and warranty risk: a software defect affecting regenerative braking led to an over-the-air recall in the year, and future defects could raise warranty costs.",
        ],
        "outlook": {
            2023: "The Company expects deliveries of 205,000 to 220,000 vehicles in the coming year and capital expenditure of about USD 1.9 billion for the third plant.",
            2024: "The Company expects deliveries of 230,000 to 245,000 vehicles in the coming year, capital expenditure of about USD 2.1 billion, and gross margin recovery from cost-down programmes.",
        },
    },
}


def fmt(v: float) -> str:
    if isinstance(v, float) and v < 100:
        return f"{v:.2f}"
    return f"{v:,.0f}"


class PageBuilder:
    def __init__(self, doc_id: str, page: int):
        self.doc_id, self.page, self.y, self.blocks = doc_id, page, MARGIN + 18, []

    def text(self, section, body, size=10.5, heading=False, chunk=True):
        chars_per_line = 92 if not heading else 60
        lines = max(1, -(-len(body) // chars_per_line))
        h = lines * (size * 1.45) + 4
        bbox = [MARGIN, round(self.y, 1), PAGE_W - MARGIN, round(self.y + h, 1)]
        self.blocks.append(dict(kind="heading" if heading else "text", section=section, text=body, bbox=bbox, chunk=chunk, size=size))
        self.y += h + (8 if heading else 12)

    def table(self, section, caption, header, rows):
        row_h = 18
        top = self.y
        cap_h = 18
        row_boxes = []
        y = top + cap_h + row_h
        for r in rows:
            row_boxes.append(dict(cells=r, bbox=[MARGIN, round(y, 1), PAGE_W - MARGIN, round(y + row_h, 1)]))
            y += row_h
        bbox = [MARGIN, round(top, 1), PAGE_W - MARGIN, round(y, 1)]
        self.blocks.append(dict(kind="table", section=section, caption=caption, header=header, rows=row_boxes, bbox=bbox, chunk=True))
        self.y = y + 16


def build_doc(company: str, info: dict, year: int):
    doc_id = f"{info['ticker'].lower()}-fy{year}"
    f, p = info["fin"][year], info["fin"][year - 1]
    seg, pseg = info["segments"][year], info["segments"][year - 1]
    pages: list[PageBuilder] = []

    pg = PageBuilder(doc_id, 1)
    pg.text("Cover", f"{company} Annual Report {year}", size=20, heading=True, chunk=False)
    pg.text("Cover", f"Fiscal year ended 31 December {year} · {info['sector']} · Ticker {info['ticker']}", chunk=False)
    if info["kind"] == "bank":
        letter = (f"Dear shareholders, {company} delivered net income of USD {fmt(f['net'])} million in {year}, "
                  f"compared with USD {fmt(p['net'])} million a year earlier, while strengthening our CET1 ratio to {f['cet1']}%.")
    else:
        letter = (f"Dear shareholders, {company} grew revenue to USD {fmt(f['rev'])} million in {year} from USD {fmt(p['rev'])} million, "
                  f"and net income was USD {fmt(f['net'])} million. We remain focused on disciplined capital allocation.")
    pg.text("Letter to shareholders", letter)
    pages.append(pg)

    pg = PageBuilder(doc_id, 2)
    pg.text("Business overview", "Business overview", size=14, heading=True, chunk=False)
    pg.text("Business overview", info["business"])
    pg.text("Business overview", "Reportable segments are organised by product line, and segment results are reviewed monthly by the chief operating decision maker. Intersegment revenue is eliminated on consolidation.")
    pages.append(pg)

    pg = PageBuilder(doc_id, 3)
    pg.text("Management's discussion and analysis", "Management's discussion and analysis", size=14, heading=True, chunk=False)
    pg.text("Management's discussion and analysis", info["drivers"][year])
    if info["kind"] == "bank":
        pg.text("Management's discussion and analysis", f"Total revenue was USD {fmt(f['nii'] + f['nonii'])} million and the provision for credit losses was USD {fmt(f['prov'])} million. Non-interest expense was USD {fmt(f['nonie'])} million.")
    else:
        gm = 100 * (f["rev"] - f["cogs"]) / f["rev"]
        pg.text("Management's discussion and analysis", f"Gross margin was {gm:.1f}% for the year. Operating expenses were USD {fmt(f['opex'])} million and capital expenditure was USD {fmt(f['capex'])} million.")
        if "units" in f:
            pg.text("Management's discussion and analysis", f"Vehicle deliveries totalled {fmt(f['units'])} units, compared with {fmt(p['units'])} units in the prior year.")
    pages.append(pg)

    pg = PageBuilder(doc_id, 4)
    pg.text("Financial statements", "Consolidated statement of income", size=14, heading=True, chunk=False)
    hdr = ["USD millions", f"FY{year}", f"FY{year - 1}"]
    if info["kind"] == "bank":
        rows = [
            ["Net interest income", fmt(f["nii"]), fmt(p["nii"])],
            ["Non-interest income", fmt(f["nonii"]), fmt(p["nonii"])],
            ["Total revenue", fmt(f["nii"] + f["nonii"]), fmt(p["nii"] + p["nonii"])],
            ["Provision for credit losses", fmt(f["prov"]), fmt(p["prov"])],
            ["Non-interest expense", fmt(f["nonie"]), fmt(p["nonie"])],
            ["Net income", fmt(f["net"]), fmt(p["net"])],
            ["Diluted EPS (USD)", fmt(f["eps"]), fmt(p["eps"])],
        ]
    else:
        rows = [
            ["Revenue", fmt(f["rev"]), fmt(p["rev"])],
            ["Cost of revenue", fmt(f["cogs"]), fmt(p["cogs"])],
            ["Gross profit", fmt(f["rev"] - f["cogs"]), fmt(p["rev"] - p["cogs"])],
            ["Operating expenses", fmt(f["opex"]), fmt(p["opex"])],
            ["Operating income", fmt(f["rev"] - f["cogs"] - f["opex"]), fmt(p["rev"] - p["cogs"] - p["opex"])],
            ["Net income", fmt(f["net"]), fmt(p["net"])],
            ["Diluted EPS (USD)", fmt(f["eps"]), fmt(p["eps"])],
        ]
    pg.table("Financial statements", "Consolidated statement of income", hdr, rows)
    pages.append(pg)

    pg = PageBuilder(doc_id, 5)
    pg.text("Financial statements", "Consolidated balance sheet highlights", size=14, heading=True, chunk=False)
    if info["kind"] == "bank":
        rows = [
            ["Total assets", fmt(f["assets"]), fmt(p["assets"])],
            ["Loans, net", fmt(f["loans"]), fmt(p["loans"])],
            ["Total deposits", fmt(f["deposits"]), fmt(p["deposits"])],
            ["CET1 ratio (%)", f"{f['cet1']}", f"{p['cet1']}"],
        ]
    else:
        rows = [
            ["Cash and equivalents", fmt(f["cash"]), fmt(p["cash"])],
            ["Total assets", fmt(f["assets"]), fmt(p["assets"])],
            ["Long-term debt", fmt(f["debt"]), fmt(p["debt"])],
            ["Total liabilities", fmt(f["liab"]), fmt(p["liab"])],
            ["Shareholders' equity", fmt(f["assets"] - f["liab"]), fmt(p["assets"] - p["liab"])],
        ]
    pg.table("Financial statements", "Balance sheet highlights", hdr, rows)
    pg.text("Financial statements", "Segment revenue", size=14, heading=True, chunk=False)
    rows = [[k, fmt(v), fmt(pseg[k])] for k, v in seg.items()]
    pg.table("Segment information", "Revenue by segment", hdr, rows)
    pages.append(pg)

    pg = PageBuilder(doc_id, 6)
    pg.text("Risk factors", "Risk factors", size=14, heading=True, chunk=False)
    for r in info["risks"]:
        pg.text("Risk factors", r)
    pages.append(pg)

    pg = PageBuilder(doc_id, 7)
    pg.text("Outlook", "Outlook", size=14, heading=True, chunk=False)
    pg.text("Outlook", info["outlook"][year])
    pg.text("Outlook", "Forward-looking statements in this section are subject to the risks described above and actual results may differ materially.")
    pages.append(pg)

    doc = dict(
        doc_id=doc_id, company=company, ticker=info["ticker"], sector=info["sector"],
        fiscal_year=year, title=f"{company} Annual Report {year}", pages=len(pages),
        page_size=[PAGE_W, PAGE_H], source="sample",
    )
    chunks, layout = [], {}
    for pgb in pages:
        layout[str(pgb.page)] = []
        for bi, b in enumerate(pgb.blocks):
            cid = f"{doc_id}-p{pgb.page}-b{bi}"
            entry = dict(id=cid, kind=b["kind"], bbox=b["bbox"], section=b["section"])
            if b["kind"] == "table":
                entry.update(caption=b["caption"], header=b["header"], rows=b["rows"])
                lines = [b["caption"], " | ".join(b["header"])] + [" | ".join(r["cells"]) for r in b["rows"]]
                text = "\n".join(lines)
            else:
                entry.update(text=b["text"], size=b["size"])
                text = b["text"]
            layout[str(pgb.page)].append(entry)
            if b["chunk"]:
                chunks.append(dict(
                    id=cid, doc_id=doc_id, company=company, fiscal_year=year,
                    section=b["section"], page=pgb.page, kind="table" if b["kind"] == "table" else "text",
                    text=text, bbox=b["bbox"],
                    rows=[dict(cells=r["cells"], bbox=r["bbox"]) for r in b["rows"]] if b["kind"] == "table" else None,
                ))
    doc["layout"] = layout
    return doc, chunks


def find(chunks, doc_id, section=None, contains=None, kind=None):
    out = []
    for c in chunks:
        if c["doc_id"] != doc_id:
            continue
        if section and c["section"] != section:
            continue
        if kind and c["kind"] != kind:
            continue
        if contains and contains not in c["text"]:
            continue
        out.append(c["id"])
    return out


def main():
    docs, chunks = [], []
    for company, info in COMPANIES.items():
        for year in (2023, 2024):
            d, cs = build_doc(company, info, year)
            docs.append(d)
            chunks.extend(cs)

    golden = []

    def q(question, relevant, qtype):
        assert relevant, question
        golden.append(dict(id=f"q{len(golden) + 1:03d}", question=question, relevant=relevant, type=qtype))

    for company, info in COMPANIES.items():
        t = info["ticker"].lower()
        poss = company + ("'" if company.endswith("s") else "'s")
        for year in (2023, 2024):
            did = f"{t}-fy{year}"
            inc = find(chunks, did, contains="Consolidated statement of income")
            q(f"What was {poss} net income in FY{year}?", inc, "table-lookup")
            q(f"What diluted EPS did {company} report for {year}?", inc, "table-lookup")
            q(f"Which segment generated the most revenue for {company} in {year}?", find(chunks, did, contains="Revenue by segment"), "table-lookup")
            q(f"What drove {poss} results in fiscal {year}?", find(chunks, did, section="Management's discussion and analysis")[:1], "narrative")
            q(f"What are the main risk factors disclosed by {company} in the {year} annual report?", find(chunks, did, section="Risk factors"), "narrative")
            q(f"What capital expenditure or guidance did {company} give in its {year} outlook?", find(chunks, did, section="Outlook")[:1], "narrative")
        q(f"How did {poss} balance sheet change between FY2023 and FY2024?", find(chunks, f"{t}-fy2024", contains="Balance sheet highlights"), "table-lookup")

    q("Compare the FY2024 net income of Helios Power and Kestrel Motors.",
      find(chunks, "hlpw-fy2024", contains="Consolidated statement of income") + find(chunks, "kstm-fy2024", contains="Consolidated statement of income"), "cross-document")
    q("Which company faced curtailment risk from transmission congestion?", find(chunks, "hlpw-fy2023", contains="Curtailment") + find(chunks, "hlpw-fy2024", contains="Curtailment"), "narrative")
    q("Which company had an over-the-air recall related to regenerative braking?", find(chunks, "kstm-fy2023", contains="regenerative") + find(chunks, "kstm-fy2024", contains="regenerative"), "narrative")
    q("What was Aurelia Bank's CET1 ratio at the end of 2024?", find(chunks, "aurb-fy2024", contains="Balance sheet highlights"), "table-lookup")
    q("How many vehicles did Kestrel Motors deliver in 2024?", find(chunks, "kstm-fy2024", contains="Vehicle deliveries"), "narrative")
    q("Compare storage segment revenue growth at Helios Power between 2023 and 2024.", find(chunks, "hlpw-fy2024", contains="Revenue by segment"), "table-lookup")

    out = ROOT / "api" / "_data" / "sample_corpus.json"
    out.write_text(json.dumps(dict(
        note="SAMPLE corpus of fictional companies, generated by scripts/build_sample_corpus.py. Not real financial data.",
        documents=docs, chunks=chunks,
    ), indent=1))
    gold = ROOT / "eval" / "golden_set.jsonl"
    gold.write_text("\n".join(json.dumps(g) for g in golden) + "\n")
    print(f"{len(docs)} documents, {len(chunks)} chunks, {len(golden)} golden questions")


if __name__ == "__main__":
    main()
