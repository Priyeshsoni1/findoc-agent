"""Download public annual-report PDFs and write data/raw/manifest.jsonl.

Two sources, both free:

1) SEC EDGAR "ARS" filings (the glossy annual report to shareholders, filed as PDF):
       python ingestion/download_filings.py sec --tickers AAPL,MSFT,JPM --years 2023,2024 \
           --user-agent "Your Name your.email@example.com"
   SEC requires a descriptive User-Agent with contact details and allows
   at most 10 requests per second; this script stays well under that.

2) Any list of PDF URLs, e.g. NSE / BSE annual reports from company IR pages:
       python ingestion/download_filings.py csv --file ingestion/sources.example.csv

Run from your own machine. Downloads are cached; rerunning skips existing files.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def write_manifest(entries: list[dict]):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / "manifest.jsonl"
    existing = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                e = json.loads(line)
                existing[e["doc_id"]] = e
    for e in entries:
        existing[e["doc_id"]] = e
    path.write_text("\n".join(json.dumps(e) for e in existing.values()) + "\n")
    print(f"manifest: {len(existing)} documents -> {path.relative_to(ROOT)}")


def fetch(client: httpx.Client, url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 10_000:
        return True
    r = client.get(url, follow_redirects=True)
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        print(f"   skip {url} (HTTP {r.status_code}, not a PDF)")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return True


def cmd_sec(args):
    if "@" not in args.user_agent:
        sys.exit("SEC requires --user-agent with a contact email, e.g. 'Jane Doe jane@example.com'")
    headers = {"User-Agent": args.user_agent, "Accept-Encoding": "gzip, deflate"}
    years = {int(y) for y in args.years.split(",")}
    entries = []
    with httpx.Client(headers=headers, timeout=60) as client:
        tickers = client.get("https://www.sec.gov/files/company_tickers.json").json()
        by_ticker = {v["ticker"].upper(): v for v in tickers.values()}
        for t in [x.strip().upper() for x in args.tickers.split(",") if x.strip()]:
            info = by_ticker.get(t)
            if not info:
                print(f"unknown ticker {t}")
                continue
            cik = int(info["cik_str"])
            subs = client.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
            recent = subs["filings"]["recent"]
            for form, acc, date in zip(recent["form"], recent["accessionNumber"], recent["reportDate"]):
                if form != "ARS" or not date:
                    continue
                fy = int(date[:4])
                if fy not in years:
                    continue
                folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
                time.sleep(0.2)
                idx = client.get(f"{folder}/index.json").json()
                pdfs = [i["name"] for i in idx["directory"]["item"] if i["name"].lower().endswith(".pdf")]
                if not pdfs:
                    continue
                doc_id = f"{t.lower()}-fy{fy}"
                dest = RAW / f"{doc_id}.pdf"
                print(f"{doc_id}: {pdfs[0]}")
                time.sleep(0.2)
                if fetch(client, f"{folder}/{pdfs[0]}", dest):
                    entries.append(dict(doc_id=doc_id, company=subs["name"].title(), ticker=t,
                                        sector=subs.get("sicDescription", ""), fiscal_year=fy,
                                        path=str(dest.relative_to(ROOT)), url=f"{folder}/{pdfs[0]}", source="sec-ars"))
    write_manifest(entries)


def cmd_csv(args):
    entries = []
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0 (FinDoc research downloader)"}, timeout=90) as client, \
            open(args.file, newline="") as fh:
        for row in csv.DictReader(fh):
            fy = int(row["fiscal_year"])
            doc_id = row.get("doc_id") or f"{slug(row.get('ticker') or row['company'])}-fy{fy}"
            dest = RAW / f"{doc_id}.pdf"
            print(f"{doc_id}: {row['url']}")
            if fetch(client, row["url"], dest):
                entries.append(dict(doc_id=doc_id, company=row["company"], ticker=row.get("ticker"),
                                    sector=row.get("sector", ""), fiscal_year=fy,
                                    path=str(dest.relative_to(ROOT)), url=row["url"], source=row.get("source", "ir-site")))
            time.sleep(0.5)
    write_manifest(entries)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sec")
    s.add_argument("--tickers", required=True)
    s.add_argument("--years", default="2023,2024")
    s.add_argument("--user-agent", required=True)
    c = sub.add_parser("csv")
    c.add_argument("--file", required=True)
    args = ap.parse_args()
    cmd_sec(args) if args.cmd == "sec" else cmd_csv(args)


if __name__ == "__main__":
    main()
