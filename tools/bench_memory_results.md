# blood-dlp — memory profiling (peak RSS, blood-dlp vs yt-dlp)

Date: 2027-01-02T00:37:11Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp` (dev/default)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Peak RSS = `VmHWM` polled from `/proc/<pid>/status` after exec (KiB); median of 3 runs (live: 0 runs, 2.0s apart).
- All children ran under a resource cap (capped). Wall time here is polled every 5 ms (secondary to `tools/.blood/tools bench-downloads`).

| Case | blood-dlp peak RSS (KiB) | blood-dlp wall (ms) | yt-dlp peak RSS (KiB) | yt-dlp wall (ms) | RSS ratio (yt/blood) | RSS saved |
|---|---:|---:|---:|---:|---:|---:|
| --version | **5504.0** | 3.3 | 63968.0 | 1794.1 | 11.62x | 57.1 MiB |
| --help | **5748.0** | 9.4 | 63932.0 | 1826.6 | 11.12x | 56.8 MiB |
| --ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json | **9320.0** | 11.6 | 81144.0 | 2644.2 | 8.71x | 70.1 MiB |
| --ignore-config --no-clean-info-json --simulate --dump-single-json --load-info-json <synthetic-playlist-500.json> | **18516.0** | 115.6 | 81244.0 | 8078.8 | 4.39x | 61.3 MiB |
| --ignore-config --simulate --dump-json --load-info-json <synthetic-video-500-formats.json> | **15204.0** | 42.4 | 81232.0 | 4196.2 | 5.34x | 64.5 MiB |

## Per-case notes

### --version

- Command: `--version`
- blood-dlp: RSS runs `3972, 6116, 5504` KiB, wall runs `3.3, 4.8, 3.2` ms, stdout 11 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `63968, 63928, 64000` KiB, wall runs `1809.6, 1747.1, 1794.1` ms, stdout 11 B / 1 lines, errors `[]`

### --help

- Command: `--help`
- blood-dlp: RSS runs `5736, 6416, 5748` KiB, wall runs `8.6, 9.4, 9.5` ms, stdout 62474 B / 871 lines, errors `[]`
- yt-dlp: RSS runs `63932, 64028, 63836` KiB, wall runs `1936.8, 1774.0, 1826.6` ms, stdout 62474 B / 871 lines, errors `[]`

### --ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json

- Command: `--ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json`
- blood-dlp: RSS runs `9440, 9320, 9056` KiB, wall runs `10.1, 12.2, 11.6` ms, stdout 85205 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `81144, 81008, 81148` KiB, wall runs `2644.2, 2598.3, 2767.6` ms, stdout 85205 B / 1 lines, errors `[]`

### --ignore-config --no-clean-info-json --simulate --dump-single-json --load-info-json <synthetic-playlist-500.json>

- Command: `--ignore-config --no-clean-info-json --simulate --dump-single-json --load-info-json /tmp/bdlp-bench-mem-w3re2d61/synth-playlist-500.json`
- blood-dlp: RSS runs `18504, 18632, 18516` KiB, wall runs `133.7, 115.6, 101.8` ms, stdout 1020679 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `81244, 81120, 81380` KiB, wall runs `8267.0, 8078.8, 7701.8` ms, stdout 1430327 B / 1 lines, errors `[]`

### --ignore-config --simulate --dump-json --load-info-json <synthetic-video-500-formats.json>

- Command: `--ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-mem-w3re2d61/synth-video-500-formats.json`
- blood-dlp: RSS runs `15488, 15204, 15204` KiB, wall runs `42.4, 42.0, 44.6` ms, stdout 986147 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `81232, 81288, 81088` KiB, wall runs `4196.2, 4142.8, 4334.1` ms, stdout 986187 B / 1 lines, errors `[]`

## Method / caveats

- Peak RSS is the child's VmHWM from /proc/<pid>/status, polled every 0.5 ms after /proc/<pid>/comm matches the target binary. Linux wait4 ru_maxrss is NOT used: a forked child inherits the Python parent's ~12-20 MiB RSS at fork, which inflates short-lived processes.
- Live cases skipped (--skip-live): no network requests were made.
- Synthetic playlist entries are full `_type: video` dicts (no network); `--no-clean-info-json` is needed so yt-dlp keeps the `entries` array from the file (its default sanitizer strips `entries`).
- Synthetic large video duplicates fixtures/yt-info.json's first format 500 times with unique format_id/url.
