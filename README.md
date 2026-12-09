# snag-book

A homeowner's snag list and holdback check for carpentry work. Before work
starts, write down the job: what was agreed, the total, and the percentage
you will hold back until everything is checked. Write each thing the
carpenter agreed to deliver as an item. When you inspect, record each item as
ok or defect, with the date. A defect can be marked fixed, but it only counts
again once you check it ok. Record payments as you make them. `status` says
how many items are still open and the most you can have paid under your own
holdback rule. `sheet` prints a plain dated list you can show the carpenter.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace.

## The itch

Razorpay's [Fix My Itch](https://razorpay.com/m/fix-my-itch/) initiative
lists (Home Services category, itch score 66, verified on the live page on
2026-12-09):

> How do homeowners verify carpenter work quality before payment?

That list is AI-curated from crowdsourced problems; inclusion is not proof of
market demand. This repo is one small take on one entry. It cannot judge
whether work is good. It gives a household a written, dated list of what was
agreed and what was found, tied to a payment rule you set yourself before the
work is done.

## What exists already

A dated look at the landscape (2026-12-09): snag and punch list tools are
common. A web search that day surfaced Punch Zero, PunchFinal, SnaggingTrack,
Snag Link, SnagID, Pakka, Bolt ERP and HandoverCheck. By their titles and
descriptions, most are aimed at contractors, builders and site teams. The
search also found checklist templates and trackers for Indian interior
handovers (for example from Houscade and Studio Matrx) and small open-source punch list repos on GitHub such as
`yassine2med/punch-list-manager`. None of these were installed or tested for
this note, so this repo does not compare features. It makes no uniqueness
claim. It differs only in scope, as far as their descriptions go: free,
offline, one file, no account, one job at a time, and the output that ties
open items to a payment holdback you chose.

## Install

Python 3.9 or newer. No dependencies, nothing to install:

```
curl -O https://raw.githubusercontent.com/mehul82099/snag-book/main/snag_book.py
python3 snag_book.py --help
```

## Commands

| Command | What it does |
|---|---|
| `init` | create the store |
| `job NAME --site S --on D --total A [--holdback PCT]` | start a job; `--holdback` is a whole percent from 0 to 100 (default 0) |
| `item JOB TEXT [--area W]` | add something the carpenter agreed to deliver |
| `ok JOB N --on D [--note T]` | item N checked ok |
| `defect JOB N --on D [--note T]` | item N has a defect |
| `fixed JOB N --on D` | the carpenter says defect N is fixed; not yet rechecked |
| `pay JOB AMT --on D [--note T]` | record a payment you made |
| `status JOB --as-of D` | item counts, open items, holdback, paid, and the most you can have paid under your rule |
| `sheet JOB --as-of D` | print a plain dated snag list |
| `list` | all jobs |

Rules, all explicit: an item is in one of four states as of a date: not
checked, ok, defect, or fixed (marked fixed, not rechecked). Only ok closes an
item. A defect must be marked fixed before it can be checked again, and only
a defect can be marked fixed. An ok item can later become a defect. While any
item is open, or the job has no items, the holdback stays unpaid. Holdback =
total x percent, rounded half up to the paisa. When every item is ok, the most
you can have paid is the full total. Events for an item cannot go back in
date, and nothing can be dated before the job date. `status` and `sheet`
ignore events and payments dated after the as-of date. Every date is passed
in explicitly; the tool never reads the clock.

## A run

Quoted arguments are shown as typed in a shell; the output is verbatim from a
real run (error text goes to stderr and is shown here after the command).

```
$ python3 snag_book.py init
created snag-book store: snag-book.json
$ python3 snag_book.py job "Wardrobe and shelves" --site "3BHK Powai" --on 2026-11-20 --total 45,000 --holdback 10
job #1: Wardrobe and shelves (3BHK Powai), agreed Rs 45000.00, holdback 10% = Rs 4500.00
$ python3 snag_book.py item 1 "Wardrobe doors close flush" --area "master bedroom"
job #1 item 1: Wardrobe doors close flush
$ python3 snag_book.py item 1 "Drawer slides run smooth" --area "master bedroom"
job #1 item 2: Drawer slides run smooth
$ python3 snag_book.py item 1 "Shelf edges sanded and sealed"
job #1 item 3: Shelf edges sanded and sealed
$ python3 snag_book.py pay 1 20,000 --on 2026-11-20 --note advance
job #1: paid Rs 20000.00 on 2026-11-20
$ python3 snag_book.py pay 1 20,500 --on 2026-12-01 --note "on delivery"
job #1: paid Rs 20500.00 on 2026-12-01
$ python3 snag_book.py ok 1 1 --on 2026-12-02
job #1 item 1 checked ok on 2026-12-02
$ python3 snag_book.py defect 1 2 --on 2026-12-02 --note "left drawer sticks"
job #1 item 2 recorded as a defect on 2026-12-02
$ python3 snag_book.py status 1 --as-of 2026-12-03
job #1: Wardrobe and shelves (3BHK Powai), agreed Rs 45000.00 on 2026-11-20
as of 2026-12-03: 3 item(s): 1 ok, 1 defect, 0 fixed but not rechecked, 1 not checked
  open: item 2 Drawer slides run smooth [defect]
  open: item 3 Shelf edges sanded and sealed [not checked]
your holdback rule: 10% = Rs 4500.00, unpaid until every item is checked ok
paid: Rs 40500.00
most you can have paid under your rule now: Rs 40500.00
you can still pay under your rule: Rs 0.00
$ python3 snag_book.py fixed 1 2 --on 2026-12-05
job #1 item 2 marked fixed by the carpenter (not rechecked) on 2026-12-05
$ python3 snag_book.py ok 1 3 --on 2026-12-05
job #1 item 3 checked ok on 2026-12-05
$ python3 snag_book.py status 1 --as-of 2026-12-06
job #1: Wardrobe and shelves (3BHK Powai), agreed Rs 45000.00 on 2026-11-20
as of 2026-12-06: 3 item(s): 2 ok, 0 defect, 1 fixed but not rechecked, 0 not checked
  open: item 2 Drawer slides run smooth [fixed]
your holdback rule: 10% = Rs 4500.00, unpaid until every item is checked ok
paid: Rs 40500.00
most you can have paid under your rule now: Rs 40500.00
you can still pay under your rule: Rs 0.00
$ python3 snag_book.py ok 1 2 --on 2026-12-07
job #1 item 2 checked ok on 2026-12-07
$ python3 snag_book.py status 1 --as-of 2026-12-08
job #1: Wardrobe and shelves (3BHK Powai), agreed Rs 45000.00 on 2026-11-20
as of 2026-12-08: 3 item(s): 3 ok, 0 defect, 0 fixed but not rechecked, 0 not checked
your holdback rule: 10% = Rs 4500.00, unpaid until every item is checked ok
paid: Rs 40500.00
most you can have paid under your rule now: Rs 45000.00
you can still pay under your rule: Rs 4500.00
$ python3 snag_book.py sheet 1 --as-of 2026-12-08
SNAG LIST, JOB #1 (as of 2026-12-08)
Job: Wardrobe and shelves
Site: 3BHK Powai
Agreed on: 2026-11-20, total Rs 45000.00
1. Wardrobe doors close flush (master bedroom): ok on 2026-12-02
2. Drawer slides run smooth (master bedroom): ok on 2026-12-07
3. Shelf edges sanded and sealed: ok on 2026-12-05
These are my own dated notes.
$ python3 snag_book.py fixed 1 3 --on 2026-12-09
error: item 3 is ok, only a defect can be marked fixed
```

The last command exits with code 2.

## Limits

- It records what you type. It does not judge workmanship, measure anything,
  or know what a job should cost.
- The holdback is your own rule. It is not a contract term and gives no
  legal advice. If you and the carpenter have not agreed to a holdback, this
  tool does not make one binding. Dates are the dates you typed.
- It does not talk to the carpenter. `sheet` only prints text for you to show
  or send.
- Amounts are in rupees, kept as integer paise. No GST, no receipts.
- It does not store photos. Item text and notes are plain text.
- Single user, one local file. No sync, no backups, no encryption. Site names
  and notes are stored in plain text in the JSON file.
- Durability is limited to this: the store is written to a temp file and
  swapped in with an atomic replace, so a failed write leaves the old store
  in place. This is tested. Nothing more is claimed.

## Tests

```
python -m unittest -v
```

49 tests, standard library only, no clock or timezone dependence. CI runs on
ubuntu-24.04 and windows-latest with Python 3.9 and 3.13.

## License

MIT. See LICENSE.
