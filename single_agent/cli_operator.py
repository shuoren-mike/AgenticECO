#!/usr/bin/env python3
"""cli_operator.py — adapter for running a general-purpose CLI agent as the (vanilla) operator.

Used by the single-agent control arm: a stock CLI coding agent (e.g. `claude -p`
or `codex exec`) is ITSELF the operator — it reads the layout PNG with native
vision and invokes the registered EDA runners through its shell tool, driving
the repair loop in one invocation with no delegation, orchestration, or
preregistration.

Proxy settings are injected explicitly (Python subprocesses do not inherit
interactive shell wrappers).

run_operator(backend, prompt, run_dir, ...) -> dict with rc / final_text / stderr / wall_s / transcript path.
The VERDICT never comes from final_text — it comes from the independent signoff
artifacts and the request audit trail; final_text is the agent's self-report only.
"""
from __future__ import annotations
import json, os, subprocess, time
from pathlib import Path
from shutil import which

CONFIG = Path(__file__).with_name("backends.json")


def load_config(path=CONFIG) -> dict:
    return json.loads(Path(path).read_text())


def subscription_warnings() -> list[str]:
    w = []
    if os.environ.get("ANTHROPIC_API_KEY"):
        w.append("ANTHROPIC_API_KEY set -> claude may bill API instead of subscription.")
    if os.environ.get("OPENAI_API_KEY"):
        w.append("OPENAI_API_KEY set -> codex may bill API instead of subscription.")
    return w


def build_cmd(be: dict, prompt: str, model: str | None) -> tuple[list[str], str | None]:
    """Return (argv, stdin_text). claude takes the prompt as an arg; codex reads it from stdin ('-')."""
    kind = be["kind"]
    cmd = list(be["command"])
    mdl = model or be.get("model")
    if kind == "claude":
        cmd += ["-p", prompt]
        if mdl:
            cmd += ["--model", mdl]
        cmd += list(be.get("extra", []))
        return cmd, None
    if kind == "codex":
        if mdl:
            cmd += ["--model", mdl]
        cmd += list(be.get("extra", []))
        cmd += ["-"]
        return cmd, prompt
    raise ValueError(f"unsupported backend kind: {kind}")


def run_operator(backend: str, prompt: str, run_dir: str,
                 model: str | None = None, timeout: int = 3600,
                 cwd: str | None = None, config_path=CONFIG) -> dict:
    cfg = load_config(config_path)
    be = cfg["backends"][backend]
    run = Path(run_dir); run.mkdir(parents=True, exist_ok=True)

    if not which(be["command"][0]):
        return {"backend": backend, "rc": 127, "final_text": "",
                "stderr": f"command not found: {be['command'][0]}", "wall_s": 0.0,
                "transcript": None, "warnings": subscription_warnings()}

    argv, stdin_text = build_cmd(be, prompt, model)
    env = os.environ.copy()
    env.update(cfg.get("proxy", {}))
    env.update(be.get("env", {}))

    (run / "prompt.txt").write_text(prompt)
    (run / "argv.json").write_text(json.dumps(argv, indent=1))

    t0 = time.time()
    try:
        p = subprocess.run(argv, input=stdin_text, text=True, capture_output=True,
                           timeout=timeout, env=env, cwd=cwd or str(run), check=False)
        rc, out, err = p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired as e:
        rc, out, err = 124, (e.stdout or ""), f"timeout after {timeout}s"
    wall = round(time.time() - t0, 1)

    (run / "final_text.txt").write_text(out)
    (run / "stderr.txt").write_text(err)
    result = {"backend": backend, "rc": rc, "final_text": out.strip(), "stderr": err.strip(),
              "wall_s": wall, "transcript": str(run / "final_text.txt"),
              "warnings": subscription_warnings()}
    (run / "result.json").write_text(json.dumps({k: v for k, v in result.items()
                                                 if k != "final_text"} | {"final_len": len(out)}, indent=1))
    return result


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default=None)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--model", default=None)
    ap.add_argument("--timeout", type=int, default=3600)
    a = ap.parse_args()
    cfg = load_config()
    be = a.backend or cfg.get("default", "claude")
    for warn in subscription_warnings():
        print("WARN:", warn)
    r = run_operator(be, a.prompt, a.run_dir, model=a.model, timeout=a.timeout)
    print(json.dumps({k: v for k, v in r.items() if k != "final_text"}, indent=1))
    print("---- FINAL TEXT ----")
    print(r["final_text"][:2000])
