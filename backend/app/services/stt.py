"""Speech-to-text configuration and Deepgram helpers."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import Settings


def stt_capabilities(settings: Settings) -> dict[str, Any]:
    """Return the public STT configuration used by the browser."""

    provider = settings.stt_provider.lower().strip()
    has_key = bool(settings.deepgram_api_key)
    if provider == "webspeech":
        effective = "webspeech"
        reason = "STT_PROVIDER=webspeech"
    elif provider == "deepgram":
        effective = "deepgram" if has_key else "webspeech"
        reason = None if has_key else "DEEPGRAM_API_KEY non configurata"
    else:
        effective = "deepgram" if has_key else "webspeech"
        reason = None if has_key else "DEEPGRAM_API_KEY non configurata"
    return {
        "provider": effective,
        "language": settings.deepgram_language,
        "model": settings.deepgram_model,
        "sample_rate": settings.deepgram_sample_rate,
        "endpoint": "/ws/stt" if effective == "deepgram" else None,
        "reason": reason,
    }


def deepgram_stream_url(settings: Settings) -> str:
    params = {
        "model": settings.deepgram_model,
        "language": settings.deepgram_language,
        "smart_format": "true",
        "interim_results": "true",
        "encoding": "linear16",
        "sample_rate": str(settings.deepgram_sample_rate),
        "channels": "1",
        "punctuate": "true",
        "endpointing": str(settings.deepgram_endpointing_ms),
        "utterance_end_ms": "1200",
        "vad_events": "true",
    }
    return f"{settings.deepgram_stream_url}?{urlencode(params)}"


async def transcribe_recording(
    settings: Settings, data: bytes, content_type: str | None
) -> str:
    if not settings.deepgram_api_key:
        raise RuntimeError("DEEPGRAM_API_KEY non configurata")
    params = {
        "model": settings.deepgram_model,
        "language": settings.deepgram_language,
        "smart_format": "true",
    }
    headers = {
        "Authorization": f"Token {settings.deepgram_api_key}",
        "Content-Type": content_type or "audio/webm",
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            f"{settings.deepgram_rest_url}/v1/listen",
            params=params,
            headers=headers,
            content=data,
        )
    if response.status_code >= 400:
        raise RuntimeError(f"Deepgram {response.status_code}: {response.text[:300]}")
    payload = response.json()
    try:
        return payload["results"]["channels"][0]["alternatives"][0]["transcript"]
    except (KeyError, IndexError):
        return ""
