# OBS-SL2T — live ASL → English captions in OBS Studio

Real-time American Sign Language to English captions inside **OBS Studio** (free,
open-source), powered by **Sign-Speak IRIS 5**. Built for Deaf creators, ASL
teachers, coaches and course platforms who stream without an interpreter and
without paying for premium livestream software.

- Live demo: https://captions.multimediaworx.net/studio.html
- Hackathon entry name: OBS-SL2T — The IRIS 5 Hackathon, December 2026

## What it does

1. A signer signs ASL to a webcam.
2. The studio page (Chrome) opens a Sign-Speak IRIS 5 real-time WebRTC session.
3. The transcript streams into a local caption bridge.
4. OBS shows it in a transparent Browser Source overlay — bottom/white by
   default, or top/yellow/dark with large phone-readable text.
5. Designed text is sized for the viewer's screen, not the streamer's monitor:
   `size=` (vh) and `max=` (characters on screen) keep captions to at most two
   lines, rolling up word by word while signing.
6. After recording, the REST API (`response_format: "srt"`) returns a subtitle
   file for YouTube, and the transcript can be written to WordPress.

## Architecture

![OBS-SL2T architecture](01_architecture.png)

```
Webcam ─► Chrome studio.html ─► Sign-Speak API (IRIS 5, WebRTC)
                    │                        ▲  client secret minted server-side
                    ▼                        │
        /captions/ingest ─► bridge.py ─► SSE ─► OBS Browser Source overlay
                                   └─► session .jsonl ─► .srt (YouTube)
```

## Repo contents

| File | Role |
|---|---|
| `studio.html` | Chrome page: webcam + Sign-Speak WebRTC session, posts transcript to bridge |
| `main.py` | FastAPI service: `GET /health` + `POST /realtime/secret` — mints one-use Sign-Speak realtime client secrets server-side, with safe error pass-through |
| `bridge.py` | Caption bridge (stdlib only): `/phone`, `/ingest`, `/overlay`, `/events`, `/srt` |
| `phone.html` | Fallback capture page: Pixel Gboard sign-to-text into the same overlay |
| `requirements.txt` | Python dependencies |
| `.env.example` | Environment template (no real keys) |
| `ACCESSIBILITY_LAYOUT.md` | Caption sizing rules + scene accessibility commitments |
| `OBS_SCENES.md` | OBS scene/source map |

## How Sign-Speak is used

- `POST /v1/realtime/client_secrets` (server-side, `Authorization: Bearer`) mints a
  short-lived `s8k_cs_…` client secret for one WebRTC session (`slr.model:
  iris.5.glance`, interim `iris.5.glimpse`, fps 15).
- Browser posts the SDP offer to `POST /v1/realtime/calls`; events arrive on the
  data channel `sign-speak-events` (`session.admitted`, `slr.start`,
  `slr.transcript.done`).
- Recorded pass: `POST /v1/sign/translations` with `model: iris.5.gaze` and
  `response_format: "srt"`; poll `GET /sign/translations/{id}` (or the
  `sign.translation.completed` webhook). The returned caption file uploads via
  YouTube `captions.insert`.

Secret keys live only in `/etc/sl2t/sl2t.env` on the server. The browser never
receives them. Microphone audio is never uploaded (camera only).

## Run locally

```bash
python3 -m venv venv && . venv/bin/activate
pip install -r requirements.txt
export SIGN_SPEAK_API_KEY=s8k_sk_...   # your Sign-Speak secret key
python3 bridge.py --port 8088 --out ./sessions
uvicorn main:app --host 127.0.0.1 --port 8001
# open http://127.0.0.1:8088/phone  and  http://127.0.0.1:8001/docs
```

## Use studio.html (live Sign-Speak IRIS 5 captions)

1. Open `https://<host>/studio.html?session=live` in **Chrome** (camera permission).
2. Press **Start session**. The page asks our `/api/realtime/secret` for a one-use
   Sign-Speak client secret, opens the camera (video only), posts the WebRTC offer to
   `https://api.sign-speak.com/v1/realtime/calls` and joins the `sign-speak-events`
   data channel.
3. Wait for **ready / admitted**, press **Space** (or *Begin signing*), sign ASL, then
   press **Space** again (*Finish phrase*). The transcript is POSTed to
   `/captions/ingest` for that session.
4. In OBS, a Browser Source on `/captions/overlay?session=live` (or the top/yellow
   style) shows the text. The same text stays in the transcript panel and
   `session.jsonl` on the server.

The OBS offer contains an audio m-line first (required by Sign-Speak) but no
microphone track is added — `getUserMedia({audio:false})` only.

## Verification / API usage

API usage for this project can be checked against the Sign-Speak account under
the key label `hackathon-obs-sl2t`: requests come from the bridge/API server.
Hackathon judges have a quota-capped key for the hosted demo.

## Privacy & consent

- Only a 2D landmark representation is sent for live recognition; video is not
  stored by Sign-Speak.
- No microphone audio is captured or uploaded.
- Session transcripts are stored on the server only for the active session and
  can be deleted.
- ASL videos and personal data are used with consent.

## License

MIT (see LICENSE). Sign-Speak's API, models and documentation remain theirs.
