#!/usr/bin/env python3
"""Offline unit tests for the extractor tooling (capture_fixture / gen_registry).

Run with: python3 tools/test_tools.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_tool(name):
    path = os.path.join(ROOT, "tools", name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_capture_fixture_post_bodies():
    cf = load_tool("capture_fixture")
    with tempfile.TemporaryDirectory() as d:
        rec = cf.Recorder(d, 1024 * 1024, False)
        rec._add("https://example.com/api", "POST", 200, {"content-type": "application/json"}, b'{"id":1}', req_body=b'{"video":1}')
        rec._add("https://example.com/api", "POST", 200, {"content-type": "application/json"}, b'{"id":2}', req_body=b'{"video":2}')
        assert len(rec.entries) == 2, rec.entries
        files = [e["file"] for e in rec.entries]
        assert files[0] != files[1]
        assert rec.entries[0]["request_body"] == '{"video":1}'
        assert rec.entries[1]["request_body"] == '{"video":2}'
        with open(os.path.join(d, files[0]), "rb") as f:
            assert f.read() == b'{"id":1}'
        with open(os.path.join(d, files[1]), "rb") as f:
            assert f.read() == b'{"id":2}'
        # Same body again replaces the matching entry instead of duplicating it.
        rec._add("https://example.com/api", "POST", 200, {"content-type": "application/json"}, b'{"id":3}', req_body=b'{"video":1}')
        assert len(rec.entries) == 2
        assert rec.entries[0]["file"] != files[0]
        assert not os.path.exists(os.path.join(d, files[0]))
        # GETs still dedup by method+url (empty body).
        rec._add("https://example.com/page", "GET", 200, {"content-type": "text/html"}, b"one")
        rec._add("https://example.com/page", "GET", 200, {"content-type": "text/html"}, b"two")
        gets = [e for e in rec.entries if e["method"] == "GET"]
        assert len(gets) == 1
        assert "request_body" not in gets[0]
    assert cf.request_body_bytes(type("R", (), {"data": b"x"})()) == b"x"
    assert cf.request_body_bytes(type("R", (), {"data": "y"})()) == b"y"
    assert cf.request_body_bytes(type("R", (), {"data": None})()) == b""
    assert cf.request_body_bytes(type("R", (), {"data": {"a": "1"}})()) == b"a=1"


def test_gen_registry_normalizes_valid_url():
    gr = load_tool("gen_registry")
    raw = r"https?://(?:www\.)?example\.com/(?P<id>\d+)"
    escaped = r"https?://(?:www\\.)?example\\.com/(?P<id>\\d+)"
    assert gr.normalize_meta_value(raw) == raw
    assert gr.normalize_meta_value(escaped) == raw
    assert gr.blood_escape(gr.normalize_meta_value(raw)) == escaped
    assert gr.blood_escape(gr.normalize_meta_value(escaped)) == escaped
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "tools", "gen_registry.py"), "--check"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert proc.returncode == 0, proc.stderr.decode()
    # A header written with single backslashes renders the same as the escaped form.
    with tempfile.TemporaryDirectory() as d:
        hdr = (
            '// @bdlp-extractor ie_key="X" name="x" suitable="x_suitable" extract="x_extract" '
            'valid_url="https?://example\\.com/(?P<id>\\d+)"\n'
            'pub fn x_suitable(url: str) -> bool { true }\n'
            'pub fn x_extract(url: str) -> Info fails { DlpError } { Info.new() }\n'
        )
        with open(os.path.join(d, "x.blood"), "w", encoding="utf-8") as f:
            f.write(hdr)
        entries, errors = gr.parse_entries(d)
        assert not errors
        assert entries[0]["valid_url"] == r"https?://example\.com/(?P<id>\d+)"
        rendered = gr.render(entries)
        assert r'valid_url: "https?://example\\.com/(?P<id>\\d+)"' in rendered


def test_validate_fixture_body_lookup_is_documented():
    # fixture_replay.blood matches recorded `request_body` values; capture_fixture writes them.
    with open(os.path.join(ROOT, "fixture_replay.blood"), "r", encoding="utf-8") as f:
        text = f.read()
    assert "request_body" in text
    with open(os.path.join(ROOT, "tools", "capture_fixture.py"), "r", encoding="utf-8") as f:
        cap = f.read()
    assert "request_body" in cap


def main():
    tests = [
        test_capture_fixture_post_bodies,
        test_gen_registry_normalizes_valid_url,
        test_validate_fixture_body_lookup_is_documented,
    ]
    for t in tests:
        t()
        print(f"ok {t.__name__}")
    print(f"{len(tests)} tool test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
