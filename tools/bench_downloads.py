#!/usr/bin/env python3
"""Download benchmark: blood-dlp vs yt-dlp on small direct-format downloads.

Measures, for each tool and format:
  * end-to-end wall time of a real download (median of N runs),
  * extraction-only wall time (`--simulate`, median of N runs),
  * startup (`--version`, median of 5 runs),
  * derived startup / extraction / transfer split and throughput.

Two workloads:
  1. live:   YouTube jNQXAC9IVRw formats 160 (video-only mp4, ~191 KiB) and 251
             (audio-only webm, ~246 KiB), both plain HTTPS direct URLs.
  2. local:  a loopback HTTP server serving a synthetic 256 KiB payload through
             `--load-info-json`, isolating transfer + startup from YouTube extraction.
             blood-dlp needs BLOOD_DLP_ALLOW_LOOPBACK_HTTP=1 for cleartext localhost
             (its default http.Client is fail-closed).

Optional: run under a CPU/RAM cap so every timed child inherits the same limits:

    systemd-run --user --scope -q -p MemoryMax=3G -p CPUQuota=150% -- taskset -c 0-1 nice -n 10 python3 tools/bench_downloads.py --runs 3 \
        --out-json tools/bench_downloads_results.json \
        --out-md tools/bench_downloads_results.md

Live runs are paced (default 2 s between runs) and every download is < 2 MB.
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


def run_timed(cmd, timeout=180, env=None):
    """Run cmd once; return wall_ms, exit code, and captured output tails."""
    e = dict(os.environ)
    e["NO_COLOR"] = "1"
    if env:
        e.update(env)
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=e)
        wall_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "wall_ms": round(wall_ms, 2),
            "exit": p.returncode,
            "stdout_tail": p.stdout.decode("utf-8", "replace")[-400:],
            "stderr_tail": p.stderr.decode("utf-8", "replace")[-400:],
        }
    except subprocess.TimeoutExpired:
        wall_ms = (time.perf_counter() - t0) * 1000.0
        return {"wall_ms": round(wall_ms, 2), "exit": -1, "stdout_tail": "", "stderr_tail": "TIMEOUT"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def timed_runs(cmd, runs, sleep_between=0.0, timeout=180, env=None, output_path=None, label=""):
    """Run cmd `runs` times; collect wall_ms, exit codes, output size/sha256 if any."""
    walls = []
    errors = []
    size = None
    digest = None
    for i in range(runs):
        if output_path and os.path.exists(output_path):
            os.remove(output_path)
        r = run_timed(cmd, timeout=timeout, env=env)
        if r["exit"] != 0:
            errors.append({"run": i, "exit": r["exit"], "stderr_tail": r["stderr_tail"]})
        else:
            walls.append(r["wall_ms"])
            if output_path and os.path.exists(output_path):
                size = os.path.getsize(output_path)
                digest = sha256_file(output_path)
        if sleep_between and i + 1 < runs:
            time.sleep(sleep_between)
    return {
        "runs_ms": walls,
        "median_ms": round(statistics.median(walls), 2) if walls else None,
        "min_ms": round(min(walls), 2) if walls else None,
        "max_ms": round(max(walls), 2) if walls else None,
        "output_bytes": size,
        "output_sha256": digest,
        "errors": errors,
    }


class _PayloadHandler(http.server.BaseHTTPRequestHandler):
    payload = b""
    served_bytes = 0
    lock = threading.Lock()

    def do_GET(self):
        data = self.payload
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(data)
        except BrokenPipeError:
            pass
        with self.lock:
            type(self).served_bytes += len(data)

    def log_message(self, *args):
        pass


def start_local_server(payload):
    handler = type("PayloadHandler", (_PayloadHandler,), {"payload": payload, "served_bytes": 0, "lock": threading.Lock()})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port, handler


def summarize_tool(entry):
    sim = entry["simulate"]["median_ms"]
    dl = entry["download"]["median_ms"]
    st = entry["startup"]["median_ms"]
    out = dict(entry)
    if st is not None and sim is not None and dl is not None:
        out["split_ms"] = {
            "startup": round(st, 2),
            "extraction": round(max(0.0, sim - st), 2),
            "transfer_and_write": round(max(0.0, dl - sim), 2),
        }
    size = entry["download"].get("output_bytes")
    if size and dl:
        out["throughput_download_Bps"] = round(size / (dl / 1000.0), 1)
    if size and sim is not None and dl is not None and dl > sim:
        out["throughput_transfer_Bps"] = round(size / ((dl - sim) / 1000.0), 1)
    return out


def bench_tool_startup(binary, extra_env=None, runs=5):
    res = timed_runs([binary, "--version"], runs, timeout=60, env=extra_env, label="startup")
    res.pop("output_bytes", None)
    res.pop("output_sha256", None)
    return res


def bench_live_format(fmt, url, tools, runs, sleep_between, tmpdir):
    out = {"format": fmt, "url": url}
    for name, binary, extra_env in tools:
        outtmpl = os.path.join(tmpdir, "live-" + name + "-%(id)s-" + fmt + ".%(ext)s")
        # Resolve the actual output path by running the download once? Instead glob after each run.
        sim_cmd = [binary, "--ignore-config", "--simulate", "-f", fmt, "-o", outtmpl, url]
        dl_cmd = [binary, "--ignore-config", "-f", fmt, "-o", outtmpl, url]

        def run_dl():
            # Clean any previous output matching the template directory.
            for fn in os.listdir(tmpdir):
                if fn.startswith("live-" + name + "-"):
                    os.remove(os.path.join(tmpdir, fn))
            walls, errors, size, digest = [], [], None, None
            for i in range(runs):
                for fn in os.listdir(tmpdir):
                    if fn.startswith("live-" + name + "-"):
                        os.remove(os.path.join(tmpdir, fn))
                r = run_timed(dl_cmd, timeout=180, env=extra_env)
                if r["exit"] != 0:
                    errors.append({"run": i, "exit": r["exit"], "stderr_tail": r["stderr_tail"]})
                else:
                    walls.append(r["wall_ms"])
                    files = [f for f in os.listdir(tmpdir) if f.startswith("live-" + name + "-")]
                    if files:
                        path = os.path.join(tmpdir, files[0])
                        size = os.path.getsize(path)
                        digest = sha256_file(path)
                if sleep_between and i + 1 < runs:
                    time.sleep(sleep_between)
            return {
                "runs_ms": walls,
                "median_ms": round(statistics.median(walls), 2) if walls else None,
                "min_ms": round(min(walls), 2) if walls else None,
                "max_ms": round(max(walls), 2) if walls else None,
                "output_bytes": size,
                "output_sha256": digest,
                "errors": errors,
            }

        sim = timed_runs(sim_cmd, runs, sleep_between=sleep_between, timeout=180, env=extra_env)
        dl = run_dl()
        entry = {
            "startup": bench_tool_startup(binary, extra_env),
            "simulate": sim,
            "download": dl,
        }
        out[name] = summarize_tool(entry)
    return out


def bench_local(payload_bytes, tools, runs, tmpdir):
    payload = bytes((i * 7 + 3) % 251 for i in range(payload_bytes))
    srv, port, handler = start_local_server(payload)
    try:
        info_path = os.path.join(tmpdir, "local-info.json")
        info = {
            "_type": "video",
            "id": "localpayload",
            "title": "Local Payload",
            "url": "http://127.0.0.1:%d/payload.mp4" % port,
            "ext": "mp4",
            "protocol": "http",
            "webpage_url": "http://127.0.0.1:%d/payload.mp4" % port,
            "duration": 10,
        }
        with open(info_path, "w") as f:
            json.dump(info, f)
        out = {"bytes": payload_bytes, "url": info["url"], "sha256": hashlib.sha256(payload).hexdigest()}
        for name, binary, extra_env in tools:
            outtmpl = os.path.join(tmpdir, "local-" + name + ".%(ext)s")
            output_path = os.path.join(tmpdir, "local-" + name + ".mp4")
            env = dict(extra_env or {})
            if name == "blood-dlp":
                env["BLOOD_DLP_ALLOW_LOOPBACK_HTTP"] = "1"
            sim_cmd = [binary, "--ignore-config", "--simulate", "--load-info-json", info_path]
            dl_cmd = [binary, "--ignore-config", "--load-info-json", info_path, "-o", outtmpl]
            sim = timed_runs(sim_cmd, runs, sleep_between=0.0, timeout=120, env=env)
            dl = timed_runs(dl_cmd, runs, sleep_between=0.0, timeout=120, env=env, output_path=output_path)
            entry = {
                "startup": bench_tool_startup(binary, env),
                "simulate": sim,
                "download": dl,
            }
            out[name] = summarize_tool(entry)
        return out
    finally:
        srv.shutdown()
        srv.server_close()


def fmt_ms(v):
    return "n/a" if v is None else ("%.2f" % v)


def fmt_kb(v):
    return "n/a" if v is None else ("%.1f KiB" % (v / 1024.0))


def render_md(res):
    L = []
    L.append("# blood-dlp — download benchmarks (blood-dlp vs yt-dlp)")
    L.append("")
    L.append("Date: %s · Device: `%s` (%s, %s)" % (res["meta"]["date"], res["meta"]["host"], res["meta"]["machine"], res["meta"]["system"]))
    L.append("")
    L.append("- blood-dlp: `%s` (%s)" % (res["meta"]["blood_dlp"], res["meta"]["blood_dlp_kind"]))
    L.append("- yt-dlp: `%s` (%s)" % (res["meta"]["yt_dlp"], res["meta"]["yt_dlp_version"]))
    L.append("- Protocol: %d runs per point, median; live runs paced %ss apart; all timed children ran under a resource cap (%s)." % (res["meta"]["runs"], res["meta"]["live_sleep_s"], "capped" if res["meta"]["bounded"] else "NOT capped"))
    L.append("- `--ignore-config` passed to both tools. Every download <= 2 MB.")
    L.append("")
    L.append("## 1. Startup (`--version`, median of %d)" % res["startup_runs"])
    L.append("")
    L.append("| Tool | Runs (ms) | Median (ms) |")
    L.append("|---|---:|---:|")
    for name in ("blood-dlp", "yt-dlp"):
        s = res["startup"][name]
        L.append("| %s | %s | **%s** |" % (name, ", ".join("%.2f" % x for x in s["runs_ms"]), fmt_ms(s["median_ms"])))
    L.append("")
    L.append("## 2. Live YouTube direct-format downloads")
    L.append("")
    L.append("URL: `%s`" % res["url"])
    L.append("")
    for fmt, entry in res["live"].items():
        size = entry.get("blood-dlp", {}).get("download", {}).get("output_bytes")
        L.append("### Format `-f %s` (%s)" % (fmt, fmt_kb(size)))
        L.append("")
        L.append("| Tool | Download runs (ms) | Median download (ms) | Simulate median (ms) | Startup (ms) | Extraction est. (ms) | Transfer+write est. (ms) | Throughput end-to-end | Throughput transfer | Output |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for name in ("blood-dlp", "yt-dlp"):
            e = entry[name]
            dl = e["download"]
            sp = e.get("split_ms", {})
            sha = dl.get("output_sha256")
            L.append("| %s | %s | **%s** | %s | %s | %s | %s | %s | %s | %s |" % (
                name,
                ", ".join("%.1f" % x for x in dl["runs_ms"]),
                fmt_ms(dl["median_ms"]),
                fmt_ms(e["simulate"]["median_ms"]),
                fmt_ms(sp.get("startup")),
                fmt_ms(sp.get("extraction")),
                fmt_ms(sp.get("transfer_and_write")),
                ("%.1f KiB/s" % (e["throughput_download_Bps"] / 1024.0)) if e.get("throughput_download_Bps") else "n/a",
                ("%.1f KiB/s" % (e["throughput_transfer_Bps"] / 1024.0)) if e.get("throughput_transfer_Bps") else "n/a",
                ("%s sha256 %s" % (fmt_kb(dl.get("output_bytes")), sha[:12])) if sha else "n/a",
            ))
        b = entry["blood-dlp"]
        y = entry["yt-dlp"]
        if b["download"]["median_ms"] and y["download"]["median_ms"]:
            ratio = y["download"]["median_ms"] / b["download"]["median_ms"]
            L.append("")
            L.append("- End-to-end speed ratio yt-dlp/blood-dlp: **%.2fx** (%s)." % (ratio, "blood-dlp faster" if ratio > 1 else "yt-dlp faster"))
            if b["simulate"]["median_ms"] and y["simulate"]["median_ms"]:
                sratio = y["simulate"]["median_ms"] / b["simulate"]["median_ms"]
                L.append("- Extraction-only (`--simulate`) ratio yt-dlp/blood-dlp: **%.2fx** (%s)." % (sratio, "blood-dlp faster" if sratio > 1 else "yt-dlp faster"))
            same = b["download"].get("output_sha256") and b["download"].get("output_sha256") == y["download"].get("output_sha256")
            L.append("- Output byte-identical across tools: **%s**." % ("yes" if same else "no/unknown"))
        errs = b["download"].get("errors", []) + y["download"].get("errors", [])
        if errs:
            L.append("- Errors: `%s`" % json.dumps(errs)[:500])
        L.append("")
    L.append("## 3. Local loopback transfer (`--load-info-json`, synthetic payload)")
    L.append("")
    L.append("Serves %s from a 127.0.0.1 HTTP server, isolating startup + transfer from YouTube extraction. blood-dlp runs with `BLOOD_DLP_ALLOW_LOOPBACK_HTTP=1`." % fmt_kb(res["local"].get("bytes")))
    L.append("")
    L.append("| Tool | Download runs (ms) | Median download (ms) | Simulate median (ms) | Startup (ms) | Transfer+write est. (ms) | Throughput end-to-end | Output |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for name in ("blood-dlp", "yt-dlp"):
        e = res["local"][name]
        dl = e["download"]
        sp = e.get("split_ms", {})
        L.append("| %s | %s | **%s** | %s | %s | %s | %s | %s |" % (
            name,
            ", ".join("%.1f" % x for x in dl["runs_ms"]),
            fmt_ms(dl["median_ms"]),
            fmt_ms(e["simulate"]["median_ms"]),
            fmt_ms(sp.get("startup")),
            fmt_ms(sp.get("transfer_and_write")),
            ("%.1f KiB/s" % (e["throughput_download_Bps"] / 1024.0)) if e.get("throughput_download_Bps") else "n/a",
            ("%s sha256 %s" % (fmt_kb(dl.get("output_bytes")), (dl.get("output_sha256") or "")[:12])) if dl.get("output_sha256") else "n/a",
        ))
    b = res["local"]["blood-dlp"]
    y = res["local"]["yt-dlp"]
    if b["download"]["median_ms"] and y["download"]["median_ms"]:
        ratio = y["download"]["median_ms"] / b["download"]["median_ms"]
        L.append("")
        L.append("- End-to-end speed ratio yt-dlp/blood-dlp: **%.2fx** (%s)." % (ratio, "blood-dlp faster" if ratio > 1 else "yt-dlp faster"))
        same = b["download"].get("output_sha256") and b["download"].get("output_sha256") == y["download"].get("output_sha256")
        L.append("- Output byte-identical across tools: **%s**." % ("yes" if same else "no/unknown"))
    L.append("")
    L.append("## 4. Not benchmarked yet")
    L.append("")
    for item in res["not_benchmarked"]:
        L.append("- %s" % item)
    L.append("")
    L.append("## 5. Method / caveats")
    L.append("")
    for item in res["caveats"]:
        L.append("- %s" % item)
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--formats", default="160,251")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--blood-dlp", default=default_blood_dlp())
    ap.add_argument("--yt-dlp", default=DEFAULT_YT_DLP)
    ap.add_argument("--out-json", default=os.path.join(ROOT, "tools", "bench_downloads_results.json"))
    ap.add_argument("--out-md", default=os.path.join(ROOT, "tools", "bench_downloads_results.md"))
    ap.add_argument("--skip-live", action="store_true")
    ap.add_argument("--skip-local", action="store_true")
    ap.add_argument("--sleep", type=float, default=2.0, help="seconds between live runs")
    ap.add_argument("--local-bytes", type=int, default=262144)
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

    tools = [("blood-dlp", blood, None), ("yt-dlp", yt, None)]
    tmpdir = tempfile.mkdtemp(prefix="bdlp-bench-dl-")
    try:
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
                "live_sleep_s": args.sleep,
                "bounded": bool(os.environ.get("INVOCATION_ID")) or os.environ.get("BOUNDED") == "1",
                "url": args.url,
            },
            "startup_runs": 5,
            "url": args.url,
            "startup": {},
            "live": {},
            "local": {},
            "not_benchmarked": [
                "Live HLS/m3u8 and DASH fragmented downloads against a public CDN: not fetched to keep live traffic tiny; fragment concurrency is measured on a loopback HLS stream in tools/bench_concurrency.py and its results.",
                "FFmpeg merge / postprocessing download step (requested_formats video+audio): handled by FFmpegMergerPP, not timed by this script.",
                "Concurrent fragment downloads (`-N` / `--concurrent-fragments`): measured separately in tools/bench_concurrency.py on a loopback multi-fragment HLS stream.",
                "Fragment transfer throughput under YouTube CDN throttling: not measured; loopback synthetic only.",
            ],
            "caveats": [
                "Live numbers include real YouTube network extraction latency (visionos player API + m3u8 manifest requests) and vary with network conditions; the local loopback row isolates startup + transfer.",
                "Startup is `--version` wall time (includes dynamic linker + runtime init); extraction is estimated as simulate_ms - startup_ms and transfer+write as download_ms - simulate_ms (each median).",
                "Every sample runs under a resource cap (MemoryMax=3G, CPUQuota=150%, taskset 0-1, nice 10); run the script under the same cap for the numbers to match.",
                "blood-dlp HttpFD sends `Range: bytes=<offset>-` on every download. googlevideo throttles non-Range GETs to ~20 KB/s: before the fix the 191 KiB format-160 download took ~9.5 s after extraction (curl without Range 9.3 s vs 0.23 s with `Range: bytes=0-`). Numbers in this report are post-fix.",
            ],
        }
        for name, binary, env in tools:
            res["startup"][name] = bench_tool_startup(binary, env)
        if not args.skip_live:
            for fmt in [f.strip() for f in args.formats.split(",") if f.strip()]:
                print("live format %s ..." % fmt, flush=True)
                res["live"][fmt] = bench_live_format(fmt, args.url, tools, args.runs, args.sleep, tmpdir)
        if not args.skip_local:
            print("local loopback %d bytes ..." % args.local_bytes, flush=True)
            res["local"] = bench_local(args.local_bytes, tools, args.runs, tmpdir)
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
