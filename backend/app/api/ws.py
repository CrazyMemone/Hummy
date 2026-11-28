"""WebSocket endpoints for agent/timeline events and Deepgram streaming STT."""

from __future__ import annotations

import asyncio
import json
import logging

import websockets
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.stt import deepgram_stream_url, stt_capabilities
from app.utils import iso

logger = logging.getLogger(__name__)
router = APIRouter(tags=["realtime"])


@router.websocket("/ws/executions/{execution_id}")
async def execution_socket(websocket: WebSocket, execution_id: str) -> None:
    ctx = websocket.app.state.ctx
    await ctx.hub.connect(execution_id, websocket)
    await websocket.send_json(
        {
            "type": "connected",
            "execution_id": execution_id,
            "server_time": iso(),
            "clients": ctx.hub.count(execution_id),
        }
    )
    try:
        while True:
            raw = await websocket.receive_text()
            if raw == "ping":
                await websocket.send_json({"type": "pong", "server_time": iso()})
            # The demo protocol is server -> client; client messages are keepalives.
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # pragma: no cover - network race
        logger.info("WebSocket closed: %s", exc)
    finally:
        await ctx.hub.disconnect(execution_id, websocket)


@router.websocket("/ws/stt")
async def speech_socket(websocket: WebSocket) -> None:
    """Proxy browser PCM audio to Deepgram streaming and return transcripts.

    Browser -> backend: binary Int16 PCM (16 kHz mono) while PTT is held.
    Browser -> backend: {"type": "finalize"} on release.
    Backend -> browser: ready / partial / final / error.
    """

    ctx = websocket.app.state.ctx
    settings = ctx.settings
    capabilities = stt_capabilities(settings)
    await websocket.accept()

    if capabilities["provider"] != "deepgram":
        await websocket.send_json(
            {
                "type": "error",
                "code": "stt_unavailable",
                "message": capabilities.get("reason") or "Deepgram non configurato",
            }
        )
        await websocket.close(code=1011)
        return

    try:
        deepgram = await websockets.connect(
            deepgram_stream_url(settings),
            additional_headers={"Authorization": f"Token {settings.deepgram_api_key}"},
            open_timeout=10,
            max_size=2**21,
        )
    except Exception as exc:  # pragma: no cover - external service
        logger.warning("Deepgram connection failed: %s", exc)
        await websocket.send_json(
            {
                "type": "error",
                "code": "deepgram_connect",
                "message": "Deepgram non raggiungibile. Controlla la chiave o riprova.",
            }
        )
        await websocket.close(code=1011)
        return

    await websocket.send_json(
        {
            "type": "ready",
            "provider": "deepgram",
            "model": settings.deepgram_model,
            "language": settings.deepgram_language,
            "sample_rate": settings.deepgram_sample_rate,
        }
    )

    stop = asyncio.Event()

    async def client_to_deepgram() -> None:
        try:
            while not stop.is_set():
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                audio = message.get("bytes")
                if audio:
                    await deepgram.send(audio)
                    continue
                text = message.get("text")
                if not text:
                    continue
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    continue
                command = data.get("type")
                if command == "finalize":
                    await deepgram.send(json.dumps({"type": "Finalize"}))
                elif command == "keepalive":
                    await deepgram.send(json.dumps({"type": "KeepAlive"}))
                elif command == "close":
                    await deepgram.send(json.dumps({"type": "CloseStream"}))
                    break
        except WebSocketDisconnect:
            pass
        except Exception as exc:  # pragma: no cover - network race
            logger.info("STT client stream ended: %s", exc)
        finally:
            stop.set()

    async def deepgram_to_client() -> None:
        try:
            async for raw in deepgram:
                if isinstance(raw, bytes):
                    continue
                data = json.loads(raw)
                event_type = data.get("type")
                if event_type == "Results":
                    alternatives = (data.get("channel") or {}).get("alternatives") or [{}]
                    alternative = alternatives[0] if alternatives else {}
                    transcript = (alternative.get("transcript") or "").strip()
                    is_final = bool(data.get("is_final") or alternative.get("is_final"))
                    if transcript:
                        await websocket.send_json(
                            {
                                "type": "final" if is_final else "partial",
                                "transcript": transcript,
                                "speech_final": bool(data.get("speech_final")),
                                "confidence": alternative.get("confidence"),
                            }
                        )
                elif event_type == "UtteranceEnd":
                    await websocket.send_json({"type": "utterance_end"})
                elif event_type == "Metadata":
                    await websocket.send_json(
                        {"type": "metadata", "request_id": data.get("request_id")}
                    )
                elif event_type == "Error":
                    await websocket.send_json(
                        {
                            "type": "error",
                            "code": "deepgram",
                            "message": data.get("description") or "Errore Deepgram",
                        }
                    )
        except Exception as exc:  # pragma: no cover - network race
            logger.info("Deepgram stream ended: %s", exc)
        finally:
            stop.set()

    tasks = [
        asyncio.create_task(client_to_deepgram()),
        asyncio.create_task(deepgram_to_client()),
    ]
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in tasks:
        if not task.done():
            task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    try:
        await deepgram.close()
    except Exception:
        pass
    try:
        await websocket.close()
    except Exception:
        pass
