# blood-dlp — concurrent fragment downloads (`-N` / `--concurrent-fragments`)

Date: 2027-01-02T00:34:58Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp` (dev/default)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Stream: 16 HLS fMP4 segments x 64 KiB + 4 KiB init, 60 ms server delay per segment (sequential floor ~960 ms).
- 3 runs per point, median; all children under a resource cap (capped); peak RSS = VmHWM polled every 2 ms after exec.
- Output verified byte-identical to init || seg0 || ... || seg15 (sha256 `eb3294ae080411d8`).

| Tool | Case | -N | Governor cap | Wall median (ms) | Speedup vs N=1 | Server peak in-flight | Peak RSS (KiB) | Output OK |
|---|---|---:|---:|---:|---:|---:|---:|---|
| blood-dlp | blood-dlp -N 1 | 1 | 200% (8) | 1012.7 | 1.00x | 1 | 11508.0 | yes |
| blood-dlp | blood-dlp -N 2 | 2 | 200% (8) | 536.9 | 1.89x | 2 | 12652.0 | yes |
| blood-dlp | blood-dlp -N 4 | 4 | 200% (8) | 284.9 | 3.56x | 4 | 13568.0 | yes |
| blood-dlp | blood-dlp -N 8 | 8 | 200% (8) | 165.5 | 6.12x | 8 | 16136.0 | yes |
| blood-dlp | blood-dlp -N 8 (default governor) | 8 | default 100% (4) | 281.8 | 3.59x | 4 | 13576.0 | yes |
| yt-dlp | yt-dlp -N 1 | 1 | none | 4224.1 | 1.00x | 1 | 81228.0 | yes |
| yt-dlp | yt-dlp -N 2 | 2 | none | 3818.7 | 1.11x | 2 | 81060.0 | yes |
| yt-dlp | yt-dlp -N 4 | 4 | none | 3473.2 | 1.22x | 4 | 81200.0 | yes |
| yt-dlp | yt-dlp -N 8 | 8 | none | 3463.8 | 1.22x | 8 | 81316.0 | yes |

## Findings

- blood-dlp HLS fragment concurrency: -N 1 1012.7 ms (peak in-flight 1) -> -N 4 284.9 ms (peak 4), speedup 3.56x; -N 8 165.5 ms, speedup 6.12x.
- Default governor (100% of 4 logical CPUs = 4 workers) clamps -N 8 to ~4 in-flight: 281.8 ms (peak in-flight 4), confirming the CPU-budget cap works; raise with --max-cpu-percent to use more fragment workers.
- yt-dlp reference on the same stream: -N 1 4224.1 ms -> -N 4 3473.2 ms (speedup 1.22x), -N 8 3463.8 ms; peak RSS 79.3 MiB vs blood-dlp 13.2 MiB at -N 4.
- All blood-dlp outputs byte-identical to the expected init+segments stream (order preserved under concurrency).

## Method / notes

- Loopback HTTP with a 60 ms artificial delay per segment: measures fragment scheduling/parallelism, not YouTube CDN throughput.
- blood-dlp enforces the Limits governor: effective workers = min(N, clamp(logical_cpus * --max-cpu-percent / 100, 1, 64)). Default --max-cpu-percent 100 on 4 logical CPUs caps at 4 workers; the sweep passes --max-cpu-percent 200 to allow up to 8.
- The server is a Python ThreadingHTTPServer; per-connection threads handle the delayed segments concurrently, so peak in-flight equals what the client actually issued.
- yt-dlp is run with the same --load-info-json (protocol m3u8_native) and -N; its downloader concatenates init + fragments natively without ffmpeg.
