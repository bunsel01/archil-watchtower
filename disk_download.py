#!/usr/bin/env python3
"""Download one file from the watchtower disk to a local path.

Usage: disk_download.py <remote-path-on-disk> <local-path>
Auth: ARCHIL_API_KEY in the environment; disk via ARCHIL_DISK_ID.
"""
import os
import sys

os.environ.pop("NO_PROXY", None)
os.environ.pop("no_proxy", None)
import httpx

_orig = httpx.AsyncClient.__init__


def _h(self, *a, **k):
    k["http2"] = False
    return _orig(self, *a, **k)


httpx.AsyncClient.__init__ = _h
import archil

key = os.environ.get("ARCHIL_API_KEY")
if not key:
    raise SystemExit("ARCHIL_API_KEY is not set in the environment")
archil.configure(api_key=key, region="aws-us-east-1")
remote, local = sys.argv[1], sys.argv[2]
sb = archil.create_sandbox(
    name="wt-dl-" + os.path.basename(local).replace(".", "-")[:20],
    vcpu_count=1, mem_size_mib=512, base_image="python:3.13",
    mounts=[archil.SandboxMountSpec(
        disk=os.environ.get("ARCHIL_DISK_ID", "dsk-0000000000275a30"),
        path="/mnt/watchtower")],
    max_ttl_seconds=600, idle_ttl_seconds=120, on_timeout="delete",
)
try:
    sb.files.download_file(remote, local)
    print("downloaded", remote, "->", local)
finally:
    sb.stop()
    try:
        sb.delete()
    except Exception:
        pass
