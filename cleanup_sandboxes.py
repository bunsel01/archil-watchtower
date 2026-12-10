#!/usr/bin/env python3
"""One-off cleanup: delete stopped wt-* sandboxes (name reuse requires it).

Auth: ARCHIL_API_KEY in the environment.
"""
import os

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
for s in archil.list_sandboxes():
    print(s.id, s.name, s.status)
    if s.name.startswith("wt-") and str(s.status) != "running":
        try:
            s.delete()
            print("  deleted")
        except Exception as e:
            print("  delete failed:", e)
