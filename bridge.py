#!/usr/bin/env python3
"""
ASL caption bridge - zero-cost, zero-dependency caption pipeline for
Gboard sign-to-text (Pixel 10/11) -> OBS overlay + SRT + transcript.

No pip installs. Python 3.9+ stdlib only.

  python3 bridge.py --port 8088 --out ./sessions

Endpoints
  GET  /phone                  phone capture page (open on the Pixel in Chrome)
  POST /ingest                 {"session": "...", "text": "<full textarea value>", "t": 1699999999.0}
  GET  /events?session=NAME    Server-Sent Events stream (used by OBS Browser Source)
  GET  /overlay?session=NAME   transparent caption overlay for OBS
  GET  /srt?session=NAME       generated .srt (approximate timings)
  GET  /txt?session=NAME       plain transcript
  GET  /sessions               list sessions
  GET  /health                 liveness probe
"""

import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

SEGMENT_BREAK = "\x00"   # boundary marker between "New segment" resets

HERE = os.path.dirname(os.path.abspath(__file__))
SESSIONS = {}           # name -> SessionState
LOCK = threading.Lock()
OUT_DIR = os.path.join(HERE, "sessions")


class SessionState:
    def __init__(self, name):
        self.name = name
        self.text = ""                 # latest full text
        self.chars = []                # [(t, char)] replayed timeline
        self.base = 0                  # index in chars where the *current* field text starts
        self.subscribers = []          # list of queue.Queue
        self.path = os.path.join(OUT_DIR, f"{name}.jsonl")
        self.lock = threading.Lock()
        os.makedirs(OUT_DIR, exist_ok=True)

    # ---- ingest -------------------------------------------------------
    def update(self, text, t):
        with self.lock:
            old = self.text
            self.text = text
            # keep only the part of the timeline that still matches
            p = 0
            n = min(len(old), len(text))
            while p < n and old[p] == text[p]:
                p += 1
            if text and p == 0:
                # Brand-new content that shares no prefix with what we had:
                # either the field was cleared ("New segment") or Gboard
                # restarted. Keep history, mark a boundary.
                if old or (self.chars and self.chars[-1][1] != SEGMENT_BREAK):
                    self.chars.append((t, SEGMENT_BREAK))
                self.base = len(self.chars)
                for ch in text:
                    self.chars.append((t, ch))
            elif not text:
                # Field cleared: emit a boundary so the .srt stays continuous.
                if old and (not self.chars or self.chars[-1][1] != SEGMENT_BREAK):
                    self.chars.append((t, SEGMENT_BREAK))
                self.base = len(self.chars)
            else:
                del self.chars[self.base + p:]
                for ch in text[p:]:
                    self.chars.append((t, ch))
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": t, "text": text}, ensure_ascii=False) + "\n")
            self._publish()

    def _publish(self):
        payload = {"text": self.text}
        for q in list(self.subscribers):
            try:
                q.put_nowait(payload)
            except Exception:
                pass

    def subscribe(self):
        import queue
        q = queue.Queue(maxsize=8)
        with self.lock:
            self.subscribers.append(q)
            q.put_nowait({"text": self.text})
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    # ---- outputs ------------------------------------------------------
    def transcript(self):
        return self.text

    def cues(self, max_chars=84, max_gap=6.0, min_gap=0.6):
        """Group the timestamped character stream into caption cues."""
        with self.lock:
            chars = list(self.chars)
        if not chars:
            return []
        out, buf, start, last_t = [], "", None, None
        enders = ".!?"
        for t, ch in chars:
            if ch == SEGMENT_BREAK:
                if buf.strip():
                    out.append((start, (last_t or start) + min_gap, buf.strip()))
                buf, start, last_t = "", None, None
                continue
            if start is None:
                if ch.isspace():
                    continue       # skip leading whitespace so cue timing is tight
                start = t
            # gap break: long silence between characters
            if last_t is not None and t - last_t > max_gap and buf.strip():
                out.append((start, last_t + min_gap, buf.strip()))
                buf, start = "", t
            buf += ch
            last_t = t
            if ch in enders and len(buf) > 20:
                out.append((start, t, buf.strip()))
                buf, start = "", None
            elif len(buf) >= max_chars and ch == " ":
                out.append((start, t, buf.strip()))
                buf, start = "", None
        if buf.strip():
            out.append((start, (last_t or start) + min_gap, buf.strip()))
        # ensure monotonic, non-zero duration
        fixed = []
        for i, (s, e, txt) in enumerate(out):
            if e <= s:
                e = s + min_gap
            nxt = out[i + 1][0] if i + 1 < len(out) else None
            if nxt is not None and e > nxt:
                e = max(s + 0.3, nxt)
            fixed.append((s, e, txt))
        return fixed

    def srt(self):
        def ts(sec):
            ms = int(round(sec * 1000))
            h, ms = divmod(ms, 3600000)
            m, ms = divmod(ms, 60000)
            s, ms = divmod(ms, 1000)
            return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

        cues = self.cues()
        if not cues:
            return ""
        base = cues[0][0]
        lines = []
        for i, (s, e, txt) in enumerate(cues, 1):
            lines.append(f"{i}\n{ts(s - base)} --> {ts(e - base)}\n{txt}\n")
        return "\n".join(lines)


def get_session(name, create=True):
    with LOCK:
        s = SESSIONS.get(name)
        if s is None and create:
            s = SessionState(name)
            SESSIONS[name] = s
        return s


class Handler(BaseHTTPRequestHandler):
    server_version = "ASLCaptionBridge/1.0"

    def log_message(self, fmt, *args):
        pass  # quiet; OBS polls a lot

    # -- helpers --------------------------------------------------------
    def _send(self, code, body, ctype="text/plain; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file(self, name, ctype):
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            return self._send(404, "missing " + name)
        with open(path, "rb") as f:
            self._send(200, f.read(), ctype)

    # -- routes ---------------------------------------------------------
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        sess = (q.get("session") or ["live"])[0]

        if u.path in ("/", "/phone"):
            return self._file("phone.html", "text/html; charset=utf-8")
        if u.path == "/health":
            return self._send(200, "ok")
        if u.path == "/sessions":
            with LOCK:
                names = sorted(SESSIONS)
            return self._send(200, json.dumps(names), "application/json")
        if u.path == "/overlay":
            page = OVERLAY_HTML.replace("__SESSION__", sess)
            return self._send(200, page, "text/html; charset=utf-8")
        if u.path == "/events":
            return self._sse(sess)
        if u.path == "/txt":
            s = get_session(sess, create=False)
            return self._send(200, (s.transcript() if s else ""))
        if u.path == "/srt":
            s = get_session(sess, create=False)
            body = s.srt() if s else ""
            fname = f"{sess}.srt"
            self.send_response(200)
            self.send_header("Content-Type", "application/x-subrip; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            data = body.encode("utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
            return
        return self._send(404, "not found")

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/ingest":
            return self._send(404, "not found")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            data = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            return self._send(400, f"bad json: {exc}")
        name = str(data.get("session") or "live")[:64]
        text = str(data.get("text") or "")
        t = float(data.get("t") or time.time())
        get_session(name).update(text, t)
        return self._send(200, '{"ok":true}', "application/json")

    def _sse(self, sess):
        s = get_session(sess)
        q = s.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Accel-Buffering", "no")   # important behind nginx
        self.end_headers()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                try:
                    payload = q.get(timeout=15)
                    msg = "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
                    self.wfile.write(msg.encode("utf-8"))
                    self.wfile.flush()
                except Exception:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            s.unsubscribe(q)


OVERLAY_HTML = """<!doctype html>
<html><head><meta charset="utf-8">
<style>
  html,body{margin:0;padding:0;background:transparent;overflow:hidden;}
  #wrap{position:fixed;left:0;right:0;bottom:0;padding:0 3vw 4vh;
        font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
        font-weight:700;font-size:4.2vh;line-height:1.28;color:#fff;
        text-align:center;letter-spacing:.01em;
        text-shadow:0 0 .18em #000,0 0 .35em #000,0 .06em .12em rgba(0,0,0,.9);}
  #txt{display:inline-block;max-width:92%;background:rgba(0,0,0,.55);
       border-radius:.4em;padding:.35em .6em;white-space:pre-wrap;}
  #txt:empty{display:none;}
  body.pos-top #wrap{bottom:auto;top:0;padding:4vh 3vw 0;}
  body.bg-dark #txt{background:rgba(0,0,0,.82);}
  body.fg-yellow #wrap{color:#ffe04a;}
</style></head>
<body><div id="wrap"><span id="txt"></span></div>
<script>
const SESSION = "__SESSION__";
let MAX = 220;
const el = document.getElementById('txt');
const q = new URLSearchParams(location.search);
if (q.get('pos') === 'top') document.body.classList.add('pos-top');
if (q.get('bg') === 'dark') document.body.classList.add('bg-dark');
const c = q.get('color');
if (c === 'yellow') document.body.classList.add('fg-yellow');
else if (c && /^[0-9a-fA-F]{6}$/.test(c)) document.getElementById('wrap').style.color = '#' + c;
const sz = parseFloat(q.get('size'));
if (sz) document.getElementById('wrap').style.fontSize = sz + 'vh';
const mx = parseInt(q.get('max'), 10);
if (mx >= 20) MAX = mx;

function lineCount() {
  const cs = getComputedStyle(el);
  let lh = parseFloat(cs.lineHeight);
  if (!lh || isNaN(lh)) lh = parseFloat(cs.fontSize) * 1.28;
  const pad = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
  return Math.max(1, Math.round((el.clientHeight - pad) / lh));
}

let full = '';
function render() {
  let text = full.replace(/\\s+/g, ' ').trim();
  if (!text) { el.textContent = ''; return; }
  if (text.length > MAX) text = text.slice(-MAX);
  el.textContent = text;
  // Roll-up: keep only the newest 2 rendered lines; older words drop off the top.
  let guard = 0;
  while (lineCount() > 2 && guard < 200) {
    const m = text.match(/^\\S+\\s+/);
    if (!m) { text = text.slice(1); } else { text = text.slice(m[0].length); }
    el.textContent = text;
    guard++;
  }
}

const es = new EventSource('events?session=' + encodeURIComponent(SESSION));
es.onmessage = e => {
  try {
    const d = JSON.parse(e.data);
    full = (d.text || '');
    render();
  } catch (_) {}
};
es.onerror = () => {};
</script></body></html>
"""


def main():
    global OUT_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8088)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.out:
        OUT_DIR = os.path.abspath(a.out)
    os.makedirs(OUT_DIR, exist_ok=True)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"caption bridge on http://{a.host}:{a.port}")
    print(f"  phone page : http://<this-host>:{a.port}/phone")
    print(f"  OBS overlay: http://127.0.0.1:{a.port}/overlay?session=live")
    print(f"  srt        : http://127.0.0.1:{a.port}/srt?session=live")
    print(f"  sessions in: {OUT_DIR}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
