#!/usr/bin/env python3
"""Archil driver for Watchtower: run a command in a sandbox with the
watchtower disk mounted, then stop the sandbox.

Usage:
  archil_run.py inspect            # list disk contents
  archil_run.py cycle              # run one watcher cycle inside the sandbox
  archil_run.py shell "<cmd>"     # run an arbitrary command (debugging)

Auth: set ARCHIL_API_KEY in the environment. The disk id defaults to the
author's watchtower disk; override with ARCHIL_DISK_ID to use your own.

Note: the NO_PROXY cleanup and the HTTP/1.1 patch below are workarounds
for proxied environments (some proxies reset HTTP/2 POST streams); they
are harmless elsewhere.
"""
import os
import sys

os.environ.pop("NO_PROXY", None)
os.environ.pop("no_proxy", None)

import httpx

_orig_async_init = httpx.AsyncClient.__init__


def _http1_async_init(self, *args, **kwargs):
    kwargs["http2"] = False
    return _orig_async_init(self, *args, **kwargs)


httpx.AsyncClient.__init__ = _http1_async_init

import archil

REGION = "aws-us-east-1"
DISK_ID = os.environ.get("ARCHIL_DISK_ID", "dsk-0000000000275a30")
MOUNT_PATH = "/mnt/watchtower"
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))


def configure():
    key = os.environ.get("ARCHIL_API_KEY")
    if not key:
        raise SystemExit("ARCHIL_API_KEY is not set in the environment")
    archil.configure(api_key=key, region=REGION)


def run_sandbox(name, commands, base_image="python:3.13"):
    """Create a sandbox with the disk mounted, run commands in order, stop it.

    Returns list of (command, exit_code, stdout, stderr).
    """
    configure()
    import time as _time
    unique = f"{name}-{_time.strftime('%H%M%S')}"
    sb = archil.create_sandbox(
        name=unique,
        vcpu_count=1,
        mem_size_mib=2048,
        base_image=base_image,
        mounts=[archil.SandboxMountSpec(disk=DISK_ID, path=MOUNT_PATH)],
        max_ttl_seconds=3600,
        idle_ttl_seconds=600,
        on_timeout="delete",
    )
    print(f"sandbox {sb.id} ({unique}) status={sb.status}", flush=True)
    results = []
    try:
        for cmd in commands:
            res = sb.exec(cmd, timeout_seconds=600)
            out = getattr(res, "stdout", "") or ""
            err = getattr(res, "stderr", "") or ""
            code = getattr(res, "exit_code", None)
            print(f"--- cmd: {cmd}\n exit={code}\n{out}", flush=True)
            if err:
                print(f" stderr:\n{err}", flush=True)
            results.append((cmd, code, out, err))
            if code not in (0, None):
                print(f"WARNING: command exited {code}, continuing", flush=True)
    finally:
        sb.stop()
        try:
            sb.delete()
        except Exception as e:
            print(f"delete note: {e}", flush=True)
        print(f"sandbox {sb.id} stopped", flush=True)
    return results


def run_cycle():
    """One real watcher cycle: sandbox + disk, upload code, run, verify, stop."""
    configure()
    import time as _time
    run_tag = _time.strftime("%H%M%S")
    sb = archil.create_sandbox(
        name=f"wt-cycle-{run_tag}",
        vcpu_count=1,
        mem_size_mib=2048,
        base_image="python:3.13",
        mounts=[archil.SandboxMountSpec(disk=DISK_ID, path=MOUNT_PATH)],
        max_ttl_seconds=3600,
        idle_ttl_seconds=600,
        on_timeout="delete",
    )
    print(f"sandbox {sb.id} (wt-cycle-{run_tag}) status={sb.status}", flush=True)
    try:
        sb.exec("mkdir -p /tmp/watchtower", timeout_seconds=60)
        sb.files.upload_file(os.path.join(PROJECT_DIR, "watchtower.py"),
                             "/tmp/watchtower/watchtower.py")
        sb.files.upload_file(os.path.join(PROJECT_DIR, "sources.json"),
                             "/tmp/watchtower/sources.json")
        print("uploaded watchtower.py + sources.json", flush=True)
        res = sb.exec(
            "python3 /tmp/watchtower/watchtower.py --disk /mnt/watchtower "
            "--config /tmp/watchtower/sources.json",
            timeout_seconds=600,
        )
        print(f"--- watcher exit={getattr(res, 'exit_code', None)}\n"
              f"{getattr(res, 'stdout', '')}", flush=True)
        if getattr(res, "stderr", ""):
            print(f" stderr:\n{res.stderr}", flush=True)
        # Verify the disk actually persisted the run.
        verify = sb.exec(
            "echo '== disk tree =='; find /mnt/watchtower -maxdepth 2 | sort; "
            "echo '== state.json =='; cat /mnt/watchtower/state.json; "
            "echo '== notebook tail =='; tail -30 /mnt/watchtower/notebook.md; "
            "echo '== smoke.txt =='; cat /mnt/watchtower/smoke.txt",
            timeout_seconds=120,
        )
        print(f"--- verify exit={getattr(verify, 'exit_code', None)}\n"
              f"{getattr(verify, 'stdout', '')}", flush=True)
        if getattr(verify, "stderr", ""):
            print(f" stderr:\n{verify.stderr}", flush=True)
    finally:
        sb.stop()
        try:
            sb.delete()
        except Exception as e:
            print(f"delete note: {e}", flush=True)
        print(f"sandbox {sb.id} stopped", flush=True)
    return 0


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    mode = argv[1]
    if mode == "inspect":
        run_sandbox("wt-inspect", [
            "ls -la /mnt/watchtower",
            "find /mnt/watchtower -maxdepth 3 -type f | head -100",
            "find /mnt/watchtower -maxdepth 3 -type f -exec wc -c {} + | tail -5",
        ])
        return 0
    if mode == "cycle":
        return run_cycle()
    if mode == "shell":
        run_sandbox("wt-shell", [" ".join(argv[2:])])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
