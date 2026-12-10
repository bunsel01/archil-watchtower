#!/usr/bin/env python3
"""Watchtower — persistent bug-bounty program change watcher.

Runs INSIDE an Archil sandbox with the watchtower disk mounted at
/mnt/watchtower (or $WATCHTOWER_DISK). Each run:

  1. Fetches the hunter's public discovery sources (Immunefi, HackenProof,
     CodeHawks, devgrantsdaily, r.xyz — public pages only, no logins).
  2. Normalizes each page to a set of program/entry links (the "program set").
  3. Diffs the set against the previous snapshot stored on the disk.
  4. Appends a dated entry to notebook.md on the disk, records new programs
     in candidates.md for the hunter pipeline, and stores the raw page +
     normalized snapshot for the next run.

First run for a source is a BASELINE (no alert). A fetch failure never
deletes a program: the previous snapshot stands and the failure is logged.

Usage inside the sandbox:
  python3 watchtower.py [--disk /mnt/watchtower] [--config sources.yaml]
"""
import argparse
import hashlib
import html as html_mod
import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))
UA = {"User-Agent": "Watchtower/1.0 (+bug-bounty program watcher; public pages only)"}

# Generic paths that are navigation/chrome, never programs.
STOPLIST = re.compile(
    r"^(/(|about|blog|faq|contact|terms|privacy|careers|press|login|signup|"
    r"register|search|explore|programs|bug-bounty|contests|bounties|leaderboard"
    r"|docs|help|support|legal|cookies|disclosure|submit|create|dashboard"
    r"|settings|notifications|api|feed|home|index\.html?))$",
    re.I,
)


def now_wib():
    return datetime.now(WIB)


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, body, None
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return e.code, body, f"HTTP {e.code}"
    except Exception as e:
        return 0, b"", f"{type(e).__name__}: {e}"


def extract_items(source, body_bytes):
    """Extract the program/entry set from a page.

    Returns a sorted list of {"url": ..., "title": ...} dicts.
    Generic href extraction, filtered to plausible program links; each
    source config may add an include pattern to narrow it.
    """
    try:
        text = body_bytes.decode("utf-8", errors="ignore")
    except Exception:
        return []
    include = source.get("include")
    inc_re = re.compile(include, re.I) if include else None
    exclude = source.get("exclude")
    exc_re = re.compile(exclude, re.I) if exclude else None
    items = {}
    for m in re.finditer(
        r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', text, re.I | re.S
    ):
        href, inner = m.group(1).strip(), m.group(2)
        title = html_mod.unescape(re.sub(r"<[^>]+>", " ", inner)).strip()
        title = re.sub(r"\s+", " ", title)
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        if inc_re:
            # Narrow mode: only same-host program paths count.
            if href.startswith("http"):
                if source.get("host") and source["host"] not in href:
                    continue
                path = re.sub(r"^https?://[^/]+", "", href)
            else:
                path = href
            path = path.split("?")[0].split("#")[0]
            if len(path) < 2 or not inc_re.search(path):
                continue
            key = path.rstrip("/")
        else:
            # Broad mode: any link (internal or external) is an entry;
            # only navigation chrome is dropped.
            if href.startswith("http"):
                if source.get("host") and source["host"] not in href:
                    key = href.split("?")[0].split("#")[0].rstrip("/")
                else:
                    path = re.sub(r"^https?://[^/]+", "", href).split("?")[0].split("#")[0]
                    if len(path) < 2 or STOPLIST.search(path):
                        continue
                    key = source["base"] + path.rstrip("/")
            else:
                path = href.split("?")[0].split("#")[0]
                if len(path) < 2 or STOPLIST.search(path):
                    continue
                key = source["base"] + path.rstrip("/")
        if not title:
            title = key.rstrip("/").split("/")[-1].replace("-", " ").title()
        if exc_re and exc_re.search(key):
            continue
        if key not in items or len(title) > len(items[key]):
            items[key] = title
    if inc_re:
        # Phase B: program links embedded in page JSON (e.g. Immunefi's
        # Next.js payload), not in <a> tags. Same include pattern, unanchored.
        search_re = re.compile(include.lstrip("^").rstrip("$"), re.I)
        for m in search_re.finditer(text):
            path = m.group(0).split("?")[0].split("#")[0]
            path = re.sub(r"/information/?$", "", path).rstrip("/")
            if len(path) < 2:
                continue
            key = path
            if exc_re and exc_re.search(key):
                continue
            if key not in items:
                slug = key.rstrip("/").split("/")[-1]
                items[key] = slug.replace("-", " ").title()
    return [{"url": k, "title": v} for k, v in sorted(items.items())]


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def append_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", default=os.environ.get("WATCHTOWER_DISK", "/mnt/watchtower"))
    ap.add_argument("--config", default="sources.json")
    args = ap.parse_args(argv)

    disk = args.disk
    snap_dir = os.path.join(disk, "snapshots")
    runs_dir = os.path.join(disk, "runs")
    os.makedirs(snap_dir, exist_ok=True)
    os.makedirs(runs_dir, exist_ok=True)

    with open(args.config, "r", encoding="utf-8") as f:
        config = json.load(f)
    sources = config["sources"]

    start = now_wib()
    run_id = start.strftime("%Y%m%d-%H%M") + "-wib"
    run_record = {"run_id": run_id, "started_wib": start.isoformat(), "sources": {}}
    state = load_json(os.path.join(disk, "state.json"), {"sources": {}})

    notebook_lines = [f"\n## Run {run_id} — {start.strftime('%Y-%m-%d %H:%M WIB')}\n"]
    new_candidates = []

    for src in sources:
        name = src["name"]
        status, body, err = fetch(src["url"])
        sha = hashlib.sha256(body).hexdigest()[:16] if body else ""
        prev = load_json(os.path.join(snap_dir, f"{name}.json"), None)
        prev_items = {i["url"]: i["title"] for i in prev["items"]} if prev else {}
        prev_sha = prev["sha256"] if prev else None

        if status == 0 or err:
            rec = {"url": src["url"], "status": status, "error": err,
                   "bytes": len(body), "sha256": sha,
                   "result": "FETCH_FAILED", "items": len(prev_items)}
            notebook_lines.append(
                f"- **{name}**: FETCH FAILED ({err or 'no response'}). "
                f"Previous snapshot stands ({len(prev_items)} programs).\n")
        else:
            items = extract_items(src, body)
            item_map = {i["url"]: i["title"] for i in items}
            added = sorted(set(item_map) - set(prev_items))
            removed = sorted(set(prev_items) - set(item_map))
            if prev is None:
                result = "BASELINE"
                notebook_lines.append(
                    f"- **{name}**: BASELINE — {len(items)} programs recorded "
                    f"({status}, {len(body)} bytes, sha {sha}).\n")
            elif added or removed:
                result = "CHANGED"
                notebook_lines.append(
                    f"- **{name}**: CHANGED — {len(added)} added, {len(removed)} removed "
                    f"({len(items)} now, {status}, {len(body)} bytes, sha {sha}).\n")
                kw = src.get("candidate_keywords")
                for u in added:
                    link = u if u.startswith("http") else src["base"] + u
                    notebook_lines.append(f"  - NEW: {item_map[u]} — {link}\n")
                    if kw and not any(
                        k in (item_map[u] + " " + u).lower() for k in kw
                    ):
                        # Mixed feeds (e.g. devgrantsdaily) carry grants,
                        # fellowships and hackathons alongside the rare
                        # bounty item. Log the addition, but only surface
                        # bounty-related items as hunter candidates.
                        notebook_lines.append(
                            "    (feed item, not bounty-related — logged "
                            "only, not surfaced as a candidate)\n")
                        continue
                    new_candidates.append(
                        {"run": run_id, "source": name, "title": item_map[u],
                         "url": link})
                for u in removed:
                    link = u if u.startswith("http") else src["base"] + u
                    notebook_lines.append(f"  - GONE: {prev_items[u]} — {link}\n")
            elif sha != prev_sha:
                result = "PAGE_CHANGED_NO_DELTA"
                notebook_lines.append(
                    f"- **{name}**: page bytes changed (sha {prev_sha} → {sha}) "
                    f"but program set identical ({len(items)}). Noise, not a flag.\n")
            else:
                result = "NO_CHANGE"
                notebook_lines.append(
                    f"- **{name}**: no change ({len(items)} programs, sha {sha}).\n")
            save_json(os.path.join(snap_dir, f"{name}.json"),
                      {"source": name, "url": src["url"], "fetched_wib": start.isoformat(),
                       "status": status, "bytes": len(body), "sha256": sha,
                       "items": items})
            with open(os.path.join(snap_dir, f"{name}.html"), "wb") as f:
                f.write(body)
            rec = {"url": src["url"], "status": status, "bytes": len(body),
                   "sha256": sha, "result": result, "items": len(item_map),
                   "added": len(added) if prev else 0,
                   "removed": len(removed) if prev else 0}
        run_record["sources"][name] = rec
        state["sources"][name] = {"last_run": run_id, "sha256": sha,
                                  "items": rec["items"], "status": status}

    if new_candidates:
        cand_lines = ["\n## Candidates surfaced " + start.strftime("%Y-%m-%d %H:%M WIB")
                      + f" (run {run_id})\n"]
        for c in new_candidates:
            cand_lines.append(f"- [{c['source']}] {c['title']} — {c['url']}\n")
        cand_lines.append(
            "\n_Next step for the hunter: first-pass triage per the hunter lane; "
            "do not file anything from this list without a local PoC._\n")
        append_text(os.path.join(disk, "candidates.md"), "".join(cand_lines))
        notebook_lines.append(
            f"\n**{len(new_candidates)} new candidate(s)** → candidates.md\n")

    end = now_wib()
    run_record["finished_wib"] = end.isoformat()
    run_record["duration_s"] = round((end - start).total_seconds(), 1)
    run_record["new_candidates"] = len(new_candidates)
    save_json(os.path.join(runs_dir, f"{run_id}.json"), run_record)
    state["last_run"] = run_id
    state["last_run_wib"] = end.isoformat()
    save_json(os.path.join(disk, "state.json"), state)

    notebook_lines.append(
        f"\n_Run finished {end.strftime('%H:%M:%S WIB')} "
        f"({run_record['duration_s']} s); {len(new_candidates)} new candidate(s)._ \n")
    append_text(os.path.join(disk, "notebook.md"), "".join(notebook_lines))

    # Console summary (this is the verifiable cycle output).
    print(f"WATCHTOWER run {run_id} — {run_record['duration_s']} s")
    for name, rec in run_record["sources"].items():
        print(f"  {name}: {rec['result']} status={rec['status']} "
              f"bytes={rec['bytes']} items={rec['items']} "
              f"+{rec.get('added', 0)}/-{rec.get('removed', 0)}")
    print(f"  new candidates: {len(new_candidates)}")
    print(f"  notebook: {disk}/notebook.md | state: {disk}/state.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
