# Blood maintenance commands

Run these commands in the repository root with Blood 0.0.30. The maintenance package and its tests are independent of the player executable.

```sh
blood pkg fetch
blood build bdlp.main --release --frozen --offline -o blood-dlp
(
    cd tools
    blood pkg fetch
    blood check
    blood lint
    blood test
    mkdir -p .blood
    blood build dlptools.main --release -o .blood/tools
)
tools/.blood/tools registry --check
tools/.blood/tools validate --all
```

## Extractors

- `registry` regenerates extractor_registry.blood using [the template](registry.template). Use `--check` to detect stale output or `--list` to inspect the headers. Alternate directories and destinations use `--extractor-dir DIR --out FILE`.
- `validate --fixture NAME` runs a single captured fixture. Repeat the flag to select multiple fixtures or use `--all`. Add `--write-validation` to update each validation.json. Use `--json` for the full reports or `--verbose` to print all fields. Select the executable with `--binary PATH`.
- `inventory --yt-dlp-src DIR` scans the extractor classes and test declarations in a yt-dlp checkout. The default location is `$YTDLP_SRC` or `~/yt-dlp-src`. Use `--json-out FILE` and `--md-out FILE` to override the EXTRACTOR_COMPAT reports. The scanner reads conventional class definitions and literal lists without executing Python. Computed declarations, unusual indentation and multiline signatures can affect counts. A packaged install may omit the test_all_urls.py module.
- `parity [--only NAME] [--json]` uses parity_cases.json. Select an alternate file with `--cases FILE` or inspect cases with `--list`. Use `--blood-dlp PATH` to compare another build. CI pins the standalone 2026.12.06 reference because help text varies between versions.

Parity, `validate --url URL` and `capture URL --name NAME` use an external reference executable. Specify `--yt-dlp PATH` or put yt-dlp on PATH. No Python installation is needed with a standalone reference. Capture and live validation support `--flat-playlist` and `--timeout SECONDS`.

Capture runs the reference executable with page dumps and HTTP tracing enabled. It writes a sanitized reference and base64-decoded metadata pages under `fixtures/extractors` or `--out DIR`. It preserves simple POST bodies, redirects and HEAD probes. It omits media content and retains only content type, location, date, last-modified and upload timestamp response headers. Missing metadata dumps, unresolved redirects or unsupported binary POST bodies can prevent capture. Check site-specific headers before replay. Use `--max-bytes N` to adjust the 1 MB limit and `--allow-truncate` for oversized pages.

Existing fixtures require `--force` to replace recorded files. This removes the previous validation report and obsolete generated response files listed in the previous manifest. Review URLs, POST bodies and responses for private data before sharing.

## Benchmarks

All benchmark commands use temporary media and return a nonzero status on a failed sample. For offline runs against the local binary only, use the following forms. The flags `--out-json FILE` and `--out-md FILE` select report destinations. By default the hot path prints its table and the other suites also update the corresponding `tools/bench_*_results` files.

```sh
tools/.blood/tools bench-hotpath --runs 5
tools/.blood/tools bench-playlists --skip-live --skip-yt-dlp
tools/.blood/tools bench-memory --skip-live --skip-yt-dlp
tools/.blood/tools bench-downloads --skip-live --skip-yt-dlp
tools/.blood/tools bench-concurrency --ns 1,2,4,8 --skip-yt-dlp
```

The reports share a cases table with wall time, peak resident memory, output size, SHA-256 and errors for each binary. Peak memory comes from the system time command on macOS or GNU time on Linux and is zero when unavailable. Historical benchmark files have the previous report layout. The concurrency run checks every download against the full expected HLS payload with a 60 ms delay per segment.

Use `--playlist-entries N` and `--video-formats N` to vary the generated metadata. The hot path accepts a second binary with `--baseline PATH`. The download suite accepts `--local-bytes N`, `--skip-local` and `--formats 160,251`. Live cases use `--url URL` or `--playlist-url URL` and `--sleep SECONDS`. Choose material you are authorized to use.
