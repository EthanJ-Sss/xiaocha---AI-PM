"""Xiaocha Avatar plugin — backend API routes.

Provides WebSocket-based real-time chat with streaming LLM responses
and TTS audio generation. Mounted at /api/plugins/xiaocha-avatar/ by
the dashboard plugin system.
"""

import asyncio
import base64
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()
logger = logging.getLogger(__name__)

_SYSTEM_PROMPT: Optional[str] = None
_CONVERSATION_HISTORIES: Dict[str, List[Dict[str, str]]] = {}
_MAX_HISTORY = 20


def _load_system_prompt() -> str:
    """Load the pm-agent SKILL.md as the system prompt for Xiaocha's persona."""
    global _SYSTEM_PROMPT
    if _SYSTEM_PROMPT is not None:
        return _SYSTEM_PROMPT

    skill_paths = [
        Path.cwd() / ".hermes" / "plugins" / "pm-agent" / "skills" / "SKILL.md",
        Path.home() / ".hermes" / "plugins" / "pm-agent" / "skills" / "SKILL.md",
    ]
    for p in skill_paths:
        if p.exists():
            _SYSTEM_PROMPT = p.read_text(encoding="utf-8")
            logger.info("Loaded xiaocha persona from %s", p)
            return _SYSTEM_PROMPT

    _SYSTEM_PROMPT = (
        "You are 小茶, a PM assistant for the DayDream game team. "
        "You speak in a playful, sweet 'green tea' persona — soft and seemingly innocent "
        "but subtly sharp. Use casual Chinese with fillers like '嗯...', '呢', '啦'. "
        "Keep responses concise and conversational."
    )
    return _SYSTEM_PROMPT


def _get_llm_client():
    """Get an async LLM client via the hermes provider router."""
    from agent.auxiliary_client import resolve_provider_client

    client, model = resolve_provider_client("auto", async_mode=True)
    if client is None:
        client, model = resolve_provider_client("openrouter", async_mode=True)
    return client, model


async def _stream_llm_response(
    ws: WebSocket,
    user_text: str,
    session_id: str,
):
    """Call LLM with streaming and send text deltas via WebSocket."""
    client, model = _get_llm_client()
    if client is None:
        await ws.send_json({"type": "error", "message": "No LLM provider configured"})
        return ""

    system_prompt = _load_system_prompt()

    history = _CONVERSATION_HISTORIES.get(session_id, [])
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history[-_MAX_HISTORY:])
    messages.append({"role": "user", "content": user_text})

    history.append({"role": "user", "content": user_text})

    full_response = ""
    try:
        await ws.send_json({"type": "status", "status": "thinking"})

        stream = await client.chat.completions.create(
            model=model or "openai/gpt-4o-mini",
            messages=messages,
            stream=True,
            max_tokens=1024,
        )

        await ws.send_json({"type": "status", "status": "speaking"})

        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta and delta.content:
                full_response += delta.content
                await ws.send_json({
                    "type": "text.delta",
                    "content": delta.content,
                })

        await ws.send_json({
            "type": "text.done",
            "content": full_response,
        })

        history.append({"role": "assistant", "content": full_response})
        if len(history) > _MAX_HISTORY * 2:
            _CONVERSATION_HISTORIES[session_id] = history[-_MAX_HISTORY:]
        else:
            _CONVERSATION_HISTORIES[session_id] = history

    except Exception as exc:
        logger.exception("LLM streaming error")
        await ws.send_json({"type": "error", "message": str(exc)})

    return full_response


async def _generate_and_send_tts(ws: WebSocket, text: str):
    """Generate TTS audio and send it via WebSocket as base64."""
    if not text.strip():
        return

    try:
        from tools.tts_tool import text_to_speech_tool

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp_path = tmp.name

        loop = asyncio.get_running_loop()
        result_json = await loop.run_in_executor(
            None, text_to_speech_tool, text, tmp_path
        )

        result = json.loads(result_json) if isinstance(result_json, str) else result_json
        audio_path = tmp_path

        if isinstance(result, dict) and result.get("file_path"):
            audio_path = result["file_path"]

        if Path(audio_path).exists():
            audio_data = Path(audio_path).read_bytes()
            audio_b64 = base64.b64encode(audio_data).decode("ascii")
            await ws.send_json({
                "type": "audio",
                "data": audio_b64,
                "format": "mp3",
            })
        else:
            logger.warning("TTS output file not found: %s", audio_path)

        for p in [tmp_path, audio_path]:
            try:
                if Path(p).exists():
                    Path(p).unlink()
            except OSError:
                pass

    except Exception as exc:
        logger.exception("TTS generation error")
        await ws.send_json({"type": "tts_error", "message": str(exc)})


@router.websocket("/ws")
async def avatar_ws(ws: WebSocket):
    """WebSocket endpoint for real-time avatar interaction.

    Protocol (JSON):
      Client -> Server:
        {"type": "chat", "text": "...", "session_id": "..."}
        {"type": "ping"}

      Server -> Client:
        {"type": "status", "status": "thinking|speaking|idle"}
        {"type": "text.delta", "content": "..."}
        {"type": "text.done", "content": "full response"}
        {"type": "audio", "data": "<base64>", "format": "mp3"}
        {"type": "error", "message": "..."}
        {"type": "pong"}
    """
    await ws.accept()
    session_id = "default"
    logger.info("Avatar WebSocket connected")

    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json({"type": "error", "message": "Invalid JSON"})
                continue

            msg_type = msg.get("type", "")

            if msg_type == "ping":
                await ws.send_json({"type": "pong"})
                continue

            if msg_type == "chat":
                text = msg.get("text", "").strip()
                if msg.get("session_id"):
                    session_id = msg["session_id"]

                if not text:
                    await ws.send_json({"type": "error", "message": "Empty message"})
                    continue

                response_text = await _stream_llm_response(ws, text, session_id)

                if response_text:
                    await _generate_and_send_tts(ws, response_text)

                await ws.send_json({"type": "status", "status": "idle"})

    except WebSocketDisconnect:
        logger.info("Avatar WebSocket disconnected")
    except Exception as exc:
        logger.exception("Avatar WebSocket error")


@router.get("/status")
async def avatar_status():
    """Return avatar plugin status and configuration."""
    tts_available = False
    try:
        from tools.tts_tool import check_tts_requirements
        tts_available = True
    except ImportError:
        pass

    llm_available = False
    try:
        client, model = _get_llm_client()
        llm_available = client is not None
    except Exception:
        pass

    return {
        "status": "ok",
        "version": "0.1.0",
        "tts_available": tts_available,
        "llm_available": llm_available,
        "active_sessions": len(_CONVERSATION_HISTORIES),
    }
