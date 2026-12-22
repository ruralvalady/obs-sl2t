"""
OBS-SL2T — server-side Sign-Speak realtime credential service.

Where this runs (Hostinger VPS)
    file          /opt/sl2t/app/main.py
    interpreter   /opt/sl2t/venv/bin/python  (uvicorn[standard] installed)
    run           uvicorn main:app --host 127.0.0.1 --port 8001
    systemd       sl2t-api.service
    env file      /etc/sl2t/sl2t.env   (root:root, chmod 600; never committed)
    public URL    https://captions.multimediaworx.net/api/...
                  https://obs-sl2t-hackathon.multimediaworx.net/api/...
    nginx         location /api/ -> http://127.0.0.1:8001/   (prefix stripped)
                  location = /api/realtime/secret -> 8001/realtime/secret (rate-limited)

Endpoints
    GET  /                 service name + endpoint list
    GET  /health           liveness; reports whether a Sign-Speak key is configured
    POST /realtime/secret  mints a one-use Sign-Speak WebRTC client secret for the
                           studio page, server-side, with the secret API key.

What this service does NOT do
    - It never returns, logs or stores SIGN_SPEAK_API_KEY. Only the browser gets the
      short-lived, single-call `s8k_cs_…` client secret created for one session.
    - No microphone audio is handled. The studio page captures webcam video only.
    - The old landmark/WebSocket receiver that used to live in this file was a
      different prototype and is not part of OBS-SL2T.

Sign-Speak API flow for POST /realtime/secret
    1. Server  POST {base}/realtime/client_secrets  (Authorization: Bearer secret key)
               body: {"session": {"modalities": ["slr"], "slr": {"model": "iris.5.glance", "fps": 15}}}
    2. Returns a client secret value (s8k_cs_…) + ice_servers + expires_at.
    3. The browser then sends the WebRTC offer to {base}/realtime/calls with that
       client secret (see studio.html). Usage is billed per input second by Sign-Speak.

Environment
    SIGN_SPEAK_API_KEY    required. Secret key s8k_sk_… created in the Sign-Speak portal.
    SIGN_SPEAK_API_BASE   optional, default https://api.sign-speak.com/v1
    SL2T_SLR_MODEL        optional, default iris.5.glance
    SL2T_SLR_FPS          optional, default 30 (allowed by Sign-Speak: 15 or 30)
    SL2T_SLR_INTERIM_MODEL optional, default iris.5.glimpse; set empty to omit interim model
    SL2T_SLR_INTERIM_RATE_HZ  optional, default 3 (1-30; FAQ's responsive setting)
    SL2T_MIN_REMAINING_SECONDS  optional, default 10: refuse to mint when the
                          rolling-30-day input-second quota has less left
    SL2T_HTTP_TIMEOUT     optional, default 25 seconds
"""

from __future__ import annotations

import logging
import os
import time
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

SIGN_SPEAK_BASE = os.environ.get("SIGN_SPEAK_API_BASE", "https://api.sign-speak.com/v1").rstrip("/")
SIGN_SPEAK_API_KEY = os.environ.get("SIGN_SPEAK_API_KEY", "").strip()
DEFAULT_SLR_MODEL = os.environ.get("SL2T_SLR_MODEL", "iris.5.glance").strip()
DEFAULT_SLR_FPS = int(os.environ.get("SL2T_SLR_FPS", "30"))
DEFAULT_SLR_INTERIM_MODEL = os.environ.get("SL2T_SLR_INTERIM_MODEL", "iris.5.glimpse").strip()
DEFAULT_SLR_INTERIM_RATE_HZ = int(os.environ.get("SL2T_SLR_INTERIM_RATE_HZ", "3"))
MIN_REMAINING_SECONDS = float(os.environ.get("SL2T_MIN_REMAINING_SECONDS", "10"))
HTTP_TIMEOUT = float(os.environ.get("SL2T_HTTP_TIMEOUT", "25"))

log = logging.getLogger("uvicorn.error")

app = FastAPI(
    title="OBS-SL2T API",
    version="1.0.0",
    description="Server-side Sign-Speak credential service for OBS-SL2T live ASL captions.",
    # Public docs/openapi are intentionally off; the judge-facing page is studio.html.
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


class SecretRequest(BaseModel):
    """Optional overrides for the Sign-Speak realtime session."""

    model: Optional[str] = Field(default=None, description="IRIS model, e.g. iris.5.glance")
    interim_model: Optional[str] = Field(default=None, description="Interim model, e.g. iris.5.glimpse")
    interim_rate_hz: Optional[int] = Field(default=None, ge=1, le=30, description="Interim results per second (default 3)")
    fps: Optional[int] = Field(default=None, ge=1, le=30, description="Recognition frame rate: 15 or 30")


@app.get("/")
async def index():
    return {
        "service": "OBS-SL2T API",
        "endpoints": ["GET /health", "POST /realtime/secret"],
    }


@app.get("/health")
async def health():
    # Never includes the key; tells operators whether the env file is loaded.
    return {
        "ok": True,
        "service": "obs-sl2t-api",
        "signspeak_key_configured": bool(SIGN_SPEAK_API_KEY),
        "model": DEFAULT_SLR_MODEL,
    }


async def _remaining_input_seconds(client: httpx.AsyncClient, headers: dict) -> Optional[float]:
    """Best-effort credit guard: remaining rolling-30-day input seconds.

    GET /usage is secret-key only and requires start_time.  Returns None when the
    quota is not reported or unlimited (we then rely on Sign-Speak's 402/429 at
    mint time).  Never raises: a usage hiccup should not block a valid mint.
    """
    now = int(time.time())
    try:
        r = await client.get(
            f"{SIGN_SPEAK_BASE}/usage",
            headers=headers,
            params={"start_time": now - 30 * 24 * 3600, "end_time": now, "bucket": "day"},
        )
        if r.status_code != 200:
            return None
        quota = (r.json() or {}).get("quota") or {}
        meter = quota.get("input_seconds") or {}
        limit, used = meter.get("limit_seconds"), meter.get("used_seconds")
        if isinstance(limit, (int, float)) and isinstance(used, (int, float)):
            return float(limit) - float(used)
    except Exception as exc:  # timeout, bad JSON, etc.
        log.warning("usage check skipped: %s", type(exc).__name__)
    return None


@app.post("/realtime/secret")
async def realtime_secret(req: Optional[SecretRequest] = None):
    """Mint one one-use Sign-Speak realtime client secret.

    Called by studio.html (same origin, through nginx /api/realtime/secret).
    The secret API key stays here; the browser only receives s8k_cs_…
    """
    if not SIGN_SPEAK_API_KEY:
        raise HTTPException(
            status_code=503,
            detail={"error": "signspeak_key_not_configured"},
        )

    model = (req.model if req and req.model else DEFAULT_SLR_MODEL).strip()
    fps = req.fps if req and req.fps else DEFAULT_SLR_FPS
    if fps not in (15, 30):
        raise HTTPException(status_code=400, detail={"error": "invalid_fps", "allowed": [15, 30]})
    if not model or len(model) > 64:
        raise HTTPException(status_code=400, detail={"error": "invalid_model"})
    rate_hz = req.interim_rate_hz if (req and req.interim_rate_hz) else DEFAULT_SLR_INTERIM_RATE_HZ
    if not isinstance(rate_hz, int) or not (1 <= rate_hz <= 30):
        raise HTTPException(status_code=400, detail={"error": "invalid_interim_rate_hz", "allowed": [1, 30]})

    slr: dict = {"model": model, "fps": fps}
    interim = (req.interim_model if req and req.interim_model else DEFAULT_SLR_INTERIM_MODEL).strip()
    if interim:
        slr["interim"] = {"model": interim, "rate_hz": rate_hz}

    payload = {"session": {"modalities": ["slr"], "slr": slr}}
    headers = {
        "Authorization": f"Bearer {SIGN_SPEAK_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            # Credit guard: refuse to start when the reported input-second quota is
            # (nearly) used up. Unknown/unlimited quota -> let Sign-Speak decide.
            remaining = await _remaining_input_seconds(client, headers)
            if remaining is not None and remaining < MIN_REMAINING_SECONDS:
                raise HTTPException(
                    status_code=402,
                    detail={
                        "error": "insufficient_input_seconds",
                        "remaining_seconds": round(remaining, 2),
                        "minimum_seconds": MIN_REMAINING_SECONDS,
                    },
                )

            upstream = await client.post(
                f"{SIGN_SPEAK_BASE}/realtime/client_secrets",
                headers=headers,
                json=payload,
            )
    except HTTPException:
        raise
    except httpx.TimeoutException:
        log.warning("Sign-Speak client secret request timed out")
        raise HTTPException(status_code=504, detail={"error": "signspeak_timeout"})
    except httpx.HTTPError as exc:
        log.warning("Sign-Speak client secret request failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail={"error": "signspeak_unreachable"})

    if upstream.status_code not in (200, 201):
        # Pass through Sign-Speak's actionable client errors (402 credit, 429 cap,
        # 403 permission, 400 invalid request) with only a safe error summary.
        safe_detail: dict = {"error": "signspeak_error", "upstream_status": upstream.status_code}
        try:
            body = upstream.json()
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                for key in ("code", "type", "message"):
                    if isinstance(err.get(key), str):
                        safe_detail[key] = err[key][:300]
            elif isinstance(err, str):
                safe_detail["message"] = err[:300]
            if isinstance(body, dict) and isinstance(body.get("detail"), str):
                safe_detail["message"] = body["detail"][:300]
        except Exception:
            pass
        log.warning("Sign-Speak client secret rejected: status=%s error=%s",
                    upstream.status_code, safe_detail.get("code") or safe_detail.get("message"))
        status = upstream.status_code if upstream.status_code in (400, 401, 402, 403, 429) else 502
        raise HTTPException(status_code=status, detail=safe_detail)

    try:
        data = upstream.json()
    except Exception:
        raise HTTPException(status_code=502, detail={"error": "signspeak_bad_json"})

    cs = data.get("client_secret") if isinstance(data, dict) else None
    value = cs.get("value") if isinstance(cs, dict) else None
    if not value or not str(value).startswith("s8k_cs_"):
        log.warning("Sign-Speak response missing client secret")
        raise HTTPException(status_code=502, detail={"error": "signspeak_missing_client_secret"})

    log.info("minted realtime client secret (model=%s fps=%s interim=%s rate=%s)",
             model, fps, interim or "-", rate_hz)
    return {
        "id": data.get("id"),
        "client_secret": {
            "value": value,
            "expires_at": cs.get("expires_at"),
        },
        "ice_servers": data.get("ice_servers") or [],
        "session": data.get("session"),
    }
