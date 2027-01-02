<div align="center">

# blood-dlp

**yt-dlp, reimplemented in Blood.**

A native YouTube downloader with yt-dlp's CLI: same flags, same output, same files.
It runs 3 to 440 times faster.

[![Tests](https://github.com/icmedev/blood-dlp/actions/workflows/tests.yml/badge.svg)](https://github.com/icmedev/blood-dlp/actions/workflows/tests.yml)
[![Release](https://github.com/icmedev/blood-dlp/actions/workflows/release.yml/badge.svg)](https://github.com/icmedev/blood-dlp/actions/workflows/release.yml)
[![Blood tests](https://img.shields.io/badge/tests-1398%20passing-brightgreen?style=flat-square)](#tests--parity)
[![CLI parity](https://img.shields.io/badge/CLI%20parity-15%2F15-blue?style=flat-square)](#tests--parity)
[![Output](https://img.shields.io/badge/output-byte--identical-8b5cf6?style=flat-square)](#tests--parity)
[![Blood](https://img.shields.io/badge/Blood-0.0.28-e34f26?style=flat-square)](https://blood-lang.org)
[![License](https://img.shields.io/badge/license-Unlicense-lightgrey?style=flat-square)](LICENSE)

</div>

---

**blood-dlp** is [yt-dlp](https://github.com/yt-dlp/yt-dlp)'s core rewritten from scratch in
[Blood](https://blood-lang.org), a systems language that compiles to a single native binary. It
contains the option parser, the `YoutubeDL` engine, YouTube extraction with a real player-JS
n-sig solver, the download engine, FFmpeg merging and post-processing, subtitles and cookies.

On YouTube, the CLI is a drop-in replacement. `--help` at 62,474 bytes, `--dump-json`,
`--dump-single-json`, the `-F` format table and downloaded media are byte-identical to
yt-dlp 2026.12.06. Startup is about 375 times faster, live downloads are 3.2 to 3.7 times faster,
and peak memory is 4.4 to 11.6 times lower.

```console
$ blood-dlp --version
2026.12.06

$ blood-dlp -f 'bestvideo[height<=720]+bestaudio/best' --print format_id \
      'https://www.youtube.com/watch?v=jNQXAC9IVRw'
395+251
```

## Highlights

- **Byte-identical output.** `--help`, `--dump-json`, `--dump-single-json`, `-F`, subtitle files
  and downloaded media match `/usr/bin/yt-dlp` 2026.12.06 exactly.
- **Same CLI.** yt-dlp's 323-option table, optparse-compatible parsing (`--opt=val`, `-fVAL`,
  bundled shorts, prefix abbreviations), config files, `--print`/`--get-*`, exit codes.
- **Real YouTube extraction.** Watch pages through the innertube player API (visionOS, tv_samsung
  and web clients), full format lists (25/25 format ids, format 18 included), a genuine player-JS
  **n-sig/sig solver** written in Blood, HLS manifests, storyboards, live streams, search
  (`ytsearch:`, `youtube.com/results`), hashtags and continuation pages.
- **Complete download engine.** `HttpFD` (Range resume, `.part`) and `FragmentFD` (HLS/m3u8 and
  DASH fragments, `EXT-X-MAP`, `BYTERANGE`, AES-128, live playlist reload), FFmpeg merging of
  video and audio into one file, `-c`/`--no-part` interruption recovery, `-N` concurrent fragments.
- **Subtitles.** `--list-subs`, `--write-subs`, `--write-auto-subs`, `--sub-langs`, `--sub-format`,
  `--convert-subs` (vtt/srt/ttml/json3).
- **Playlists and channels.** `youtube:tab` (playlist, channel tabs, handles), continuation
  pages with `--playlist-items`/`--playlist-start`/`--playlist-end` bounds, `--flat-playlist`,
  per-entry `--dump-json`, `--dump-single-json`.
- **Post-processing and output options.** `-x`/`--audio-format`/`--audio-quality`/`-k`,
  `--remux-video`, `--recode-video`, `--embed-thumbnail`, `--embed-subs`, `--embed-metadata`,
  `--embed-chapters`, `--embed-info-json`, SponsorBlock (`--sponsorblock-mark`,
  `--sponsorblock-remove`, `--sponsorblock-chapter-title`, `--sponsorblock-api`,
  `--no-sponsorblock`), `--remove-chapters`, `--force-keyframes-at-cuts`, `--exec`,
  `--exec-before-download`, `--xattrs`; sidecars and filters `--write-info-json`,
  `--write-thumbnail`/`--write-all-thumbnails`, `--write-description`, `--write-comments`
  (info JSON only), `--download-archive`, `--match-filters`, `--download-sections`,
  `--limit-rate`, `--dateafter`/`--datebefore`/`--date`, `--max-downloads` (exits 101).
- **Resource governor.** `--max-cpu-percent` (default 100) and `--max-ram-mb` (default 512) cap the
  engine's own CPU and memory budget, including how many `-N` fragment workers may run.

## Benchmarks

All rows were measured on the same machine against `/usr/bin/yt-dlp` 2026.12.06 on Linux x86_64
and report medians. Every row produced identical stdout or an identical file sha256.

### CLI commands

| Command | blood-dlp | yt-dlp | Speedup |
|---|---:|---:|---:|
| `--version` | 4.60 ms | 1,726.20 ms | **375.4×** |
| `--help` | 3.94 ms | 1,736.04 ms | **440.4×** |
| 40-flag option parse | 3.80 ms | 1,719.08 ms | **452.5×** |
| `--dump-json --load-info-json` | 11.94 ms | 2,595.85 ms | **217.5×** |
| `--print title --load-info-json` | 12.76 ms | 2,537.07 ms | **198.9×** |
| Format selection (`-f … --print format_id`) | 12.70 ms | 2,406.47 ms | **189.5×** |
| URL matching (per URL) | 0.88 ms | 1.88 ms | **2.14×** |

### Live YouTube downloads

| Case | blood-dlp | yt-dlp | Ratio |
|---|---:|---:|---:|
| Startup (`--version`) | 3.00 ms | 1,691.89 ms | **564×** |
| `-f 160` (190.7 KiB) end-to-end | 1,081.5 ms | 3,434.9 ms | **3.18×** (extraction only 4.08×) |
| `-f 251` (246.3 KiB) end-to-end | 1,024.3 ms | 3,806.6 ms | **3.72×** (extraction only 4.04×) |
| Loopback 256 KiB transfer | 15.05 ms | 2,493.2 ms | **166×** |

### Memory: peak RSS

| Case | blood-dlp | yt-dlp | Ratio |
|---|---:|---:|---:|
| `--version` | 5.4 MiB | 62.5 MiB | **11.6× lower** |
| `--help` | 5.6 MiB | 62.4 MiB | **11.1× lower** |
| `--dump-json --load-info-json` | 9.1 MiB | 79.2 MiB | **8.7× lower** |
| Live `--dump-json` | 15.7 MiB | 80.5 MiB | **5.1× lower** |
| Live `-f 160` download | 15.6 MiB | 80.9 MiB | **5.2× lower** |
| 500-entry playlist `--dump-single-json` | 18.1 MiB | 79.2 MiB | **4.4× lower** |
| 500-format video `--dump-json` | 14.8 MiB | 79.3 MiB | **5.3× lower** |

### Concurrent fragments (`-N`)

16-segment HLS stream over loopback, 60 ms delay per segment:

| Case | Wall time | Speedup | Peak RSS |
|---|---:|---:|---:|
| blood-dlp `-N 1` | 1012.7 ms | 1.00× | 11.2 MiB |
| blood-dlp `-N 2` | 536.9 ms | 1.89× | 12.4 MiB |
| blood-dlp `-N 4` | 284.9 ms | 3.56× | 13.3 MiB |
| blood-dlp `-N 8` (`--max-cpu-percent 200`) | 165.5 ms | **6.12×** | 15.8 MiB |
| blood-dlp `-N 8` (governor clamps to 4 workers at default 100%) | 281.8 ms | 3.59× | 13.3 MiB |
| yt-dlp `-N 1` | 4,224.1 ms | 1.00× | 79.3 MiB |
| yt-dlp `-N 8` | 3,463.8 ms | 1.22× | 79.4 MiB |

### Large playlists and large info-json

| Case | blood-dlp | yt-dlp | Ratio |
|---|---:|---:|---:|
| 500-entry playlist `--dump-single-json` | 83 ms / 18.3 MiB | 7.72 s / 79.2 MiB | **93.1× faster** |
| 500-format video `--dump-json` | 43 ms / 14.9 MiB | 4.10 s / 79.3 MiB | **95.2× faster** |

> CLI, memory, concurrency, playlist and hot-path numbers were measured on the release binary
> built from `main` with `--release --opt z --strip-blame`. URL matching compares each tool
> across its full extractor list. The two live YouTube download rows and the live memory rows
> are from the last live measurement on 2026-12-30, because the test network returns bot-check
> 429s. Full tables and method notes are in [`tools/bench_*_results.md`](tools/).

## Contents

- [Install](#install)
- [Quick start](#quick-start)
- [Usage](#usage)
- [What works](#what-works)
- [How it works](#how-it-works)
- [Tests & parity](#tests--parity)
- [Limitations & roadmap](#limitations--roadmap)
- [Project layout](#project-layout)
- [Development](#development)
- [Credits & license](#credits--license)

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/icmedev/blood-dlp/main/install.sh | sh
```

The script picks the release binary for Linux x86_64 or macOS arm64, verifies its SHA-256
against the release's `SHA256SUMS.txt`, and installs it to `~/.local/bin/blood-dlp`. Set
`BLOOD_DLP_VERSION=v2026.12.06` to pin a release, or `BLOOD_DLP_INSTALL_DIR=/usr/local/bin` to
change the target directory. `ffmpeg` on `PATH` is still needed for merging and post-processing.

Or with [Homebrew](https://brew.sh), on macOS arm64 and Linux x86_64:

```sh
brew tap icmedev/blood-dlp
brew install blood-dlp
brew upgrade blood-dlp
```

Binaries are published to [Releases](https://github.com/icmedev/blood-dlp/releases) when a `v*`
tag is pushed, and the [Homebrew tap](https://github.com/icmedev/homebrew-blood-dlp) follows the
latest release. The Linux binary needs glibc 2.39 or newer (Ubuntu 24.04+, Debian 13+, Fedora 40+).

GitHub Actions runs the full gate set on every push to `main` and every pull request: `blood
check`, `blood lint`, the build, all 1398 tests, CLI parity, extractor validation and the tooling
tests.

## Quick start

To build from source: [Blood](https://blood-lang.org) 0.0.28 or newer and `ffmpeg` on `PATH` for
video and audio merging or other post-processing. Blood is pre-alpha and moves fast, and
`package.lock` pins this project to `v0.0.28`. blood-dlp needs no Python and has no runtime
dependencies.

```sh
# fetch dependencies (http, regex, html, brotli, http.tls, tls) and build
blood pkg fetch
blood build bdlp.main -o blood-dlp

./blood-dlp --version      # 2026.12.06
./blood-dlp --help         # 62,474 bytes, identical to yt-dlp's
```

## Usage

```sh
# download the best quality (video+audio merged with ffmpeg)
./blood-dlp 'https://www.youtube.com/watch?v=jNQXAC9IVRw'

# pick a format like yt-dlp
./blood-dlp -f 'bestvideo[height<=720]+bestaudio/best' 'https://www.youtube.com/watch?v=jNQXAC9IVRw'

# list formats (byte-identical to yt-dlp -F)
./blood-dlp -F 'https://www.youtube.com/watch?v=jNQXAC9IVRw'

# subtitles
./blood-dlp --skip-download --write-subs --write-auto-subs --sub-langs en --sub-format vtt \
    -o 'sub.%(ext)s' 'https://www.youtube.com/watch?v=jNQXAC9IVRw'

# playlists and channels (flat, fast; continuations follow with bounds)
./blood-dlp --flat-playlist --print '%(id)s' 'https://www.youtube.com/@veritasium/videos'
./blood-dlp --flat-playlist --playlist-start 1 --playlist-end 10 --print '%(id)s' 'https://www.youtube.com/@veritasium/videos'
./blood-dlp --dump-single-json 'https://www.youtube.com/playlist?list=PL...'

# search
./blood-dlp --flat-playlist --print '%(id)s' 'ytsearch10:blood-dlp'

# post-processing: extract audio, embed metadata and thumbnail
./blood-dlp -x --audio-format mp3 --embed-metadata --embed-thumbnail 'https://www.youtube.com/watch?v=jNQXAC9IVRw'

# archive, filter and info-json sidecar
./blood-dlp --download-archive archive.txt --match-filters 'duration < 600' --write-info-json \
    'https://www.youtube.com/watch?v=jNQXAC9IVRw'

# live streams (record until interrupted; stop with Ctrl-C or timeout)
./blood-dlp -f 269 -o 'live-%(id)s.%(ext)s' 'https://www.youtube.com/watch?v=4xDzrJKXOOY'

# inspect anything as JSON
./blood-dlp --simulate --dump-json 'https://www.youtube.com/watch?v=jNQXAC9IVRw' | jq .formats[0]

# offline: work from a saved info json
./blood-dlp --load-info-json fixtures/yt-info.json --print title

# faster fragment downloads, with a resource cap
./blood-dlp -N 4 --max-cpu-percent 200 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
```

Most yt-dlp flags work unchanged: `-o` templates, `--print`, `--get-*`, `--cookies FILE`,
`--proxy URL`, `--retries`, `--socket-timeout`, `--merge-output-format`, `-k`, `-c`, `--no-part`,
`--extractor-args`, `--ignore-config`, `--config-locations`, `-x`, `--embed-thumbnail`,
`--write-info-json`, `--download-archive`, `--match-filters`, `-q`, `-v`. Run `./blood-dlp --help`
for the full list.

## What works

### YouTube

- **Watch pages.** `youtube.com/watch`, `youtu.be`, `/shorts/`, `/live/`, `/embed/`, `youtube-nocookie.com`
- **Clients.** `visionos` and `tv_samsung` by default, plus `web`, `web_safari`, `web_embedded`
  and `android` selectable with `--extractor-args "youtube:player_client=…"`
- **Formats.** 25/25 format ids matching yt-dlp on a reference video (including progressive format
  18), 49/49 on another; identical heights, widths, codecs, fps, bitrates, `quality` and DRC
  tie-breaks; default selection `395+251` matches yt-dlp
- **n-sig / sig.** Discovers the player JS from the watch page and executes the real n function in
  Blood's JS interpreter. A URL deciphered this way returns `206 Partial Content` to a ranged GET;
  raw or wrong-player `n` returns `403`.
- **Live streams.** Extraction and recording over HLS, default selection `270+234` like yt-dlp
- **Playlists and channels.** `youtube:tab`: `playlist?list=`, `watch?list=`,
  `/channel/<id>/<tab>`, `/c/`, `/user/`, `@handle`, feeds, hashtag URLs; innertube continuation
  pages with `--playlist-items`/`--playlist-start`/`--playlist-end` bounds; `--flat-playlist`;
  per-entry `--dump-json`; `--dump-single-json`; `channel_is_verified`; yt-dlp-style error when a
  channel or playlist redirects to the YouTube home page
- **Search.** `ytsearch:`, `ytsearchN:`, `ytsearchall:` and `youtube.com/results` through
  innertube search, with query continuations and count truncation
- **Subtitles.** Manual and automatic captions, translated captions, HLS timed-text renditions;
  `--list-subs` output and written `.vtt`/`.srt`/`.ttml` files byte-identical to yt-dlp
- **Storyboards, HLS manifests, microformat metadata**

### Engine

- **Format selection.** `-f`, `-S`, filters, and the default spec with yt-dlp's sort fields
- **Output templates.** `%(field)s`, `%()j/l/q/h/B`, restrict/windows/trim filename rules
- **Downloads.** `HttpFD` (streaming, `.part`, Range/206 resume, `--no-part`) and `FragmentFD`
  (HLS/m3u8 and DASH fragments, `EXT-X-MAP`, `BYTERANGE`, AES-128 decryption, live playlist reload,
  fragment-level resume, `-N` concurrent fragments with ordered output)
- **Post-processing.** FFmpeg merge (`FFmpegMergerPP`, `--merge-output-format`, `-k`), audio
  extraction (`-x`, `--audio-format`, `--audio-quality`, `--keep-video`), `--remux-video`,
  `--recode-video`, `--embed-thumbnail`, `--embed-subs`, `--embed-metadata`, `--embed-chapters`,
  `--embed-info-json`, SponsorBlock (`--sponsorblock-mark`, `--sponsorblock-remove`,
  `--sponsorblock-chapter-title`, `--sponsorblock-api`, `--no-sponsorblock`),
  `--remove-chapters`, `--force-keyframes-at-cuts`, `--exec`, `--exec-before-download`, `--xattrs`
  (needs `setfattr`). Postprocessors run in yt-dlp's order; merged, remuxed and extracted-audio
  output matches yt-dlp in the tested cases
- **Sidecars, archives and filters.** `--write-info-json` (clean info JSON), `--write-thumbnail`,
  `--write-all-thumbnails`, `--write-description`, `--write-comments` (writes the info JSON;
  comment extraction itself is not implemented), `--download-archive`, `--match-filters`,
  `--download-sections`, `--limit-rate`, `--dateafter`/`--datebefore`/`--date`,
  `--max-downloads` (exits 101)
- **Networking.** HTTP/1.1 over `pkg/http`, TLS 1.3, gzip/deflate/zstd/brotli, redirects, retries,
  timeouts, `--proxy` (HTTP CONNECT and SOCKS4/4a/5/5h), `--source-address`, cookies
  (`--cookies FILE`)
- **JSON.** `--dump-json`, `--dump-single-json` and `--load-info-json` are byte-identical to yt-dlp
- **Config.** `--ignore-config`, `--config-locations`, config file parsing, early-exit commands

### Extractor framework

- Per-extractor Blood modules (`extractors/*.blood`), a generated registry, offline fixture replay
  (`HttpClient.Fixture`), `tools/capture_fixture.py`, `tools/validate_extractor.py` (compares
  against yt-dlp's info dict field by field), and `tools/extractor_inventory.py` writing
  `EXTRACTOR_COMPAT.md` and `EXTRACTOR_COMPAT.json`
- 194 extractor classes ported across 163 modules, 87 of them fixture-validated against upstream
  (89 captured fixtures, 0 failing). They include YouTube, PeerTube, Bluesky, public broadcasters
  and more. Many of the remaining ported extractors are not yet fixture-validated because their
  sites are dead or geo-blocked from this network. See [`EXTRACTOR_COMPAT.md`](EXTRACTOR_COMPAT.md)
  and [`GUIDE.md`](GUIDE.md)

## How it works

```mermaid
flowchart TD
    A["main.blood: CLI entry"] --> B["options.blood: 323 options · config files · --help"]
    A --> C["ytdl_core.blood: YoutubeDL pipeline"]
    C --> D["format_select.blood · format_table.blood"]
    C --> E["youtube.blood: YoutubeIE · YoutubeTabIE"]
    E --> F["nsig.blood: player JS discovery"]
    F --> G["jsinterp.blood · jsvalue.blood: JS interpreter"]
    C --> H["downloader.blood: HttpFD · FragmentFD (HLS/DASH)"]
    H --> I["net.blood: HTTP · TLS · proxy · retries"]
    C --> J["postprocessor.blood: FFmpeg suite"]
    C --> K["outtmpl.blood: output templates"]
    C --> L["extractors/ · extractor_registry.blood · extractor_common.blood"]
    E --> M["cookies.blood · aes.blood"]
```

| Module | Role |
|---|---|
| `main.blood` | CLI entry: parses options, runs `YoutubeDL`, downloads and post-processes, returns exit codes |
| `options.blood` | yt-dlp's option table, optparse-compatible parser, config files, byte-exact `--help` |
| `ytdl_core.blood` | `YoutubeDL` pipeline: extraction, playlists, format processing, output emission |
| `format_select.blood` | format sorting/filtering, `-f`/`-S` specs, default selection tie-breaks |
| `format_table.blood` | `-F` / `--list-formats` rendering |
| `youtube.blood` | `YoutubeIE` + `YoutubeTabIE`: clients, formats, captions, playlists, live |
| `nsig.blood` | player-JS discovery and n-sig/sig solving |
| `jsinterp.blood`, `jsvalue.blood`, `devalue.blood` | JavaScript interpreter, values, devalue parser |
| `downloader.blood` | `HttpFD` + `FragmentFD` (HLS, DASH, AES-128, resume, concurrency) |
| `net.blood` | HTTP client over `pkg/http`: TLS, proxy CONNECT/SOCKS, retries, streaming |
| `postprocessor.blood` | FFmpeg post-processing suite and chapter/metadata postprocessors |
| `outtmpl.blood` | output templates and filename sanitization |
| `extractor_common.blood`, `extractor_formats.blood` | extractor helpers, m3u8/mpd/ism/f4m/xspf/smil parsers |
| `extractors.blood`, `extractor_registry.blood`, `extractors/` | extractor framework and site extractors |
| `cookies.blood`, `aes.blood` | Netscape cookie jar, AES (ECB/CTR/CBC/GCM), browser cookie decryptors |
| `utils*.blood`, `traversal.blood`, `jsonx.blood` | yt-dlp's utils surface, `traverse_obj`, yt-dlp-compatible JSON |
| `limits.blood` | resource governor (`--max-cpu-percent`, `--max-ram-mb`, `-N` worker clamp) |
| `types.blood` | shared types (`Info`, `DlpError`, …) |

## Tests & parity

- **1398 Blood tests pass.** `blood test` reports 1398 passed, 0 failed and 6 skipped.
- **448 / 448 of yt-dlp's offline test cases are mapped to Blood.** 442 pass, 6 are skipped and 0
  fail. Five skips match yt-dlp's own skips (`test_windows_escaping`, `test_comments`, `test_packed`,
  `test_replace`, `test_load_certifi`). The sixth is Python zipimport plugin loading, which does not
  apply to Blood. The rest of the suite covers extractor fixtures, harness units, post-processing
  and the download path.
- **CLI parity harness.** `python3 tools/parity.py` reports 15/15: `--version`, `--help`,
  `--help` short, no args, unknown option, `--load-info-json` (`--print`, `--get-*`, `--dump-json`,
  `--dump-single-json`, templates), 40-flag parse, no-warnings dump.
- **Extractor validation.** `python3 tools/validate_extractor.py --all` passes 93/93 fixtures
  against yt-dlp's reference info dicts.
- **Registry freshness.** `python3 tools/gen_registry.py --check`.

## Limitations & roadmap

blood-dlp currently targets YouTube. Known limits:

- **Extractor catalogue.** 194 of yt-dlp's 2,042 extractor classes are ported, 87 of them
  fixture-validated (89 captured fixtures, 0 failing). Many sites are dead or geo-blocked from
  this network, so a large share of the ported extractors are not yet fixture-validated. The
  framework, guide and tooling support adding more in parallel. `GenericIE` still handles simple
  pages (HTML5 media, JSON-LD, direct media, common embeds).
- **`--cookies-from-browser` is not supported.** Blood has no SQLite package and no keyring
  access. `--cookies FILE` with a Netscape-format cookie file works and is sent on every request.
- **TLS is version 1.3 only** through Blood's `pkg/tls`. The standard library blocks TLS 1.2-only
  servers, client certificates and `--no-check-certificates`.
- **n-sig covers the modern web player generation.** The solver does not handle the TV
  (`tv-player-ias.js`) or `player_ias_tcl` player variants yet. Live formats use direct URLs that
  do not need n-sig.
- **Comment extraction is not implemented.** `--write-comments` writes the info JSON and prints
  a notice when no comments are present.
- **A few post-processing options are parsed but not wired yet.** `--use-postprocessor`,
  `--parse-metadata`/`--replace-in-metadata` and standalone `--convert-thumbnails` are not
  applied; `--exec` whens `pre_process`/`after_filter`/`playlist` are not run.

## Project layout

```text
blood-dlp/
├── main.blood, options.blood, ytdl_core.blood, …   # 32 Blood modules (+ *_tests.blood)
├── extractors/                                     # per-site extractors (163 modules + tests)
├── extractor_registry.blood                        # generated by tools/gen_registry.py
├── fixtures/                                       # offline test fixtures (yt-watch.html, yt-info.json, …)
│   └── extractors/                                 # per-extractor captured requests + reference.json
├── tools/
│   ├── parity.py, parity_cases.json                # CLI parity harness vs yt-dlp
│   ├── capture_fixture.py, validate_extractor.py   # extractor fixtures + upstream validation
│   ├── gen_registry.py, extractor_inventory.py     # registry + EXTRACTOR_COMPAT.{md,json}
│   ├── test_tools.py                               # unit tests for the tools
│   └── bench_*.py, bench_*_results.{json,md}       # download / memory / concurrency / playlist / hot-path benchmarks
├── GUIDE.md                                        # extractor porting guide
├── EXTRACTOR_COMPAT.md, EXTRACTOR_COMPAT.json      # extractor compatibility tracker
├── package.blood, package.lock                     # Blood package manifest + lockfile
└── blood-lint.json                                 # lint configuration
```

## Development

Every command runs through the Blood toolchain (`blood 0.0.28`):

```sh
blood check                                # type/effect check
blood lint                                 # lint (exit 0; 5 known advice-only notes in utils.blood)
blood build bdlp.main -o blood-dlp         # build the binary (needed before blood test: some tests spawn it)
blood test                                 # 1398 tests
python3 tools/parity.py                    # CLI parity vs /usr/bin/yt-dlp
python3 tools/validate_extractor.py --all  # extractor fixtures vs yt-dlp reference
python3 tools/gen_registry.py --check      # extractor registry is up to date
python3 tools/test_tools.py                # tooling unit tests
```

Adding an extractor: write `extractors/<name>.blood` with an `@bdlp-extractor` header plus
`<name>_suitable` / `<name>_extract`, add `extractors/<name>_tests.blood`, capture a fixture with
`python3 tools/capture_fixture.py`, run `python3 tools/gen_registry.py`, then validate with
`python3 tools/validate_extractor.py`. [`GUIDE.md`](GUIDE.md) documents the full mapping from
yt-dlp's `InfoExtractor` API to Blood.

## Credits & license

- Ported from [yt-dlp](https://github.com/yt-dlp/yt-dlp) and its predecessor youtube-dl. All credit
  for the original design, CLI and test suite goes to their authors.
- Written in [Blood](https://blood-lang.org).
- Released under the [Unlicense](LICENSE), public domain, same as yt-dlp.
