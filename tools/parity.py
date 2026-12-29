#!/usr/bin/env python3
"""CLI parity harness for blood-dlp.

Runs each case in tools/parity_cases.json against yt-dlp and blood-dlp, normalizes
stdout/stderr/exit code, and diffs them.

Usage:
    python3 tools/parity.py                 # run all cases
    python3 tools/parity.py --only version  # run cases whose name contains "version"
    python3 tools/parity.py --list
    python3 tools/parity.py --json
"""
import argparse
import difflib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CASES = os.path.join(ROOT, "tools", "parity_cases.json")
DEFAULT_YT_DLP = "/usr/bin/yt-dlp"
DEFAULT_BLOOD_DLP = os.path.join(ROOT, "blood-dlp")


def expand_args(args):
    return [a.replace("{root}", ROOT) for a in args]


def normalize(text, flags):
    if text is None:
        return ""
    text = text.replace(ROOT, "<ROOT>")
    if "prog" in flags:
        text = re.sub(r"\b(?:yt-dlp|blood-dlp)\b", "<PROG>", text)
    if "version" in flags:
        text = re.sub(r"\b\d{4}\.\d{2}\.\d{2}(?:\.\d+)?\b", "<VERSION>", text)
    if "whitespace" in flags:
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def run_case(binary, case, timeout):
    args = expand_args(case.get("args", []))
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["NO_COLOR"] = "1"
    try:
        proc = subprocess.run(
            [binary] + args,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            env=env,
        )
        return {
            "exit": proc.returncode,
            "stdout": proc.stdout.decode("utf-8", "replace"),
            "stderr": proc.stderr.decode("utf-8", "replace"),
            "timeout": False,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "exit": None,
            "stdout": (exc.stdout or b"").decode("utf-8", "replace"),
            "stderr": (exc.stderr or b"").decode("utf-8", "replace"),
            "timeout": True,
        }
    except FileNotFoundError:
        return {"exit": None, "stdout": "", "stderr": f"binary not found: {binary}", "timeout": False}


def diff_text(label, want, got, max_lines):
    if want == got:
        return []
    lines = list(
        difflib.unified_diff(
            want.splitlines(keepends=True),
            got.splitlines(keepends=True),
            fromfile=f"yt-dlp {label}",
            tofile=f"blood-dlp {label}",
            n=2,
        )
    )
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... ({len(lines) - max_lines} more diff lines truncated)\n"]
    return lines


def main():
    ap = argparse.ArgumentParser(description="blood-dlp CLI parity harness")
    ap.add_argument("--cases", default=DEFAULT_CASES)
    ap.add_argument("--yt-dlp", default=DEFAULT_YT_DLP)
    ap.add_argument("--blood-dlp", default=DEFAULT_BLOOD_DLP)
    ap.add_argument("--only", action="append", default=[], help="run cases whose name contains this substring (repeatable)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--max-diff", type=int, default=60)
    ap.add_argument("--verbose", "-v", action="store_true")
    ns = ap.parse_args()

    with open(ns.cases, "r", encoding="utf-8") as f:
        data = json.load(f)
    cases = data["cases"] if isinstance(data, dict) else data
    if ns.only:
        cases = [c for c in cases if any(s in c["name"] for s in ns.only)]
    if ns.list:
        for c in cases:
            print(f"{c['name']}\t{' '.join(c.get('args', []))}")
        return 0
    if not cases:
        print("no parity cases matched", file=sys.stderr)
        return 2

    results = []
    passed = 0
    for case in cases:
        flags = case.get("normalize", ["prog", "version"])
        timeout = float(case.get("timeout", ns.timeout))
        want = run_case(ns.yt_dlp, case, timeout)
        got = run_case(ns.blood_dlp, case, timeout)
        diffs = []
        if want["timeout"] or got["timeout"]:
            diffs.append(f"timeout: yt-dlp={want['timeout']} blood-dlp={got['timeout']}\n")
        if want["exit"] != got["exit"]:
            diffs.append(f"exit code: yt-dlp={want['exit']} blood-dlp={got['exit']}\n")
        for stream in ("stdout", "stderr"):
            w = normalize(want[stream], flags)
            g = normalize(got[stream], flags)
            if w != g:
                diffs.extend(diff_text(stream, w, g, ns.max_diff))
        ok = len(diffs) == 0
        if ok:
            passed += 1
        results.append({"name": case["name"], "ok": ok, "diffs": "".join(diffs)})
        if ns.json:
            continue
        print(f"[{'PASS' if ok else 'FAIL'}] {case['name']}")
        if not ok:
            sys.stdout.write("".join(diffs))
        elif ns.verbose:
            print(f"       exit={got['exit']} stdout={len(got['stdout'])}B stderr={len(got['stderr'])}B")

    if ns.json:
        print(json.dumps({"passed": passed, "failed": len(results) - passed, "results": results}, indent=2))
        return 0 if passed == len(results) else 1
    print(f"\nparity: {passed}/{len(results)} passed, {len(results) - passed} failed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
