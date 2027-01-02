# blood-dlp — download benchmarks (blood-dlp vs yt-dlp)

Date: 2027-01-02T00:38:14Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp` (dev/default)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Protocol: 5 runs per point, median; live runs paced 2.0s apart; all timed children ran under a resource cap (capped).
- `--ignore-config` passed to both tools. Every download <= 2 MB.

## 1. Startup (`--version`, median of 5)

| Tool | Runs (ms) | Median (ms) |
|---|---:|---:|
| blood-dlp | 2.82, 3.48, 4.96, 2.81, 3.00 | **3.00** |
| yt-dlp | 1726.11, 1686.38, 1691.89, 1715.96, 1673.49 | **1691.89** |

## 2. Live YouTube direct-format downloads

URL: `https://www.youtube.com/watch?v=jNQXAC9IVRw`

## 3. Local loopback transfer (`--load-info-json`, synthetic payload)

Serves 256.0 KiB from a 127.0.0.1 HTTP server, isolating startup + transfer from YouTube extraction. blood-dlp runs with `BLOOD_DLP_ALLOW_LOOPBACK_HTTP=1`.

| Tool | Download runs (ms) | Median download (ms) | Simulate median (ms) | Startup (ms) | Transfer+write est. (ms) | Throughput end-to-end | Output |
|---|---:|---:|---:|---:|---:|---:|---|
| blood-dlp | 15.5, 15.1, 14.1, 14.4, 15.2 | **15.05** | 7.97 | 3.44 | 7.08 | 17010.0 KiB/s | 256.0 KiB sha256 7b7155584ecd |
| yt-dlp | 2499.4, 2562.1, 2493.2, 2492.6, 2473.5 | **2493.23** | 2488.36 | 1713.29 | 4.87 | 102.7 KiB/s | 256.0 KiB sha256 7b7155584ecd |

- End-to-end speed ratio yt-dlp/blood-dlp: **165.66x** (blood-dlp faster).
- Output byte-identical across tools: **yes**.

## 4. Not benchmarked yet

- Live HLS/m3u8 and DASH fragmented downloads against a public CDN: not fetched to keep live traffic tiny; fragment concurrency is measured on a loopback HLS stream by `tools/.blood/tools bench-concurrency`; see its results.
- FFmpeg merge / postprocessing download step (requested_formats video+audio): handled by FFmpegMergerPP, not timed by this script.
- Concurrent fragment downloads (`-N` / `--concurrent-fragments`): measured separately with `tools/.blood/tools bench-concurrency` on a loopback multi-fragment HLS stream.
- Fragment transfer throughput under YouTube CDN throttling: not measured; loopback synthetic only.

## 5. Method / caveats

- Live numbers include real YouTube network extraction latency (visionos player API + m3u8 manifest requests) and vary with network conditions; the local loopback row isolates startup + transfer.
- Startup is `--version` wall time (includes dynamic linker + runtime init); extraction is estimated as simulate_ms - startup_ms and transfer+write as download_ms - simulate_ms (each median).
- Every sample runs under a resource cap (MemoryMax=3G, CPUQuota=150%, taskset 0-1, nice 10); run the script under the same cap for the numbers to match.
- blood-dlp HttpFD sends `Range: bytes=<offset>-` on every download. googlevideo throttles non-Range GETs to ~20 KB/s: before the fix the 191 KiB format-160 download took ~9.5 s after extraction (curl without Range 9.3 s vs 0.23 s with `Range: bytes=0-`). Numbers in this report are post-fix.
