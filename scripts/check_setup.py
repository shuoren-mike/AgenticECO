#!/usr/bin/env python3
"""Preflight: is this clone able to run the offline loop / the real engine?"""
from __future__ import annotations
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ok = True

def check(label: str, good: bool, hint: str = "") -> None:
    global ok
    print(f"[{'ok' if good else '!!'}] {label}" + ("" if good else f"  -> {hint}"))
    ok = ok and good

check("python >= 3.10", sys.version_info >= (3, 10))
sys.path.insert(0, str(ROOT))
try:
    import agenticeco  # noqa: F401
    check("agenticeco imports", True)
except Exception as e:  # pragma: no cover
    check("agenticeco imports", False, str(e))

tw = ROOT / "third_party" / "TaiWei"
check("engine submodule present", (tw / ".git").exists() or any(tw.iterdir()) if tw.exists() else False,
      "git submodule update --init third_party/TaiWei")
check("openroad on PATH or in engine tree",
      shutil.which("openroad") is not None or bool(list(tw.glob("**/bin/openroad"))) if tw.exists() else False,
      "build the engine per third_party/README.md (offline smoke works without it)")
r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests")],
                   capture_output=True, text=True)
check("unit tests pass", r.returncode == 0, r.stderr.strip().splitlines()[-1] if r.stderr else "")
sys.exit(0 if ok else 1)
