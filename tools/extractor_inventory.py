#!/usr/bin/env python3
"""Build the extractor compatibility inventory for blood-dlp.

Scans a yt-dlp source checkout (`--yt-dlp-src` or `YTDLP_SRC`) for every
InfoExtractor class, its module, `_VALID_URL` count and upstream test cases
(`_TEST`/`_TESTS`/`_WEBPAGE_TESTS` in the extractor module plus
`test/test_all_urls.py` URL-matching methods), then cross-references:

  - `extractors/*.blood` + `extractor_registry.blood`  -> ported
  - `fixtures/extractors/<name>/` (manifest + reference + validation.json) -> fixture-validated
  - helper support in Blood (`extractor_common.blood` + `extractor_formats.blood`)
    -> framework-ready: yes | partial | needs-base | base

Writes EXTRACTOR_COMPAT.json and EXTRACTOR_COMPAT.md at the project root.

Usage:
    python3 tools/extractor_inventory.py
    python3 tools/extractor_inventory.py --json-out EXTRACTOR_COMPAT.json --md-out EXTRACTOR_COMPAT.md
"""
import argparse
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_YTDLP_SRC = os.environ.get("YTDLP_SRC") or os.path.expanduser("~/yt-dlp-src")
FIXTURE_ROOT = os.path.join(ROOT, "fixtures", "extractors")

# Helpers whose yt-dlp method name differs from, or is provided outside, the
# `InfoExtractor.<name>` functions in extractor_common.blood / extractor_formats.blood.
EXTRA_SUPPORTED_HELPERS = {
    "suitable", "extract", "match_valid_url", "match_id", "url_result", "playlist_result",
    "parse_m3u8_formats_and_subtitles", "extract_m3u8_formats", "extract_m3u8_formats_and_subtitles",
    "parse_mpd_formats_and_subtitles", "extract_mpd_formats", "extract_mpd_formats_and_subtitles",
    "parse_ism_formats_and_subtitles", "extract_ism_formats_and_subtitles",
    "parse_f4m_formats", "extract_f4m_formats", "parse_xspf", "extract_xspf_playlist",
    "parse_smil_formats", "sort_formats", "check_formats", "remove_duplicate_formats",
    "raise_geo_restricted", "raise_login_required", "raise_no_formats", "raise_unsupported_url",
    "report_warning", "report_error", "to_screen", "get_netrc_login_info",
    "extract", "suitable", "download_webpage", "download_webpage_handle", "download_json",
    "download_webpage_opts", "download_webpage_handle_opts", "download_json_opts",
    "search_regex", "search_regex_group", "html_search_regex", "search_json",
    "html_search_meta", "html_search_meta_any", "html_extract_title", "hidden_inputs",
    "og_search_property", "og_search_property_any", "og_search_title", "og_search_description",
    "og_search_thumbnail", "og_search_video_url", "yield_json_ld", "search_json_ld",
    "request_webpage",  # Blood: HttpClient.fetch(HttpRequest.new(method, url)) / HttpRequest.head(url)
    "yield_json_ld_opts", "search_json_ld_opts", "search_nextjs_data", "search_nextjs_v13_data",
    "search_nuxt_json", "search_nextjs_data_opts", "search_nextjs_v13_data_opts",
    "search_nuxt_json_opts", "parse_json", "parse_json_lenient", "parse_xml",
}


def blood_info_extractor_helpers():
    """Names of yt-dlp `_helper` methods that Blood implements as `InfoExtractor.<helper>`."""
    helpers = set()
    for fn in ("extractor_common.blood", "extractor_formats.blood"):
        path = os.path.join(ROOT, fn)
        if not os.path.isfile(path):
            continue
        text = open(path, "r", encoding="utf-8").read()
        for m in re.finditer(r"^pub fn InfoExtractor\.([a-zA-Z0-9_]+)\s*\(", text, re.M):
            name = m.group(1)
            if name.endswith("_opts") or name.endswith("_base"):
                continue
            helpers.add(name)
    helpers |= EXTRA_SUPPORTED_HELPERS
    return helpers


def parse_blood_registry():
    """ie_key -> {name, source_file} from extractor_registry.blood."""
    out = {}
    path = os.path.join(ROOT, "extractor_registry.blood")
    if not os.path.isfile(path):
        return out
    text = open(path, "r", encoding="utf-8").read()
    for m in re.finditer(
        r'RegistryEntry \{ ie_key: "([^"]+)", name: "([^"]+)", valid_url: "[^"]*", source_file: "([^"]+)" \}', text
    ):
        out[m.group(1)] = {"name": m.group(2), "source_file": m.group(3)}
    return out


def parse_fixtures():
    """ie_key -> {fixture, url, validated, passed, failed} from fixtures/extractors/*."""
    out = {}
    if not os.path.isdir(FIXTURE_ROOT):
        return out
    for name in sorted(os.listdir(FIXTURE_ROOT)):
        d = os.path.join(FIXTURE_ROOT, name)
        if not os.path.isdir(d):
            continue
        manifest_p = os.path.join(d, "manifest.json")
        ref_p = os.path.join(d, "reference.json")
        if not os.path.isfile(manifest_p) or not os.path.isfile(ref_p):
            continue
        try:
            manifest = json.load(open(manifest_p, "r", encoding="utf-8"))
            ref = json.load(open(ref_p, "r", encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        ie_key = ref.get("extractor_key") or ref.get("extractor") or name
        info = {
            "fixture": f"fixtures/extractors/{name}",
            "fixture_name": name,
            "url": manifest.get("url", ""),
            "validated": None,
            "passed": 0,
            "failed": 0,
        }
        val_p = os.path.join(d, "validation.json")
        if os.path.isfile(val_p):
            try:
                val = json.load(open(val_p, "r", encoding="utf-8"))
                info["validated"] = bool(val.get("ok"))
                info["passed"] = int(val.get("passed", 0))
                info["failed"] = int(val.get("failed", 0))
            except (OSError, json.JSONDecodeError):
                pass
        out[ie_key] = info
    return out


def parse_all_urls_tests(src):
    """Count test/test_all_urls.py TestAllURLsMatching methods per IE class/name."""
    path = os.path.join(src, "test", "test_all_urls.py")
    counts = {"classes": {}, "names": {}, "total": 0}
    if not os.path.isfile(path):
        return counts
    try:
        tree = ast.parse(open(path, "r", encoding="utf-8").read())
    except SyntaxError:
        return counts
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != "TestAllURLsMatching":
            continue
        for item in node.body:
            if not isinstance(item, ast.FunctionDef) or not item.name.startswith("test_"):
                continue
            counts["total"] += 1
            src_seg = ast.get_source_segment(open(path, "r", encoding="utf-8").read(), item) or ""
            for cls in set(re.findall(r"\b([A-Z][A-Za-z0-9_]*IE)\b", src_seg)):
                counts["classes"][cls] = counts["classes"].get(cls, 0) + 1
            for lit in set(re.findall(r"['\"]([A-Za-z0-9_:\-.]+)['\"]", src_seg)):
                counts["names"].setdefault(lit.lower(), 0)
                counts["names"][lit.lower()] += 1
    return counts


def collect_classes(src):
    """Parse every extractor module for InfoExtractor classes."""
    extractor_root = os.path.join(src, "yt_dlp", "extractor")
    modules = []
    for dirpath, dirnames, filenames in os.walk(extractor_root):
        dirnames.sort()
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            if fn in ("__init__.py", "common.py", "lazy_extractors.py"):
                continue
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, extractor_root)[:-3].replace(os.sep, ".")
            modules.append((rel, path))

    raw = []
    for mod, path in modules:
        try:
            text = open(path, "r", encoding="utf-8").read()
            tree = ast.parse(text)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = []
            for b in node.bases:
                if isinstance(b, ast.Name):
                    bases.append(b.id)
                elif isinstance(b, ast.Attribute):
                    bases.append(b.attr)
            cls = {
                "class": node.name,
                "module": mod,
                "bases": bases,
                "direct_base": bases[0] if bases else "",
                "ie_name_attr": None,
                "valid_url_count": 0,
                "has_valid_url": False,
                "module_tests": 0,
                "helpers_used": set(),
                "own_methods": set(),
                "imports": [],
            }
            for item in node.body:
                if isinstance(item, ast.Assign):
                    targets = [t.id for t in item.targets if isinstance(t, ast.Name)]
                    val = item.value
                    if "_VALID_URL" in targets:
                        cls["has_valid_url"] = True
                        if isinstance(val, ast.Constant):
                            cls["valid_url_count"] = 1 if isinstance(val.value, str) else 0
                        elif isinstance(val, (ast.List, ast.Tuple)):
                            cls["valid_url_count"] = len(val.elts)
                        else:
                            cls["valid_url_count"] = 1
                    elif "IE_NAME" in targets and isinstance(val, ast.Constant) and isinstance(val.value, str):
                        cls["ie_name_attr"] = val.value
                    elif "_TEST" in targets:
                        if isinstance(val, ast.Dict):
                            cls["module_tests"] += 1
                    elif "_TESTS" in targets or "_WEBPAGE_TESTS" in targets:
                        if isinstance(val, (ast.List, ast.Tuple)):
                            cls["module_tests"] += len(val.elts)
                        elif isinstance(val, ast.Dict):
                            cls["module_tests"] += 1
                elif isinstance(item, ast.ImportFrom):
                    for alias in item.names:
                        cls["imports"].append(alias.name)
                elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    cls["own_methods"].add(item.name)
                    for sub in ast.walk(item):
                        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                            attr = sub.func.attr
                            if attr.startswith("_") and not attr.startswith("__") and isinstance(sub.func.value, ast.Name) and sub.func.value.id == "self":
                                cls["helpers_used"].add(attr)
            raw.append(cls)
    return raw


def build_inventory(src):
    helpers = blood_info_extractor_helpers()
    ported = parse_blood_registry()
    fixtures = parse_fixtures()
    url_tests = parse_all_urls_tests(src)
    raw = collect_classes(src)

    class_names = {c["class"] for c in raw}
    # resolve IE-ness: direct/transitive base is InfoExtractor or an IE-looking base
    ie_cache = {}

    def is_ie(name, depth=0):
        if name == "InfoExtractor":
            return True
        if name in ie_cache:
            return ie_cache[name]
        if depth > 12:
            return False
        target = next((c for c in raw if c["class"] == name), None)
        if target is not None:
            res = any(is_ie(b, depth + 1) for b in target["bases"])
        else:
            res = name.endswith("IE") and name != "InfoExtractor"
        ie_cache[name] = res
        return res

    # subclasses map for base-class detection
    subclasses = {}
    for c in raw:
        for b in c["bases"]:
            subclasses.setdefault(b, []).append(c["class"])

    ie_name_map = {}
    rows = []
    for c in raw:
        if c["class"] == "InfoExtractor" or not is_ie(c["class"]):
            continue
        if not c["bases"]:
            continue
        ie_key = c["class"][:-2] if c["class"].endswith("IE") else c["class"]
        ie_name = c["ie_name_attr"] or ie_key
        if c["ie_name_attr"]:
            ie_name_map[ie_name.lower()] = c["class"]
        is_base = c["class"].endswith("BaseIE") or (c["direct_base"] != "InfoExtractor" and c["class"] in subclasses and c["valid_url_count"] == 0)
        missing = []
        for h in sorted(c["helpers_used"]):
            if h in c["own_methods"]:
                continue
            name = h[1:]  # strip leading underscore
            if name not in helpers:
                missing.append(h)
        if is_base:
            readiness = "base"
        elif c["direct_base"] != "InfoExtractor":
            readiness = "needs-base"
        elif missing:
            readiness = "partial"
        else:
            readiness = "yes"
        p = ported.get(ie_key)
        fx = fixtures.get(ie_key)
        url_match = url_tests["classes"].get(c["class"], 0) + url_tests["names"].get(ie_name.lower(), 0)
        # avoid double counting when a method references both the class and IE_NAME
        url_match = url_tests["classes"].get(c["class"], 0) if c["class"] in url_tests["classes"] else url_tests["names"].get(ie_name.lower(), 0)
        notes = []
        if is_base:
            notes.append("base class")
        if c["direct_base"] != "InfoExtractor" and not is_base:
            notes.append(f"base={c['direct_base']}")
        if missing:
            shown = ", ".join(missing[:6])
            if len(missing) > 6:
                shown += f" (+{len(missing) - 6})"
            notes.append(f"missing helpers: {shown}")
        if fx:
            if fx["validated"] is True:
                notes.append(f"fixture-validated ({fx['passed']} fields)")
            elif fx["validated"] is False:
                notes.append(f"fixture failing ({fx['failed']} fields)")
            else:
                notes.append("fixture captured (not validated yet)")
        rows.append({
            "ie_key": ie_key,
            "ie_name": ie_name,
            "class": c["class"],
            "module": c["module"],
            "valid_urls": c["valid_url_count"],
            "module_tests": c["module_tests"],
            "url_match_tests": url_match,
            "upstream_tests": c["module_tests"] + url_match,
            "framework_ready": readiness,
            "missing_helpers": missing,
            "direct_base": c["direct_base"],
            "ported": bool(p),
            "ported_file": p["source_file"] if p else None,
            "fixture": fx["fixture"] if fx else None,
            "fixture_validated": fx["validated"] if fx else None,
            "notes": "; ".join(notes),
        })
    rows.sort(key=lambda r: (r["ie_key"].lower(), r["module"], r["class"]))
    return rows, helpers, url_tests, ported, fixtures


def summarize(rows, ported, fixtures, url_tests, helpers, src):
    version = "unknown"
    try:
        sys.path.insert(0, src)
        import yt_dlp.version as yv
        version = yv.__version__
    except Exception:
        pass
    ready_counts = {}
    for r in rows:
        ready_counts[r["framework_ready"]] = ready_counts.get(r["framework_ready"], 0) + 1
    return {
        "yt_dlp_version": version,
        "yt_dlp_source": os.path.basename(os.path.normpath(src)),
        "total_ie_classes": len(rows),
        "total_modules": len({r["module"] for r in rows}),
        "total_valid_url_patterns": sum(r["valid_urls"] for r in rows),
        "total_upstream_tests": sum(r["upstream_tests"] for r in rows),
        "total_module_tests": sum(r["module_tests"] for r in rows),
        "total_url_match_tests": sum(r["url_match_tests"] for r in rows),
        "test_all_urls_methods": url_tests["total"],
        "framework_ready_counts": ready_counts,
        "supported_helpers": len(helpers),
        "ported_count": sum(1 for r in rows if r["ported"]),
        "fixture_count": len(fixtures),
        "fixture_validated_count": sum(1 for r in rows if r["fixture_validated"] is True),
        "fixture_failing_count": sum(1 for r in rows if r["fixture_validated"] is False),
        "ready_with_tests_unported": sum(
            1 for r in rows if r["framework_ready"] == "yes" and r["upstream_tests"] > 0 and not r["ported"]
        ),
    }


def render_md(inv):
    s = inv["summary"]
    rows = inv["extractors"]
    lines = []
    lines.append("# blood-dlp — extractor compatibility inventory")
    lines.append("")
    lines.append("Generated by `python3 tools/extractor_inventory.py` from yt-dlp **%s**." % s["yt_dlp_version"])
    lines.append("")
    lines.append("Status columns:")
    lines.append("- **framework-ready**: `yes` = direct `InfoExtractor` subclass whose `self._helper` calls are all implemented in Blood (`extractor_common.blood` / `extractor_formats.blood`); `partial` = some helpers missing (listed in notes); `needs-base` = subclasses another extractor that must be ported first; `base` = abstract base class.")
    lines.append("- **ported**: registered in `extractor_registry.blood` (from `extractors/*.blood`).")
    lines.append("- **fixture-validated**: `fixtures/extractors/<name>/` captured and `tools/validate_extractor.py` reports PASS (`validation.json`).")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Metric | Count |")
    lines.append("|---|---:|")
    lines.append(f"| Upstream IE classes | {s['total_ie_classes']} |")
    lines.append(f"| Upstream modules | {s['total_modules']} |")
    lines.append(f"| `_VALID_URL` patterns | {s['total_valid_url_patterns']} |")
    lines.append(f"| Upstream test cases (module `_TEST(S)`/`_WEBPAGE_TESTS`) | {s['total_module_tests']} |")
    lines.append(f"| Upstream `test_all_urls.py` methods | {s['test_all_urls_methods']} |")
    lines.append(f"| Framework-ready (`yes`) | {s['framework_ready_counts'].get('yes', 0)} |")
    lines.append(f"| Framework-ready, partial helpers | {s['framework_ready_counts'].get('partial', 0)} |")
    lines.append(f"| Needs base extractor first | {s['framework_ready_counts'].get('needs-base', 0)} |")
    lines.append(f"| Base classes | {s['framework_ready_counts'].get('base', 0)} |")
    lines.append(f"| Framework-ready + upstream tests, unported | {s['ready_with_tests_unported']} |")
    lines.append(f"| Ported (registry) | {s['ported_count']} |")
    lines.append(f"| Fixtures captured | {s['fixture_count']} |")
    lines.append(f"| Fixtures validated | {s['fixture_validated_count']} |")
    lines.append(f"| Supported helper names | {s['supported_helpers']} |")
    lines.append("")
    lines.append("## Ported extractors")
    lines.append("")
    lines.append("| IE key | IE name | Module | Source file | Fixture | Fixture validated | Notes |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in rows:
        if r["ported"] or r["fixture"]:
            lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                r["ie_key"], r["ie_name"], r["module"], r["ported_file"] or "-",
                r["fixture"] or "-",
                {True: "yes", False: "no", None: "pending"}.get(r["fixture_validated"], "-"),
                r["notes"] or "-",
            ))
    lines.append("")
    lines.append("## Candidate shortlist")
    lines.append("")
    lines.append("Framework-ready extractors with upstream tests that are not ported yet (top 50 by test count).")
    lines.append("")
    lines.append("| IE key | IE name | Module | `_VALID_URL` | module tests | url-match tests |")
    lines.append("|---|---|---|---:|---:|---:|")
    shortlist = [r for r in rows if r["framework_ready"] == "yes" and r["upstream_tests"] > 0 and not r["ported"]]
    shortlist.sort(key=lambda r: (-r["upstream_tests"], r["ie_key"].lower()))
    for r in shortlist[:50]:
        lines.append("| %s | %s | %s | %d | %d | %d |" % (
            r["ie_key"], r["ie_name"], r["module"], r["valid_urls"], r["module_tests"], r["url_match_tests"]
        ))
    lines.append("")
    lines.append("## Full inventory")
    lines.append("")
    lines.append("| IE key | IE name | Module | Valid URLs | Tests | URL-match | Framework-ready | Ported | Fixture-validated | Notes |")
    lines.append("|---|---|---|---:|---:|---:|---|---|---|---|")
    for r in rows:
        fv = {True: "yes", False: "no", None: "pending"}.get(r["fixture_validated"], "-") if r["fixture"] else "-"
        notes = r["notes"].replace("|", "/")
        lines.append("| %s | %s | %s | %d | %d | %d | %s | %s | %s | %s |" % (
            r["ie_key"], r["ie_name"], r["module"], r["valid_urls"], r["module_tests"],
            r["url_match_tests"], r["framework_ready"], "yes" if r["ported"] else "no", fv, notes or "-"
        ))
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Regenerate EXTRACTOR_COMPAT.json/.md")
    ap.add_argument("--yt-dlp-src", default=os.environ.get("YTDLP_SRC", DEFAULT_YTDLP_SRC))
    ap.add_argument("--json-out", default=os.path.join(ROOT, "EXTRACTOR_COMPAT.json"))
    ap.add_argument("--md-out", default=os.path.join(ROOT, "EXTRACTOR_COMPAT.md"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    src = os.path.expanduser(args.yt_dlp_src)
    if not os.path.isdir(os.path.join(src, "yt_dlp", "extractor")):
        print(f"error: yt-dlp extractor source not found under {src}", file=sys.stderr)
        return 2
    rows, helpers, url_tests, ported, fixtures = build_inventory(src)
    summary = summarize(rows, ported, fixtures, url_tests, helpers, src)
    inv = {
        "summary": summary,
        "ported": ported,
        "fixtures": fixtures,
        "extractors": rows,
    }
    with open(args.json_out, "w", encoding="utf-8") as f:
        json.dump(inv, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    md = render_md(inv)
    with open(args.md_out, "w", encoding="utf-8") as f:
        f.write(md)
    if not args.quiet:
        print(f"wrote {args.json_out} and {args.md_out}")
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
