# blood-dlp — large playlist / large info-json performance

Date: 2027-01-01T03:39:04Z · Device: `icmecodes-acer-aspiree5` (x86_64, Linux 7.3.6-15-omarchy)

- blood-dlp: `blood-dlp` (dev/default)
- yt-dlp: `/usr/bin/yt-dlp` (2026.12.06)
- Peak RSS = `VmHWM` polled from `/proc/<pid>/status` after exec (KiB); medians over N runs; all children under a resource cap (capped).

| Case | blood-dlp wall (ms) | blood-dlp RSS (KiB) | blood-dlp stdout | yt-dlp wall (ms) | yt-dlp RSS (KiB) | yt-dlp stdout | Notes |
|---|---:|---:|---|---:|---:|---|---|
| Synthetic 500-entry playlist --load-info-json --dump-single-json | 160.8 | 32410.0 | 1 lines / 1020679 B | 6716.6 | 81238.0 | 1 lines / 1430327 B | apples-to-apples: one playlist JSON out of both tools |
| Synthetic 500-entry playlist --load-info-json --dump-json | 180.8 | 32324.0 | 500 lines / 980284 B | 7202.7 | 81276.0 | 500 lines / 1278784 B | both tools emit one JSON line per entry; bytes differ under --no-clean-info-json (980284 B vs 1278784 B) |
| Large 500-format video --load-info-json --dump-json | 93.8 | 27776.0 | 1 lines / 986147 B | 3627.4 | 81074.0 | 1 lines / 986187 B | parse/select/serialize 500-format info json (1014226 B) |

## Per-case detail

### Synthetic 500-entry playlist --load-info-json --dump-single-json

- blood-dlp command: `blood-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-dyok8yoy/synth-playlist-500.json --dump-single-json`
- yt-dlp command: `yt-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-dyok8yoy/synth-playlist-500.json --dump-single-json`
- blood-dlp: wall runs `165.3, 156.3` ms, RSS runs `32352, 32468` KiB, errors `[]`
- yt-dlp: wall runs `6707.5, 6725.7` ms, RSS runs `81312, 81164` KiB, errors `[]`

### Synthetic 500-entry playlist --load-info-json --dump-json

- blood-dlp command: `blood-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-dyok8yoy/synth-playlist-500.json --dump-json`
- yt-dlp command: `yt-dlp --ignore-config --no-clean-info-json --simulate --load-info-json /tmp/bdlp-bench-pl-dyok8yoy/synth-playlist-500.json --dump-json`
- blood-dlp: wall runs `182.3, 179.3` ms, RSS runs `32320, 32328` KiB, errors `[]`
- yt-dlp: wall runs `7294.8, 7110.7` ms, RSS runs `81276, 81276` KiB, errors `[]`

### Large 500-format video --load-info-json --dump-json

- blood-dlp command: `blood-dlp --ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-pl-dyok8yoy/synth-video-500-formats.json`
- yt-dlp command: `yt-dlp --ignore-config --simulate --dump-json --load-info-json /tmp/bdlp-bench-pl-dyok8yoy/synth-video-500-formats.json`
- blood-dlp: wall runs `84.8, 102.9` ms, RSS runs `27708, 27844` KiB, errors `[]`
- yt-dlp: wall runs `3719.7, 3535.2` ms, RSS runs `81100, 81048` KiB, errors `[]`

## Findings / gaps

- Synthetic playlist `--dump-json`: both tools emitted 500 entry JSON lines; output bytes differ under `--no-clean-info-json` (blood-dlp 980284 B vs yt-dlp 1278784 B).
- Synthetic 500-entry playlist `--dump-single-json`: blood-dlp 160.8 ms / 31.7 MiB vs yt-dlp 6716.6 ms / 79.3 MiB (wall 41.8x, RSS 2.5x).
- Large 500-format video `--load-info-json --dump-json`: blood-dlp 93.8 ms / 27.1 MiB vs yt-dlp 3627.4 ms / 79.2 MiB (wall 38.7x, RSS 2.9x).

## Method / caveats

- Synthetic playlist/video info jsons are generated deterministically at runtime into a temp dir (not committed): 500 entries = 254986 B; 500 formats = 1014226 B.
- The live playlist case was skipped in this run (`--skip-live`); the synthetic cases need no network.
- `--no-clean-info-json` is passed on the playlist load-info-json cases because yt-dlp's default sanitizer strips the `entries` array from the loaded file.
- Peak RSS is the child's VmHWM from /proc/<pid>/status polled every 0.5 ms after exec (comm matches the binary); wall time is polled every 0.5 ms.
