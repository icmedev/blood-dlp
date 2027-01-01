# blood-dlp extractor porting guide

Audience: contributors porting extractors from yt-dlp.
The reference extractors in `extractors/` verify everything here: Freesound, Pyvideo, Soundgasm, Vocaroo and Wikimedia.

## 1. What the framework is

| Piece | Path | Role |
|---|---|---|
| Extractor modules | `extractors/<name>.blood` | One file per upstream extractor module. Declares an `@bdlp-extractor` metadata header, `<name>_suitable(url)`, `<name>_extract(url)`, and optional pure `<name>_extract_from_html` / `_from_json` helpers. |
| Generated registry | `extractor_registry.blood` | Emitted by `tools/gen_registry.py` from the metadata headers. Holds the `RegistryEntry` list and the `registry_suitable` / `registry_extract` dispatch. Never edit by hand. |
| Registry integration | `extractors.blood` | `gen_extractors()`, `get_info_extractor()`, `find_extractor_by_name()`, `extractor_suitable()`, `suitable_extractor()` and `extract_with()` include the generated registry. Order: built-in YouTube family and TestURL, then registry entries in filename order, then Generic last. |
| Offline HTTP replay | `fixture_replay.blood` | `HttpClient.Fixture(dir)` layer: serves recorded responses from `fixtures/extractors/<name>/manifest.json` (exact/normalized URL match, follows recorded redirects, supports HEAD). `main.blood` selects it when `BDLP_FIXTURE_DIR` is set. It replays metadata only and does not stream downloads. |
| Fixture capture | `tools/capture_fixture.py` | Runs yt-dlp in-process, records every metadata request/response into `fixtures/extractors/<name>/` and saves the sanitized yt-dlp info dict as `reference.json`. |
| Validator | `tools/validate_extractor.py` | Runs the built `blood-dlp` against a fixture (offline) or a live URL and compares it with the yt-dlp reference field by field. `--write-validation` stores `validation.json` in the fixture dir. |
| Compatibility tracker | `tools/extractor_inventory.py` writes `EXTRACTOR_COMPAT.md` and `EXTRACTOR_COMPAT.json` | Inventory of all yt-dlp extractor classes: module, `_VALID_URL` count, upstream tests, framework readiness, ported, fixture-validated. |

Gates:

```sh
blood check
blood lint
blood test < /dev/null
blood build bdlp.main -o blood-dlp
python3 tools/parity.py
```

## 2. Module convention

One file `extractors/<name>.blood` in namespace `bdlp`. Subdirectories work: Blood loads every `.blood` under the package root and discovers sibling `*_tests.blood` files in subfolders.

```blood
namespace bdlp

// @bdlp-extractor ie_key="Vocaroo" name="Vocaroo" suitable="vocaroo_suitable" extract="vocaroo_extract" valid_url="https?://(?:www\\.)?(?:vocaroo\\.com|voca\\.ro)/(?:embed/)?(?P<id>\\w+)"
//
// Port of yt_dlp/extractor/vocaroo.py (VocarooIE).
// Upstream test: https://vocaroo.com/1de8yA3LNe77

pub const VOCAROO_IE_KEY: str = "Vocaroo"
pub const VOCAROO_IE_NAME: str = "Vocaroo"
pub const VOCAROO_VALID_URL: str = "https?://(?:www\\.)?(?:vocaroo\\.com|voca\\.ro)/(?:embed/)?(?P<id>\\w+)"

pub fn vocaroo_suitable(url: str) -> bool {
    re_is_match(VOCAROO_VALID_URL, url)
}

pub fn vocaroo_extract(url: str) -> Info needs { HttpClient } fails { DlpError } {
    // ... fetch + parse, return Info ...
}
```

Rules:
- The metadata header is a `//` line comment, not `///`, because `///` must attach to the next item with no blank line. `valid_url` may be written as a raw regex with single backslashes, for example `\.`, or already Blood-escaped with double backslashes. `tools/gen_registry.py` normalizes either spelling into a proper Blood string literal in `extractor_registry.blood`.
- `ie_key` equals yt-dlp's `ie_key()`, which is the class name minus the trailing `IE`: `VocarooIE` becomes `Vocaroo`. `name` equals yt-dlp's `IE_NAME`, for example `wikimedia.org` or `soundgasm`. `ie_key` and `name` must be unique across the registry.
- `suitable(url)` is a regex match on `_VALID_URL` using `re_is_match`. For embed-only extractors with `_VALID_URL = False`, use the embed regex or `false`.
- `extract(url)` returns `Info needs { HttpClient } fails { DlpError }`. Add `std.sys.Stdio` to its `needs` if it calls helpers that need it (`extract_m3u8_formats*`, `parse_mpd_formats*`, `report_warning`). `registry_extract` provides both `HttpClient` and `std.sys.Stdio`. It should reject non-matching URLs with `DlpError.make(.UnsupportedUrl, ...)`.
- Provide a pure helper when practical, such as `<name>_extract_from_html(url, html)` or `<name>_extract_from_json(url, id, json)`, and have `extract` fetch the page and call it. Unit tests can then test the parser directly and the full `extract` path through `HttpClient.Fixture`.
- For multi-IE upstream modules, such as `soundgasm.py` with `SoundgasmIE` and `SoundgasmProfileIE`, either add one file per extractor class or put several `@bdlp-extractor` lines in one file with distinct `ie_key`, `suitable` and `extract` names. The generator sorts by file name, then declaration order.
- Do not modify `extractor_common.blood`, `extractors.blood`, `main.blood` or `ytdl_core.blood` unless the framework is missing something you need. Report it instead.

Adding an extractor:

```sh
# 1. write extractors/<name>.blood (+ extractors/<name>_tests.blood)
python3 tools/gen_registry.py          # regenerates extractor_registry.blood
python3 tools/gen_registry.py --check  # CI-style staleness check
```

## 3. Mapping yt-dlp to Blood

### URL matching and ids

| yt-dlp | Blood |
|---|---|
| `_VALID_URL = r'...'` | `pub const <X>_VALID_URL: str = "..."` (double backslashes) |
| `self.suitable(url)` / `cls.suitable(url)` | `re_is_match(<X>_VALID_URL, url)` |
| `self._match_id(url)` | `re_text_named(<X>_VALID_URL, url.clone(), "id") ?? ""` |
| `self._match_valid_url(url).group('name')` | `re_text_named(<X>_VALID_URL, url.clone(), "name")` |
| `self._match_valid_url(url).group(1)` | `re_text_idx(<X>_VALID_URL, url.clone(), 1u64)` |
| `urllib.parse.unquote(s)` | `url_percent_decode(s, false)` (utils_url) |
| `urllib.parse.urlencode(pairs)` / `update_url_query` | `urlencode_pairs([("k", "v"), ...])` / `update_url_query(url, pairs)`; `update_url_query_opt(url, [(k, Option<str>)])` supports `None` to delete a key (utils_url) |
| `urljoin(base, path)` | `urljoin_local(base, path)` (extractor_common) |

### Fetching

| yt-dlp | Blood |
|---|---|
| `self._download_webpage(url, id, note)` | `ie.download_webpage(url, id, "webpage")?` |
| `self._download_webpage(..., fatal=False)` | `ie.download_webpage_opts(url, id, "webpage", Option.None, false)?` returns `Option<str>` |
| `self._download_webpage_handle(...)` | `ie.download_webpage_handle(url, id, "webpage")?` returns `(str, HttpResponse)` |
| `self._download_json(url, id, ...)` | `ie.download_json(url, id, "JSON metadata", Option.None)?` returns `Json` |
| `self._download_json(..., fatal=False)` | `ie.download_json_opts(url, id, "JSON metadata", Option.None, false)?` returns `Option<Json>` |
| `self._download_json(..., transform_source='strip_jsonp')` | `ie.download_json(url, id, note, .Some("strip_jsonp"))` |
| `self._download_json(..., headers=..., query=..., fatal=...)` | `ie.download_json_full(url, id, note, transform, fatal, headers, query)?` returns `Option<Json>` (`headers: Vec<(str,str)>`, `query: Vec<(str, Option<str>)>`) |
| `self._download_webpage(..., headers=..., query=...)` | `ie.download_webpage_full(url, id, note, expected_status, fatal, headers, query)?` returns `Option<str>`; `ie.download_webpage_handle_full(...)` returns `Option<(str, HttpResponse)>` |
| `self._request_webpage(HEADRequest(url), id, headers=...)` | `HttpClient.fetch(HttpRequest.head(url).with_header("Referer", "..."))?` |
| `self._request_webpage(Request(url, method=...), ...)` | `HttpClient.fetch(HttpRequest.new("GET", url).with_header(...))?` |
| `self._download_xml(url, id)` | `parse_xml_local(ie.download_webpage(url, id, "XML")?, false, true)?` then walk `EcXmlNode`, or `parse_xml` returning `Json`. There is no `download_xml` wrapper yet. |
| `self._download_smil_formats` / `_extract_smil_formats` | `extractor_formats.blood` (`parse_smil_formats_node` etc.) |

### Regex / HTML / JSON helpers (in `extractor_common.blood` unless noted)

| yt-dlp | Blood |
|---|---|
| `self._search_regex(pat, s, name, default=None, fatal=True, group=None)` | `ie.search_regex(pat, s, name, default, fatal)?` returns `Option<str>`; named/other group: `ie.search_regex_group(pat, s, name, default, fatal, group)?` |
| `self._html_search_regex(pat, html, name, ...)` | `ie.html_search_regex(pat, html, name, default, fatal)?` (cleans HTML) |
| `self._search_regex([pat1, pat2], ...)` (list) | try patterns in order, first `Some` |
| `self._og_search_title/description/thumbnail/video_url(html)` | `ie.og_search_title/description/thumbnail/video_url(html, default, fatal)?` |
| `self._og_search_property(prop, html, ...)` | `ie.og_search_property(prop, html, default, fatal)?` |
| `self._html_search_meta(query, html, ...)` | `ie.html_search_meta(query, html, default, fatal)?` (single query; `html_search_meta_any` for a list) |
| `self._html_extract_title(html)` | `ie.html_extract_title(html)` returns `Option<str>` |
| `self._hidden_inputs(html)` | `ie.hidden_inputs(html)` returns `Vec<(str, str)>` |
| `self._search_json(pat, text, var, id, default=..., fatal=...)` | `ie.search_json(text, var, default, fatal)?` (note: `var` is the start pattern; returns `Json`; default is `Option<Json>`) |
| `self._parse_json(text, id, ...)` | `ie.parse_json(text)?` or `parse_json_local(text, true, true)?` |
| `self._parse_xml(text, name, fatal)` | `ie.parse_xml(xml_string, name, fatal)` |
| `self._yield_json_ld(html, id)` | `ie.yield_json_ld(html, video_id)` |
| `self._search_json_ld(html, id, default={})` | `ie.search_json_ld(html, video_id)` (fatal version) / `search_json_ld_opts(html, video_id, expected_type, fatal)?` |
| `self._search_nextjs_data(html, id)` | `ie.search_nextjs_data(html, video_id)?` / `search_nextjs_data_opts` |
| `self._search_nextjs_v13_data(html, id)` | `ie.search_nextjs_v13_data(html, video_id)?` |
| `self._search_nuxt_json(html, id)` | `ie.search_nuxt_json(html, video_id)?` / `search_nuxt_json_opts` |
| `get_element_by_class(cls, html)` | `get_element_by_class(cls, html)` (utils.blood) |
| `get_element_by_id(id, html)` | `get_element_by_attribute("id", id, html)` (utils.blood) |
| `get_element_by_attribute(attr, val, html)` | `get_element_by_attribute(attr, val, html)` (utils.blood) |
| `clean_html(s)` | `clean_html_local(s)` |
| `mimetype2ext(mt)` | `mimetype2ext_local(mt)` returns `Option<str>` |
| `parse_codecs(s)` | `parse_codecs_info(s)` returns `Info`; read `info_get_str(ci, "vcodec")` / `"acodec"` |
| `parse_iso8601(s)` / `unified_timestamp(s)` | `parse_iso8601_local(s)` / `unified_timestamp_local(Some(s))` returns `Option<i64>`; `unified_timestamp_local` handles ISO 8601, RFC 2822 and HTTP Last-Modified dates |
| `truncate_string(s, left, right=0)` | `truncate_string(s, left, right)` (utils.blood; byte/UTF-8-safe) |
| `unified_strdate(s)` | `unified_strdate(s)` (utils_time) |
| `int_or_none(v, scale=...)` | `ec_parse_i64_opt(s)` / `jget_i64`; for scale use floor division (see pitfalls) |
| `float_or_none(v, scale=...)` | `ec_parse_f64_opt(s)` / `jget_f64`; divide by scale as `f64` |
| `url_or_none(v)` | `url_or_none_local(Some(v))` |
| `determine_ext(url)` | `determine_ext_local(url)` / `determine_ext_opt(url, default)` |
| `self._extract_m3u8_formats(...)` | `ie.extract_m3u8_formats(url, id)?` returns `Vec<Info>`; full params: `ie.extract_m3u8_formats_opts(url, id, ext, entry_protocol, m3u8_id, live, fatal, headers, query)` (extractor_formats) |
| `self._extract_m3u8_formats_and_subtitles(...)` | `ie.extract_m3u8_formats_and_subtitles_opts(url, id, ext, entry_protocol, m3u8_id, live, fatal, headers, query)` / `_and_subtitles`; an `ext` of None falls back to `m4a` (audio-only) or `mp4` |
| `self._extract_mpd_formats(...)` | `ie.extract_mpd_formats(url, id)?` / `extract_mpd_formats_and_subtitles`; full params: `ie.extract_mpd_formats_opts(url, id, mpd_id, fatal, headers, query)` / `extract_mpd_formats_and_subtitles_opts(...)` |
| `self._extract_akamai_formats_and_subtitles(manifest_url, id, hosts)` | `ie.extract_akamai_formats_and_subtitles(manifest_url, id, hosts)` returns `(Vec<Info>, Info)`; `hosts` is an `Info` with optional `hds`, `hls` and `http` keys |
| `self._get_tokenized_src(url, id, format_id)` in SRGSSR | `ie.get_tokenized_src(url, id, format_id)` returns `str` |
| `self._merge_subtitles(target, source)` | `merge_subtitles(target, source)` / `ie.merge_subtitles(target, source)` returns the merged `Info` |
| `self._extract_ism_formats(...)` / `_extract_f4m_formats(...)` / `_extract_xspf_playlist(...)` | same names in extractor_formats; `ie.extract_f4m_formats_opts(url, id, f4m_id, fatal)` for id/fatal |
| `self._parse_html5_media_entries(...)` / `_parse_jwplayer_data(...)` | **Not exported yet.** Private copies exist in `generic.blood` (`g_parse_html5_media_entries`, `g_parse_jwplayer_data`); promote them to `extractor_common.blood` before porting sites that need them |
| `traverse_obj(data, ...)` | hand-written navigation with `j_obj_get`, `j_as_str`, `j_as_list`, `j_as_i64`, `j_as_f64`, `j_as_object`, `jget_i64`, `jget_f64`, `ec_jget_str` |

JSON value constructors: `Json.str(s)`, `Json.int(i)`, `Json.float(f)`, `Json.bool(b)`, `Json.Null`, `Json.list(v)`, `Info.new()` + `info.set(key, value)` / `Info.to_json()`.

### Results

`extract_with(ie_key, url)` returns `Info` rather than `IeResult`, so extractors return `Info` directly:

- Single video: `id` and either a `formats` list of `Info` dicts or `url` and `ext`, plus `title`, `uploader`, `duration`, `timestamp`, `thumbnail`, `description` and other fields. `title: ""` is legal; the core fills `<extractor> video #<id>` when the title is empty.
- URL redirect result: `{ "_type": "url", "url": "...", "ie_key": "Youtube" }` as an entry in a playlist, or top-level `_type: "url_transparent"` with extra fields.
- Playlist: `_type: "playlist"`, `id`, `entries: Json.List([...])`, optional `title`, `webpage_url`. Entries are either direct video dicts (`id`, `url`, `title`, ...) or `{_type: "url", url, ie_key}`.
- The core fills: `extractor`, `extractor_key`, `webpage_url`, `original_url`, `ext` (from URL), `protocol` (`determine_protocol` semantics), `upload_date` from `timestamp`, `display_id` from `id`, `format_id` numbering, format sorting, `title` fallback. Set `webpage_url` in the extractor only if it differs from the requested URL.

### Errors, login, geo

| yt-dlp | Blood |
|---|---|
| `raise ExtractorError('Unable to extract X')` | `fail DlpError.make(.Extractor, "Unable to extract X")` |
| `self.raise_login_required(msg)` | `ie.raise_login_required(msg)` (fails `.Login`) |
| `self.raise_geo_restricted(msg)` | `ie.raise_geo_restricted(msg)` (fails `.Geo`) |
| `self.raise_no_formats(info, msg)` | `ie.raise_no_formats(info, msg)` (fails `.NoFormats`) |
| `self.raise_unsupported_url(msg)` | `ie.raise_unsupported_url(msg)` (fails `.UnsupportedUrl`) |
| `self.report_warning(msg)` | `ie.report_warning(msg)` (needs `std.sys.Stdio`; add to signature if used) |
| `self._search_regex(..., default=None, fatal=False)` | pass `default: Option.None, fatal: false` and handle `Option<str>` |

For login/geo responses: detect the marker (e.g. JSON error code / HTML text), then `fail DlpError.make(.Login, "...")` or `.Geo`. Do not silently return an empty info dict; the CLI prints `ERROR: <msg>` and maps the error kind.

## 4. Offline fixture workflow

```sh
# 1. capture: one run, no retries; bodies capped at 1 MB
python3 tools/capture_fixture.py "https://example.com/video/123" --name example
#   writes fixtures/extractors/example/{manifest.json, reference.json, req-NN.*}
#   playlist extractors: add --flat-playlist (records the flag in manifest.json)
#   yt-dlp source: a yt-dlp checkout (set YTDLP_SRC or pass --yt-dlp-src)

# 2. port extractors/example.blood, add extractors/example_tests.blood, regenerate registry
python3 tools/gen_registry.py

# 3. gates
blood check
blood test extractors/example_tests.blood < /dev/null
blood build bdlp.main -o blood-dlp

# 4. validate offline against the yt-dlp reference
python3 tools/validate_extractor.py --fixture example --write-validation
python3 tools/validate_extractor.py --all          # every fixture
python3 tools/validate_extractor.py --url URL      # live comparison against /usr/bin/yt-dlp

# 5. refresh compat tracker
python3 tools/extractor_inventory.py
```

Fixture layout:

```
fixtures/extractors/<name>/
  manifest.json    { schema, extractor, url, yt_dlp_version, flags.flat_playlist,
                     requests: [{url, method, status, content_type, headers, file, size}], warnings }
  reference.json   sanitized yt-dlp info dict (no cookies/http_headers/requested_downloads/epoch)
  req-NN.<ext>     captured response bodies (<= 1 MB each; media bodies are never saved)
  validation.json  written by validate_extractor.py --write-validation (ok/passed/failed/fields)
```

`capture_fixture.py` records redirect hops (`301`/`302`/`307`/`308` with `Location`) and the final 200 under its final URL; `HttpClient.Fixture` replays the chain. `HEAD` responses keep headers (e.g. Vocaroo's `x-bz-upload-timestamp`). Bodies over `--max-bytes` (default 1 MB) fail unless `--allow-truncate`; media content types are recorded without a body. POST/PUT/PATCH requests are deduplicated by `(method, url, request body)` and the body is stored as `request_body` in the manifest; `HttpClient.Fixture` matches `request_body` so per-video POST responses replay distinctly.

Offline test pattern (see `extractors/*_tests.blood`):

```blood
test "example: extract via fixture replay layer" {
    provide { std.sys.Host, http.Client.Stub(.empty()), HttpClient.Fixture("fixtures/extractors/example") } {
        let info: Info = example_extract("https://example.com/video/123")?
        assert info.get_str("id") == .Some("123")
    }
}

test "example: parser against captured fixture" {
    provide { std.sys.Host } {
        let html: str = std.sys.Fs.read_text("fixtures/extractors/example/req-01.html")?
        let info: Info = example_extract_from_html("https://example.com/video/123", html)?
        assert info.get_str("title") == .Some("...")
    }
}
```

`validate_extractor.py` compares: `_type`, `id`, `title`, `duration`, `uploader`, `uploader_id`, `upload_date`, `timestamp`, `description`, `ext`, `thumbnail`, `license`, `view_count`, `display_id`, `webpage_url`, `categories`, `tags`; `formats` count + per-format `format_id/ext/width/height/tbr/vcodec/acodec/protocol/format_note/quality/filesize/url`; `subtitles` languages + ext lists; playlist `entries` count + per-entry `_type/id/title/url/ie_key/ext/thumbnail/description`. Floats compare within 0.01.

## 5. Compatibility tracking

`python3 tools/extractor_inventory.py` scans a yt-dlp source checkout with Python's abstract syntax tree parser. It reads `yt_dlp/extractor/**/*.py` from `--yt-dlp-src` or `YTDLP_SRC` and writes:

- `EXTRACTOR_COMPAT.json`: per-IE `{ie_key, ie_name, class, module, valid_urls, module_tests, url_match_tests, upstream_tests, framework_ready, missing_helpers, direct_base, ported, ported_file, fixture, fixture_validated, notes}` plus a summary.
- `EXTRACTOR_COMPAT.md`: summary table, ported table, candidate shortlist (framework-ready, tested and unported, top 50 by test count), and full inventory table.

`framework_ready` values:
- `yes`: direct `InfoExtractor` subclass whose `self._helper` calls are all in the supported helper set from `extractor_common.blood`, `extractor_formats.blood` and documented extras.
- `partial`: some helpers are missing; the notes list them.
- `needs-base`: subclasses another extractor (`base=<Class>`); port the base first.
- `base`: abstract base class (`*BaseIE`).

Snapshot (yt-dlp 2026.12.12): 2042 IE classes across 943 modules, 1775 `_VALID_URL` patterns, 6204 module test cases and 14 `test_all_urls.py` methods; 742 framework-ready, 220 partial, 798 needs-base, 282 base; 194 ported and 87 fixture-validated (89 fixtures captured).

## 6. Porting recipe

1. Pick targets from the **Candidate shortlist** in `EXTRACTOR_COMPAT.md` where `framework_ready = yes`, `upstream_tests > 0` and the extractor is not ported. Prefer single-page HTML/JSON extractors with a live upstream test URL.
2. Capture: `python3 tools/capture_fixture.py <url> --name <name>`; confirm `reference.json` has the fields you expect and every `req-NN.*` is <= 1 MB. If the upstream test URL is dead/403/404, pick another extractor or another test case in the same module.
3. Port into `extractors/<name>.blood` following sections 2 and 3. Name functions and constants `<snake>_suitable`, `<snake>_extract`, `<SNAKE>_IE_KEY` and so on. Use `snake` from the upstream module or IE name.
4. Write `extractors/<name>_tests.blood` with URL matching for positive and negative cases, a pure parser test against the fixture file, a full `extract` test under `HttpClient.Fixture`, and registry dispatch where `suitable_extractor(url)` returns the expected `ie_key`.
5. `python3 tools/gen_registry.py`; run `blood check`, `blood test extractors/<name>_tests.blood < /dev/null`, `blood build bdlp.main -o blood-dlp`; run `python3 tools/validate_extractor.py --fixture <name> --write-validation` until PASS.
6. `python3 tools/extractor_inventory.py` to refresh the compatibility tracker (include the fixture directory and `validation.json` in your change).
7. Run the full gates before submitting: `blood check`; `blood lint`, which exits 0 with only the 5 pre-existing utils.blood advices; `blood test < /dev/null` with all tests passing; the build; and `python3 tools/parity.py` at 15/15.

Do not:
- edit `extractor_registry.blood` by hand (regenerate);
- edit `extractor_common.blood` / `extractors.blood` / `main.blood` / `ytdl_core.blood` unless the framework is missing something you need (report missing helpers instead);
- download media, stress loops, or fixtures > 1 MB.

## 7. Blood pitfalls found while porting

- No `let mut`: locals are mutable; write `let x: T = ...` then `x = ...`.
- Free functions that mutate an `Info` (`info_set_str`, `info_set_int`, `info_set_f64`, ...) need `mut info` at the call site (`info_set_str(mut info, "id", id)`), or just use methods: `info.set("id", Json.str(id))` (dot `mut` is automatic). Functions taking `mut f: Info` must be declared `mut f` in the signature and called with `mut f`.
- `///` doc comments must attach to the next item (no blank line between). Module metadata uses `// @bdlp-extractor ...` line comments.
- Propagate fallible helpers with `?` (e.g. `soundgasm_extract_from_html(url, webpage)?`); the compiler refuses silently dropped `DlpError`.
- Tests calling functions with `needs { HttpClient }` must provide `HttpClient.Live` or `HttpClient.Fixture(...)`; `extract_with` also needs `std.sys.Stdio`, provided by `std.sys.Host`.
- Regex crate limitations: no lookahead/lookbehind or backreferences (`(?!...)`, `(?P=q)`, `\1`). Rewrite patterns: e.g. Soundgasm's `m4a\s*:\s*(["'])(?P<url>(?:(?!\1).)+)\1` became `(?s)m4a\s*:\s*["']([^"']+)["']`. `(?s)`, `(?i)`, named groups, non-greedy and `\b` work.
- `re_replace_all` does not expand capture groups (`$1` is literal). Do group substitution with `re_first_group("^prefix(rest)", s)` and use the returned group.
- `re_text_named` / `re_text_idx` return `Option<str>`; `re_first_group` returns the first non-empty capture group (or group 0 if no groups).
- Integer division truncates toward zero; Python `//` floors. yt-dlp's `int_or_none(v, scale=1000)` uses floor division. For negative values, for example Wikimedia bandwidth `-1` producing `tbr: -1`, use `(b - 999) / 1000` when `b < 0` (see `wikimedia_floor_div1000`).
- `find` fallback idiom: `let i: u64 = s.find("x") ?? std.u64.MAX`; slicing is byte-based `s[a..b].clone()`; views must be `.clone()`d when stored/returned past their lender (`v.clone()` in match arms over borrowed `Json`).
- Blood regex patterns in metadata comments and constants need double backslashes (`\\.`, `\\s`, `\\d`), and quotes escaped as `\"`.
- `str.length` is bytes (`len()`); compare with `0u64` explicitly.
- `Info.get("k")` returns `Option<Json>`; JSON `null` is `Json.Null`, missing key is `.None`. `info.get_str(...)` returns `.None` for non-strings and null. `parse_json_local(text, true, true)?` parses leniently.
- The `match` wildcard arm is `_ =>`, not `._ =>`.

## 8. Reference extractors

| Extractor | Fixture | Validation | Notes |
|---|---|---|---|
| `Freesound` (`freesound`) | `fixtures/extractors/freesound` | PASS | HTML `og:audio` and Open Graph tags, redirect chain 301, 301, 200, 2 formats (lq/hq) |
| `Pyvideo` (`pyvideo`) | `fixtures/extractors/pyvideo` | PASS | JSON from raw.githubusercontent.com, playlist result with direct and url entries |
| `Soundgasm` (`soundgasm`) | `fixtures/extractors/soundgasm` | PASS | HTML regex, `http` to `https` redirect replay |
| `Vocaroo` (`Vocaroo`) | `fixtures/extractors/vocaroo` | PASS | HEAD request headers (`x-bz-upload-timestamp`), timestamp and upload_date |
| `Wikimedia` (`wikimedia.org`) | `fixtures/extractors/wikimedia` | PASS | MediaWiki API JSON, 7 formats with codecs/ext/tbr, 3 subtitle languages, extmetadata, 16 categories |

