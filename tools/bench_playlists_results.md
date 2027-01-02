# blood-dlp — large playlist / large info-json performance

Date: 2027-01-02T00:35:57Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp` (dev/default)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Peak RSS = `VmHWM` polled from `/proc/<pid>/status` after exec (KiB); medians over N runs; all children under a resource cap (capped).

| Case | blood-dlp wall (ms) | blood-dlp RSS (KiB) | blood-dlp stdout | yt-dlp wall (ms) | yt-dlp RSS (KiB) | yt-dlp stdout | Notes |
|---|---:|---:|---|---:|---:|---|---|
| Synthetic 500-entry playlist --load-info-json --dump-single-json | 82.9 | 18752.0 | 1 lines / 1020679 B | 7718.8 | 81128.0 | 1 lines / 1430327 B | apples-to-apples: one playlist JSON out of both tools |
| Synthetic 500-entry playlist --load-info-json --dump-json | 103.8 | 20448.0 | 500 lines / 980284 B | 7566.5 | 81172.0 | 500 lines / 1278784 B | yt-dlp emits one JSON per entry; blood-dlp emits only the playlist JSON (gap) |
| Large 500-format video --load-info-json --dump-json | 43.0 | 15252.0 | 1 lines / 986147 B | 4096.5 | 81228.0 | 1 lines / 986187 B | parse/select/serialize 500-format info json (1014226 B) |

## Per-case detail

### Synthetic 500-entry playlist --load-info-json --dump-single-json

- blood-dlp command: `blood-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-lh38pyxi/synth-playlist-500.json --dump-single-json`
- yt-dlp command: `yt-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-lh38pyxi/synth-playlist-500.json --dump-single-json`
- blood-dlp: wall runs `89.6, 81.9, 82.9` ms, RSS runs `18484, 18788, 18752` KiB, errors `[]`
- yt-dlp: wall runs `7718.8, 7762.0, 7525.3` ms, RSS runs `81176, 81128, 81072` KiB, errors `[]`

### Synthetic 500-entry playlist --load-info-json --dump-json

- blood-dlp command: `blood-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-lh38pyxi/synth-playlist-500.json --dump-json`
- yt-dlp command: `yt-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-lh38pyxi/synth-playlist-500.json --dump-json`
- blood-dlp: wall runs `103.8, 102.2, 108.5` ms, RSS runs `20300, 20540, 20448` KiB, errors `[]`
- yt-dlp: wall runs `7552.7, 7983.7, 7566.5` ms, RSS runs `81044, 81272, 81172` KiB, errors `[]`

### Large 500-format video --load-info-json --dump-json

- blood-dlp command: `blood-dlp --ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-pl-lh38pyxi/synth-video-500-formats.json`
- yt-dlp command: `yt-dlp --ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-pl-lh38pyxi/synth-video-500-formats.json`
- blood-dlp: wall runs `43.0, 40.5, 44.5` ms, RSS runs `15196, 15300, 15252` KiB, errors `[]`
- yt-dlp: wall runs `4096.5, 4078.7, 4409.1` ms, RSS runs `81228, 81244, 81096` KiB, errors `[]`

## Findings / gaps

- Synthetic playlist `--dump-json`: yt-dlp emitted 500 entry JSON lines; blood-dlp emitted 500 line(s) — main.blood emits outputs only for the top-level result, not per playlist entry (gap).
- Synthetic 500-entry playlist `--dump-single-json`: blood-dlp 82.9 ms / 18.3 MiB vs yt-dlp 7718.8 ms / 79.2 MiB (wall 93.1x, RSS 4.3x).
- Large 500-format video `--load-info-json --dump-json`: blood-dlp 43.0 ms / 14.9 MiB vs yt-dlp 4096.5 ms / 79.3 MiB (wall 95.2x, RSS 5.3x).

## Method / caveats

- Synthetic playlist/video info jsons are generated deterministically at runtime into a temp dir (not committed): 500 entries = 254986 B; 500 formats = 1014226 B.
- The live playlist case uses `--flat-playlist --print %(id)s`, which yt-dlp resolves with a handful of innertube browse requests; 2 runs with 2.0s pacing. blood-dlp currently errors before any request.
- `--no-clean-info-json` is passed on the playlist load-info-json cases because yt-dlp's default sanitizer strips the `entries` array from the loaded file.
- Peak RSS is the child's VmHWM from /proc/<pid>/status polled every 0.5 ms after exec (comm matches the binary); wall time is polled every 0.5 ms.
