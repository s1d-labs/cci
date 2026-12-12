"""What this family scrapes: the antitrust orders of the Competition Commission of India (CCI), www.cci.gov.in.

FAMILY must equal the repo name (s1d-labs/<FAMILY>) and the family on scrape.s1d.me/runners.
One queue item = one month of order dates, newest first. The months before SEED_FROM are already collected (ws_trideep,
schema cci, loaded from the GitHub-mode run of 2026-12-11), so the pool reads only SEED_FROM and later (lab rule 1).
The setup workflow runs each week: the last three months get a new key each ISO week, so the pool lists them again; it downloads only orders that are
not stored yet (KNOWN_UPTO, and the hub's own records).
"""
import json
import os
from datetime import date
from pathlib import Path

FAMILY = json.loads((Path(__file__).parent / "scrape.json").read_text())["family"]
SITE = "https://www.cci.gov.in"
_today = date.today()
MONTHS = [f"{y}-{m:02d}" for y in range(2010, _today.year + 1) for m in range(1, 13) if (y, m) <= (_today.year, _today.month)]
SEED_FROM = os.environ.get("CCI_SEED_FROM", "2026-10")   # the check workflow sets an earlier month
_week = _today.strftime("%G-W%V")
# orders with this id or lower are in ws_trideep (cci.orders, max id on 2026-12-12); the task skips them. The check sets 0.
KNOWN_UPTO = int(os.environ.get("CCI_KNOWN_UPTO", "1293"))

PROJECTS = [
    {
        "name": f"{FAMILY}-antitrust-orders",
        "title": "CCI antitrust orders: parties, sections of the Act, bid-rigging and cartel words, tender ids",
        "task": "crawl",
        "target": "www.cci.gov.in",
        "env": {"SITE": SITE},
        "probe": f"{FAMILY}:www.cci.gov.in",
        "unit_label": "month", "record_label": "order",
        # lab rule for a new project: 2 workers, 2 s or more between requests; the list call shares 60 a minute with every visitor
        "max_workers": 2, "threads": 1, "delay_ms": 3000,
        "items": [{"key": m if m < MONTHS[-3] else f"{m}@{_week}", "payload": {"month": m, "expected": 6, "known_upto": KNOWN_UPTO}}
                  for m in reversed(MONTHS) if m >= SEED_FROM],                  # about 6 orders a month (1,246 / 204)
    },
]

# robots.txt is a static file: the check does not use the list call's limit of 60 requests a minute
PROBES = [{"name": f"{FAMILY}:www.cci.gov.in", "url": f"{SITE}/robots.txt", "expect": "User-agent"}]
