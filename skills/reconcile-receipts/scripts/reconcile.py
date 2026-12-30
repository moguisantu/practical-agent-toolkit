#!/usr/bin/env python3
"""Compare normalized receipt and statement CSVs locally. Does not modify inputs."""
import argparse
import csv
from collections import defaultdict
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re
import sys
import unicodedata

BASE = {"id", "date", "merchant", "currency", "amount"}
OPTIONAL = {"ref", "source"}
PARTS = ("subtotal", "tax", "tip", "discount")
MONEY = re.compile(r"-?[0-9]{1,15}(?:\.[0-9]{1,6})?\Z")
MAX_ROWS = 10000
MAX_EDGES = 50000

def fmt(d):
    return format(d if d else abs(d), "f")

def money(v):
    if not MONEY.fullmatch(v):
        raise ValueError("use plain decimal numbers (up to 15 whole digits and 6 decimal places)")
    return Decimal(v)

def shop(s):
    # Do not transliterate names, strip accents, infer vendors or substring-match.
    s = unicodedata.normalize("NFKC", s).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())

def parts_check(row, amt):
    basis = row.get("basis", "")
    if basis not in {"", "net", "gross"}:
        raise ValueError("basis must be net, gross or blank")
    parts = {k: money(row[k]) for k in PARTS if row.get(k)}
    if any(v < 0 for v in parts.values()):
        raise ValueError("enter itemized receipt fields as nonnegative magnitudes, including for refunds")
    need = ("subtotal", "tip", "discount") + (("tax",) if basis == "net" else ())
    if not basis or any(k not in parts for k in need):
        return {"status":"not_checked"}
    expected = parts["subtotal"] + parts["tip"] - parts["discount"]
    if basis == "net":
        expected += parts["tax"]
    if expected < 0:
        raise ValueError("components imply a negative magnitude; check discount and sign convention")
    return {"status":"matches_total" if expected == abs(amt) else "check_total",
            "expected_magnitude":fmt(expected), "printed_minus_expected":fmt(abs(amt)-expected)}

def read_csv(path, receipt):
    seen, items = set(), []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        headers = reader.fieldnames or []
        allowed = BASE | OPTIONAL | ({"basis", *PARTS} if receipt else set())
        if len(set(headers)) != len(headers) or not BASE <= set(headers) or set(headers)-allowed:
            raise ValueError(f"{path.name}: invalid headers; required {', '.join(sorted(BASE))}; allowed {', '.join(sorted(allowed))}")
        for row in reader:
            loc = f"{path.name}:{reader.line_num}"
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("row width does not match header")
                row = {k:v.strip() for k,v in row.items()}
                if len(items) >= MAX_ROWS: raise ValueError(f"more than {MAX_ROWS} rows; use a smaller statement period")
                if any(not row[k] for k in BASE): raise ValueError("empty required field")
                if row["id"] in seen: raise ValueError("repeated id within file; use unique row identifiers")
                seen.add(row["id"])
                if not re.fullmatch("[A-Z]{3}",row["currency"]): raise ValueError("expected an uppercase three-letter currency")
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",row["date"]): raise ValueError("expected YYYY-MM-DD")
                day, amt, merchant = date.fromisoformat(row["date"]), money(row["amount"]), shop(row["merchant"])
                if not merchant and not row.get("ref"): raise ValueError("unusable merchant name and no shared reference")
                entry = {"id":row["id"], "date":day.isoformat(), "merchant":row["merchant"], "currency":row["currency"],
                         "amount":fmt(amt), "row":loc, "source":row.get("source") or loc}
                if receipt: entry["arithmetic"] = parts_check(row, amt)
                items.append((entry,day.toordinal(),amt,merchant,row.get("ref","")))
            except ValueError as e:
                raise ValueError(f"{loc}: {e}") from e
    return items

def analyze(rs, ss, window):
    index, radj, sadj = defaultdict(list), [[] for _ in rs], [[] for _ in ss]
    for j,(p,d,a,m,r) in enumerate(ss):
        if m: index[p["currency"],a,d,"merchant",m].append(j)
        if r: index[p["currency"],a,d,"ref",r].append(j)
    edge_count = attempts = 0
    for i,(p,d,a,m,r) in enumerate(rs):
        for k in range(d-window, d+window+1):
            ids = set()
            if m: ids.update(index.get((p["currency"],a,k,"merchant",m),()))
            if r: ids.update(index.get((p["currency"],a,k,"ref",r),()))
            attempts += len(ids)
            if attempts > 2*MAX_EDGES:
                raise ValueError("too many potential pairs; narrow the time period or date window")
            for j in sorted(ids):
                sref = ss[j][4]
                if r and sref and r != sref: continue
                edge_count += 1
                if edge_count > MAX_EDGES: raise ValueError("too many candidate pairs; narrow the statement period")
                radj[i].append(j); sadj[j].append(i)
    def render(rows, matches, other, reverse):
        out = []
        for p, peers in zip(rows,matches):
            item = dict(p[0]); unique = len(peers)==1 and len(reverse[peers[0]])==1
            item["status"] = "unmatched" if not peers else "unique_candidate" if unique else "ambiguous"
            item["candidates"] = sorted(other[j][0]["id"] for j in peers)
            out.append(item)
        return out
    def totals(rows):
        by = defaultdict(lambda:Decimal(0))
        for p, _,a,_,_ in rows: by[p["currency"]]+=a
        return {k:fmt(v) for k,v in sorted(by.items())}
    def flags(rows):
        groups = defaultdict(list)
        for p,d,a,m,r in rows:
            if m: groups[p["currency"],d,a,m].append(p["id"])
        return [sorted(v) for v in groups.values() if len(v)>1]
    return {"date_window_days":window,"receipts":render(rs,radj,ss,sadj),"statement":render(ss,sadj,rs,radj),
            "totals_by_currency":{"receipts":totals(rs),"statement":totals(ss)},
            "same_day_same_merchant_same_amount":{"receipts":flags(rs),"statement":flags(ss)}}

def safe_cell(s):
    """Display-only serialization: literal values remain in the JSON report."""
    probe = unicodedata.normalize("NFKC", s)
    i = 0
    while i < len(probe) and (probe[i].isspace() or unicodedata.category(probe[i]) in {"Cc", "Cf"}):
        i += 1
    # A visible prefix doesn't rely on spreadsheet apostrophe-escaping behavior.
    risky = i > 0 or probe[i:].startswith(("=", "+", "-", "@", "'"))
    # Keep actual CR/LF and other control/format chars out of the human-review CSV.
    text = "".join("\\u{:04x}".format(ord(c)) if unicodedata.category(c) in
                   {"Cc", "Cf", "Zl", "Zp"} else c for c in s)
    return ("TEXT: " if risky else "") + text

def to_csv(result):
    cols = ["side","id","date","merchant","currency","amount","status","candidate_ids_json","arithmetic","row","source"]
    writer=csv.DictWriter(sys.stdout,fieldnames=cols,lineterminator="\n",quoting=csv.QUOTE_ALL); writer.writeheader()
    for side in ("receipts","statement"):
        for p in result[side]:
            d = {k:p[k] for k in ("id","date","merchant","currency","status","row","source")}
            d.update(side=side,candidate_ids_json=json.dumps(p["candidates"],ensure_ascii=False),arithmetic=p.get("arithmetic",{}).get("status",""))
            writer.writerow({**{k:safe_cell(str(v)) for k,v in d.items()}, "amount":p["amount"]})

def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("receipts",type=Path); ap.add_argument("statement",type=Path)
    ap.add_argument("--days",type=int,default=3,choices=range(32),metavar="0..31",help="symmetric inclusive date window (default 3)")
    ap.add_argument("--format",choices=("json","csv"),default="json")
    args=ap.parse_args()
    try:
        if args.receipts.samefile(args.statement): raise ValueError("two distinct input files required")
        result=analyze(read_csv(args.receipts,True),read_csv(args.statement,False),args.days)
        if args.format=="csv": to_csv(result)
        else: print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError, csv.Error, OSError) as e:
        print(f"reconcile: {e}",file=sys.stderr); return 2
    return 0

if __name__=="__main__":
    sys.exit(main())
