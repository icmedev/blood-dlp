#!/usr/bin/env python3
"""Large-playlist / large-info-json performance: blood-dlp vs yt-dlp.

Workloads:
  1. real playlist / channel tab URL with `--flat-playlist --print %(id)s`
     (one YouTube URL, tiny request count), recording timing and RSS next to
     yt-dlp's.
  2. synthetic playlist via `--load-info-json` (N full `_type: video` entries):
       a. `--simulate --dump-single-json`  (one playlist JSON, both tools)
       b. `--simulate --dump-json`         (per-entry JSON lines; yt-dlp emits N,
                                            blood-dlp emits only the playlist)
  3. large synthetic single-video info json via `--load-info-json`
     (N formats): `--simulate --dump-json`.

Optional: run under a CPU/RAM cap so every timed child inherits the same limits:

    systemd-run --user --scope -q -p MemoryMax=3G -p CPUQuota=150% -- taskset -c 0-1 nice -n 10 python3 tools/bench_playlists.py --runs 3 --live-runs 2 \
        --out-json tools/bench_playlists_results.json \
        --out-md tools/bench_playlists_results.md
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
DEFAULT_PLAYLIST_URL = "https://www.youtube.com/@veritasium/videos"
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

def measure(cmd, runs, sleep_between=0.0, timeout=300, env=None, validate=None):
    samples = []
    errors = []
    for i in range(runs):
        r = run_wait4(cmd, timeout=timeout, env=env)
        if r["exit"] != 0:
            errors.append({"run": i, "exit": r["exit"], "stderr_tail": r["stderr_tail"]})
        else:
            if validate is not None:
                try:
                    ok = bool(validate(r))
                except Exception as exc:
                    ok = False
                    r["validate_error"] = str(exc)
                r["valid"] = ok
                if not ok:
                    errors.append({"run": i, "validate_failed": True})
            samples.append(r)
        if sleep_between and i + 1 < runs:
            time.sleep(sleep_between)
    rss = [s["peak_rss_kb"] for s in samples if s["peak_rss_kb"] is not None]
    walls = [s["wall_ms"] for s in samples]
    return {
        "runs": samples,
        "peak_rss_kb_runs": rss,
        "peak_rss_kb_median": round(statistics.median(rss), 1) if rss else None,
        "wall_ms_runs": walls,
        "wall_ms_median": round(statistics.median(walls), 2) if walls else None,
        "stdout_lines": samples[-1]["stdout_lines"] if samples else None,
        "stdout_bytes": samples[-1]["stdout_bytes"] if samples else None,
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
    L.append("# blood-dlp — large playlist / large info-json performance")
    L.append("")
    L.append("Date: %s · Device: `%s` (%s, %s)" % (res["meta"]["date"], res["meta"]["host"], res["meta"]["machine"], res["meta"]["system"]))
    L.append("")
    L.append("- blood-dlp: `%s` (%s)" % (res["meta"]["blood_dlp"], res["meta"]["blood_dlp_kind"]))
    L.append("- yt-dlp: `%s` (%s)" % (res["meta"]["yt_dlp"], res["meta"]["yt_dlp_version"]))
    L.append("- Peak RSS = `VmHWM` polled from `/proc/<pid>/status` after exec (KiB); medians over N runs; all children under a resource cap (%s)." % ("capped" if res["meta"]["bounded"] else "NOT capped"))
    L.append("")
    L.append("| Case | blood-dlp wall (ms) | blood-dlp RSS (KiB) | blood-dlp stdout | yt-dlp wall (ms) | yt-dlp RSS (KiB) | yt-dlp stdout | Notes |")
    L.append("|---|---:|---:|---|---:|---:|---|---|")
    for name, case in res["cases"].items():
        b = case["blood-dlp"]
        y = case["yt-dlp"]
        L.append("| %s | %s | %s | %s lines / %s B | %s | %s | %s lines / %s B | %s |" % (
            case["label"],
            ("%.1f" % b["wall_ms_median"]) if b["wall_ms_median"] is not None else "fail",
            ("%.1f" % b["peak_rss_kb_median"]) if b["peak_rss_kb_median"] is not None else "fail",
            b["stdout_lines"] if b["stdout_lines"] is not None else 0,
            b["stdout_bytes"] if b["stdout_bytes"] is not None else 0,
            ("%.1f" % y["wall_ms_median"]) if y["wall_ms_median"] is not None else "fail",
            ("%.1f" % y["peak_rss_kb_median"]) if y["peak_rss_kb_median"] is not None else "fail",
            y["stdout_lines"] if y["stdout_lines"] is not None else 0,
            y["stdout_bytes"] if y["stdout_bytes"] is not None else 0,
            case.get("note", ""),
        ))
    L.append("")
    L.append("## Per-case detail")
    L.append("")
    for name, case in res["cases"].items():
        L.append("### %s" % case["label"])
        L.append("")
        L.append("- blood-dlp command: `%s`" % case["blood-dlp"].get("command", ""))
        L.append("- yt-dlp command: `%s`" % case["yt-dlp"].get("command", ""))
        for tool in ("blood-dlp", "yt-dlp"):
            c = case[tool]
            err_tail = ""
            if not c["runs"] and c["errors"]:
                err_tail = "; stderr: `%s`" % (c["errors"][-1].get("stderr_tail", "").strip().replace("\n", " ")[:160])
            L.append("- %s: wall runs `%s` ms, RSS runs `%s` KiB, errors `%s`%s" % (
                tool,
                ", ".join("%.1f" % x for x in c["wall_ms_runs"]),
                ", ".join(str(x) for x in c["peak_rss_kb_runs"]),
                json.dumps(c["errors"])[:300],
                err_tail,
            ))
        L.append("")
    L.append("## Findings / gaps")
    L.append("")
    for item in res["findings"]:
        L.append("- %s" % item)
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
    ap.add_argument("--playlist-url", default=DEFAULT_PLAYLIST_URL)
    ap.add_argument("--blood-dlp", default=default_blood_dlp())
    ap.add_argument("--yt-dlp", default=DEFAULT_YT_DLP)
    ap.add_argument("--out-json", default=os.path.join(ROOT, "tools", "bench_playlists_results.json"))
    ap.add_argument("--out-md", default=os.path.join(ROOT, "tools", "bench_playlists_results.md"))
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

    tmpdir = tempfile.mkdtemp(prefix="bdlp-bench-pl-")
    try:
        pl_path = os.path.join(tmpdir, "synth-playlist-%d.json" % args.playlist_entries)
        make_synth_playlist(pl_path, args.playlist_entries)
        big_path = os.path.join(tmpdir, "synth-video-%d-formats.json" % args.video_formats)
        make_synth_large_video(big_path, args.video_formats)
        pl_size = os.path.getsize(pl_path)
        big_size = os.path.getsize(big_path)

        def val_json(r):
            return r["stdout_head"].lstrip().startswith("{")

        def val_playlist(r):
            return r["stdout_head"].lstrip().startswith("{") and r["stdout_bytes"] > 1000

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
                "bounded": bool(os.environ.get("INVOCATION_ID")) or os.environ.get("BOUNDED") == "1",
                "playlist_url": args.playlist_url,
                "playlist_entries": args.playlist_entries,
                "playlist_json_bytes": pl_size,
                "video_formats": args.video_formats,
                "video_json_bytes": big_size,
            },
            "cases": {},
            "findings": [],
            "caveats": [
                "Synthetic playlist/video info jsons are generated deterministically at runtime into a temp dir (not committed): %d entries = %d B; %d formats = %d B." % (args.playlist_entries, pl_size, args.video_formats, big_size),
                "The live playlist case uses `--flat-playlist --print %%(id)s`, which yt-dlp resolves with a handful of innertube browse requests; %d runs with %ss pacing. blood-dlp currently errors before any request." % (args.live_runs, args.sleep),
                "`--no-clean-info-json` is passed on the playlist load-info-json cases because yt-dlp's default sanitizer strips the `entries` array from the loaded file.",
                "Peak RSS is the child's VmHWM from /proc/<pid>/status polled every 0.5 ms after exec (comm matches the binary); wall time is polled every 0.5 ms.",
            ],
        }

        def add_case(name, label, note, blood_argv, yt_argv, runs, sleep_s, validate, command_desc=None):
            case = {"label": label, "note": note, "blood-dlp": {}, "yt-dlp": {}}
            for tool, binary, argv in (("blood-dlp", blood, blood_argv), ("yt-dlp", yt, yt_argv)):
                full = [binary] + argv
                m = measure(full, runs, sleep_between=sleep_s, validate=validate)
                m["command"] = command_desc or (" ".join([os.path.basename(binary)] + argv))
                case[tool] = m
            res["cases"][name] = case
            print("measured %s" % name, flush=True)

        if not args.skip_live:
            live_args = ["--ignore-config", "--flat-playlist", "--print", "%(id)s", args.playlist_url]
            add_case(
                "real_playlist_flat",
                "Live playlist/channel tab `--flat-playlist` (%s)" % args.playlist_url,
                "blood-dlp: extractor YoutubeTab not implemented (functional gap)",
                live_args, live_args, args.live_runs, args.sleep,
                lambda r: r["stdout_lines"] > 0,
            )

        pl_args = ["--ignore-config", "--no-clean-info-json", "--simulate", "--load-info-json", pl_path]
        add_case(
            "synth_playlist_dump_single_%d" % args.playlist_entries,
            "Synthetic %d-entry playlist --load-info-json --dump-single-json" % args.playlist_entries,
            "apples-to-apples: one playlist JSON out of both tools",
            pl_args + ["--dump-single-json"], pl_args + ["--dump-single-json"],
            args.runs, 0.0, val_playlist,
        )
        add_case(
            "synth_playlist_dump_json_%d" % args.playlist_entries,
            "Synthetic %d-entry playlist --load-info-json --dump-json" % args.playlist_entries,
            "yt-dlp emits one JSON per entry; blood-dlp emits only the playlist JSON (gap)",
            pl_args + ["--dump-json"], pl_args + ["--dump-json"],
            args.runs, 0.0, val_json,
        )
        big_args = ["--ignore-config", "--simulate", "--dump-json", "--load-info-json", big_path]
        add_case(
            "large_video_load_info_%d" % args.video_formats,
            "Large %d-format video --load-info-json --dump-json" % args.video_formats,
            "parse/select/serialize %d-format info json (%d B)" % (args.video_formats, big_size),
            big_args, big_args,
            args.runs, 0.0, val_json,
        )

        # Derive findings from the measurements.
        live = res["cases"].get("real_playlist_flat")
        if live is not None:
            b = live["blood-dlp"]
            y = live["yt-dlp"]
            if b["wall_ms_median"] is None:
                res["findings"].append(
                    "Live playlist `--flat-playlist`: blood-dlp FAILED (`%s`) with 0 entries; yt-dlp returned %s entries in %.0f ms at %.1f MiB peak RSS. This is a functional gap (YoutubeTabIE.extract is a stub with no entries and main.blood's process_one_url does not dispatch YoutubeTab), not a speed win."
                    % ((b["errors"][0]["stderr_tail"].strip().splitlines()[-1] if b["errors"] else "error")[:120], y["stdout_lines"], y["wall_ms_median"] or 0, (y["peak_rss_kb_median"] or 0) / 1024.0)
                )
        for cname in list(res["cases"].keys()):
            if cname.startswith("synth_playlist_dump_json"):
                b = res["cases"][cname]["blood-dlp"]
                y = res["cases"][cname]["yt-dlp"]
                res["findings"].append(
                    "Synthetic playlist `--dump-json`: yt-dlp emitted %s entry JSON lines; blood-dlp emitted %s line(s) — main.blood emits outputs only for the top-level result, not per playlist entry (gap)."
                    % (y["stdout_lines"], b["stdout_lines"])
                )
        single = res["cases"].get("synth_playlist_dump_single_%d" % args.playlist_entries)
        if single is not None:
            b = single["blood-dlp"]
            y = single["yt-dlp"]
            if b["wall_ms_median"] and y["wall_ms_median"]:
                res["findings"].append(
                    "Synthetic %d-entry playlist `--dump-single-json`: blood-dlp %.1f ms / %.1f MiB vs yt-dlp %.1f ms / %.1f MiB (wall %.1fx, RSS %.1fx)."
                    % (args.playlist_entries, b["wall_ms_median"], (b["peak_rss_kb_median"] or 0) / 1024.0,
                       y["wall_ms_median"], (y["peak_rss_kb_median"] or 0) / 1024.0,
                       y["wall_ms_median"] / b["wall_ms_median"],
                       (y["peak_rss_kb_median"] or 1) / (b["peak_rss_kb_median"] or 1))
                )
        bigc = res["cases"].get("large_video_load_info_%d" % args.video_formats)
        if bigc is not None:
            b = bigc["blood-dlp"]
            y = bigc["yt-dlp"]
            if b["wall_ms_median"] and y["wall_ms_median"]:
                res["findings"].append(
                    "Large %d-format video `--load-info-json --dump-json`: blood-dlp %.1f ms / %.1f MiB vs yt-dlp %.1f ms / %.1f MiB (wall %.1fx, RSS %.1fx)."
                    % (args.video_formats, b["wall_ms_median"], (b["peak_rss_kb_median"] or 0) / 1024.0,
                       y["wall_ms_median"], (y["peak_rss_kb_median"] or 0) / 1024.0,
                       y["wall_ms_median"] / b["wall_ms_median"],
                       (y["peak_rss_kb_median"] or 1) / (b["peak_rss_kb_median"] or 1))
                )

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
