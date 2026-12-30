#!/usr/bin/env python3
"""Validate a Blood extractor against a yt-dlp reference info dict.

Two modes:
  --fixture DIR|NAME   replay a captured fixture (fixtures/extractors/<name>/) offline:
                       runs `blood-dlp --simulate --skip-download --dump-single-json URL`
                       with BDLP_FIXTURE_DIR set to the fixture directory, then compares
                       the output to the fixture's reference.json (captured from yt-dlp).
  --url URL            live mode: run yt-dlp and blood-dlp on the URL and compare.
  --all                validate every fixture under fixtures/extractors/.

Comparison prints PASS/FAIL per field:
  top-level: _type, id, title, duration, uploader, uploader_id, upload_date,
             timestamp, description, ext, thumbnail, license, view_count,
             display_id, webpage_url, categories, tags
  formats:   count, then per-format format_id, ext, width, height, tbr, vcodec,
             acodec, protocol, format_note, quality, filesize, url
  playlist:  entry count, then per-entry _type, id, title, url, ie_key, ext,
             thumbnail, description
  subtitles: language keys + per-language ext list

Usage:
    python3 tools/validate_extractor.py --fixture soundgasm
    python3 tools/validate_extractor.py --all
    python3 tools/validate_extractor.py --url https://vocaroo.com/1de8yA3LNe77
    python3 tools/validate_extractor.py --all --json
    python3 tools/validate_extractor.py --all --write-validation
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BIN = os.path.join(ROOT, "blood-dlp")
DEFAULT_YTDLP = "/usr/bin/yt-dlp"
FIXTURE_ROOT = os.path.join(ROOT, "fixtures", "extractors")

TOP_FIELDS = [
    "_type", "id", "title", "duration", "uploader", "uploader_id", "upload_date",
    "timestamp", "description", "ext", "thumbnail", "license", "view_count",
    "display_id", "webpage_url", "categories", "tags",
]
FORMAT_FIELDS = [
    "format_id", "ext", "width", "height", "tbr", "vcodec", "acodec",
    "protocol", "format_note", "quality", "filesize", "url",
]
ENTRY_FIELDS = ["_type", "id", "title", "url", "ie_key", "ext", "thumbnail", "description"]
STRICT_FLOAT_TOL = 0.01


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def values_equal(want, got):
    if want is None and got is None:
        return True
    if is_num(want) and is_num(got):
        if abs(float(want) - float(got)) <= max(STRICT_FLOAT_TOL, abs(float(want)) * 1e-9):
            return True
        return False
    if isinstance(want, list) and isinstance(got, list):
        if len(want) != len(got):
            return False
        return all(values_equal(a, b) for a, b in zip(want, got))
    return want == got


def fmt_val(v):
    if isinstance(v, str) and len(v) > 90:
        return json.dumps(v[:87] + "...")
    return json.dumps(v, ensure_ascii=False)


class Report:
    def __init__(self, label):
        self.label = label
        self.rows = []  # (level, field, ok, detail)
        self.passed = 0
        self.failed = 0

    def check(self, field, want, got):
        ok = values_equal(want, got)
        if ok:
            self.passed += 1
            self.rows.append(("PASS", field, True, fmt_val(got)))
        else:
            self.failed += 1
            self.rows.append(("FAIL", field, False, f"got={fmt_val(got)} want={fmt_val(want)}"))

    def info(self, field, detail):
        self.rows.append(("INFO", field, True, detail))

    def error(self, msg):
        self.failed += 1
        self.rows.append(("FAIL", "<error>", False, msg))

    @property
    def ok(self):
        return self.failed == 0 and len(self.rows) > 0

    def render(self, verbose=False):
        out = [f"== {self.label} =="]
        for level, field, ok, detail in self.rows:
            if level == "INFO" and not verbose:
                continue
            out.append(f"[{level}] {field}: {detail}")
        out.append(f"result: {'PASS' if self.ok else 'FAIL'} ({self.passed} passed, {self.failed} failed)")
        return "\n".join(out)

    def to_dict(self):
        return {
            "label": self.label,
            "ok": self.ok,
            "passed": self.passed,
            "failed": self.failed,
            "rows": [
                {"level": lvl, "field": f, "ok": ok, "detail": d}
                for lvl, f, ok, d in self.rows
            ],
        }


def compare_info(ref, got, label):
    rep = Report(label)
    if not isinstance(ref, dict):
        rep.error("reference is not a JSON object")
        return rep
    if not isinstance(got, dict):
        rep.error("blood-dlp output is not a JSON object")
        return rep

    ref_type = ref.get("_type") or "video"
    got_type = got.get("_type") or "video"
    rep.check("_type", ref_type, got_type)

    for field in TOP_FIELDS:
        if field == "_type":
            continue
        if field not in ref and field not in got:
            continue
        rep.check(field, ref.get(field), got.get(field))

    # formats
    ref_formats = ref.get("formats")
    got_formats = got.get("formats")
    if isinstance(ref_formats, list):
        if not isinstance(got_formats, list):
            rep.check("formats.count", len(ref_formats), None)
        else:
            rep.check("formats.count", len(ref_formats), len(got_formats))
            for i in range(min(len(ref_formats), len(got_formats))):
                rf = ref_formats[i] if isinstance(ref_formats[i], dict) else {}
                gf = got_formats[i] if isinstance(got_formats[i], dict) else {}
                for field in FORMAT_FIELDS:
                    if field not in rf and field not in gf:
                        continue
                    rep.check(f"formats[{i}].{field}", rf.get(field), gf.get(field))

    # subtitles
    ref_subs = ref.get("subtitles")
    if isinstance(ref_subs, dict):
        got_subs = got.get("subtitles") if isinstance(got.get("subtitles"), dict) else {}
        rep.check("subtitles.count", len(ref_subs), len(got_subs))
        rep.check("subtitles.languages", sorted(ref_subs.keys()), sorted(got_subs.keys()))
        for lang in sorted(ref_subs.keys()):
            if lang not in got_subs:
                continue
            rf = ref_subs[lang] if isinstance(ref_subs[lang], list) else []
            gf = got_subs[lang] if isinstance(got_subs[lang], list) else []
            rep.check(f"subtitles.{lang}.count", len(rf), len(gf))
            rep.check(
                f"subtitles.{lang}.exts",
                [x.get("ext") if isinstance(x, dict) else None for x in rf],
                [x.get("ext") if isinstance(x, dict) else None for x in gf],
            )

    # playlists
    ref_entries = ref.get("entries")
    if isinstance(ref_entries, list):
        got_entries = got.get("entries") if isinstance(got.get("entries"), list) else None
        if got_entries is None:
            rep.check("entries.count", len(ref_entries), None)
        else:
            rep.check("entries.count", len(ref_entries), len(got_entries))
            for i in range(min(len(ref_entries), len(got_entries))):
                re_ = ref_entries[i] if isinstance(ref_entries[i], dict) else {}
                ge_ = got_entries[i] if isinstance(got_entries[i], dict) else {}
                for field in ENTRY_FIELDS:
                    if field not in re_ and field not in ge_:
                        continue
                    rep.check(f"entries[{i}].{field}", re_.get(field), ge_.get(field))
    return rep


def run_cmd(args, env, timeout):
    try:
        proc = subprocess.run(
            args, cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout, env=env,
        )
    except subprocess.TimeoutExpired:
        return None, f"timeout after {timeout}s: {' '.join(args)}"
    except FileNotFoundError:
        return None, f"binary not found: {args[0]}"
    return proc, None


def run_dump(binary, url, flat, timeout, fixture_dir=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["NO_COLOR"] = "1"
    if fixture_dir:
        env["BDLP_FIXTURE_DIR"] = os.path.abspath(fixture_dir)
    args = [binary, "--ignore-config", "--simulate", "--skip-download", "--dump-single-json", "--no-warnings"]
    if flat:
        args.append("--flat-playlist")
    args.append(url)
    proc, err = run_cmd(args, env, timeout)
    if err:
        return None, err
    stdout = proc.stdout.decode("utf-8", "replace")
    stderr = proc.stderr.decode("utf-8", "replace")
    if proc.returncode != 0:
        return None, f"exit {proc.returncode}: {stderr.strip()[:500] or stdout.strip()[:500]}"
    try:
        return json.loads(stdout), None
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON output ({exc}): {stdout.strip()[:300]}"


def validate_fixture_dir(fixture_dir, args):
    manifest_path = os.path.join(fixture_dir, "manifest.json")
    ref_path = os.path.join(fixture_dir, "reference.json")
    if not os.path.isfile(manifest_path) or not os.path.isfile(ref_path):
        rep = Report(os.path.relpath(fixture_dir, ROOT))
        rep.error("manifest.json or reference.json missing")
        return rep, None
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    with open(ref_path, "r", encoding="utf-8") as f:
        ref = json.load(f)
    url = manifest.get("url", "")
    flat = bool(manifest.get("flags", {}).get("flat_playlist", False))
    got, err = run_dump(args.binary, url, flat, args.timeout, fixture_dir=fixture_dir)
    label = f"{manifest.get('extractor', os.path.basename(fixture_dir))} ({os.path.relpath(fixture_dir, ROOT)})"
    if err:
        rep = Report(label)
        rep.error(f"blood-dlp failed: {err}")
        return rep, {"manifest": manifest, "got": None}
    rep = compare_info(ref, got, label)
    return rep, {"manifest": manifest, "got": got}


def validate_live_url(url, args):
    flat = args.flat_playlist
    got, err = run_dump(args.binary, url, flat, args.timeout)
    if err:
        rep = Report(url)
        rep.error(f"blood-dlp failed: {err}")
        return rep
    ref, yerr = run_dump(args.yt_dlp, url, flat, args.timeout)
    if yerr:
        rep = Report(url)
        rep.error(f"yt-dlp failed: {yerr}")
        return rep
    return compare_info(ref, got, url)


def main():
    ap = argparse.ArgumentParser(description="Validate a Blood extractor against a yt-dlp reference info dict")
    ap.add_argument("--fixture", action="append", default=[], help="fixture directory or name under fixtures/extractors/")
    ap.add_argument("--all", action="store_true", help="validate every fixture under fixtures/extractors/")
    ap.add_argument("--url", action="append", default=[], help="live URL to compare against yt-dlp")
    ap.add_argument("--flat-playlist", action="store_true", help="pass --flat-playlist (live URL mode)")
    ap.add_argument("--binary", default=DEFAULT_BIN, help="blood-dlp binary path")
    ap.add_argument("--yt-dlp", default=DEFAULT_YTDLP, help="yt-dlp binary for live mode")
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--json", action="store_true", help="print machine-readable JSON")
    ap.add_argument("--verbose", "-v", action="store_true", help="also print INFO rows")
    ap.add_argument("--write-validation", action="store_true", help="write validation.json into each validated fixture dir")
    args = ap.parse_args()

    fixture_dirs = []
    if args.all:
        if os.path.isdir(FIXTURE_ROOT):
            for name in sorted(os.listdir(FIXTURE_ROOT)):
                d = os.path.join(FIXTURE_ROOT, name)
                if os.path.isdir(d):
                    fixture_dirs.append(d)
    for f in args.fixture:
        if os.path.isdir(f):
            fixture_dirs.append(os.path.abspath(f))
        elif os.path.isdir(os.path.join(FIXTURE_ROOT, f)):
            fixture_dirs.append(os.path.join(FIXTURE_ROOT, f))
        elif os.path.isdir(os.path.join(ROOT, f)):
            fixture_dirs.append(os.path.abspath(os.path.join(ROOT, f)))
        else:
            print(f"error: fixture not found: {f}", file=sys.stderr)
            return 2

    if not fixture_dirs and not args.url:
        ap.print_help()
        return 2

    reports = []
    for d in fixture_dirs:
        rep, ctx = validate_fixture_dir(d, args)
        reports.append(rep)
        if args.write_validation and ctx is not None:
            payload = {
                "ok": rep.ok,
                "passed": rep.passed,
                "failed": rep.failed,
                "extractor": ctx["manifest"].get("extractor"),
                "url": ctx["manifest"].get("url"),
                "fields": [
                    {"level": lvl, "field": f, "ok": ok, "detail": det}
                    for lvl, f, ok, det in rep.rows if lvl != "INFO"
                ],
            }
            with open(os.path.join(d, "validation.json"), "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.write("\n")
    for url in args.url:
        reports.append(validate_live_url(url, args))

    if args.json:
        print(json.dumps({
            "ok": all(r.ok for r in reports),
            "results": [r.to_dict() for r in reports],
        }, ensure_ascii=False, indent=2))
    else:
        for r in reports:
            print(r.render(verbose=args.verbose))
            print()
        passed = sum(1 for r in reports if r.ok)
        print(f"validation: {passed}/{len(reports)} fixture(s)/URL(s) passed")
    return 0 if all(r.ok for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
