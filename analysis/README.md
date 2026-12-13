# analysis

`build_report.py` makes the HTML report "Caught, fined, still bidding" (pub.s1d.me, 13 Dec 2026).

Run it:

```
python3 -I analysis/build_report.py DATA_DIR OUT.html
```

`DATA_DIR` holds these inputs (copy in the bucket: `from-box/cci/report-2026-12-13/`):

- `case_facts.jsonl`: one row for each of the 190 orders that cite Section 3(3)(d) or say "bid rigging" (also in `ws_trideep.cci.case_facts`).
- `orders_year_section.tsv`: orders for each year and topic.
- `guilty_bidders.json`, `guilty_bids_full.tsv`: name matches of guilty firms in `scrape_hub.eprocure.bid_index` (`flags & 2` = award).
- `research.json`: appeals, recovery, the 2023 law, stories and sources (from public court and news pages).

A name match is an indicator, not proof that two firms are the same legal entity.
