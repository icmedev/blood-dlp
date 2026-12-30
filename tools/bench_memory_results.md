# blood-dlp memory profiling: peak RSS for blood-dlp and yt-dlp

Date: 2026-12-30T05:19:41Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp-rel` (release)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Peak RSS is `VmHWM` polled from `/proc/<pid>/status` after exec, in KiB, as the median of 3 runs; live cases use 2 runs 2.0s apart.
- All children ran under a resource cap. Wall time is polled every 5 ms here and is secondary to `bench_downloads.py`.

| Case | blood-dlp peak RSS (KiB) | blood-dlp wall (ms) | yt-dlp peak RSS (KiB) | yt-dlp wall (ms) | RSS ratio (yt/blood) | RSS saved |
|---|---:|---:|---:|---:|---:|---:|
| --version | **5332.0** | 7.5 | 63804.0 | 2449.5 | 11.97x | 57.1 MiB |
| --help | **5848.0** | 8.1 | 63764.0 | 2977.7 | 10.90x | 56.6 MiB |
| --ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json | **9156.0** | 116.6 | 81196.0 | 3435.6 | 8.87x | 70.4 MiB |
| --ignore-config --simulate --dump-json https://www.youtube.com/watch?v=jNQXAC9IVRw | **16030.0** | 1313.0 | 82446.0 | 5710.2 | 5.14x | 64.9 MiB |
| --ignore-config -f 160 -o <tmp>/mem-%(id)s-%(format_id)s.%(ext)s https://www.youtube.com/watch?v=jNQXAC9IVRw | **15978.0** | 1190.0 | 82818.0 | 6453.7 | 5.18x | 65.3 MiB |
| --ignore-config --no-clean-info-json --simulate --dump-single-json --load-info-json <synthetic-playlist-500.json> | **45220.0** | 1968.0 | 81152.0 | 12755.9 | 1.79x | 35.1 MiB |
| --ignore-config --simulate --dump-json --load-info-json <synthetic-video-500-formats.json> | **32860.0** | 11047.2 | 81256.0 | 6740.6 | 2.47x | 47.3 MiB |

## Per-case notes

### --version

- Command: `--version`
- blood-dlp: RSS runs `5328, 5344, 5332` KiB, wall runs `7.5, 15.3, 7.4` ms, stdout 11 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `63492, 63884, 63804` KiB, wall runs `2304.8, 2786.8, 2449.5` ms, stdout 11 B / 1 lines, errors `[]`

### --help

- Command: `--help`
- blood-dlp: RSS runs `5956, 5204, 5848` KiB, wall runs `8.1, 7.5, 9.2` ms, stdout 62474 B / 871 lines, errors `[]`
- yt-dlp: RSS runs `63764, 63940, 63640` KiB, wall runs `2977.7, 3307.9, 2181.1` ms, stdout 62474 B / 871 lines, errors `[]`

### --ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json

- Command: `--ignore-config --simulate --dump-json --load-info-json fixtures/yt-info.json`
- blood-dlp: RSS runs `9156, 9208, 9016` KiB, wall runs `116.2, 122.5, 116.6` ms, stdout 85205 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `81308, 81144, 81196` KiB, wall runs `3334.5, 3435.6, 4230.2` ms, stdout 85205 B / 1 lines, errors `[]`

### --ignore-config --simulate --dump-json https://www.youtube.com/watch?v=jNQXAC9IVRw

- Command: `--ignore-config --simulate --dump-json https://www.youtube.com/watch?v=jNQXAC9IVRw`
- blood-dlp: RSS runs `16004, 16056` KiB, wall runs `1285.0, 1341.1` ms, stdout 56282 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `81428, 83464` KiB, wall runs `6411.4, 5009.0` ms, stdout 87431 B / 1 lines, errors `[]`

### --ignore-config -f 160 -o <tmp>/mem-%(id)s-%(format_id)s.%(ext)s https://www.youtube.com/watch?v=jNQXAC9IVRw

- Command: `--ignore-config -f 160 -o <tmp>/mem-%(id)s-%(format_id)s.%(ext)s https://www.youtube.com/watch?v=jNQXAC9IVRw`
- blood-dlp: RSS runs `16016, 15940` KiB, wall runs `1430.0, 949.9` ms, stdout 151 B / 2 lines, errors `[]`
- yt-dlp: RSS runs `84372, 81264` KiB, wall runs `6295.2, 6612.1` ms, stdout 404 B / 7 lines, errors `[]`

### --ignore-config --no-clean-info-json --simulate --dump-single-json --load-info-json <synthetic-playlist-500.json>

- Command: `--ignore-config --no-clean-info-json --simulate --dump-single-json --load-info-json /tmp/bdlp-bench-mem-b_68x6ir/synth-playlist-500.json`
- blood-dlp: RSS runs `45220, 45284, 45084` KiB, wall runs `1877.0, 2183.5, 1968.0` ms, stdout 1020679 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `81152, 81008, 81324` KiB, wall runs `12755.9, 12829.8, 12019.2` ms, stdout 1430327 B / 1 lines, errors `[]`

### --ignore-config --simulate --dump-json --load-info-json <synthetic-video-500-formats.json>

- Command: `--ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-mem-b_68x6ir/synth-video-500-formats.json`
- blood-dlp: RSS runs `32764, 32868, 32860` KiB, wall runs `11405.3, 10812.7, 11047.2` ms, stdout 986147 B / 1 lines, errors `[]`
- yt-dlp: RSS runs `81256, 81124, 81260` KiB, wall runs `6740.6, 7715.4, 6693.1` ms, stdout 986187 B / 1 lines, errors `[]`

## Method / caveats

- Peak RSS is the child's `VmHWM` from `/proc/<pid>/status`, polled every 0.5 ms once `/proc/<pid>/comm` matches the target binary. The script does not use Linux `wait4` `ru_maxrss`, because a forked child inherits the Python parent's 12 to 20 MiB RSS at fork, which inflates short-lived processes.
- Live cases use the network for YouTube extraction and one about 191 KiB download. They run 2 times, 2.0s apart, under a resource cap.
- Synthetic playlist entries are full `_type: video` dicts and need no network. `--no-clean-info-json` is required because yt-dlp's default sanitizer strips the `entries` array from the file.
- The synthetic large video duplicates the first format in `fixtures/yt-info.json` 500 times with a unique `format_id` and `url`.
