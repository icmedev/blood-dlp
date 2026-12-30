# blood-dlp — concurrent fragment downloads (`-N` / `--concurrent-fragments`)

Date: 2026-12-30T05:50:10Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp-rel` (release)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Stream: 16 HLS fMP4 segments x 64 KiB + 4 KiB init, 60 ms server delay per segment (sequential floor ~960 ms).
- 5 runs per point, median; all children under a resource cap (capped); peak RSS = VmHWM polled every 2 ms after exec.
- Output verified byte-identical to init || seg0 || ... || seg15 (sha256 `eb3294ae080411d8`).

| Tool | Case | -N | Governor cap | Wall median (ms) | Speedup vs N=1 | Server peak in-flight | Peak RSS (KiB) | Output OK |
|---|---|---:|---:|---:|---:|---:|---:|---|
| blood-dlp | blood-dlp -N 1 | 1 | 200% (8) | 993.8 | 1.00x | 1 | 7704.0 | yes |
| blood-dlp | blood-dlp -N 2 | 2 | 200% (8) | 510.1 | 1.95x | 2 | 8328.0 | yes |
| blood-dlp | blood-dlp -N 4 | 4 | 200% (8) | 270.1 | 3.68x | 4 | 8892.0 | yes |
| blood-dlp | blood-dlp -N 8 | 8 | 200% (8) | 1141.5 | 0.87x | 8 | 9388.0 | yes |
| blood-dlp | blood-dlp -N 8 (default governor) | 8 | default 50% (2) | 510.5 | 1.95x | 2 | 8288.0 | yes |
| yt-dlp | yt-dlp -N 1 | 1 | none | 4873.3 | 1.00x | 1 | 81216.0 | yes |
| yt-dlp | yt-dlp -N 2 | 2 | none | 4796.9 | 1.02x | 2 | 81152.0 | yes |
| yt-dlp | yt-dlp -N 4 | 4 | none | 3832.5 | 1.27x | 4 | 81336.0 | yes |
| yt-dlp | yt-dlp -N 8 | 8 | none | 2584.3 | 1.89x | 8 | 81232.0 | yes |

## Findings

- blood-dlp HLS fragment concurrency: -N 1 993.8 ms (peak in-flight 1) -> -N 4 270.1 ms (peak 4), speedup 3.68x; -N 8 1141.5 ms, speedup 0.87x.
- Default governor (50% of 4 logical CPUs = 2 workers) clamps -N 8 to ~2 in-flight: 510.5 ms (peak in-flight 2), confirming the CPU-budget cap works; raise with --max-cpu-percent to use more fragment workers.
- yt-dlp reference on the same stream: -N 1 4873.3 ms -> -N 4 3832.5 ms (speedup 1.27x), -N 8 2584.3 ms; peak RSS 79.4 MiB vs blood-dlp 8.7 MiB at -N 4.
- All blood-dlp outputs byte-identical to the expected init+segments stream (order preserved under concurrency).

## Method / notes

- Loopback HTTP with a 60 ms artificial delay per segment: measures fragment scheduling/parallelism, not YouTube CDN throughput.
- blood-dlp enforces the Limits governor: effective workers = min(N, clamp(logical_cpus * --max-cpu-percent / 100, 1, 64)). Default --max-cpu-percent 50 on 4 logical CPUs caps at 2 workers; the sweep passes --max-cpu-percent 200 to allow up to 8.
- The server is a Python ThreadingHTTPServer; per-connection threads handle the delayed segments concurrently, so peak in-flight equals what the client actually issued.
- yt-dlp is run with the same --load-info-json (protocol m3u8_native) and -N; its downloader concatenates init + fragments natively without ffmpeg.
