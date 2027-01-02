# blood-dlp — concurrent fragment downloads (`-N` / `--concurrent-fragments`)

Date: 2027-01-01T23:36:42Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp` (dev/default)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Stream: 16 HLS fMP4 segments x 64 KiB + 4 KiB init, 60 ms server delay per segment (sequential floor ~960 ms).
- 3 runs per point, median; all children under a resource cap (capped); peak RSS = VmHWM polled every 2 ms after exec.
- Output verified byte-identical to init || seg0 || ... || seg15 (sha256 `eb3294ae080411d8`).

| Tool | Case | -N | Governor cap | Wall median (ms) | Speedup vs N=1 | Server peak in-flight | Peak RSS (KiB) | Output OK |
|---|---|---:|---:|---:|---:|---:|---:|---|
| blood-dlp | blood-dlp -N 1 | 1 | 200% (8) | 1035.4 | 1.00x | 1 | 13336.0 | yes |
| blood-dlp | blood-dlp -N 2 | 2 | 200% (8) | 529.5 | 1.96x | 2 | 14120.0 | yes |
| blood-dlp | blood-dlp -N 4 | 4 | 200% (8) | 281.7 | 3.68x | 4 | 15568.0 | yes |
| blood-dlp | blood-dlp -N 8 | 8 | 200% (8) | 158.9 | 6.52x | 8 | 16228.0 | yes |
| blood-dlp | blood-dlp -N 8 (default governor) | 8 | default 100% (4) | 276.2 | 3.75x | 4 | 14800.0 | yes |
| yt-dlp | yt-dlp -N 1 | 1 | none | 4272.8 | 1.00x | 1 | 81208.0 | yes |
| yt-dlp | yt-dlp -N 2 | 2 | none | 4414.6 | 0.97x | 2 | 81252.0 | yes |
| yt-dlp | yt-dlp -N 4 | 4 | none | 4413.0 | 0.97x | 4 | 81152.0 | yes |
| yt-dlp | yt-dlp -N 8 | 8 | none | 4241.6 | 1.01x | 8 | 81308.0 | yes |

## Findings

- blood-dlp HLS fragment concurrency: -N 1 1035.4 ms (peak in-flight 1) -> -N 4 281.7 ms (peak 4), speedup 3.68x; -N 8 158.9 ms, speedup 6.52x.
- Default governor (100% of 4 logical CPUs = 4 workers) clamps -N 8 to ~4 in-flight: 276.2 ms (peak in-flight 4), confirming the CPU-budget cap works; raise with --max-cpu-percent to use more fragment workers.
- yt-dlp reference on the same stream: -N 1 4272.8 ms -> -N 4 4413.0 ms (speedup 0.97x), -N 8 4241.6 ms; peak RSS 79.2 MiB vs blood-dlp 15.2 MiB at -N 4.
- All blood-dlp outputs byte-identical to the expected init+segments stream (order preserved under concurrency).

## Method / notes

- Loopback HTTP with a 60 ms artificial delay per segment: measures fragment scheduling/parallelism, not YouTube CDN throughput.
- blood-dlp enforces the Limits governor: effective workers = min(N, clamp(logical_cpus * --max-cpu-percent / 100, 1, 64)). Default --max-cpu-percent 100 on 4 logical CPUs caps at 4 workers; the sweep passes --max-cpu-percent 200 to allow up to 8.
- The server is a Python ThreadingHTTPServer; per-connection threads handle the delayed segments concurrently, so peak in-flight equals what the client actually issued.
- yt-dlp is run with the same --load-info-json (protocol m3u8_native) and -N; its downloader concatenates init + fragments natively without ffmpeg.
