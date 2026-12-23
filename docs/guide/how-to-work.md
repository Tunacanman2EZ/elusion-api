# Guide: how to work

Covers the original opening, the test runner, isolation, why no counts are written down.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

# Working on the Elusion API

Read this before changing anything. Everything in it cost real hours to learn.

This is the Flask service behind Elusion RPG, a Godot game in a separate
repository. It owns the things a client must not be trusted with: level, XP, the
derived stat maxima, every loot roll, and loot bags. `docs/apicontract.md` in
the game repo is the agreement between the two — change that first, then both
sides.

**The security model is one page: [SECURITY.md](SECURITY.md).** Read it before
changing anything that touches authentication, ranks, the economy or chat
moderation. Every promise on it names the test that holds it, and
`test_security_doc.py` fails if a suite it names has gone or a check it quotes has
been renamed — so the page cannot quietly drift out of date the way two comments
in this repository already did.

## How to work in here

**Run the tests before and after. Every time.**

```
.\run_tests.ps1
```

It discovers every `test_*.py` beside it, runs them all, and exits non-zero if
any one of them does. **The exit code is the source of truth**; the total it
prints is scraped from each suite's own summary line, and it says so when a
scrape misses rather than reporting a confident zero.

**It runs several suites at once** (19 Oct): `-Jobs N`, by default one per
CPU and at most 6; `-Jobs 1` is the old one-at-a-time loop, for when anything
looks odd. Same discovery, one process per suite, the transcript in name
order, the same exit code - and a suite that could not even be started, or a
run that missed one, now fails the run instead of passing it with nothing
run. **A new suite must keep its databases in testdir.PATH and its servers
on port 0**, or it cannot run beside the others; and a check that waits on
a clock has to survive a busy machine (test_presence's renewal raced its own
sweep until the order was fixed).

**The slowest start first, and test_presence is two halves** (Nov 2026: a
run was 274 s, 206 of them test_presence.py, started a minute in). The
runner starts `$slowFirst` (presence's two halves, deploy, security,
killwatch, gifts) before the rest; the console and transcript stay in name
order. test_presence.py holds every presence check and runs part 1 (the
shared server: P-1 to P-11, P-19b, P-6, P-13); `test_presence_2.py` runs the
same file's part 2 (every section with a server of its own, then P-9b and
P-9c) in a process of its own. Run both to run it all; a new section goes in
`part_one()` or `part_two()`, and P-31 fails on one in neither. Its test
sockets read without limit (`connect()` there): a socket nobody reads stopped
reading after 16 waiting messages, and its close waited out a 10 s timeout -
the crowd's fifteen were 45 s of nothing.

One suite on its own:

```
.\venv\Scripts\python.exe test_economy.py
```

Every suite builds a throwaway database in your temp folder, so none of them
ever touches `elusion.db` - and in a folder of its own for each run
(`testdir.PATH`, testdir.py), so two suites, or two copies of one, can run at
the same time. **A new suite puts its databases under `testdir.PATH`**, never
at a fixed name in `tempfile.gettempdir()`: that is the shared folder, and two
runs at once wrote over each other's data (UPGRADES.md, item 2).
**And that is checked, not trusted** (19 Oct): `test_isolation.py` reads
every suite's source and fails one that loads app.py before it sets
`ELUSION_DB`, sets nothing, or points it anywhere but testdir.PATH or the temp
folder. A new suite that forgets is a red run, not a quiet write to the
owner's real accounts.

**THERE IS NO CHECK COUNT WRITTEN DOWN HERE, AND THAT IS DELIBERATE.** This
line used to say "262 checks" and the Layout below used to give a figure for
each of five suites. Every one of those numbers was wrong - `test_api.py` alone
had gone from 262 to 454. A number in a comment cannot fail, so it stays wrong
until somebody trusts it. `run_tests.ps1` counts; this file does not.

**AND THIS PARAGRAPH BROKE ITS OWN RULE.** It went on to say "there are
twenty-six now" - a count, in the passage explaining why counts do not belong
here - and by the time anybody read this sentence there were twenty-seven. The
suite number is as perishable as the check number and for the same reason, so
it is gone too. `run_tests.ps1` prints `Suites: N` at the top of every run.

**`elusion.db` holds real accounts and password hashes.** It is gitignored and
must stay that way. Do not paste rows from it anywhere.

**Kill the old process before starting a new one.** Windows will let a second
process bind port 5000 without an error. The symptom is a 404 on a route that
plainly exists in the file in front of you, because the process actually
answering is running last week's code. This cost an hour once.

**Re-read a file immediately before editing it**, not at the start of the
session. Working from a stale copy has silently reverted finished work here.

