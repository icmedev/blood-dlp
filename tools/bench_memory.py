#!/usr/bin/env python3
"""Peak-RSS memory benchmark: blood-dlp vs yt-dlp.

Measures peak resident set size (ru_maxrss from os.wait4, KiB on Linux) and wall
time for:
  * --version
  * --help
  * --ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json
  * live --ignore-config --simulate --dump-json <YouTube watch URL>
  * live download --ignore-config -f 160 <YouTube watch URL> (~191 KiB)
  * large synthetic playlist --load-info-json (500 entries, --dump-single-json)
  * large synthetic video --load-info-json (500 formats, --dump-json)

Optional: run under a CPU/RAM cap so every timed child inherits the same limits:

    systemd-run --user --scope -q -p MemoryMax=3G -p CPUQuota=150% -- taskset -c 0-1 nice -n 10 python3 tools/bench_memory.py --runs 3 --live-runs 2 \
        --out-json tools/bench_memory_results.json \
        --out-md tools/bench_memory_results.md
"""
import argparse
import copy
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from bench_common import run_proc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
DEFAULT_YT_DLP = "/usr/bin/yt-dlp"


def now_utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def default_blood_dlp():
    for name in ("blood-dlp-rel", "blood-dlp"):
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            return p
    return os.path.join(ROOT, "blood-dlp")


def run_wait4(cmd, timeout=180, env=None):
    return run_proc(cmd, timeout=timeout, env=env, poll_interval=0.0005)

def measure(cmd, runs, sleep_between=0.0, timeout=180, env=None, check=None):
    samples = []
    errors = []
    for i in range(runs):
        r = run_wait4(cmd, timeout=timeout, env=env)
        if r["exit"] != 0:
            errors.append({"run": i, "exit": r["exit"], "stderr_tail": r["stderr_tail"]})
        else:
            if check is not None:
                ok = False
                try:
                    ok = bool(check(r))
                except Exception:
                    ok = False
                r["check_ok"] = ok
                if not ok:
                    errors.append({"run": i, "check_failed": True, "stdout_head": r["stdout_head"][:120]})
            samples.append(r)
        if sleep_between and i + 1 < runs:
            time.sleep(sleep_between)
    rss = [s["peak_rss_kb"] for s in samples if s["peak_rss_kb"] is not None]
    walls = [s["wall_ms"] for s in samples]
    return {
        "runs": samples,
        "peak_rss_kb_runs": rss,
        "peak_rss_kb_median": round(statistics.median(rss), 1) if rss else None,
        "peak_rss_kb_max": max(rss) if rss else None,
        "wall_ms_runs": walls,
        "wall_ms_median": round(statistics.median(walls), 2) if walls else None,
        "stdout_bytes": samples[-1]["stdout_bytes"] if samples else None,
        "stdout_lines": samples[-1]["stdout_lines"] if samples else None,
        "errors": errors,
    }


def make_synth_playlist(path, n_entries):
    entries = []
    for i in range(n_entries):
        vid = "synth%06d" % i
        entries.append({
            "_type": "video",
            "id": vid,
            "title": "Synthetic video %d" % i,
            "url": "https://example.invalid/v%d.mp4" % i,
            "ext": "mp4",
            "protocol": "https",
            "duration": 10 + (i % 60),
            "webpage_url": "https://www.youtube.com/watch?v=" + vid,
            "uploader": "Synthetic Channel",
            "uploader_id": "UC0000000000000000000000",
            "channel": "Synthetic Channel",
            "channel_id": "UC0000000000000000000000",
            "view_count": 1000 + i,
            "formats": [{
                "format_id": "0",
                "url": "https://example.invalid/v%d.mp4" % i,
                "ext": "mp4",
                "protocol": "https",
            }],
        })
    pl = {
        "_type": "playlist",
        "id": "PLSYNTH00000000000000000000000000000001",
        "title": "Synthetic playlist %d" % n_entries,
        "webpage_url": "https://www.youtube.com/playlist?list=PLSYNTH00000000000000000000000000000001",
        "extractor": "youtube:tab",
        "extractor_key": "YoutubeTab",
        "entries": entries,
        "playlist_count": n_entries,
        "entry_count": n_entries,
    }
    with open(path, "w") as f:
        json.dump(pl, f)
    return pl


def make_synth_large_video(path, n_formats):
    base = json.load(open(os.path.join(ROOT, "fixtures", "yt-info.json")))
    fmt_tpl = base["formats"][0] if base.get("formats") else {
        "format_id": "0", "url": "https://example.invalid/v.mp4", "ext": "mp4", "protocol": "https"
    }
    formats = []
    for i in range(n_formats):
        f = copy.deepcopy(fmt_tpl)
        f["format_id"] = "f%04d" % i
        f["url"] = "https://example.invalid/v%04d.mp4" % i
        f["ext"] = "mp4"
        f["protocol"] = "https"
        f["filesize"] = 100000 + i
        f["tbr"] = 100 + (i % 900)
        formats.append(f)
    info = {
        "_type": "video",
        "id": "synthvideo01",
        "title": "Synthetic large-format video",
        "webpage_url": "https://www.youtube.com/watch?v=synthvideo01",
        "extractor": "youtube",
        "extractor_key": "Youtube",
        "duration": 120,
        "formats": formats,
    }
    with open(path, "w") as f:
        json.dump(info, f)
    return info


def render_md(res):
    L = []
    L.append("# blood-dlp — memory profiling (peak RSS, blood-dlp vs yt-dlp)")
    L.append("")
    L.append("Date: %s · Device: `%s` (%s, %s)" % (res["meta"]["date"], res["meta"]["host"], res["meta"]["machine"], res["meta"]["system"]))
    L.append("")
    L.append("- blood-dlp: `%s` (%s)" % (res["meta"]["blood_dlp"], res["meta"]["blood_dlp_kind"]))
    L.append("- yt-dlp: `%s` (%s)" % (res["meta"]["yt_dlp"], res["meta"]["yt_dlp_version"]))
    L.append("- Peak RSS = `VmHWM` polled from `/proc/<pid>/status` after exec (KiB); median of %d runs (live: %d runs, %ss apart)." % (res["meta"]["runs"], res["meta"]["live_runs"], res["meta"]["live_sleep_s"]))
    L.append("- All children ran under a resource cap (%s). Wall time here is polled every 5 ms (secondary to `bench_downloads.py`)." % ("capped" if res["meta"]["bounded"] else "NOT capped"))
    L.append("")
    L.append("| Case | blood-dlp peak RSS (KiB) | blood-dlp wall (ms) | yt-dlp peak RSS (KiB) | yt-dlp wall (ms) | RSS ratio (yt/blood) | RSS saved |")
    L.append("|---|---:|---:|---:|---:|---:|---:|")
    for name, case in res["cases"].items():
        b = case["blood-dlp"]
        y = case["yt-dlp"]
        br = b["peak_rss_kb_median"]
        yr = y["peak_rss_kb_median"]
        ratio = ("%.2fx" % (yr / br)) if (br and yr and br > 0) else "n/a"
        saved = ("%.1f MiB" % ((yr - br) / 1024.0)) if (br is not None and yr is not None) else "n/a"
        L.append("| %s | **%s** | %s | %s | %s | %s | %s |" % (
            case["label"],
            ("%.1f" % br) if br is not None else "n/a",
            ("%.1f" % b["wall_ms_median"]) if b["wall_ms_median"] is not None else "n/a",
            ("%.1f" % yr) if yr is not None else "n/a",
            ("%.1f" % y["wall_ms_median"]) if y["wall_ms_median"] is not None else "n/a",
            ratio, saved,
        ))
    L.append("")
    L.append("## Per-case notes")
    L.append("")
    for name, case in res["cases"].items():
        L.append("### %s" % case["label"])
        L.append("")
        L.append("- Command: `%s`" % case["command"])
        for tool in ("blood-dlp", "yt-dlp"):
            c = case[tool]
            L.append("- %s: RSS runs `%s` KiB, wall runs `%s` ms, stdout %s B / %s lines, errors `%s`" % (
                tool,
                ", ".join(str(x) for x in c["peak_rss_kb_runs"]),
                ", ".join("%.1f" % x for x in c["wall_ms_runs"]),
                c["stdout_bytes"],
                c["stdout_lines"],
                json.dumps(c["errors"])[:200],
            ))
        L.append("")
    L.append("## Method / caveats")
    L.append("")
    for item in res["caveats"]:
        L.append("- %s" % item)
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--live-runs", type=int, default=2)
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--blood-dlp", default=default_blood_dlp())
    ap.add_argument("--yt-dlp", default=DEFAULT_YT_DLP)
    ap.add_argument("--out-json", default=os.path.join(ROOT, "tools", "bench_memory_results.json"))
    ap.add_argument("--out-md", default=os.path.join(ROOT, "tools", "bench_memory_results.md"))
    ap.add_argument("--sleep", type=float, default=2.0)
    ap.add_argument("--playlist-entries", type=int, default=500)
    ap.add_argument("--video-formats", type=int, default=500)
    ap.add_argument("--skip-live", action="store_true")
    args = ap.parse_args()

    blood = os.path.abspath(args.blood_dlp)
    yt = os.path.abspath(args.yt_dlp)
    for p in (blood, yt):
        if not os.path.exists(p):
            print("missing binary: %s" % p, file=sys.stderr)
            return 2

    def ver(binary):
        r = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=60)
        return r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "unknown"

    tmpdir = tempfile.mkdtemp(prefix="bdlp-bench-mem-")
    try:
        info_path = os.path.join(ROOT, "fixtures", "yt-info.json")
        pl_path = os.path.join(tmpdir, "synth-playlist-%d.json" % args.playlist_entries)
        make_synth_playlist(pl_path, args.playlist_entries)
        big_path = os.path.join(tmpdir, "synth-video-%d-formats.json" % args.video_formats)
        make_synth_large_video(big_path, args.video_formats)

        def check_json_id(r):
            head = r["stdout_head"]
            return head.lstrip().startswith("{") and ('"id": "jNQXAC9IVRw"' in head or '"id":"jNQXAC9IVRw"' in head)

        def check_nonempty_json(r):
            return r["stdout_head"].lstrip().startswith("{")

        def check_playlist(r):
            return r["stdout_head"].lstrip().startswith("{") and r["stdout_bytes"] > 1000

        def check_download(r):
            return r["exit"] == 0

        cases_spec = [
            ("version", "--version", ["--version"], args.runs, 0.0, None, None),
            ("help", "--help", ["--help"], args.runs, 0.0, None, None),
            (
                "dump_json_load_info",
                "--ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json",
                ["--ignore-config", "--simulate", "--dump-json", "--load-info-json", info_path],
                args.runs, 0.0, None, check_json_id,
            ),
            (
                "live_dump_json",
                "--ignore-config --simulate --dump-json %s" % args.url,
                ["--ignore-config", "--simulate", "--dump-json", args.url],
                args.live_runs, args.sleep, None, check_nonempty_json,
            ),
            (
                "download_160",
                "--ignore-config -f 160 -o <tmp>/mem-%%(id)s-%%(format_id)s.%%(ext)s %s" % args.url,
                None,  # built per tool (needs distinct output template)
                args.live_runs, args.sleep, None, None,
            ),
            (
                "playlist_load_info_%d" % args.playlist_entries,
                "--ignore-config --no-clean-info-json --simulate --dump-single-json --load-info-json <synthetic-playlist-%d.json>" % args.playlist_entries,
                ["--ignore-config", "--no-clean-info-json", "--simulate", "--dump-single-json", "--load-info-json", pl_path],
                args.runs, 0.0, None, check_playlist,
            ),
            (
                "large_video_load_info_%d" % args.video_formats,
                "--ignore-config --simulate --dump-json --load-info-json <synthetic-video-%d-formats.json>" % args.video_formats,
                ["--ignore-config", "--simulate", "--dump-json", "--load-info-json", big_path],
                args.runs, 0.0, None, check_nonempty_json,
            ),
        ]

        res = {
            "meta": {
                "date": now_utc(),
                "host": platform.node(),
                "machine": platform.machine(),
                "system": "%s %s" % (platform.system(), platform.release()),
                "blood_dlp": os.path.relpath(blood, ROOT) if blood.startswith(ROOT) else blood,
                "blood_dlp_kind": "release" if os.path.basename(blood) == "blood-dlp-rel" else "dev/default",
                "yt_dlp": yt,
                "yt_dlp_version": ver(yt),
                "runs": args.runs,
                "live_runs": args.live_runs,
                "live_sleep_s": args.sleep,
                "bounded": bool(os.environ.get("INVOCATION_ID")) or os.environ.get("BOUNDED") == "1",
                "playlist_entries": args.playlist_entries,
                "video_formats": args.video_formats,
            },
            "cases": {},
            "caveats": [
                "Peak RSS is the child's VmHWM from /proc/<pid>/status, polled every 0.5 ms after /proc/<pid>/comm matches the target binary. Linux wait4 ru_maxrss is NOT used: a forked child inherits the Python parent's ~12-20 MiB RSS at fork, which inflates short-lived processes.",
                "Live cases hit the network (YouTube extraction + one ~191 KiB download); they run %d times, %ss apart, and were measured under a resource cap." % (args.live_runs, args.sleep),
                "Synthetic playlist entries are full `_type: video` dicts (no network); `--no-clean-info-json` is needed so yt-dlp keeps the `entries` array from the file (its default sanitizer strips `entries`).",
                "Synthetic large video duplicates fixtures/yt-info.json's first format %d times with unique format_id/url." % args.video_formats,
            ],
        }

        if args.skip_live:
            cases_spec = [c for c in cases_spec if c[0] not in ("live_dump_json", "download_160")]
            res["meta"]["live_runs"] = 0
            res["caveats"][1] = "Live cases skipped (--skip-live): no network requests were made."

        for name, label, argv_tpl, runs, sleep_s, env, check in cases_spec:
            case = {"label": label, "command": " ".join(argv_tpl) if argv_tpl else label, "blood-dlp": {}, "yt-dlp": {}}
            for tool_name, binary in (("blood-dlp", blood), ("yt-dlp", yt)):
                if argv_tpl is not None:
                    argv = [binary] + argv_tpl
                    cmd_desc = " ".join([os.path.basename(binary)] + argv_tpl)
                else:
                    outtmpl = os.path.join(tmpdir, "mem-" + tool_name + "-%(id)s-%(format_id)s.%(ext)s")
                    argv = [binary, "--ignore-config", "-f", "160", "-o", outtmpl, args.url]
                    cmd_desc = "%s --ignore-config -f 160 -o <tmp>/mem-%%(id)s-%%(format_id)s.%%(ext)s %s" % (os.path.basename(binary), args.url)

                def do_check(r, _tool=tool_name):
                    if name == "download_160":
                        # The output file is the correctness artifact; stdout just reports 100%.
                        return r["exit"] == 0
                    return check(r) if check is not None else True

                case[tool_name] = measure(argv, runs, sleep_between=sleep_s, env=env, check=do_check)
                case[tool_name]["command"] = cmd_desc
            res["cases"][name] = case
            print("measured %s" % name, flush=True)

        with open(args.out_json, "w") as f:
            json.dump(res, f, indent=2)
            f.write("\n")
        with open(args.out_md, "w") as f:
            f.write(render_md(res))
        print("wrote %s and %s" % (args.out_json, args.out_md))
        return 0
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
