"""Build the HTML report "Caught, fined, still bidding" on CCI bid-rigging orders. Runs on a team box.

  python analysis/build_report.py DATA_DIR OUT.html

DATA_DIR holds the inputs (see analysis/README.md): case_facts.jsonl (facts read from 190 orders), orders_year_section.tsv,
guilty_bidders.json and guilty_bids_full.tsv (firms found in contravention, matched by name to bidders in the lab's tender
data), research.json (appeal outcomes and context, with sources). No natural person is named in the output.
"""
import base64
import collections
import html
import json
import re
import sys
from pathlib import Path

D, OUT = Path(sys.argv[1]), Path(sys.argv[2])
E = html.escape
CR = 1e7  # one crore

facts = [json.loads(l) for l in (D / "case_facts.jsonl").open()]
F = {r["id"]: r for r in facts}
research = json.loads((D / "research.json").read_text())
APPEAL = {int(k): v for k, v in research["appeals"].items()}
SET_ASIDE = {k for k, v in APPEAL.items() if v["status"] == "set aside"}

BUSINESS = re.compile(r"\b(ltd|limited|pvt|private|llp|co|company|corporation|corp|industries|industry|enterprises?|traders?|associates|"
                      r"works|engineers?|engineering|agenc(?:y|ies)|brothers|sons|udyog|systems?|solutions|technolog(?:y|ies)|services|"
                      r"cylinders?|cements?|steels?|polymers?|rubber|chemicals?|insurance|logistics|carriers|transport|containers|"
                      r"vessels|metals?|gas|products|international|india|infra\w*|associations?|federation|council|chamber|society|"
                      r"sales|distributors|marketing|manufactur\w*|plastics?|electric\w*|computers|pharma\w*|labs?|laboratories|"
                      r"trading|exports?|imports?|group|holdings|lines|airlines|airways|motors?|tyres?|mills?|sugars?|breweries|"
                      r"brewery|films?|pictures|productions?|media|broadcast\w*|communications?|telecom|agro|foods?|organics?|"
                      r"explosives|energies|energy|power|projects?|constructions?|builders|developers|fabricators|"
                      r"concern|firm|bank|hospital|instruments|devices|equipments?|machines?|tools|forge|alloys?|castings?|"
                      r"wires?|cables?|paper|printers?|press|graphics|imaging|digital|networks?|software|infosolutions|retail)\b", re.I)


def firm(name):
    """A firm's name as printed, or a neutral label when the name is only a person's name (lab rule: no private persons)."""
    name = re.sub(r"\s+", " ", name or "").strip()
    return name if BUSINESS.search(name) else "a sole proprietorship (name withheld)"


def inr(v, unit="cr"):
    if v is None:
        return "not stated"
    return f"₹{v / CR:,.2f} crore" if v >= CR else f"₹{v / 1e5:,.2f} lakh"


def num(n):
    return f"{n:,}"


# ---------- the numbers ----------
bid = [r for r in facts if r["topic"] == "bid_rigging"]
cartel = [r for r in facts if r["topic"] == "cartel_other"]
found = [r for r in bid if r["contravention_found"] and r["outcome"] in ("penalty", "cease_desist_only")]
pen = [r for r in bid if r["outcome"] == "penalty"]
out_bid = collections.Counter(r["outcome"] for r in bid)
pen_sum = sum(r["penalty_total_inr"] or 0 for r in pen)
pen_sum_final = sum(r["penalty_total_inr"] or 0 for r in pen if r["id"] not in SET_ASIDE)
pen_unknown = [r for r in pen if r["penalty_total_inr"] is None]
leniency = sum(1 for r in found if r["leniency"])
individuals = sum(r["individuals_penalised"] or 0 for r in found)
evidence = collections.Counter(e for r in found for e in r["evidence"] or [])
btype = collections.Counter(r["buyer_type"] or "not stated" for r in found)
years_bid = collections.defaultdict(collections.Counter)
for r in bid:
    g = ("found" if r in found else "closed" if r["outcome"] in ("closed_prima_facie", "no_contravention", "other") else "other")
    years_bid[int(r["order_date"][:4])][g] += 1
orders_year = collections.Counter()
for l in (D / "orders_year_section.tsv").open():
    y, sec, n = l.rstrip("\n").split("\t")
    orders_year[int(y)] += int(n)
total_orders = sum(orders_year.values())

# ---------- still bidding ----------
gb = json.loads((D / "guilty_bidders.json").read_text())
bids = collections.defaultdict(list)          # bidder_id -> [(portal, org, year, bids, wins, value)]
for l in (D / "guilty_bids_full.tsv").open():
    b, proj, org, y, n, w, v = l.rstrip("\n").split("\t")
    bids[int(b)].append((proj, org, int(y), int(n), int(w), float(v)))
SAME = research["same_buyer"]                 # case id -> {"label", "portals": [...], "orgs": [...]}
firms = []
for k, v in gb.items():
    cases = [c for c in v["cci"] if c[3] and c[0] not in SET_ASIDE]       # strong name matches, final orders only
    if not cases:
        continue
    cid, oy = cases[0][0], min(int(c[1]) for c in cases)
    rows = [t for b in v["bidders"] for t in bids.get(b, [])]
    after = [t for t in rows if t[2] > oy]
    same = SAME.get(str(cid))
    sb = [t for t in after if same and (t[0] in same["portals"] or t[1] in same["orgs"])]
    firms.append(dict(firm=firm(cases[0][2]), case=cid, year=oy, product=F[cid]["product"], buyer=F[cid]["buyer"],
                      bids_after=sum(t[3] for t in after), wins_after=sum(t[4] for t in after),
                      value_after=sum(t[5] for t in after), wins_same=sum(t[4] for t in sb), value_same=sum(t[5] for t in sb),
                      last=max((t[2] for t in rows), default=None)))
firms.sort(key=lambda r: (-r["wins_after"], -r["bids_after"]))
won = [r for r in firms if r["wins_after"]]
per_case = collections.defaultdict(list)
for r in firms:
    per_case[r["case"]].append(r)

# ---------- charts (inline SVG) ----------
SAFF, GREEN, NAVY, INK, GREY = "#FB8849", "#437248", "#121641", "#070707", "#c9ccd6"


def hbar(items, color=GREEN, fmt=num, w=640, label_w=230):
    items = list(items)
    h, mx = 30, max((v for _, v in items), default=1) or 1
    rows = []
    for i, (lab, v) in enumerate(items):
        bw = (w - label_w - 70) * v / mx
        y = i * h
        rows.append(f'<text x="{label_w - 8}" y="{y + 19}" text-anchor="end" class="lab">{E(lab)}</text>'
                    f'<rect x="{label_w}" y="{y + 6}" width="{bw:.1f}" height="18" rx="3" fill="{color}"><title>{E(lab)}: {fmt(v)}</title></rect>'
                    f'<text x="{label_w + bw + 6:.1f}" y="{y + 19}" class="val">{fmt(v)}</text>')
    return f'<svg viewBox="0 0 {w} {len(items) * h + 4}" role="img" class="chart">{"".join(rows)}</svg>'


def columns(years, series, colors, w=760, h=240):
    """Stacked columns: series = [(key, label)], years = {year: Counter}."""
    ys = sorted(years)
    mx = max(sum(years[y].values()) for y in ys) or 1
    bw = (w - 60) / len(ys)
    out = []
    for gy in range(0, mx + 1, max(1, mx // 4)):
        yy = h - 30 - (h - 50) * gy / mx
        out.append(f'<line x1="40" x2="{w}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="#e6e8ee"/><text x="34" y="{yy + 4:.1f}" text-anchor="end" class="axis">{gy}</text>')
    for i, y in enumerate(ys):
        x, base = 44 + i * bw, h - 30
        for (k, lab), c in zip(series, colors):
            v = years[y][k]
            if not v:
                continue
            hh = (h - 50) * v / mx
            base -= hh
            out.append(f'<rect x="{x:.1f}" y="{base:.1f}" width="{bw - 6:.1f}" height="{hh:.1f}" fill="{c}"><title>{y} · {lab}: {v}</title></rect>')
        out.append(f'<text x="{x + (bw - 6) / 2:.1f}" y="{h - 12}" text-anchor="middle" class="axis">{str(y)[2:]}</text>')
    legend = "".join(f'<span class="key"><i style="background:{c}"></i>{E(lab)}</span>' for (k, lab), c in zip(series, colors))
    return f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">{"".join(out)}</svg><div class="legend">{legend}</div>'


def funnel(stages):
    mx = stages[0][1]
    out = []
    for lab, v, c, note in stages:
        out.append(f'<div class="fstep"><div class="fbar" style="width:{max(6, 100 * v / mx):.1f}%;background:{c}"><b>{v}</b></div>'
                   f'<div class="flab">{E(lab)}<small>{E(note)}</small></div></div>')
    return '<div class="funnel">' + "".join(out) + "</div>"


EVID = {"identical_prices": "Identical prices in the bids", "price_parity_pattern": "Price patterns that match", "bid_rotation": "Bid rotation",
        "cover_bidding": "Cover bids (bids made to lose)", "market_allocation": "Sharing of tenders or quantities", "call_records": "Call records",
        "emails_messages": "E-mails or chat messages", "common_ip_or_addresses": "Same IP address or address", "common_ownership_or_relatives": "Common owners or relatives",
        "association_meeting": "Meetings of a trade association", "admission_leniency": "Admission by a leniency applicant", "other": "Other evidence"}
BTYPE = {"central_psu": "Central public sector company", "central_ministry_dept": "Central ministry or department", "railways": "Indian Railways",
         "defence": "Defence", "state_govt": "State government", "state_psu": "State public sector company", "municipal_local": "Municipal or local body",
         "health_public": "Public health body", "bank_insurance": "Public bank or insurer", "private": "Private company", "other": "Other or mixed", "not stated": "Not stated"}
OUTC = {"penalty": "Contravention, money penalty", "cease_desist_only": "Contravention, no money penalty", "no_contravention": "No contravention after investigation",
        "closed_prima_facie": "Closed without investigation", "investigation_ordered": "Investigation ordered", "settlement_commitment": "Settlement or commitment", "other": "Other"}

# ---------- tables ----------


def appeal_badge(i):
    a = APPEAL.get(i)
    if not a:
        return '<span class="badge grey">not checked</span>'
    cls = {"set aside": "red", "reduced": "amber", "upheld": "green", "pending": "blue"}.get(a["status"], "grey")
    return f'<a class="badge {cls}" href="{E(a["url"])}" target="_blank" rel="noopener" title="{E(a["note"])}">{E(a["status"])}</a>'


pen_rows = "".join(
    f'<tr><td>{E(r["order_date"])}</td><td>{E(r["product"] or "")}</td><td>{E(r["buyer"] or "not stated")}</td>'
    f'<td class="num" data-v="{r["penalty_total_inr"] or 0}">{inr(r["penalty_total_inr"])}</td><td class="num">{len(r["firms_found_in_contravention"])}</td>'
    f'<td>{"yes" if r["leniency"] else ""}</td><td>{appeal_badge(r["id"])}</td><td><a href="#case-{r["id"]}">{E(r["case_no"])}</a></td></tr>'
    for r in sorted(pen, key=lambda r: -(r["penalty_total_inr"] or 0)))

cartel_pen = sorted([r for r in cartel if r["outcome"] == "penalty"], key=lambda r: -(r["penalty_total_inr"] or 0))
seen, cartel_rows = set(), []
for r in cartel_pen:
    key = (r["product"] or "")[:12]
    dup = key in seen and "cement" in key.lower()
    seen.add(key)
    cartel_rows.append(f'<tr><td>{E(r["order_date"])}</td><td>{E(r["product"] or "")}</td><td class="num">{inr(r["penalty_total_inr"])}'
                       f'{" <small>(same case, later order)</small>" if dup else ""}</td><td>{E(r["summary"])}</td></tr>')

case_rows = "".join(
    f'<tr id="case-{r["id"]}" data-topic="{r["topic"]}" data-outcome="{r["outcome"]}"><td>{E(r["order_date"])}</td><td>{E(r["case_no"])}</td>'
    f'<td>{E({"bid_rigging": "Bid rigging", "cartel_other": "Other cartel", "procurement_other": "Procurement, not collusion", "other": "Other"}[r["topic"]])}</td>'
    f'<td>{E(OUTC.get(r["outcome"], r["outcome"]))}</td><td>{E(r["buyer"] or "")}</td><td>{E(r["product"] or "")}</td>'
    f'<td class="num" data-v="{r["penalty_total_inr"] or 0}">{inr(r["penalty_total_inr"]) if r["penalty_total_inr"] else ""}</td>'
    f'<td class="sum">{E(r["summary"] or "")}</td></tr>'
    for r in sorted(facts, key=lambda r: r["order_date"], reverse=True))

still_rows = "".join(
    f'<tr><td>{E(r["firm"])}</td><td>{E(r["product"] or "")}</td><td>{r["year"]}</td><td class="num">{num(r["bids_after"])}</td>'
    f'<td class="num">{num(r["wins_after"])}</td><td class="num" data-v="{r["value_after"]}">{inr(r["value_after"]) if r["value_after"] else "–"}</td>'
    f'<td class="num">{num(r["wins_same"]) if SAME.get(str(r["case"])) else "–"}</td><td>{r["last"] or ""}</td></tr>'
    for r in firms if r["bids_after"])

case_summ = []
for cid, rs in sorted(per_case.items(), key=lambda kv: -sum(r["wins_after"] for r in kv[1])):
    s = SAME.get(str(cid))
    wa = sum(r["wins_after"] for r in rs)
    if not wa:
        continue
    case_summ.append(f'<tr><td>{E(F[cid]["product"] or "")}</td><td>{E(F[cid]["buyer"] or "")}</td><td>{F[cid]["order_date"][:4]}</td>'
                     f'<td class="num">{len(rs)}</td><td class="num">{sum(1 for r in rs if r["wins_after"])}</td><td class="num">{num(wa)}</td>'
                     f'<td class="num">{num(sum(r["wins_same"] for r in rs)) if s else "–"}<small class="muted" style="display:block">{E(s["label"]) if s else ""}</small></td></tr>')

# ---------- page ----------
mark = base64.b64encode(Path("/usr/local/share/s1d-brand/mark-64.png").read_bytes()).decode()
fav = base64.b64encode(Path("/usr/local/share/s1d-brand/favicon-32.png").read_bytes()).decode()
R = research
found_n, pen_n = len(found), len(pen)
won_n, firms_n = len(won), len(firms)
wins_total = sum(r["wins_after"] for r in firms)
value_total = sum(r["value_after"] for r in firms)
yr_series = [("found", "Contravention found"), ("closed", "Closed or no contravention"), ("other", "Other")]

doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Caught, fined, still bidding: bid rigging in CCI orders, 2010–2026 · S1D Labs</title>
<link rel="icon" href="data:image/png;base64,{fav}">
<style>
:root{{--saffron:{SAFF};--green:{GREEN};--navy:{NAVY};--ink:{INK};--night:#0B0E15;--line:#e3e5ec;--soft:#f5f6f9;--muted:#5b6070}}
*{{box-sizing:border-box}} html{{scroll-behavior:smooth}}
body{{margin:0;font:16px/1.6 -apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;color:var(--ink);background:#fff}}
a{{color:var(--navy)}} a:hover{{color:var(--saffron)}}
header.top{{position:sticky;top:0;z-index:10;background:var(--navy);color:#fff;display:flex;align-items:center;gap:14px;padding:8px 22px}}
header.top img{{height:28px}} header.top b{{font-weight:600;letter-spacing:.2px}} header.top nav{{margin-left:auto;display:flex;gap:16px;flex-wrap:wrap}}
header.top nav a{{color:#cfd3ea;text-decoration:none;font-size:14px}} header.top nav a:hover{{color:var(--saffron)}}
.hero{{background:linear-gradient(135deg,var(--night) 0%,var(--navy) 70%);color:#fff;padding:64px 22px 48px}}
.wrap{{max-width:1080px;margin:0 auto}}
.kicker{{color:var(--saffron);font-weight:600;text-transform:uppercase;letter-spacing:1.5px;font-size:13px}}
h1{{font-size:clamp(30px,5vw,48px);line-height:1.12;margin:10px 0 16px;max-width:900px}}
.dek{{font-size:19px;color:#d9dcef;max-width:800px}}
.stats{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:34px}}
.stat{{background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);border-radius:12px;padding:16px 18px}}
.stat b{{display:block;font-size:30px;color:#fff}} .stat span{{font-size:14px;color:#c3c7df}}
.stat.hot b{{color:var(--saffron)}}
main section{{padding:46px 22px;border-bottom:1px solid var(--line)}}
main section:nth-child(even){{background:var(--soft)}}
h2{{color:var(--navy);font-size:28px;margin:0 0 6px}} h2 small{{display:block;color:var(--muted);font-size:15px;font-weight:400;margin-top:4px}}
h3{{color:var(--navy);margin:28px 0 8px}}
p.lead{{font-size:18px;max-width:820px}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:28px}} @media(max-width:860px){{.grid2,.stats{{grid-template-columns:1fr 1fr}}}} @media(max-width:520px){{.grid2{{grid-template-columns:1fr}}}}
.card{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 20px}}
.chart{{width:100%;height:auto;font-size:13px}} .chart .lab{{fill:var(--ink)}} .chart .val{{fill:var(--muted)}} .chart .axis{{fill:var(--muted);font-size:11px}}
.legend{{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--muted);margin-top:6px}} .key i{{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}}
.funnel{{display:flex;flex-direction:column;gap:8px}} .fstep{{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:14px;align-items:center}}
.fbar{{color:#fff;border-radius:6px;padding:6px 10px;min-height:34px;display:flex;align-items:center}} .flab small{{display:block;color:var(--muted);font-size:13px}}
.callout{{border-left:4px solid var(--saffron);background:#fff7f2;padding:14px 18px;border-radius:0 10px 10px 0;margin:18px 0;max-width:860px}}
.callout.green{{border-color:var(--green);background:#f1f7f2}} .callout.navy{{border-color:var(--navy);background:#f1f2f8}}
table{{width:100%;border-collapse:collapse;font-size:14px;background:#fff}} th,td{{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}
th{{background:var(--navy);color:#fff;font-weight:600;position:sticky;top:0;cursor:pointer;white-space:nowrap}} th:hover{{background:#1d2260}}
td.num,th.num{{text-align:right}} td.num{{white-space:nowrap}} td:first-child{{white-space:nowrap}} td.sum{{color:var(--muted);font-size:13px;min-width:260px}} table.fixed{{table-layout:fixed;min-width:820px}} table.fixed td,table.fixed th{{overflow-wrap:anywhere;white-space:normal}}
.tablewrap{{overflow-x:auto;border:1px solid var(--line);border-radius:12px;max-height:620px;overflow-y:auto}}
.badge{{display:inline-block;padding:1px 9px;border-radius:20px;font-size:12px;font-weight:600;text-decoration:none;white-space:nowrap}}
.badge.red{{background:#fde4e1;color:#a3271a}} .badge.amber{{background:#fff0d6;color:#8a5300}} .badge.green{{background:#e3f1e4;color:#2c5a31}}
.badge.blue{{background:#e3e7fb;color:#26307a}} .badge.grey{{background:#eceef3;color:#5b6070}}
.filters{{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}} .filters input,.filters select{{font:inherit;padding:8px 12px;border:1px solid #c9ccd6;border-radius:8px}}
.filters input{{flex:1;min-width:220px}}
.pill{{display:inline-block;background:var(--green);color:#fff;border-radius:6px;padding:0 8px;font-size:13px}}
ol.steps li,ul.facts li{{margin:6px 0}} .muted{{color:var(--muted)}} .src{{font-size:13px;color:var(--muted)}}
footer{{background:var(--night);color:#aeb3c9;padding:34px 22px;font-size:14px}} footer a{{color:var(--saffron)}}
@media print{{header.top{{position:static}} th{{position:static}} .tablewrap{{max-height:none}}}}
</style></head><body>
<header class="top"><img src="data:image/png;base64,{mark}" alt="S1D Labs"><b>S1D Labs · Investigation</b>
<nav><a href="#findings">Findings</a><a href="#pattern">Pattern</a><a href="#penalties">Penalties</a><a href="#still">Still bidding</a><a href="#cases">Case files</a><a href="#method">Method</a></nav></header>

<div class="hero"><div class="wrap">
<div class="kicker">Competition Commission of India · antitrust orders 2010–2026</div>
<h1>Caught, fined, still bidding: bid rigging in Indian public tenders</h1>
<p class="dek">We read all {num(total_orders)} antitrust orders that the Competition Commission of India (CCI) publishes. {len(bid)} orders are about bid rigging.
The CCI found collusion in {found_n} of them. We then looked for the guilty firms in {R["tender_portals"]} public tender portals.
Most of them continue to bid, and most of them continue to win.</p>
<div class="stats">
<div class="stat"><b>{num(total_orders)}</b><span>antitrust orders read (Feb 2010 – Sep 2026)</span></div>
<div class="stat"><b>{len(bid)}</b><span>orders about bid rigging in a tender or auction</span></div>
<div class="stat"><b>{found_n}</b><span>orders that found bid rigging ({pen_n} with a money penalty)</span></div>
<div class="stat"><b>{inr(pen_sum)}</b><span>bid-rigging penalties in the orders, before appeals</span></div>
<div class="stat hot"><b>{won_n} of {firms_n}</b><span>guilty firms that we found in tender data won tenders after their order</span></div>
<div class="stat hot"><b>{num(wins_total)}</b><span>tender awards to these firms after their order</span></div>
</div></div></div>

<main>
<section id="findings"><div class="wrap">
<h2>Main findings</h2>
<ol class="steps">
<li><b>Bid rigging is a small share of the CCI's work, but it is the main cartel type that it proves.</b> {len(bid)} of {num(total_orders)} orders ({100 * len(bid) / total_orders:.1f}%) are about collusion in a tender or an auction. The CCI found a contravention in {found_n} of them.</li>
<li><b>Public buyers are the victims.</b> In {sum(v for k, v in btype.items() if k not in ("private", "other", "not stated"))} of the {found_n} findings, the buyer was a government body, a public sector company or Indian Railways.</li>
<li><b>Most cases close early.</b> {out_bid["closed_prima_facie"]} bid-rigging orders closed the case without an investigation, and {out_bid["no_contravention"]} found no contravention after one.</li>
<li><b>The money rarely arrives.</b> The orders impose {inr(pen_sum)} on bid riggers, but appeal courts set aside or cut the largest penalties. In all cases, the CCI recovered {R["recovery"]["recovered"]} of {R["recovery"]["imposed"]} imposed ({R["recovery"]["share"]}) by {R["recovery"]["as_at"]}.</li>
<li><b>A finding of bid rigging does not stop a firm from winning public tenders.</b> {won_n} of the {firms_n} guilty firms that we matched in tender data won {num(wins_total)} awards after the order. Some won from the same buyer and for the same product.</li>
<li><b>Leniency helps to break cartels.</b> {leniency} of the {found_n} findings mention a lesser-penalty (leniency) applicant, most of them after 2017.</li>
</ol>
<div class="callout navy"><b>How to read this report.</b> A CCI finding is an official finding against a firm. Appeals can change it: each penalty shows its appeal status where we found it.
A match between a firm in an order and a bidder in tender data is by name only. It is an <b>indicator</b>, not proof that the bidder is the same firm. No law makes a firm that the CCI fined ineligible to bid.</div>
</div></section>

<section id="pattern"><div class="wrap">
<h2>The pattern <small>Bid-rigging orders per year, and what happened to them</small></h2>
<div class="card">{columns(years_bid, yr_series, [SAFF, GREY, NAVY])}</div>
<div class="grid2" style="margin-top:24px">
<div><h3>From complaint to penalty</h3>
{funnel([("Bid-rigging orders", len(bid), NAVY, "orders about collusion in a tender or auction"),
         ("Closed without investigation", out_bid["closed_prima_facie"], GREY, "Section 26(2): no case at first sight"),
         ("No contravention after investigation", out_bid["no_contravention"], GREY, "the Director General investigated"),
         ("Contravention found", found_n, SAFF, "cease-and-desist order"),
         ("Money penalty", pen_n, GREEN, "penalty on firms, often also on their officers")])}
<p class="muted">{out_bid["other"]} orders end for other reasons, for example conduct before Section 3 came into force on 20 May 2009.</p></div>
<div><h3>Who was the victim</h3><p class="muted">Buyer type, {found_n} orders that found bid rigging</p>
{hbar([(BTYPE.get(k, k), v) for k, v in btype.most_common()])}</div></div>
<h3>How the CCI proved it</h3><p class="muted">Types of evidence in the {found_n} orders that found bid rigging (an order can have more than one)</p>
<div class="card">{hbar([(EVID.get(k, k), v) for k, v in evidence.most_common()], color=NAVY, w=1040, label_w=300)}</div>
<div class="callout green"><b>What the evidence shows.</b> Identical prices alone are weak proof: the Supreme Court set aside the LPG cylinder case
because parallel prices to one main buyer do not prove an agreement. Recent cases use direct evidence: e-mails and chat messages, call records,
the same IP address on rival bids, and statements of leniency applicants.</div>
</div></section>

<section id="penalties"><div class="wrap">
<h2>Penalties and appeals <small>{pen_n} bid-rigging orders with a money penalty</small></h2>
<p class="lead">The orders impose {inr(pen_sum)} on firms for bid rigging. Without the orders that appeal courts set aside, it is {inr(pen_sum_final)}.
{len(pen_unknown)} orders do not show the amount in the public text (pages left out, or amounts redacted).
About {round(individuals, -1)} officers of the firms were also held liable under Section 48 (an estimate: some orders redact the list; we do not name them).</p>
<div class="tablewrap"><table class="sortable"><thead><tr><th>Order date</th><th>Product</th><th>Buyer</th><th class="num">Penalty</th><th class="num">Firms</th><th>Leniency</th><th>Appeal</th><th>Case</th></tr></thead><tbody>{pen_rows}</tbody></table></div>
<p class="src">Appeal status: from court and tribunal records and law-firm or news reports (links on each badge). "Not checked" means that we did not look for an appeal.</p>
<div class="grid2" style="margin-top:26px">
<div class="card"><h3 style="margin-top:0">The enforcement gap</h3>
<p>{E(R["recovery"]["text"])}</p><p class="src"><a href="{E(R["recovery"]["url"])}" target="_blank" rel="noopener">Source</a></p></div>
<div class="card"><h3 style="margin-top:0">What changed in 2023</h3><ul class="facts">{"".join(f"<li>{E(x)}</li>" for x in R["law_2023"])}</ul>
<p class="src"><a href="{E(R["law_url"])}" target="_blank" rel="noopener">Competition (Amendment) Act, 2023</a></p></div></div>
<h3>Cartels outside public tenders</h3>
<p class="muted">The same set of orders also has {len(cartel)} price or market cartels that are not about a tender. They carry the largest penalties. The cement penalty is in two orders: the 2012 order and the 2016 order after remand.</p>
<div class="tablewrap" style="max-height:360px"><table class="sortable"><thead><tr><th>Order date</th><th>Product</th><th class="num">Penalty</th><th>Summary</th></tr></thead><tbody>{"".join(cartel_rows)}</tbody></table></div>
</div></section>

<section id="still"><div class="wrap">
<h2>Still bidding <small>What the guilty firms did after their order</small></h2>
<p class="lead">We took the {sum(len(v["cci"]) for v in gb.values())} names of firms that orders found guilty of bid rigging, and looked for them among
{num(R["bidders"])} bidders in the lab's tender data ({R["tender_portals"]} portals, tenders from {R["tender_years"]}). {firms_n} firms have a close name match
(the name has "Ltd", "Pvt" or a similar word). We left out the orders that appeal courts set aside.</p>
<div class="stats" style="margin:8px 0 22px;grid-template-columns:repeat(auto-fit,minmax(200px,1fr))">
<div class="stat" style="background:var(--navy)"><b>{firms_n}</b><span>guilty firms with a name match</span></div>
<div class="stat" style="background:var(--navy)"><b>{sum(1 for r in firms if r["bids_after"])}</b><span>bid again after the order</span></div>
<div class="stat" style="background:var(--navy)"><b style="color:var(--saffron)">{won_n}</b><span>won again after the order</span></div>
<div class="stat" style="background:var(--navy)"><b>{num(wins_total)}</b><span>awards after the order ({inr(value_total)} as recorded)</span></div></div>
<h3>Case by case</h3>
<div class="tablewrap" style="max-height:none"><table class="sortable fixed"><colgroup><col style="width:22%"><col style="width:23%"><col style="width:8%"><col style="width:10%"><col style="width:9%"><col style="width:10%"><col style="width:18%"></colgroup><thead><tr><th>Product in the order</th><th>Buyer in the order</th><th>Order year</th><th class="num" style="white-space:normal">Firms matched</th><th class="num" style="white-space:normal">Won again</th><th class="num" style="white-space:normal">Awards after</th><th class="num" style="white-space:normal">Awards, same buyer group</th></tr></thead><tbody>{"".join(case_summ)}</tbody></table></div>
<div class="grid2" style="margin-top:22px">{"".join(f'<div class="callout">{x}</div>' for x in R["stories"])}</div>
<h3>All matched firms</h3>
<div class="filters"><input id="sf" placeholder="Search a firm or a product…"></div>
<div class="tablewrap"><table class="sortable fixed" id="still-t"><colgroup><col style="width:21%"><col style="width:21%"><col style="width:8%"><col style="width:8%"><col style="width:8%"><col style="width:12%"><col style="width:12%"><col style="width:10%"></colgroup><thead><tr><th>Firm (as in the order)</th><th>Product in the order</th><th>Order year</th><th class="num">Bids after</th><th class="num">Wins after</th><th class="num">Value as recorded</th><th class="num">Wins, same buyer group</th><th>Last bid year</th></tr></thead><tbody>{still_rows}</tbody></table></div>
<p class="src">Value as recorded: the awarded value that the portal shows; some values are rate contracts or estimates, and some awards have no value. "–": no value, or no buyer group defined for that case.</p>
<div class="callout navy"><b>Indicator, not finding.</b> A name match does not prove that the bidder is the same legal entity (lab rule: a link is certain only on PAN, GSTIN, CIN, LLPIN or DIN).
Winning a tender after a CCI order is lawful unless a buyer debars the firm. The point is that the buyers do not seem to use the CCI's findings when they evaluate bids.</div>
</div></section>

<section id="cases"><div class="wrap">
<h2>Case files <small>All {len(facts)} orders that cite Section 3(3)(d) or say "bid rigging"</small></h2>
<div class="filters"><input id="cf" placeholder="Search buyer, product, case number…">
<select id="ct"><option value="">All topics</option><option value="bid_rigging">Bid rigging</option><option value="cartel_other">Other cartel</option><option value="procurement_other">Procurement, not collusion</option><option value="other">Other</option></select>
<select id="co"><option value="">All outcomes</option>{"".join(f'<option value="{k}">{E(v)}</option>' for k, v in OUTC.items())}</select></div>
<div class="tablewrap"><table class="sortable" id="cases-t"><thead><tr><th>Order date</th><th>Case</th><th>Topic</th><th>Outcome</th><th>Buyer</th><th>Product</th><th class="num">Penalty</th><th>Summary</th></tr></thead><tbody>{case_rows}</tbody></table></div>
</div></section>

<section id="method"><div class="wrap">
<h2>Method, limits and sources</h2>
<div class="grid2"><div>
<h3>How we did it</h3><ol class="steps">
<li>The scraper of the S1D Labs family <code>cci</code> read the CCI's list of antitrust orders and all {num(R["pdfs"])} order PDFs (11 Dec 2026). Scans were read with OCR (tesseract).</li>
<li>A parser took the parties, the sections of the Act and the counts of the words "bid rigging" and "cartel" from each order.</li>
<li>{len(facts)} orders cite Section 3(3)(d) or say "bid rigging". AI agents read page 1, the penalty passages and the end of each of these orders and recorded the buyer, the product, the outcome, the penalties and the evidence.</li>
<li>We matched the firms that orders found guilty with bidder names in the lab's tender data, by exact name after we removed words such as "M/s", "Pvt" and "Ltd".</li>
<li>We checked appeal outcomes for the largest cases in court records and in law-firm and news reports.</li></ol></div>
<div><h3>Limits</h3><ul class="facts">{"".join(f"<li>{E(x)}</li>" for x in R["limits"])}</ul></div></div>
<h3>Sources</h3><ul class="facts src">{"".join(f'<li><a href="{E(u)}" target="_blank" rel="noopener">{E(t)}</a></li>' for t, u in R["sources"])}</ul>
<p class="src">Privacy: this report names firms, trade associations and public bodies. It does not name natural persons: informants, officials and officers of firms.
Firms that carry only a person's name are shown as "a sole proprietorship (name withheld)".</p>
</div></section>
</main>
<footer><div class="wrap">S1D Labs · family <code>cci</code> (github.com/s1d-labs/cci) · data: ws_trideep, schema <code>cci</code> · built {E(R["built"])}.
Source documents: <a href="https://www.cci.gov.in/antitrust/orders">cci.gov.in/antitrust/orders</a>. Corrections: tell the S1D Labs team.</div></footer>
<script>
document.querySelectorAll("table.sortable th").forEach((th,i)=>th.addEventListener("click",()=>{{
 const tb=th.closest("table").tBodies[0],rows=[...tb.rows],asc=th.dataset.asc!=="1";th.dataset.asc=asc?"1":"0";
 const v=r=>{{const c=r.cells[i];return c.dataset.v!==undefined?parseFloat(c.dataset.v):(parseFloat(c.textContent.replace(/[^0-9.-]/g,""))||c.textContent.trim().toLowerCase())}};
 rows.sort((a,b)=>{{const x=v(a),y=v(b);return (x>y?1:x<y?-1:0)*(asc?1:-1)}});rows.forEach(r=>tb.appendChild(r))}}));
function filt(inp,sel,out,tid){{const q=document.getElementById(inp).value.toLowerCase(),t=sel?document.getElementById(sel).value:"",o=out?document.getElementById(out).value:"";
 document.querySelectorAll("#"+tid+" tbody tr").forEach(r=>{{r.style.display=(r.textContent.toLowerCase().includes(q)&&(!t||r.dataset.topic===t)&&(!o||r.dataset.outcome===o))?"":"none"}})}}
["cf","ct","co"].forEach(id=>document.getElementById(id).addEventListener("input",()=>filt("cf","ct","co","cases-t")));
document.getElementById("sf").addEventListener("input",()=>filt("sf",null,null,"still-t"));
</script></body></html>"""
OUT.write_text(doc, encoding="utf-8")
print(f"{OUT}: {len(doc):,} bytes; bid-rigging {len(bid)}, found {found_n}, penalties {pen_n} ({inr(pen_sum)}), firms {firms_n}, won {won_n}, wins {wins_total}")
