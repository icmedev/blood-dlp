# blood-dlp — download benchmarks (blood-dlp vs yt-dlp)

Date: 2026-12-30T05:41:46Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp-rel` (release)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Protocol: 3 runs per point, median; live runs paced 2.0s apart; all timed children ran under a resource cap (capped).
- `--ignore-config` passed to both tools. Every download <= 2 MB.

## 1. Startup (`--version`, median of 5)

| Tool | Runs (ms) | Median (ms) |
|---|---:|---:|
| blood-dlp | 9.12, 9.98, 8.95, 10.59, 8.50 | **9.12** |
| yt-dlp | 1734.78, 1621.39, 1708.48, 1628.56, 1351.22 | **1628.56** |

## 2. Live YouTube direct-format downloads

URL: `https://www.youtube.com/watch?v=jNQXAC9IVRw`

### Format `-f 160` (190.7 KiB)

| Tool | Download runs (ms) | Median download (ms) | Simulate median (ms) | Startup (ms) | Extraction est. (ms) | Transfer+write est. (ms) | Throughput end-to-end | Throughput transfer | Output |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| blood-dlp | 1127.8, 938.9, 1081.5 | **1081.52** | 814.73 | 5.01 | 809.72 | 266.79 | 176.3 KiB/s | 714.8 KiB/s | 190.7 KiB sha256 989230fc78d6 |
| yt-dlp | 3434.9, 3208.2, 3651.0 | **3434.91** | 3320.81 | 1388.51 | 1932.30 | 114.10 | 55.5 KiB/s | 1671.4 KiB/s | 190.7 KiB sha256 989230fc78d6 |

- End-to-end speed ratio yt-dlp/blood-dlp: **3.18x** (blood-dlp faster).
- Extraction-only (`--simulate`) ratio yt-dlp/blood-dlp: **4.08x** (blood-dlp faster).
- Output byte-identical across tools: **yes**.

### Format `-f 251` (246.3 KiB)

| Tool | Download runs (ms) | Median download (ms) | Simulate median (ms) | Startup (ms) | Extraction est. (ms) | Transfer+write est. (ms) | Throughput end-to-end | Throughput transfer | Output |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| blood-dlp | 1050.4, 1013.6, 1024.3 | **1024.33** | 882.00 | 5.72 | 876.28 | 142.33 | 240.4 KiB/s | 1730.3 KiB/s | 246.3 KiB sha256 8e18a126899c |
| yt-dlp | 3702.6, 3806.6, 3972.7 | **3806.58** | 3559.38 | 1672.69 | 1886.69 | 247.20 | 64.7 KiB/s | 996.2 KiB/s | 246.3 KiB sha256 8e18a126899c |

- End-to-end speed ratio yt-dlp/blood-dlp: **3.72x** (blood-dlp faster).
- Extraction-only (`--simulate`) ratio yt-dlp/blood-dlp: **4.04x** (blood-dlp faster).
- Output byte-identical across tools: **yes**.

## 3. Local loopback transfer (`--load-info-json`, synthetic payload)

Serves 256.0 KiB from a 127.0.0.1 HTTP server, isolating startup + transfer from YouTube extraction. blood-dlp runs with `BLOOD_DLP_ALLOW_LOOPBACK_HTTP=1`.

| Tool | Download runs (ms) | Median download (ms) | Simulate median (ms) | Startup (ms) | Transfer+write est. (ms) | Throughput end-to-end | Output |
|---|---:|---:|---:|---:|---:|---:|---|
| blood-dlp | 9.6, 8.0, 10.6 | **9.63** | 5.55 | 4.73 | 4.08 | 26583.6 KiB/s | 256.0 KiB sha256 7b7155584ecd |
| yt-dlp | 2349.3, 2349.6, 2259.2 | **2349.28** | 2389.17 | 1554.93 | 0.00 | 109.0 KiB/s | 256.0 KiB sha256 7b7155584ecd |

- End-to-end speed ratio yt-dlp/blood-dlp: **243.95x** (blood-dlp faster).
- Output byte-identical across tools: **yes**.

## 4. Not benchmarked yet

- Live HLS/m3u8 and DASH fragmented downloads against a public CDN: not fetched to keep live traffic tiny; fragment concurrency is measured on a loopback HLS stream in tools/bench_concurrency.py and its results.
- FFmpeg merge / postprocessing download step (requested_formats video+audio): handled by FFmpegMergerPP, not timed by this script.
- Concurrent fragment downloads (`-N` / `--concurrent-fragments`): measured separately in tools/bench_concurrency.py on a loopback multi-fragment HLS stream.
- Fragment transfer throughput under YouTube CDN throttling: not measured; loopback synthetic only.

## 5. Method / caveats

- Live numbers include real YouTube network extraction latency (visionos player API + m3u8 manifest requests) and vary with network conditions; the local loopback row isolates startup + transfer.
- Startup is `--version` wall time (includes dynamic linker + runtime init); extraction is estimated as simulate_ms - startup_ms and transfer+write as download_ms - simulate_ms (each median).
- Every sample runs under a resource cap (MemoryMax=3G, CPUQuota=150%, taskset 0-1, nice 10); run the script under the same cap for the numbers to match.
- blood-dlp HttpFD sends `Range: bytes=<offset>-` on every download. googlevideo throttles non-Range GETs to ~20 KB/s: before the fix the 191 KiB format-160 download took ~9.5 s after extraction (curl without Range 9.3 s vs 0.23 s with `Range: bytes=0-`). Numbers in this report are post-fix.
