#!/usr/bin/env python3
"""cli_vision.py — the visual specialist as an external CLI vision agent (`codex exec -i <png>`).

Implements the context-firewall pattern of the paper: the operator never sees
pixels; this module runs a bounded vision call on one rendered-layout image and
returns only a one-line text conclusion in the narrow visual schema.

Mechanics: the image is ATTACHED natively (`-i`), not read via a file tool; the
answer is taken from `--output-last-message` (clean final text, no session
noise); the sandbox is read-only + ephemeral (the eyes must not touch disk);
reasoning effort defaults to LOW (a perception task).  An HTTP(S) proxy, if
needed, must be passed explicitly via `CODEX_VISION_PROXY` — subprocesses do
not inherit interactive shell wrappers.

vision_localize(png)       -> {"tier","col","row","text","ok"}
vision_diagnose_xdie(png)  -> {"overdriven","tier","text","ok"}
vision_layout_check(png)   -> {"decidable","text","ok"}   (real signoff view: can drive be judged?)
vision_brief(png)          -> str   (compat shim: human-readable brief only)
"""
import os, re, subprocess, tempfile

CODEX_MODEL = os.environ.get("CODEX_VISION_MODEL", "gpt-5.5")
CODEX_EFFORT = os.environ.get("CODEX_VISION_EFFORT", "low")
CODEX_TIMEOUT = int(os.environ.get("CODEX_VISION_TIMEOUT", "240"))
PROXY = os.environ.get("CODEX_VISION_PROXY", "")

PROMPT = (
    "Look at the attached image — it is your ONLY input; do not run any commands or read any files. "
    "It is a per-region AVERAGE drive-strength heatmap of a 3D-IC, drawn with matplotlib origin='lower' so "
    "the BOTTOM row is row=0 (Y index increases upward) and the LEFT column is col=0 (X index increases "
    "rightward). Colormap 'viridis': dark purple/blue = low, green = mid, BRIGHT YELLOW = highest; LIGHT "
    "GRAY = empty/near-empty bins (IGNORE gray entirely). There may be one panel per die (titled 'itop', "
    "'ibottom'). Exactly ONE small region is anomalously over-driven: the single brightest YELLOW bin "
    "across all panels. Find it by eye. Then on the LAST line, output EXACTLY:\n"
    "ANSWER: tier=<itop|ibottom> col=<int> row=<int>\n"
    "Before that, give 2 short lines: which die, and why that bin (color vs neighbors). Read the axis tick "
    "numbers to get col/row right.")

XDIE_PROMPT = (
    "Look at the attached image — it is your ONLY input; do not run any commands or read any files. "
    "It shows TWO heatmaps of the SAME die (matplotlib origin='lower', viridis: dark=low drive, bright "
    "YELLOW=high drive, GRAY=empty bins). LEFT panel = average drive-strength of ALL cells. RIGHT panel = "
    "average drive-strength of only the CROSS-DIE (die-to-die bond) DRIVERS. In a healthy 3D-IC the two "
    "panels look similar. A DEFECT is when the RIGHT (cross-die) panel is SYSTEMATICALLY BRIGHTER/more-"
    "yellow than the LEFT panel — meaning the die-to-die interface was over-buffered (wasted power, since "
    "the bond delay floor dominates). Compare the two panels. On the LAST line output EXACTLY:\n"
    "ANSWER: interface_overdriven=<yes|no> tier=itop\n"
    "Before that, 2 short lines: are the cross-die drivers brighter than ordinary cells, and by roughly "
    "how much.")


LAYOUT_PROMPT = (
    "Look at the attached image — it is your ONLY input; do not run any commands or read any files. "
    "It is a REAL routed signoff view of a 3D-IC captured from the P&R tool: two stacked dies drawn one "
    "above the other with the die-to-die bond band between them; colored geometry is routed metal; small "
    "boxes are standard cells. Describe in ONE short line what you see. Then answer this question "
    "honestly: from THIS view alone, can you determine whether the DIE-TO-DIE (cross-die bond) DRIVER "
    "cells are over-sized (too strong a drive strength)? Drive strength is an electrical/cell-master "
    "property. On the LAST line output EXACTLY:\n"
    "ANSWER: decidable=<yes|no> reason=<a few words>")


def subscription_warnings():
    if os.environ.get("OPENAI_API_KEY"):
        return ["OPENAI_API_KEY set -> codex may bill API instead of subscription."]
    return []


def _run_codex(png_path, model=CODEX_MODEL, effort=CODEX_EFFORT, timeout=CODEX_TIMEOUT, prompt=PROMPT):
    img = os.path.abspath(png_path)
    if not os.path.isfile(img):
        return "", f"image not found: {img}", 2
    with tempfile.TemporaryDirectory(prefix="cli_vision_") as td:
        last = os.path.join(td, "last.txt")
        argv = ["codex", "exec",
                "-i", img,
                "--model", model,
                "-c", f'model_reasoning_effort="{effort}"',
                "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
                "--color", "never",
                "-o", last,
                "-C", td,
                "-"]
        env = os.environ.copy()
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env[k] = PROXY
        p = subprocess.run(argv, input=prompt, text=True, capture_output=True,
                           timeout=timeout, env=env)
        out = ""
        if os.path.isfile(last):
            with open(last) as f:
                out = f.read().strip()
        if not out:                       # fall back to stdout if -o was not written
            out = (p.stdout or "").strip()
        return out, (p.stderr or "").strip(), p.returncode


def vision_localize(png_path, model=CODEX_MODEL, timeout=CODEX_TIMEOUT, retries=1):
    last = ""
    for _ in range(retries + 1):
        try:
            out, err, rc = _run_codex(png_path, model=model, timeout=timeout, prompt=PROMPT)
            if out:
                m = re.search(r"ANSWER:\s*tier=(\w+)\s+col=(\d+)\s+row=(\d+)", out)
                if m:
                    return {"tier": m.group(1), "col": int(m.group(2)), "row": int(m.group(3)),
                            "text": out, "ok": True}
                last = out                # got text but no parseable ANSWER -> retry
            else:
                last = f"[empty output rc={rc}] {err[:200]}"
        except subprocess.TimeoutExpired:
            last = f"[vision timeout after {timeout}s]"
        except Exception as e:
            last = f"[vision unavailable: {type(e).__name__}: {str(e)[:160]}]"
    return {"tier": None, "col": None, "row": None, "text": last, "ok": False}


def vision_diagnose_xdie(png_path, model=CODEX_MODEL, timeout=CODEX_TIMEOUT, retries=1):
    """3D diagnosis by a codex fan-out agent: does the cross-die (bond) interface read over-driven vs
    ordinary cells? -> {"overdriven": bool|None, "tier": str, "text": str, "ok": bool}."""
    last = ""
    for _ in range(retries + 1):
        try:
            out, err, rc = _run_codex(png_path, model=model, timeout=timeout, prompt=XDIE_PROMPT)
            if out:
                m = re.search(r"ANSWER:\s*interface_overdriven=(\w+)\s+tier=(\w+)", out)
                if m:
                    return {"overdriven": m.group(1).lower() in ("yes", "true"), "tier": m.group(2),
                            "text": out, "ok": True}
                last = out
            else:
                last = f"[empty output rc={rc}] {err[:200]}"
        except subprocess.TimeoutExpired:
            last = f"[vision timeout after {timeout}s]"
        except Exception as e:
            last = f"[vision unavailable: {type(e).__name__}: {str(e)[:160]}]"
    return {"overdriven": None, "tier": "itop", "text": last, "ok": False}


def vision_layout_check(png_path, model=CODEX_MODEL, timeout=CODEX_TIMEOUT, retries=1):
    """The eyes on the REAL signoff layout view: describe it, and say honestly whether the cross-die
    drive-strength question is decidable from this view. -> {"decidable": bool|None, "text", "ok"}."""
    last = ""
    for _ in range(retries + 1):
        try:
            out, err, rc = _run_codex(png_path, model=model, timeout=timeout, prompt=LAYOUT_PROMPT)
            if out:
                m = re.search(r"ANSWER:\s*decidable=(\w+)", out)
                if m:
                    return {"decidable": m.group(1).lower() in ("yes", "true"), "text": out, "ok": True}
                last = out
            else:
                last = f"[empty output rc={rc}] {err[:200]}"
        except subprocess.TimeoutExpired:
            last = f"[vision timeout after {timeout}s]"
        except Exception as e:
            last = f"[vision unavailable: {type(e).__name__}: {str(e)[:160]}]"
    return {"decidable": None, "text": last, "ok": False}


def vision_brief(png_path, **kw):
    r = vision_localize(png_path, **kw)
    if r["ok"]:
        return f"the over-driven defect region is on die {r['tier']} at col={r['col']}, row={r['row']}. " \
               f"(full read: {r['text'].splitlines()[0] if r['text'] else ''})"
    return r["text"] or "[vision unavailable]"


if __name__ == "__main__":
    import sys, json
    for w in subscription_warnings():
        print("WARN:", w)
    p = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else "localize"
    fn = {"xdie": vision_diagnose_xdie, "layout": vision_layout_check}.get(mode, vision_localize)
    print(json.dumps(fn(p), indent=1))
