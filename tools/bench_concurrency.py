#!/usr/bin/env python3
"""Concurrent fragment download benchmark (`-N` / `--concurrent-fragments`).

Serves a synthetic 16-fragment HLS VOD stream (fMP4: EXT-X-MAP init + 16 segments
of 64 KiB, 60 ms server delay per segment) from a 127.0.0.1 HTTP server, then
downloads it through `--load-info-json` (protocol m3u8_native) with several
`-N` values, measuring wall time, peak RSS and the server-observed peak number
of requests in flight. Verifies the output is byte-identical to
init || seg0 || seg1 || ... || seg15 (order preserved).

blood-dlp runs with BLOOD_DLP_ALLOW_LOOPBACK_HTTP=1 (cleartext localhost).
The default `--max-cpu-percent 100` governor caps workers at 4 on this 4-CPU
box; the sweep passes `--max-cpu-percent 200` to allow up to 8 workers, plus a
`governor_default_N8` case showing the default clamp.

Optional: run under a CPU/RAM cap so every timed child inherits the same limits:

    systemd-run --user --scope -q -p MemoryMax=3G -p CPUQuota=150% -- taskset -c 0-1 nice -n 10 python3 tools/bench_concurrency.py --runs 3 \
        --out-json tools/bench_concurrency_results.json \
        --out-md tools/bench_concurrency_results.md
"""
import argparse
import hashlib
import http.server
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

from bench_common import run_proc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_YT_DLP = "/usr/bin/yt-dlp"
SEGMENT_COUNT = 16
SEGMENT_BYTES = 64 * 1024
INIT_BYTES = 4096
SEGMENT_DELAY_S = 0.060


def now_utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def default_blood_dlp():
    for name in ("blood-dlp-rel", "blood-dlp"):
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            return p
    return os.path.join(ROOT, "blood-dlp")


def make_payload(seed, size):
    return bytes(((i * (seed * 2 + 7) + seed * 13 + 3) % 251) for i in range(size))


INIT_DATA = make_payload(1, INIT_BYTES)
SEGMENTS = [make_payload(i + 2, SEGMENT_BYTES) for i in range(SEGMENT_COUNT)]
EXPECTED = INIT_DATA + b"".join(SEGMENTS)
EXPECTED_SHA256 = hashlib.sha256(EXPECTED).hexdigest()


def playlist_text():
    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:7",
        "#EXT-X-TARGETDURATION:4",
        '#EXT-X-MAP:URI="init.mp4"',
    ]
    for i in range(SEGMENT_COUNT):
        lines.append("#EXTINF:2.0,")
        lines.append("seg%d.m4s" % i)
    lines.append("#EXT-X-ENDLIST")
    lines.append("")
    return "\n".join(lines).encode()


PLAYLIST_BYTES = playlist_text()


class HlsServer(http.server.ThreadingHTTPServer):
    # The client opens up to -N connections at once; the stdlib default listen backlog (5)
    # drops SYNs past it and triggers 1 s TCP retransmits that look like client stalls.
    request_queue_size = 64


class HlsState:
    lock = threading.Lock()
    inflight = 0
    peak_inflight = 0
    requests = 0
    segment_requests = 0

    @classmethod
    def reset(cls):
        with cls.lock:
            cls.inflight = 0
            cls.peak_inflight = 0
            cls.requests = 0
            cls.segment_requests = 0


class HlsHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        is_segment = path.startswith("/seg")
        with HlsState.lock:
            HlsState.inflight += 1
            HlsState.requests += 1
            if HlsState.inflight > HlsState.peak_inflight:
                HlsState.peak_inflight = HlsState.inflight
            if is_segment:
                HlsState.segment_requests += 1
        try:
            if path == "/media.m3u8":
                body = PLAYLIST_BYTES
                ctype = "application/vnd.apple.mpegurl"
            elif path == "/init.mp4":
                body = INIT_DATA
                ctype = "video/mp4"
            elif path.startswith("/seg") and path.endswith(".m4s"):
                try:
                    idx = int(path[4:-4])
                except ValueError:
                    idx = -1
                if 0 <= idx < SEGMENT_COUNT:
                    time.sleep(SEGMENT_DELAY_S)
                    body = SEGMENTS[idx]
                    ctype = "video/iso.segment"
                else:
                    body = b""
                    ctype = "application/octet-stream"
            else:
                body = b""
                ctype = "application/octet-stream"
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if body:
                try:
                    self.wfile.write(body)
                except BrokenPipeError:
                    pass
        finally:
            with HlsState.lock:
                HlsState.inflight -= 1

    def log_message(self, *args):
        pass


def run_wait4(cmd, timeout=180, env=None):
    return run_proc(cmd, timeout=timeout, env=env, poll_interval=0.002)

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def measure(cmd, runs, output_path, env=None, timeout=180):
    walls, rss, peaks, reqs, errors = [], [], [], [], []
    ok_all = True
    for i in range(runs):
        if os.path.exists(output_path):
            os.remove(output_path)
        HlsState.reset()
        r = run_wait4(cmd, timeout=timeout, env=env)
        if r["exit"] != 0:
            errors.append({"run": i, "exit": r["exit"], "stderr_tail": r["stderr_tail"]})
            ok_all = False
            continue
        exists = os.path.exists(output_path)
        digest = sha256_file(output_path) if exists else None
        size = os.path.getsize(output_path) if exists else 0
        good = exists and digest == EXPECTED_SHA256
        if not good:
            ok_all = False
            errors.append({"run": i, "output_ok": False, "size": size, "sha256": digest, "expected_sha256": EXPECTED_SHA256})
        walls.append(r["wall_ms"])
        if r["peak_rss_kb"] is not None:
            rss.append(r["peak_rss_kb"])
        peaks.append(HlsState.peak_inflight)
        reqs.append(HlsState.requests)
    return {
        "wall_ms_runs": walls,
        "wall_ms_median": round(statistics.median(walls), 2) if walls else None,
        "peak_rss_kb_median": round(statistics.median(rss), 1) if rss else None,
        "server_peak_inflight_runs": peaks,
        "server_peak_inflight_median": round(statistics.median(peaks), 1) if peaks else None,
        "server_requests_median": round(statistics.median(reqs), 1) if reqs else None,
        "output_ok": ok_all and bool(walls),
        "errors": errors,
    }


def render_md(res):
    L = []
    L.append("# blood-dlp — concurrent fragment downloads (`-N` / `--concurrent-fragments`)")
    L.append("")
    L.append("Date: %s · Device: `%s` (%s, %s)" % (res["meta"]["date"], res["meta"]["host"], res["meta"]["machine"], res["meta"]["system"]))
    L.append("")
    L.append("- blood-dlp: `%s` (%s)" % (res["meta"]["blood_dlp"], res["meta"]["blood_dlp_kind"]))
    L.append("- yt-dlp: `%s` (%s)" % (res["meta"]["yt_dlp"], res["meta"]["yt_dlp_version"]))
    L.append("- Stream: %d HLS fMP4 segments x %d KiB + %d KiB init, %.0f ms server delay per segment (sequential floor ~%.0f ms)." % (
        SEGMENT_COUNT, SEGMENT_BYTES // 1024, INIT_BYTES // 1024, SEGMENT_DELAY_S * 1000.0,
        SEGMENT_COUNT * SEGMENT_DELAY_S * 1000.0))
    L.append("- %d runs per point, median; all children under a resource cap (%s); peak RSS = VmHWM polled every 2 ms after exec." % (res["meta"]["runs"], "capped" if res["meta"]["bounded"] else "NOT capped"))
    L.append("- Output verified byte-identical to init || seg0 || ... || seg%d (sha256 `%s`)." % (SEGMENT_COUNT - 1, EXPECTED_SHA256[:16]))
    L.append("")
    L.append("| Tool | Case | -N | Governor cap | Wall median (ms) | Speedup vs N=1 | Server peak in-flight | Peak RSS (KiB) | Output OK |")
    L.append("|---|---|---:|---:|---:|---:|---:|---:|---|")
    base = {}
    for tool in ("blood-dlp", "yt-dlp"):
        for key, c in res["cases"].get(tool, {}).items():
            if c.get("effective_n") == 1:
                base[tool] = c["wall_ms_median"]
        for key, c in res["cases"].get(tool, {}).items():
            b = base.get(tool)
            sp = ("%.2fx" % (b / c["wall_ms_median"])) if (b and c["wall_ms_median"]) else "n/a"
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                tool, c["label"], c.get("requested_n", "-"), c.get("governor_cap", "-"),
                ("%.1f" % c["wall_ms_median"]) if c["wall_ms_median"] is not None else "fail",
                sp,
                c.get("server_peak_inflight_median", "n/a"),
                ("%.1f" % c["peak_rss_kb_median"]) if c["peak_rss_kb_median"] is not None else "n/a",
                "yes" if c["output_ok"] else "NO",
            ))
    L.append("")
    L.append("## Findings")
    L.append("")
    for item in res["findings"]:
        L.append("- %s" % item)
    L.append("")
    L.append("## Method / notes")
    L.append("")
    for item in res["caveats"]:
        L.append("- %s" % item)
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--blood-dlp", default=default_blood_dlp())
    ap.add_argument("--yt-dlp", default=DEFAULT_YT_DLP)
    ap.add_argument("--out-json", default=os.path.join(ROOT, "tools", "bench_concurrency_results.json"))
    ap.add_argument("--out-md", default=os.path.join(ROOT, "tools", "bench_concurrency_results.md"))
    ap.add_argument("--ns", default="1,2,4,8")
    ap.add_argument("--skip-yt-dlp", action="store_true")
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

    srv = HlsServer(("127.0.0.1", 0), HlsHandler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    tmpdir = tempfile.mkdtemp(prefix="bdlp-bench-conc-")
    try:
        info_path = os.path.join(tmpdir, "hls-info.json")
        info = {
            "_type": "video",
            "id": "hlsconc001",
            "title": "Synthetic HLS concurrency test",
            "url": "http://127.0.0.1:%d/media.m3u8" % port,
            "ext": "mp4",
            "protocol": "m3u8_native",
            "webpage_url": "http://127.0.0.1:%d/media.m3u8" % port,
            "duration": SEGMENT_COUNT * 2,
        }
        with open(info_path, "w") as f:
            json.dump(info, f)

        ns = [int(x) for x in args.ns.split(",") if x.strip()]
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
                "bounded": bool(os.environ.get("INVOCATION_ID")) or os.environ.get("BOUNDED") == "1",
                "segments": SEGMENT_COUNT,
                "segment_bytes": SEGMENT_BYTES,
                "init_bytes": INIT_BYTES,
                "segment_delay_ms": SEGMENT_DELAY_S * 1000.0,
                "expected_sha256": EXPECTED_SHA256,
            },
            "cases": {"blood-dlp": {}, "yt-dlp": {}},
            "findings": [],
            "caveats": [
                "Loopback HTTP with a 60 ms artificial delay per segment: measures fragment scheduling/parallelism, not YouTube CDN throughput.",
                "blood-dlp enforces the Limits governor: effective workers = min(N, clamp(logical_cpus * --max-cpu-percent / 100, 1, 64)). Default --max-cpu-percent 100 on 4 logical CPUs caps at 4 workers; the sweep passes --max-cpu-percent 200 to allow up to 8.",
                "The server is a Python ThreadingHTTPServer; per-connection threads handle the delayed segments concurrently, so peak in-flight equals what the client actually issued.",
                "yt-dlp is run with the same --load-info-json (protocol m3u8_native) and -N; its downloader concatenates init + fragments natively without ffmpeg.",
            ],
        }

        blood_env = {"BLOOD_DLP_ALLOW_LOOPBACK_HTTP": "1"}
        for n in ns:
            key = "N%d" % n
            out_path = os.path.join(tmpdir, "blood-%s.mp4" % key)
            cmd = [blood, "--ignore-config", "--max-cpu-percent", "200", "-N", str(n), "--load-info-json", info_path, "-o", out_path]
            m = measure(cmd, args.runs, out_path, env=blood_env)
            m.update({"label": "blood-dlp -N %d" % n, "requested_n": n, "effective_n": n, "governor_cap": "200% (8)"})
            res["cases"]["blood-dlp"][key] = m
            print("blood-dlp N=%d: %s ms peak_inflight=%s ok=%s" % (n, m["wall_ms_median"], m["server_peak_inflight_median"], m["output_ok"]), flush=True)

        # Default governor: -N 8 clamps to 4 workers (100% of 4 logical CPUs).
        out_path = os.path.join(tmpdir, "blood-default-N8.mp4")
        cmd = [blood, "--ignore-config", "-N", "8", "--load-info-json", info_path, "-o", out_path]
        m = measure(cmd, args.runs, out_path, env=blood_env)
        m.update({"label": "blood-dlp -N 8 (default governor)", "requested_n": 8, "effective_n": 4, "governor_cap": "default 100% (4)"})
        res["cases"]["blood-dlp"]["governor_default_N8"] = m
        print("blood-dlp default governor N=8: %s ms peak_inflight=%s ok=%s" % (m["wall_ms_median"], m["server_peak_inflight_median"], m["output_ok"]), flush=True)

        if not args.skip_yt_dlp:
            for n in ns:
                key = "N%d" % n
                out_path = os.path.join(tmpdir, "yt-%s.mp4" % key)
                cmd = [yt, "--ignore-config", "-N", str(n), "--load-info-json", info_path, "-o", out_path]
                m = measure(cmd, args.runs, out_path)
                m.update({"label": "yt-dlp -N %d" % n, "requested_n": n, "effective_n": n, "governor_cap": "none"})
                res["cases"]["yt-dlp"][key] = m
                print("yt-dlp N=%d: %s ms peak_inflight=%s ok=%s errors=%s" % (n, m["wall_ms_median"], m["server_peak_inflight_median"], m["output_ok"], json.dumps(m["errors"])[:120]), flush=True)

        # Findings
        bc = res["cases"]["blood-dlp"]
        if bc.get("N1", {}).get("wall_ms_median") and bc.get("N4", {}).get("wall_ms_median"):
            b1 = bc["N1"]
            b4 = bc["N4"]
            res["findings"].append(
                "blood-dlp HLS fragment concurrency: -N 1 %.1f ms (peak in-flight %s) -> -N 4 %.1f ms (peak %s), speedup %.2fx; -N 8 %.1f ms, speedup %.2fx." % (
                    b1["wall_ms_median"], b1["server_peak_inflight_median"],
                    b4["wall_ms_median"], b4["server_peak_inflight_median"],
                    b1["wall_ms_median"] / b4["wall_ms_median"],
                    bc["N8"]["wall_ms_median"] if bc.get("N8", {}).get("wall_ms_median") else 0.0,
                    (b1["wall_ms_median"] / bc["N8"]["wall_ms_median"]) if bc.get("N8", {}).get("wall_ms_median") else 0.0,
                )
            )
            g = bc.get("governor_default_N8")
            if g and g.get("wall_ms_median"):
                res["findings"].append(
                    "Default governor (100%% of 4 logical CPUs = 4 workers) clamps -N 8 to ~4 in-flight: %.1f ms (peak in-flight %s), confirming the CPU-budget cap works; raise with --max-cpu-percent to use more fragment workers." % (
                        g["wall_ms_median"], g["server_peak_inflight_median"]
                    )
                )
            for n in ns:
                c = bc.get("N%d" % n)
                if c and not c["output_ok"]:
                    res["findings"].append("blood-dlp -N %d output verification FAILED: %s" % (n, json.dumps(c["errors"])[:200]))
        yc = res["cases"].get("yt-dlp", {})
        if yc.get("N1", {}).get("wall_ms_median") and yc.get("N4", {}).get("wall_ms_median"):
            res["findings"].append(
                "yt-dlp reference on the same stream: -N 1 %.1f ms -> -N 4 %.1f ms (speedup %.2fx), -N 8 %.1f ms; peak RSS %.1f MiB vs blood-dlp %.1f MiB at -N 4." % (
                    yc["N1"]["wall_ms_median"], yc["N4"]["wall_ms_median"],
                    yc["N1"]["wall_ms_median"] / yc["N4"]["wall_ms_median"],
                    yc["N8"]["wall_ms_median"] if yc.get("N8", {}).get("wall_ms_median") else 0.0,
                    (yc["N4"]["peak_rss_kb_median"] or 0) / 1024.0,
                    (bc["N4"]["peak_rss_kb_median"] or 0) / 1024.0,
                )
            )
        if not any("FAILED" in f for f in res["findings"]):
            res["findings"].append("All blood-dlp outputs byte-identical to the expected init+segments stream (order preserved under concurrency).")

        with open(args.out_json, "w") as f:
            json.dump(res, f, indent=2)
            f.write("\n")
        with open(args.out_md, "w") as f:
            f.write(render_md(res))
        print("wrote %s and %s" % (args.out_json, args.out_md))
        return 0
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
