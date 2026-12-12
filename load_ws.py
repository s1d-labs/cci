"""Load the CCI data into Postgres (trideep's workspace database ws_trideep, schema cci). Runs on a team box.

  python load_ws.py DATA_DIR [PDF_INDEX]     DATA_DIR has antitrust-orders/*.jsonl, text/ and ocr/ (*.txt.gz), as crawl.py
                                             --github writes them; PDF_INDEX is index.jsonl of the PDF copies (optional)

Tables (each load replaces their rows, in one transaction, with one connection):
  cci.orders      one row per order: id, order_date, case_no, section, description, record (the whole record as jsonb)
  cci.order_text  one row per PDF and source ('pdf' = pypdf text, 'ocr' = tesseract text of a scan)
  cci.pdfs        one row per PDF: name, order_id, url, bytes, sha256, bucket_key (where the copy is kept)
"""
import csv
import gzip
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DB = os.environ.get("CCI_DB", "ws_trideep")
BUCKET_PREFIX = "from-box/cci/pdfs"

SQL = """
CREATE SCHEMA IF NOT EXISTS cci;
CREATE TABLE IF NOT EXISTS cci.orders (id int PRIMARY KEY, order_date date, case_no text, section text, description text, record jsonb);
CREATE TABLE IF NOT EXISTS cci.order_text (pdf_name text, source text, order_id int, text text, PRIMARY KEY (pdf_name, source));
CREATE TABLE IF NOT EXISTS cci.pdfs (name text PRIMARY KEY, order_id int, url text, bytes bigint, sha256 text, bucket_key text);
TRUNCATE cci.orders, cci.order_text, cci.pdfs;
\\copy cci.orders FROM '{d}/orders.csv' csv
\\copy cci.order_text FROM '{d}/text.csv' csv
\\copy cci.pdfs FROM '{d}/pdfs.csv' csv
"""


def rows(data, index):
    """(orders, texts, pdfs) as lists of CSV rows. Pure apart from reading the files."""
    recs = [json.loads(l) for f in sorted((data / "antitrust-orders").glob("*.jsonl")) for l in f.open()]
    owner = {f["url"].rsplit("/", 1)[-1]: r["id"] for r in recs for f in r["files"]}
    orders = [[r["id"], r.get("order_date"), r.get("case_no"), r.get("section"), r.get("description"), json.dumps(r, ensure_ascii=False)]
              for r in recs]
    texts = [[p.name[:-7], src, owner.get(p.name[:-7]), gzip.decompress(p.read_bytes()).decode("utf-8", "replace").replace("\x00", "")]
             for src in ("text", "ocr") for p in sorted((data / src).glob("*.txt.gz"))]
    for t in texts:
        t[1] = "pdf" if t[1] == "text" else "ocr"
    idx = {r["name"]: r for r in map(json.loads, index.open())} if index else {}
    pdfs = [[n, oid, idx.get(n, {}).get("url"), idx.get(n, {}).get("bytes"), idx.get(n, {}).get("sha256"),
             f"{BUCKET_PREFIX}/{idx[n]['release'][5:]}/{n}" if n in idx else None] for n, oid in sorted(owner.items())]
    return orders, texts, pdfs


def main(args):
    data, index = Path(args[0]), (Path(args[1]) if len(args) > 1 else None)
    orders, texts, pdfs = rows(data, index)
    with tempfile.TemporaryDirectory() as d:
        for name, rs in (("orders", orders), ("text", texts), ("pdfs", pdfs)):
            with open(f"{d}/{name}.csv", "w", newline="") as f:
                csv.writer(f).writerows(rs)
        subprocess.run(["psql", "-X", "-q", "-1", "-v", "ON_ERROR_STOP=1", "-d", DB], input=SQL.format(d=d), text=True, check=True)
    print(f"{DB}: cci.orders {len(orders)}, cci.order_text {len(texts)}, cci.pdfs {len(pdfs)}")


if __name__ == "__main__":
    main(sys.argv[1:])
