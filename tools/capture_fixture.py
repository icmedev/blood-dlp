#!/usr/bin/env python3
"""Capture an offline extractor fixture: page/API responses + yt-dlp reference info dict.

Runs yt-dlp in-process (from a yt-dlp source checkout; set YTDLP_SRC or pass --yt-dlp-src)
with a small monkeypatch on its HTTP layer, records every request/response the
extractor made, and writes:

    fixtures/extractors/<name>/
        manifest.json     requests (url, method, status, headers, file)
        reference.json    sanitized yt-dlp info dict (the comparison target)
        req-NN.<ext>      response bodies (each <= --max-bytes, default 1 MB)

Usage:
    python3 tools/capture_fixture.py URL [--name NAME] [--out DIR]
                                      [--flat-playlist] [--max-bytes N]
                                      [--yt-dlp-src PATH] [--timeout SEC]
                                      [--allow-truncate]

Policy: polite single capture (no retries/stress loops); media bodies are never
saved, only metadata pages (HTML/JSON/XML/text) up to --max-bytes.
"""
import argparse
import datetime
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "fixtures", "extractors")
DEFAULT_YTDLP_SRC = os.environ.get("YTDLP_SRC") or os.path.expanduser("~/yt-dlp-src")

MEDIA_CT_PREFIXES = ("video/", "audio/", "image/", "application/octet-stream", "font/")
TEXT_CT_HINTS = ("json", "html", "xml", "text/", "javascript", "xhtml")

DROP_RESPONSE_HEADERS = {"content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive"}
SLIM_REF_KEYS = {
    "cookies", "http_headers", "requested_downloads", "requested_subtitles",
    "_version", "epoch", "__files_to_move", "_has_drm", "release_year",
    "webpage_url_basename", "webpage_url_domain", "format", "resolution",
    "duration_string", "aspect_ratio", "dynamic_range", "video_ext", "audio_ext",
    "vbr", "abr", "filesize_approx", "fulltitle",
}


def sanitize_name(raw: str) -> str:
    s = raw.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "extractor"


def is_media_content_type(ct: str) -> bool:
    ct = (ct or "").lower()
    return any(ct.startswith(p) for p in MEDIA_CT_PREFIXES)


def is_text_content_type(ct: str) -> bool:
    ct = (ct or "").lower()
    return any(h in ct for h in TEXT_CT_HINTS)


def extension_for(ct: str, url: str) -> str:
    ct = (ct or "").lower()
    if "json" in ct:
        return "json"
    if "html" in ct or "xhtml" in ct:
        return "html"
    if "xml" in ct:
        return "xml"
    if "text/plain" in ct:
        return "txt"
    m = re.search(r"\.([a-zA-Z0-9]{1,5})(?:$|\?)", url or "")
    if m:
        return m.group(1).lower()
    return "bin"


def headers_to_dict(headers) -> dict:
    out = {}
    try:
        items = headers.items()
    except Exception:
        return out
    for k, v in items:
        lk = k.lower()
        if lk in DROP_RESPONSE_HEADERS:
            continue
        if lk in out:
            out[lk] = out[lk] + ", " + v
        else:
            out[lk] = v
    return out


def slim_reference(info: dict) -> dict:
    """Strip volatile/heavy fields from the yt-dlp info dict while keeping every field
    validate_extractor.py compares (id, title, duration, uploader, formats, entries...)."""
    if isinstance(info, dict):
        out = {}
        for k, v in info.items():
            if k in SLIM_REF_KEYS:
                continue
            if k == "formats" and isinstance(v, list):
                out[k] = [
                    {fk: fv for fk, fv in f.items() if fk not in SLIM_REF_KEYS}
                    for f in v if isinstance(f, dict)
                ]
            elif k == "entries" and isinstance(v, list):
                out[k] = [slim_reference(e) if isinstance(e, dict) else e for e in v]
            elif k == "subtitles" and isinstance(v, dict):
                out[k] = {
                    lang: [{fk: fv for fk, fv in f.items() if fk not in SLIM_REF_KEYS}
                           for f in fmts if isinstance(f, dict)]
                    for lang, fmts in v.items()
                }
            else:
                out[k] = v
        return out
    if isinstance(info, list):
        return [slim_reference(x) for x in info]
    return info


def request_body_bytes(request) -> bytes:
    data = getattr(request, "data", None)
    if data is None:
        return b""
    if isinstance(data, bytes):
        return data
    if isinstance(data, bytearray):
        return bytes(data)
    if isinstance(data, str):
        return data.encode("utf-8")
    if isinstance(data, dict):
        from urllib.parse import urlencode
        return urlencode(data, doseq=True).encode("utf-8")
    return str(data).encode("utf-8")


class Recorder:
    def __init__(self, out_dir: str, max_bytes: int, allow_truncate: bool):
        self.out_dir = out_dir
        self.max_bytes = max_bytes
        self.allow_truncate = allow_truncate
        self.entries = []
        self.seen = {}
        self.counter = 0
        self.warnings = []

    def _add(self, url: str, method: str, status: int, headers: dict, body: bytes, note: str = "",
             req_body: bytes = b"") -> None:
        key = (method.upper(), url, req_body)
        ct = headers.get("content-type", "")
        file_name = ""
        saved = 0
        truncated = False
        if method.upper() == "HEAD":
            body = b""
        if body:
            if len(body) > self.max_bytes:
                if is_media_content_type(ct):
                    self.warnings.append(f"omitted {len(body)}B media body for {url}")
                    body = b""
                elif self.allow_truncate:
                    body = body[: self.max_bytes]
                    truncated = True
                    self.warnings.append(f"truncated body for {url} to {self.max_bytes}B")
                else:
                    raise SystemExit(
                        f"response body for {url} is {len(body)}B (> --max-bytes {self.max_bytes}); "
                        f"choose a smaller test URL or pass --allow-truncate"
                    )
        if body:
            self.counter += 1
            ext = extension_for(ct, url)
            file_name = f"req-{self.counter:02d}.{ext}"
            with open(os.path.join(self.out_dir, file_name), "wb") as f:
                f.write(body)
            saved = len(body)
        entry = {
            "url": url,
            "method": method.upper(),
            "status": int(status),
            "content_type": ct,
            "headers": headers,
            "file": file_name,
            "size": saved,
        }
        if truncated:
            entry["truncated"] = True
        if note:
            entry["note"] = note
        if req_body:
            entry["request_body"] = req_body.decode("utf-8", "replace")
        if key in self.seen:
            idx = self.seen[key]
            # keep the latest capture for the same method+url
            old = self.entries[idx]
            if old.get("file"):
                try:
                    os.remove(os.path.join(self.out_dir, old["file"]))
                except OSError:
                    pass
            self.entries[idx] = entry
        else:
            self.seen[key] = len(self.entries)
            self.entries.append(entry)


def install_recorder(rec: Recorder):
    """Monkeypatch yt-dlp's HTTP layer to record every request/response."""
    from yt_dlp.networking.common import RequestHandler, Response
    from yt_dlp.networking._requests import RequestsSession

    orig_send = RequestHandler.send
    orig_session_send = RequestsSession.send
    orig_resolve = RequestsSession.resolve_redirects

    def session_send(self, request, **kwargs):
        resp = orig_session_send(self, request, **kwargs)
        if resp.status_code >= 400 and not resp.is_redirect:
            headers = headers_to_dict(resp.headers)
            rec._add(request.url, request.method, resp.status_code, headers, b"", note="error", req_body=request_body_bytes(request))
        return resp

    def resolve_redirects(self, resp, req, **kwargs):
        # requests follows redirects inside Session.send; the first 3xx response is
        # handed to resolve_redirects before any hop is followed, so record it here.
        if resp.is_redirect or 300 <= resp.status_code < 400:
            headers = headers_to_dict(resp.headers)
            rec._add(req.url, req.method, resp.status_code, headers, b"", note="redirect", req_body=request_body_bytes(req))
        yield from orig_resolve(self, resp, req, **kwargs)

    def handler_send(self, request):
        resp = orig_send(self, request)
        ct = resp.headers.get("content-type", "") if hasattr(resp.headers, "get") else ""
        headers = headers_to_dict(resp.headers)
        final_url = resp.url or request.url
        body = b""
        if request.method.upper() != "HEAD":
            cl = resp.headers.get("Content-Length")
            media = is_media_content_type(ct)
            too_big_media = media and cl and cl.isdigit() and int(cl) > rec.max_bytes
            if not too_big_media:
                chunks = []
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    if sum(len(c) for c in chunks) > 16 * 1024 * 1024:
                        rec.warnings.append(f"aborted capture >16MB for {final_url}")
                        break
                body = b"".join(chunks)
        rec._add(final_url, request.method, resp.status, headers, body, req_body=request_body_bytes(request))
        if request.url != final_url:
            # alias the original URL too: replay follows the recorded redirect chain,
            # but a direct original-URL lookup also resolves to the final body.
            pass
        return Response(io.BytesIO(body), final_url, resp.headers, resp.status, resp.reason)

    RequestHandler.send = handler_send
    RequestsSession.send = session_send
    RequestsSession.resolve_redirects = resolve_redirects
    return lambda: (
        setattr(RequestHandler, "send", orig_send),
        setattr(RequestsSession, "send", orig_session_send),
        setattr(RequestsSession, "resolve_redirects", orig_resolve),
    )


def main():
    ap = argparse.ArgumentParser(description="Capture an offline extractor fixture (responses + yt-dlp reference info)")
    ap.add_argument("url", help="URL to capture")
    ap.add_argument("--name", default="", help="fixture name (default: derived from yt-dlp extractor_key)")
    ap.add_argument("--out", default=DEFAULT_OUT, help="fixtures/extractors root directory")
    ap.add_argument("--flat-playlist", action="store_true", help="pass --flat-playlist to yt-dlp (playlist extractors)")
    ap.add_argument("--max-bytes", type=int, default=1_000_000, help="max bytes per saved response file (default 1 MB)")
    ap.add_argument("--yt-dlp-src", default=os.environ.get("YTDLP_SRC", DEFAULT_YTDLP_SRC), help="yt-dlp source tree")
    ap.add_argument("--timeout", type=float, default=60.0, help="socket timeout seconds")
    ap.add_argument("--allow-truncate", action="store_true", help="truncate oversized metadata bodies instead of failing")
    ap.add_argument("--force", action="store_true", help="overwrite an existing fixture directory")
    args = ap.parse_args()

    src = os.path.expanduser(args.yt_dlp_src)
    if not os.path.isdir(os.path.join(src, "yt_dlp")):
        raise SystemExit(f"yt-dlp source not found at {src} (set --yt-dlp-src or YTDLP_SRC)")
    sys.path.insert(0, src)
    import yt_dlp
    from yt_dlp import YoutubeDL

    # Stage 1: run yt-dlp into a temp recorder to learn extractor_key, then re-home.
    tmp_dir = os.path.join(ROOT, ".fixture_tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    for f in os.listdir(tmp_dir):
        os.remove(os.path.join(tmp_dir, f))
    rec = Recorder(tmp_dir, args.max_bytes, args.allow_truncate)
    restore = install_recorder(rec)

    params = {
        "simulate": True,
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "ignoreconfig": True,
        "socket_timeout": args.timeout,
        "flatplaylist": bool(args.flat_playlist),
        "extract_flat": "in_playlist" if args.flat_playlist else False,
        "noplaylist": False,
        "nocheckcertificate": False,
        "cachedir": False,
        "logger": type("L", (), {"debug": lambda *a, **k: None, "warning": lambda *a, **k: None, "error": lambda *a, **k: None})(),
    }
    try:
        with YoutubeDL(params) as ydl:
            info = ydl.extract_info(args.url, download=False)
            if info is None:
                raise SystemExit("yt-dlp returned no info")
            ref = ydl.sanitize_info(info)
    finally:
        restore()

    name = sanitize_name(args.name or str(ref.get("extractor_key") or ref.get("extractor") or "extractor"))
    out_dir = os.path.join(args.out, name)
    if os.path.isdir(out_dir) and os.listdir(out_dir) and not args.force:
        raise SystemExit(f"{out_dir} exists; pass --force to overwrite")
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        os.remove(os.path.join(out_dir, f))

    # Move captured response files into the final directory and rename entries.
    manifest_requests = []
    for i, e in enumerate(rec.entries):
        e = dict(e)
        if e.get("file"):
            src_f = os.path.join(tmp_dir, e["file"])
            ext = e["file"].rsplit(".", 1)[-1]
            new_file = f"req-{i + 1:02d}.{ext}"
            os.replace(src_f, os.path.join(out_dir, new_file))
            e["file"] = new_file
        manifest_requests.append(e)
    for f in os.listdir(tmp_dir):
        os.remove(os.path.join(tmp_dir, f))
    try:
        os.rmdir(tmp_dir)
    except OSError:
        pass

    ref_slim = slim_reference(ref)
    ref_text = json.dumps(ref_slim, ensure_ascii=False, indent=1, sort_keys=True)
    if len(ref_text.encode("utf-8")) > args.max_bytes:
        # Last resort: keep only the keys validate_extractor compares.
        minimal = {k: ref_slim[k] for k in ("id", "title", "duration", "uploader", "uploader_id",
                                            "upload_date", "timestamp", "description", "ext",
                                            "thumbnail", "url", "webpage_url", "_type",
                                            "playlist_count", "entries", "formats", "subtitles")
                   if k in ref_slim}
        ref_text = json.dumps(minimal, ensure_ascii=False, indent=1, sort_keys=True)
    with open(os.path.join(out_dir, "reference.json"), "w", encoding="utf-8") as f:
        f.write(ref_text + "\n")

    manifest = {
        "schema": 1,
        "extractor": name,
        "url": args.url,
        "yt_dlp_version": getattr(yt_dlp.version, "__version__", "unknown"),
        "yt_dlp_source": os.path.basename(os.path.normpath(src)),
        "captured_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "flags": {"flat_playlist": bool(args.flat_playlist)},
        "reference": "reference.json",
        "requests": manifest_requests,
        "warnings": rec.warnings,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")

    total = sum(e.get("size", 0) for e in manifest_requests) + len(ref_text.encode("utf-8"))
    print(f"captured {name}: {len(manifest_requests)} request(s), {total} bytes total -> {out_dir}")
    for e in manifest_requests:
        print(f"  {e['method']:4} {e['status']} {e.get('file') or '-'} ({e.get('size', 0)}B) {e['url'][:120]}")
    for w in rec.warnings:
        print(f"  warning: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
