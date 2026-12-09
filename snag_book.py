#!/usr/bin/env python3
"""snag-book: an offline snag list and holdback check for carpentry work.

Before work starts, write down the job (what was agreed, the total, and the
percentage you will hold back until everything is checked). Write each thing
the carpenter agreed to deliver as an item. When you inspect, record each
item as ok or defect, with the date. A defect can be marked fixed by the
carpenter, but it only counts again once you check it ok. Record payments as
you make them. `status` says how many items are open and how much you can pay
under your own holdback rule.

It records what you type. It does not judge workmanship, measure anything,
give legal advice, or talk to the carpenter.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace (temp file + os.replace).

Rules: an item is in one of four states as of a date: not checked, ok,
defect, or fixed (the carpenter says it is fixed, you have not rechecked).
Only ok closes an item. While any item is open, or the job has no items, the
holdback stays unpaid. Holdback = total x percent, rounded half up to the
paisa. Every date is passed in explicitly; the tool never reads the clock.
"""

import argparse
import datetime
import decimal
import json
import os
import re
import sys
import tempfile

STORE_VERSION = 1
D = decimal.Decimal
NOT_CHECKED, OK, DEFECT, FIXED = "not checked", "ok", "defect", "fixed"


class StoreError(Exception):
    pass


def parse_date(text):
    try:
        return datetime.date.fromisoformat(text)
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError(
            "date must be YYYY-MM-DD (got %r)" % text)


def parse_paise(text):
    t = text.strip().replace(",", "")
    if not re.match(r"^\d+(\.\d{1,2})?$", t):
        raise argparse.ArgumentTypeError("bad amount: %r" % text)
    return int((D(t) * 100).to_integral_value())


def parse_positive_paise(text):
    v = parse_paise(text)
    if v <= 0:
        raise argparse.ArgumentTypeError("amount must be more than zero")
    return v


def parse_percent(text):
    t = text.strip()
    if not re.match(r"^\d+$", t) or int(t) > 100:
        raise argparse.ArgumentTypeError(
            "holdback must be a whole number from 0 to 100: %r" % text)
    return int(t)


def parse_nonblank(text):
    if not text.strip():
        raise argparse.ArgumentTypeError("must not be blank")
    return " ".join(text.split())


def fmt(paise):
    return "Rs %d.%02d" % (paise // 100, paise % 100)


def holdback_amount(job):
    v = D(job["total"]) * D(job["holdback_pct"]) / D(100)
    return int(v.quantize(D(1), rounding=decimal.ROUND_HALF_UP))


def empty_store():
    return {"version": STORE_VERSION, "next_id": 1, "jobs": []}


def load(path):
    if not os.path.exists(path):
        raise StoreError("no store at %s (run init first)" % path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise StoreError("cannot read store %s: %s" % (path, e))
    if (not isinstance(data, dict) or data.get("version") != STORE_VERSION
            or not isinstance(data.get("jobs"), list)):
        raise StoreError("store %s is not a snag-book store" % path)
    return data


def save(path, data):
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".sb-", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def dt(text):
    return datetime.date.fromisoformat(text)


def find_job(data, jid):
    for j in data["jobs"]:
        if j["id"] == jid:
            return j
    raise StoreError("no job #%d" % jid)


def find_item(job, n):
    for it in job["items"]:
        if it["n"] == n:
            return it
    raise StoreError("job #%d has no item %d" % (job["id"], n))


def state_of(item, as_of=None):
    """State from the last event dated on or before as_of (all if None)."""
    state = NOT_CHECKED
    for e in item["events"]:
        if as_of is None or dt(e["on"]) <= as_of:
            state = e["result"]
    return state


def last_event(item):
    return item["events"][-1] if item["events"] else None


def paid(job, as_of=None):
    return sum(p["amount"] for p in job["payments"]
               if as_of is None or dt(p["on"]) <= as_of)


def counts(job, as_of):
    c = {NOT_CHECKED: 0, OK: 0, DEFECT: 0, FIXED: 0}
    for it in job["items"]:
        c[state_of(it, as_of)] += 1
    return c


def open_items(job, as_of):
    return [it for it in job["items"] if state_of(it, as_of) != OK]


def cap(job, as_of):
    """Most you may have paid under your own rule as of the date."""
    if job["items"] and not open_items(job, as_of):
        return job["total"]
    return job["total"] - holdback_amount(job)


def cmd_init(args, out):
    if os.path.exists(args.store):
        raise StoreError("store already exists: %s" % args.store)
    save(args.store, empty_store())
    out.write("created snag-book store: %s\n" % args.store)


def cmd_job(args, out):
    data = load(args.store)
    j = {"id": data["next_id"], "name": args.name, "site": args.site,
         "date": args.on.isoformat(), "total": args.total,
         "holdback_pct": args.holdback, "items": [], "payments": []}
    data["next_id"] += 1
    data["jobs"].append(j)
    save(args.store, data)
    out.write("job #%d: %s (%s), agreed %s, holdback %d%% = %s\n" % (
        j["id"], j["name"], j["site"], fmt(j["total"]), j["holdback_pct"],
        fmt(holdback_amount(j))))


def cmd_item(args, out):
    data = load(args.store)
    j = find_job(data, args.job)
    n = len(j["items"]) + 1
    j["items"].append({"n": n, "text": args.text, "area": args.area or "",
                       "events": []})
    save(args.store, data)
    out.write("job #%d item %d: %s\n" % (j["id"], n, args.text))


def record(args, out, result, verb):
    data = load(args.store)
    j = find_job(data, args.job)
    it = find_item(j, args.n)
    if args.on < dt(j["date"]):
        raise StoreError("date is before the job date %s" % j["date"])
    prev = last_event(it)
    if prev and args.on < dt(prev["on"]):
        raise StoreError("item %d was last recorded on %s; dates cannot go back" % (
            it["n"], prev["on"]))
    cur = state_of(it)
    if result == FIXED and cur != DEFECT:
        raise StoreError("item %d is %s, only a defect can be marked fixed" % (it["n"], cur))
    if result in (OK, DEFECT) and cur == DEFECT:
        raise StoreError("item %d is a defect; mark it fixed first, then check it again" % it["n"])
    it["events"].append({"on": args.on.isoformat(), "result": result,
                         "note": getattr(args, "note", None) or ""})
    save(args.store, data)
    out.write("job #%d item %d %s on %s\n" % (j["id"], it["n"], verb, args.on.isoformat()))


def cmd_ok(args, out):
    record(args, out, OK, "checked ok")


def cmd_defect(args, out):
    record(args, out, DEFECT, "recorded as a defect")


def cmd_fixed(args, out):
    record(args, out, FIXED, "marked fixed by the carpenter (not rechecked)")


def cmd_pay(args, out):
    data = load(args.store)
    j = find_job(data, args.job)
    if args.on < dt(j["date"]):
        raise StoreError("payment date is before the job date %s" % j["date"])
    j["payments"].append({"on": args.on.isoformat(), "amount": args.amount,
                          "note": args.note or ""})
    save(args.store, data)
    out.write("job #%d: paid %s on %s\n" % (j["id"], fmt(args.amount), args.on.isoformat()))


def cmd_status(args, out):
    data = load(args.store)
    j = find_job(data, args.job)
    if args.as_of < dt(j["date"]):
        raise StoreError("as-of date is before the job date %s" % j["date"])
    c = counts(j, args.as_of)
    op = open_items(j, args.as_of)
    out.write("job #%d: %s (%s), agreed %s on %s\n" % (
        j["id"], j["name"], j["site"], fmt(j["total"]), j["date"]))
    out.write("as of %s: %d item(s): %d ok, %d defect, %d fixed but not rechecked, %d not checked\n" % (
        args.as_of.isoformat(), len(j["items"]), c[OK], c[DEFECT], c[FIXED], c[NOT_CHECKED]))
    for it in op:
        out.write("  open: item %d %s [%s]\n" % (it["n"], it["text"], state_of(it, args.as_of)))
    hb = holdback_amount(j)
    out.write("your holdback rule: %d%% = %s, unpaid until every item is checked ok\n" % (
        j["holdback_pct"], fmt(hb)))
    if not j["items"]:
        out.write("note: no items recorded, so the holdback stays unpaid\n")
    p = paid(j, args.as_of)
    out.write("paid: %s\n" % fmt(p))
    limit = cap(j, args.as_of)
    out.write("most you can have paid under your rule now: %s\n" % fmt(limit))
    if p <= limit:
        out.write("you can still pay under your rule: %s\n" % fmt(limit - p))
    else:
        out.write("paid %s MORE than your rule allows while items are open\n" % fmt(p - limit))
    later = [x for x in j["payments"] if dt(x["on"]) > args.as_of]
    if later:
        out.write("note: %d payment(s) dated after the as-of date are not counted\n" % len(later))


def cmd_sheet(args, out):
    data = load(args.store)
    j = find_job(data, args.job)
    if args.as_of < dt(j["date"]):
        raise StoreError("as-of date is before the job date %s" % j["date"])
    out.write("SNAG LIST, JOB #%d (as of %s)\n" % (j["id"], args.as_of.isoformat()))
    out.write("Job: %s\n" % j["name"])
    out.write("Site: %s\n" % j["site"])
    out.write("Agreed on: %s, total %s\n" % (j["date"], fmt(j["total"])))
    for it in j["items"]:
        st = state_of(it, args.as_of)
        line = "%d. %s" % (it["n"], it["text"])
        if it["area"]:
            line += " (%s)" % it["area"]
        shown = [e for e in it["events"] if dt(e["on"]) <= args.as_of]
        if shown:
            e = shown[-1]
            line += ": %s on %s" % (st, e["on"])
            if e["note"]:
                line += " - " + e["note"]
        else:
            line += ": not checked"
        out.write(line + "\n")
    if not j["items"]:
        out.write("(no items)\n")
    out.write("These are my own dated notes.\n")


def cmd_list(args, out):
    data = load(args.store)
    if not data["jobs"]:
        out.write("no jobs\n")
    for j in sorted(data["jobs"], key=lambda j: (j["date"], j["id"])):
        out.write("#%d %s | %s | %s | %s | %d item(s)\n" % (
            j["id"], j["date"], j["name"], j["site"], fmt(j["total"]), len(j["items"])))


def build_parser():
    p = argparse.ArgumentParser(
        prog="snag_book.py",
        description="Snag list and holdback check for carpentry work.")
    p.add_argument("--store", default="snag-book.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    a = sub.add_parser("job")
    a.add_argument("name", type=parse_nonblank)
    a.add_argument("--site", type=parse_nonblank, required=True)
    a.add_argument("--on", type=parse_date, required=True)
    a.add_argument("--total", type=parse_positive_paise, required=True)
    a.add_argument("--holdback", type=parse_percent, default=0)
    a.set_defaults(fn=cmd_job)
    i = sub.add_parser("item")
    i.add_argument("job", type=int)
    i.add_argument("text", type=parse_nonblank)
    i.add_argument("--area")
    i.set_defaults(fn=cmd_item)
    for name, fn in (("ok", cmd_ok), ("defect", cmd_defect), ("fixed", cmd_fixed)):
        c = sub.add_parser(name)
        c.add_argument("job", type=int)
        c.add_argument("n", type=int)
        c.add_argument("--on", type=parse_date, required=True)
        if name != "fixed":
            c.add_argument("--note")
        c.set_defaults(fn=fn)
    pd = sub.add_parser("pay")
    pd.add_argument("job", type=int)
    pd.add_argument("amount", type=parse_positive_paise)
    pd.add_argument("--on", type=parse_date, required=True)
    pd.add_argument("--note")
    pd.set_defaults(fn=cmd_pay)
    s = sub.add_parser("status")
    s.add_argument("job", type=int)
    s.add_argument("--as-of", type=parse_date, required=True)
    s.set_defaults(fn=cmd_status)
    sh = sub.add_parser("sheet")
    sh.add_argument("job", type=int)
    sh.add_argument("--as-of", type=parse_date, required=True)
    sh.set_defaults(fn=cmd_sheet)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    try:
        args.fn(args, out)
    except StoreError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
