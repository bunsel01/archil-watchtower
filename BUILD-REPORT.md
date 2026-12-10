# Watchtower — build report

Built 2026-12-10 for the Archil Holiday Hackathon (entry window
Dec 3–14, 2026; submissions close Dec 15, 14:59 WIB).

## What was built

- `watchtower.py` — the watcher itself (pure Python standard library).
  Fetches five public bug-bounty discovery sources, normalizes each page
  to a program set, diffs it against the snapshot stored on the Archil
  disk, and appends dated entries to `notebook.md` plus genuinely new
  programs to `candidates.md`.
- `archil_run.py` — the driver: creates a fresh sandbox with the
  watchtower disk mounted at `/mnt/watchtower`, uploads the watcher,
  runs one cycle, verifies the disk actually persisted the run
  (state.json + notebook tail read back inside the same sandbox), then
  stops and deletes the sandbox.
- `cleanup_sandboxes.py`, `disk_download.py` — operator utilities.
- An hourly driver runs one cycle per hour; it stays silent on
  no-change cycles and reports only new candidates, repeated fetch
  failures, or Archil errors.

## Verification — three real cycles on Archil, 2026-12-10

| run (WIB) | result |
|---|---|
| 09:23 baseline | Immunefi 163, HackenProof 21, CodeHawks 0, devgrantsdaily 53, r.xyz 6 — all persisted to the disk |
| 09:24 diff | sets identical to baseline; page byte-churn correctly classified as `PAGE_CHANGED_NO_DELTA`; 0 candidates — persistence proven |
| 09:27 tuned extraction | r.xyz corrected to its 2 real program links (Hexens, Engram); all else stable; 0 candidates |

The first hourly cycle (10:44 WIB) then did its job and immediately
exposed a design flaw: devgrantsdaily added 10 items that hour — all
grants, fellowships and hackathons, none of them bug bounties. The fix
shipped the same day: a per-source `candidate_keywords` filter, so mixed
feeds are logged in full but only bounty-related additions are surfaced
as candidates. Verified against that hour's real items (10/10 correctly
logged-only) plus a synthetic bounty item (correctly surfaced).

## Findings during the build

- Immunefi's program list lives in the page's JSON payload, not in
  anchors — the extractor scans both.
- r.xyz returns 403 from the operator's home network but 200 from an
  Archil sandbox; the watcher runs where the sources are reachable.
- Archil rejects reusing a stopped sandbox's name — the driver uses a
  unique name per run and deletes the sandbox after stopping it.

## What remains (entry steps)

- Public repo (this repository).
- Demo video (~2–3 min) showing the disk's accumulated run history.
- Entry post tagging @archildata with #ArchilHolidayHack.
