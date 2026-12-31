#!/usr/bin/env python3
"""Micro-benchmark for the large info-json hot paths.

Measures wall time for:
  * 500-format video --load-info-json --simulate --dump-json (clean + --no-clean-info-json)
  * 500-entry playlist --load-info-json --simulate --dump-single-json
  * fixtures/yt-info.json --load-info-json --simulate --dump-json

Each case is run N times; stdout is hashed after normalizing the timestamped
`epoch` field so repeated runs can be checked for byte-identical output.
Optionally pass `--baseline BIN` to time a second binary on the same cases and
report the speedup ratio.

    systemd-run --user --scope -q -p MemoryMax=3G -p CPUQuota=150% -- \
        taskset -c 0-1 nice -n 10 python3 tools/bench_hotpath.py --runs 5
"""
import argparse
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from bench_playlists import make_synth_large_video, make_synth_playlist  # noqa: E402

DEFAULT_BLOOD_DLP = os.path.join(ROOT, "blood-dlp")
_EPOCH_RE = re.compile(rb'"epoch": \d+')


def normalize_output(data):
    return _EPOCH_RE.sub(b'"epoch": 0', data)


def run_once(binary, args, timeout):
    t0 = time.perf_counter()
    p = subprocess.run(
        [binary] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        env=dict(os.environ, NO_COLOR="1"),
    )
    wall_ms = (time.perf_counter() - t0) * 1000.0
    return wall_ms, p.returncode, p.stdout, p.stderr


def summarize_runs(walls, errors, digests, out_bytes):
    stable = len(digests) > 0 and all(d == digests[0] for d in digests)
    return {
        "runs_ms": [round(w, 2) for w in walls],
        "median_ms": round(statistics.median(walls), 2) if walls else None,
        "min_ms": round(min(walls), 2) if walls else None,
        "max_ms": round(max(walls), 2) if walls else None,
        "stdout_bytes": out_bytes,
        "stdout_sha256": digests[0] if digests else None,
        "stable_output": stable,
        "errors": errors,
    }


def measure_case(binary, args, runs, timeout, baseline=None):
    walls = []
    errors = []
    digests = []
    out_bytes = 0
    b_walls = []
    b_errors = []
    b_digests = []
    b_out_bytes = 0
    for i in range(runs):
        binaries = [(binary, walls, errors, digests, "new")] if baseline is None else [(binary, walls, errors, digests, "new"), (baseline, b_walls, b_errors, b_digests, "base")]
        for binp, wl, er, dg, tag in binaries:
            wall_ms, rc, stdout, stderr = run_once(binp, args, timeout)
            if rc != 0:
                er.append({"run": i, "exit": rc, "stderr_tail": stderr.decode("utf-8", "replace")[-300:]})
                continue
            wl.append(wall_ms)
            if tag == "new":
                out_bytes = len(stdout)
            else:
                b_out_bytes = len(stdout)
            dg.append(hashlib.sha256(normalize_output(stdout)).hexdigest())
    result = summarize_runs(walls, errors, digests, out_bytes)
    if baseline is not None:
        result["baseline"] = summarize_runs(b_walls, b_errors, b_digests, b_out_bytes)
    return result


def render_md(results, runs, baseline_path):
    L = []
    L.append("# blood-dlp hot-path micro-benchmark")
    L.append("")
    L.append("- blood-dlp: `%s`" % results["meta"]["blood_dlp"])
    if baseline_path:
        L.append("- baseline: `%s`" % results["meta"]["baseline"])
    L.append("- Runs per case: %d (median reported); output hash ignores the `epoch` field." % runs)
    L.append("")
    head = "| Case | Runs (ms) | Median (ms) | Stdout | Output stable |"
    sep = "|---|---:|---:|---:|---|"
    if baseline_path:
        head += " Baseline median (ms) | Speedup |"
        sep += "---:|---:|"
    L.append(head)
    L.append(sep)
    for name, case in results["cases"].items():
        line = "| %s | %s | %s | %d B sha256 %s | %s |" % (
            case["label"],
            ", ".join("%.1f" % x for x in case["runs_ms"]),
            ("%.2f" % case["median_ms"]) if case["median_ms"] is not None else "n/a",
            case["stdout_bytes"],
            (case["stdout_sha256"] or "")[:12],
            "yes" if case["stable_output"] else "no",
        )
        if baseline_path:
            b = case.get("baseline", {})
            bm = b.get("median_ms")
            line += " %s | %s |" % (
                ("%.2f" % bm) if bm is not None else "n/a",
                ("%.2fx" % (bm / case["median_ms"])) if (bm is not None and case["median_ms"]) else "n/a",
            )
        L.append(line)
    L.append("")
    for name, case in results["cases"].items():
        if case["errors"]:
            L.append("- %s errors: `%s`" % (name, json.dumps(case["errors"])[:300]))
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--blood-dlp", default=DEFAULT_BLOOD_DLP)
    ap.add_argument("--baseline", default=None, help="optional second binary to compare against")
    ap.add_argument("--video-formats", type=int, default=500)
    ap.add_argument("--playlist-entries", type=int, default=500)
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--out-md", default=None)
    args = ap.parse_args()

    binary = os.path.abspath(args.blood_dlp)
    baseline = os.path.abspath(args.baseline) if args.baseline else None
    for p in [binary] + ([baseline] if baseline else []):
        if not os.path.exists(p):
            print("missing binary: %s" % p, file=sys.stderr)
            return 2

    tmpdir = tempfile.mkdtemp(prefix="bdlp-hotpath-")
    big_path = os.path.join(tmpdir, "synth-video-%d-formats.json" % args.video_formats)
    pl_path = os.path.join(tmpdir, "synth-playlist-%d.json" % args.playlist_entries)
    make_synth_large_video(big_path, args.video_formats)
    make_synth_playlist(pl_path, args.playlist_entries)
    yt_info = os.path.join(ROOT, "fixtures", "yt-info.json")

    cases = [
        ("video_formats_dump_json", "%d-format video --load-info-json --dump-json" % args.video_formats,
         ["--ignore-config", "--simulate", "--dump-json", "--load-info-json", big_path]),
        ("video_formats_dump_json_noclean", "%d-format video --no-clean-info-json --dump-json" % args.video_formats,
         ["--ignore-config", "--no-clean-info-json", "--simulate", "--dump-json", "--load-info-json", big_path]),
        ("playlist_dump_single_json", "%d-entry playlist --load-info-json --dump-single-json" % args.playlist_entries,
         ["--ignore-config", "--no-clean-info-json", "--simulate", "--load-info-json", pl_path, "--dump-single-json"]),
        ("yt_info_dump_json", "fixtures/yt-info.json --load-info-json --dump-json",
         ["--ignore-config", "--simulate", "--dump-json", "--load-info-json", yt_info]),
    ]

    results = {
        "meta": {
            "blood_dlp": os.path.relpath(binary, ROOT) if binary.startswith(ROOT) else binary,
            "baseline": (os.path.relpath(baseline, ROOT) if baseline and baseline.startswith(ROOT) else baseline) if baseline else None,
            "runs": args.runs,
            "video_formats": args.video_formats,
            "playlist_entries": args.playlist_entries,
            "video_json_bytes": os.path.getsize(big_path),
            "playlist_json_bytes": os.path.getsize(pl_path),
        },
        "cases": {},
    }
    for name, label, argv in cases:
        entry = {"label": label, "command": "blood-dlp " + " ".join(argv)}
        entry.update(measure_case(binary, argv, args.runs, args.timeout, baseline))
        results["cases"][name] = entry
        print("measured %s" % name, flush=True)

    md = render_md(results, args.runs, baseline)
    sys.stdout.write(md)
    if args.out_json:
        with open(args.out_json, "w") as f:
            json.dump(results, f, indent=2)
    if args.out_md:
        with open(args.out_md, "w") as f:
            f.write(md)
    bad = any(c["errors"] or not c["stable_output"] for c in results["cases"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
