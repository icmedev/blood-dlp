# blood-dlp — large playlist / large info-json performance

Date: 2026-12-30T05:22:27Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp-rel` (release)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Peak RSS = `VmHWM` polled from `/proc/<pid>/status` after exec (KiB); medians over N runs; all children under a resource cap (capped).

| Case | blood-dlp wall (ms) | blood-dlp RSS (KiB) | blood-dlp stdout | yt-dlp wall (ms) | yt-dlp RSS (KiB) | yt-dlp stdout | Notes |
|---|---:|---:|---|---:|---:|---|---|
| Live playlist/channel tab `--flat-playlist` (https://www.youtube.com/@veritasium/videos) | fail | fail | 0 lines / 0 B | 22492.5 | 81120.0 | 456 lines / 5472 B | blood-dlp: extractor YoutubeTab not implemented (functional gap) |
| Synthetic 500-entry playlist --load-info-json --dump-single-json | 2164.7 | 45220.0 | 1 lines / 1020679 B | 13980.7 | 81004.0 | 1 lines / 1430327 B | apples-to-apples: one playlist JSON out of both tools |
| Synthetic 500-entry playlist --load-info-json --dump-json | 2625.0 | 45228.0 | 1 lines / 1020846 B | 12752.6 | 81116.0 | 500 lines / 1278784 B | yt-dlp emits one JSON per entry; blood-dlp emits only the playlist JSON (gap) |
| Large 500-format video --load-info-json --dump-json | 7619.8 | 32832.0 | 1 lines / 986147 B | 5261.5 | 81348.0 | 1 lines / 986187 B | parse/select/serialize 500-format info json (1014226 B) |

## Per-case detail

### Live playlist/channel tab `--flat-playlist` (https://www.youtube.com/@veritasium/videos)

- blood-dlp command: `blood-dlp-rel --ignore-config --flat-playlist --print %(id)s https://www.youtube.com/@veritasium/videos`
- yt-dlp command: `yt-dlp --ignore-config --flat-playlist --print %(id)s https://www.youtube.com/@veritasium/videos`
- blood-dlp: wall runs `` ms, RSS runs `` KiB, errors `[{"run": 0, "exit": 1, "stderr_tail": "ERROR: extractor YoutubeTab is not implemented\n"}, {"run": 1, "exit": 1, "stderr_tail": "ERROR: extractor YoutubeTab is not implemented\n"}]`; stderr: `ERROR: extractor YoutubeTab is not implemented`
- yt-dlp: wall runs `21789.8, 23195.3` ms, RSS runs `80880, 81360` KiB, errors `[]`

### Synthetic 500-entry playlist --load-info-json --dump-single-json

- blood-dlp command: `blood-dlp-rel --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-_oa4izgq/synth-playlist-500.json --dump-single-json`
- yt-dlp command: `yt-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-_oa4izgq/synth-playlist-500.json --dump-single-json`
- blood-dlp: wall runs `2044.9, 2235.1, 2164.7` ms, RSS runs `45220, 45300, 45184` KiB, errors `[]`
- yt-dlp: wall runs `13980.7, 12507.9, 15112.7` ms, RSS runs `81004, 81116, 80992` KiB, errors `[]`

### Synthetic 500-entry playlist --load-info-json --dump-json

- blood-dlp command: `blood-dlp-rel --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-_oa4izgq/synth-playlist-500.json --dump-json`
- yt-dlp command: `yt-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-_oa4izgq/synth-playlist-500.json --dump-json`
- blood-dlp: wall runs `2625.0, 2040.2, 3560.2` ms, RSS runs `45284, 45228, 45136` KiB, errors `[]`
- yt-dlp: wall runs `13597.9, 11343.5, 12752.6` ms, RSS runs `81196, 81100, 81116` KiB, errors `[]`

### Large 500-format video --load-info-json --dump-json

- blood-dlp command: `blood-dlp-rel --ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-pl-_oa4izgq/synth-video-500-formats.json`
- yt-dlp command: `yt-dlp --ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-pl-_oa4izgq/synth-video-500-formats.json`
- blood-dlp: wall runs `6833.2, 8689.5, 7619.8` ms, RSS runs `32832, 32908, 32804` KiB, errors `[]`
- yt-dlp: wall runs `5426.9, 5261.5, 4223.4` ms, RSS runs `81376, 81232, 81348` KiB, errors `[]`

## Findings / gaps

- Live playlist `--flat-playlist`: blood-dlp FAILED (`ERROR: extractor YoutubeTab is not implemented`) with 0 entries; yt-dlp returned 456 entries in 22493 ms at 79.2 MiB peak RSS. This is a functional gap (YoutubeTabIE.extract is a stub with no entries and main.blood's process_one_url does not dispatch YoutubeTab), not a speed win.
- Synthetic playlist `--dump-json`: yt-dlp emitted 500 entry JSON lines; blood-dlp emitted 1 line(s) — main.blood emits outputs only for the top-level result, not per playlist entry (gap).
- Synthetic 500-entry playlist `--dump-single-json`: blood-dlp 2164.7 ms / 44.2 MiB vs yt-dlp 13980.7 ms / 79.1 MiB (wall 6.5x, RSS 1.8x).
- Large 500-format video `--load-info-json --dump-json`: blood-dlp 7619.8 ms / 32.1 MiB vs yt-dlp 5261.5 ms / 79.4 MiB (wall 0.7x, RSS 2.5x).

## Method / caveats

- Synthetic playlist/video info jsons are generated deterministically at runtime into a temp dir (not committed): 500 entries = 254986 B; 500 formats = 1014226 B.
- The live playlist case uses `--flat-playlist --print %(id)s`, which yt-dlp resolves with a handful of innertube browse requests; 2 runs with 2.0s pacing. blood-dlp currently errors before any request.
- `--no-clean-info-json` is passed on the playlist load-info-json cases because yt-dlp's default sanitizer strips the `entries` array from the loaded file.
- Peak RSS is the child's VmHWM from /proc/<pid>/status polled every 0.5 ms after exec (comm matches the binary); wall time is polled every 0.5 ms.
