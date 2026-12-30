#!/usr/bin/env python3
"""Generate extractor_registry.blood from `@bdlp-extractor` headers in extractors/*.blood.

Convention: every extractor module in `extractors/<name>.blood` carries one or more
metadata header lines (doc comments):

    /// @bdlp-extractor ie_key="Vocaroo" name="Vocaroo" \
    ///   suitable="vocaroo_suitable" extract="vocaroo_extract" \
    ///   valid_url="https?://(?:www\\.)?(?:vocaroo\\.com|voca\\.ro)/..."

The generator emits `extractor_registry.blood` (namespace bdlp) with:
  - `RegistryEntry` + `REGISTRY_ENTRIES` (sorted by file name, then declaration order)
  - `registry_len`, `registry_entry`, `registry_find_by_key`, `registry_find_by_name`
  - `registry_suitable(ie_key, url)` / `registry_extract(ie_key, url)` dispatch

Usage:
    python3 tools/gen_registry.py            # regenerate extractor_registry.blood
    python3 tools/gen_registry.py --check    # exit 1 if the file is out of date
    python3 tools/gen_registry.py --list     # print parsed entries
"""
import argparse
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRACTOR_DIR = os.path.join(ROOT, "extractors")
OUT_FILE = os.path.join(ROOT, "extractor_registry.blood")

META_RE = re.compile(r"@bdlp-extractor\s+(.*)$")
FIELD_RE = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')
REQUIRED = ("ie_key", "name", "suitable", "extract", "valid_url")


def parse_entries(extractor_dir: str = EXTRACTOR_DIR):
    entries = []
    errors = []
    files = sorted(glob.glob(os.path.join(extractor_dir, "*.blood")))
    for path in files:
        base = os.path.basename(path)
        if base.endswith("_tests.blood"):
            continue
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        with open(path, "r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                m = META_RE.search(line)
                if not m:
                    continue
                fields = dict(FIELD_RE.findall(m.group(1)))
                missing = [k for k in REQUIRED if not fields.get(k)]
                if missing:
                    errors.append(f"{rel}:{lineno}: missing metadata field(s): {', '.join(missing)}")
                    continue
                fields["source_file"] = rel
                fields["_line"] = lineno
                entries.append(fields)
    # duplicate checks
    seen_keys = {}
    seen_names = {}
    for e in entries:
        if e["ie_key"] in seen_keys:
            errors.append(f"duplicate ie_key {e['ie_key']!r} in {e['source_file']} and {seen_keys[e['ie_key']]}")
        seen_keys[e["ie_key"]] = e["source_file"]
        if e["name"] in seen_names:
            errors.append(f"duplicate name {e['name']!r} in {e['source_file']} and {seen_names[e['name']]}")
        seen_names[e["name"]] = e["source_file"]
    return entries, errors


def render(entries) -> str:
    n = len(entries)
    lines = []
    lines.append("namespace bdlp")
    lines.append("")
    lines.append("// GENERATED FILE — do not edit by hand. Regenerate with `python3 tools/gen_registry.py`.")
    lines.append("// One `RegistryEntry` per `@bdlp-extractor` header in `extractors/*.blood`.")
    lines.append("")
    lines.append("pub struct RegistryEntry {")
    lines.append("    pub ie_key: str,")
    lines.append("    pub name: str,")
    lines.append("    pub valid_url: str,")
    lines.append("    pub source_file: str,")
    lines.append("}")
    lines.append("")
    if n == 0:
        lines.append("pub const REGISTRY_ENTRIES: [RegistryEntry; 1] = [")
        lines.append('    RegistryEntry { ie_key: "", name: "", valid_url: "", source_file: "" },')
        lines.append("]")
    else:
        lines.append(f"pub const REGISTRY_ENTRIES: [RegistryEntry; {n}] = [")
        for e in entries:
            lines.append(
                "    RegistryEntry { ie_key: \"%s\", name: \"%s\", valid_url: \"%s\", source_file: \"%s\" },"
                % (e["ie_key"], e["name"], e["valid_url"], e["source_file"])
            )
        lines.append("]")
    lines.append("")
    lines.append("pub fn registry_len() -> u64 {")
    if n == 0:
        lines.append("    0u64")
    else:
        lines.append("    REGISTRY_ENTRIES.len()")
    lines.append("}")
    lines.append("")
    lines.append("pub fn registry_entry(i: u64) -> RegistryEntry {")
    if n == 0:
        lines.append('    let _ = i')
        lines.append('    RegistryEntry { ie_key: "", name: "", valid_url: "", source_file: "" }')
    else:
        lines.append("    if i >= REGISTRY_ENTRIES.len() {")
        lines.append('        return RegistryEntry { ie_key: "", name: "", valid_url: "", source_file: "" }')
        lines.append("    }")
        lines.append(
            "    RegistryEntry { ie_key: REGISTRY_ENTRIES[i].ie_key.clone(), name: REGISTRY_ENTRIES[i].name.clone(), "
            "valid_url: REGISTRY_ENTRIES[i].valid_url.clone(), source_file: REGISTRY_ENTRIES[i].source_file.clone() }"
        )
    lines.append("}")
    lines.append("")
    lines.append("pub fn registry_find_by_key(ie_key: str) -> Option<RegistryEntry> {")
    if n == 0:
        lines.append("    let _ = ie_key")
        lines.append("    Option.None")
    else:
        lines.append("    for i in 0..REGISTRY_ENTRIES.len() {")
        lines.append("        if REGISTRY_ENTRIES[i].ie_key == ie_key {")
        lines.append("            return .Some(registry_entry(i))")
        lines.append("        }")
        lines.append("    }")
        lines.append("    Option.None")
    lines.append("}")
    lines.append("")
    lines.append("pub fn registry_find_by_name(name: str) -> Option<RegistryEntry> {")
    if n == 0:
        lines.append("    let _ = name")
        lines.append("    Option.None")
    else:
        lines.append("    for i in 0..REGISTRY_ENTRIES.len() {")
        lines.append("        if REGISTRY_ENTRIES[i].name == name {")
        lines.append("            return .Some(registry_entry(i))")
        lines.append("        }")
        lines.append("    }")
        lines.append("    Option.None")
    lines.append("}")
    lines.append("")
    lines.append("/// Whether a registered extractor with `ie_key` claims `url`.")
    lines.append("pub fn registry_suitable(ie_key: str, url: str) -> bool {")
    for e in entries:
        lines.append(f'    if ie_key == "{e["ie_key"]}" {{')
        lines.append(f'        return {e["suitable"]}(url)')
        lines.append("    }")
    if n == 0:
        lines.append("    let _ = ie_key")
        lines.append("    let _ = url")
    lines.append("    false")
    lines.append("}")
    lines.append("")
    lines.append("/// Dispatches extraction to the registered extractor for `ie_key`.")
    lines.append("pub fn registry_extract(ie_key: str, url: str) -> Info needs { HttpClient } fails { DlpError } {")
    for e in entries:
        lines.append(f'    if ie_key == "{e["ie_key"]}" {{')
        lines.append(f'        return {e["extract"]}(url)?')
        lines.append("    }")
    if n == 0:
        lines.append("    let _ = url")
    lines.append('    fail DlpError.make(.UnsupportedUrl, "extractor $ie_key is not implemented")')
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Generate extractor_registry.blood from extractors/*.blood metadata")
    ap.add_argument("--check", action="store_true", help="exit 1 when extractor_registry.blood is stale")
    ap.add_argument("--list", action="store_true", help="print parsed registry entries and exit")
    ap.add_argument("--extractor-dir", default=EXTRACTOR_DIR)
    ap.add_argument("--out", default=OUT_FILE)
    args = ap.parse_args()

    entries, errors = parse_entries(args.extractor_dir)
    if errors:
        for err in errors:
            print(f"error: {err}", file=sys.stderr)
        return 1
    if args.list:
        for e in entries:
            print(f"{e['ie_key']}\t{e['name']}\t{e['source_file']}\t{e['valid_url']}")
        return 0
    content = render(entries)
    if args.check:
        try:
            with open(args.out, "r", encoding="utf-8") as f:
                current = f.read()
        except FileNotFoundError:
            current = ""
        if current != content:
            print(f"{args.out} is out of date; run python3 tools/gen_registry.py", file=sys.stderr)
            return 1
        print(f"{args.out} is up to date ({len(entries)} extractor(s))")
        return 0
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"wrote {args.out} ({len(entries)} extractor(s))")
    for e in entries:
        print(f"  {e['ie_key']:20} {e['name']:20} {e['source_file']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
