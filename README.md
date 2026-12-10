# Watchtower — a persistent bug-bounty program watcher on Archil

**Archil Holiday Hackathon entry (Dec 3–14, 2026).** Watchtower watches the
public bug-bounty program listings a security-research pipeline depends on,
and surfaces new/changed programs as candidates. Its memory is an Archil
**disk**; each check runs in a fresh Archil **sandbox** and the disk
remembers everything between runs.

## How it works

```
hourly driver (cron on the operator machine)
  └─► Archil sandbox (python:3.13, 1 vCPU, 2 GiB, watchtower disk @ /mnt/watchtower)
        └─► watchtower.py fetches 5 public sources, diffs program sets vs
            the snapshots on the disk, appends to notebook.md + candidates.md
  └─► sandbox stops and is deleted; the disk keeps all state
```

Sources (public pages only, no logins, no paid APIs):

| source | what is tracked |
|---|---|
| Immunefi (`immunefi.com/bug-bounty/`) | 163 programs (slugs from the page payload) |
| HackenProof (`hackenproof.com/programs`) | 21 programs (first listing page) |
| CodeHawks (`codehawks.com`) | 0 — still a "Coming Soon" placeholder; the flip itself is the signal |
| devgrantsdaily (`devgrantsdaily.com`) | 53 dated entries (`/items/YYYY-MM-DD-slug/`) |
| r.xyz (`r.xyz`) | 2 program links (Hexens, Engram); note: unreachable from some networks, reachable from Archil sandboxes |

Per source, each run records HTTP status, byte size, SHA-256 and the
normalized program set, then classifies the outcome:

- `BASELINE` — first sight of a source, no alert.
- `CHANGED` — programs added/removed; additions go to `candidates.md`.
- `PAGE_CHANGED_NO_DELTA` — page bytes churned but the program set is
  identical (trackers, timestamps). Noise, not a flag.
- `NO_CHANGE` — identical.
- `FETCH_FAILED` — the previous snapshot stands; a failed fetch never
  deletes a program.

Mixed feeds need one extra guard: devgrantsdaily carries grants,
fellowships and hackathons alongside the rare bounty item, so that source
declares `candidate_keywords` in `sources.json` — its additions are always
logged in the notebook, but only bounty-related ones are surfaced to
`candidates.md`.

## Disk layout (`/mnt/watchtower` on the disk)

```
notebook.md            # append-only dated run entries (the watch log)
candidates.md          # new programs surfaced for the hunter pipeline
state.json             # last run + per-source hash/item counts
snapshots/<name>.json  # normalized program set + fetch metadata
snapshots/<name>.html  # latest raw page
runs/<run-id>.json     # per-run record (statuses, deltas, duration)
```

## Run it

You need an [Archil](https://archil.com) account and API key, plus the
official Python SDK:

```bash
pip install archil httpx
export ARCHIL_API_KEY=<your key>
export ARCHIL_DISK_ID=<your disk id>   # optional; defaults to the author's disk

# one check cycle on Archil (creates a sandbox, runs the watcher, deletes it)
python3 archil_run.py cycle

# inspect the disk
python3 archil_run.py inspect

# run the watcher locally against a throwaway dir (needs network)
python3 watchtower.py --disk /tmp/wt-test --config sources.json
```

`watchtower.py` is pure standard library — nothing to install in the
sandbox. `archil_run.py` carries two small workarounds for proxied
environments (drop `NO_PROXY`, force HTTP/1.1); they are harmless
elsewhere.

## Why this fits Archil

Most hackathon agents are stateless: they wake up, do a thing, forget.
Watchtower's whole point is memory — the disk holds snapshots, the
notebook and the candidate list across runs, and each sandbox is
disposable compute. The demo is the proof: run 1 baselines, run 2 diffs
against run 1's disk state, and the notebook accumulates across runs.

## What it is not

- It does not file, submit, or triage anything. New programs land in
  `candidates.md` for the hunter pipeline; a candidate becomes a finding
  only after a local proof-of-concept, per the hunter's rules.
- It does not touch wallets, credentials, or paid APIs. Public pages only.

## Status

Built and verified live on 2026-12-10: three real cycles ran on Archil
(baseline, diff, tuned-extraction), all persisted to the disk, and an
hourly driver has run it since. See `BUILD-REPORT.md` for the build log.

## License

MIT — see `LICENSE`.
