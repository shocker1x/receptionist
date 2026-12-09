"""Per-turn latency logger: one JSONL row per agent reply.

Timeline for a turn (all times in ms, measured from "user stopped speaking"):

    user stops ──► STT final ──► end-of-turn decided ──► LLM first token ──► TTS first byte ──► agent audio starts
                   transcription_delay_ms   eou_delay_ms   llm_ttft_ms         tts_ttfb_ms        voice_to_voice_ms

LiveKit reports the stage numbers in `metrics_collected` events keyed by speech_id. Voice-to-voice
comes from the session state events: user_state speaking->listening (VAD end of speech, backdated
to when speech really ended) to agent_state ->speaking (first audio frame handed to the room).
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any

from livekit.agents import AgentSession, metrics

logger = logging.getLogger("receptionist.metrics")


class TurnLogger:
    def __init__(self, session: AgentSession, out_dir: Path, config: dict[str, Any]) -> None:
        self.session = session
        self.config = config
        self.call_id = uuid.uuid4().hex[:12]
        out_dir.mkdir(parents=True, exist_ok=True)
        self.path = out_dir / f"turns-{time.strftime('%Y%m%d')}.jsonl"
        self._turns: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._user_stopped_at: float | None = None
        self._user_turn_claimed = True  # the greeting has no user turn before it

        session.on("user_state_changed", self._on_user_state)
        session.on("agent_state_changed", self._on_agent_state)
        session.on("metrics_collected", self._on_metrics)
        session.on("close", lambda _ev: self.flush(all_rows=True))

    def _row(self, speech_id: str) -> dict[str, Any]:
        if speech_id not in self._turns:
            self._turns[speech_id] = {"call_id": self.call_id, "speech_id": speech_id, **self.config}
            self._order.append(speech_id)
        return self._turns[speech_id]

    # --- events -------------------------------------------------------------------------------
    def _on_user_state(self, ev) -> None:
        ts = ev.speech_timestamp or ev.created_at
        if ev.old_state == "speaking" and ev.new_state == "listening":
            self._user_stopped_at = ts
            self._user_turn_claimed = False
        elif ev.new_state == "speaking":
            self.flush()

    def _on_agent_state(self, ev) -> None:
        if ev.new_state != "speaking":
            return
        speech = self.session.current_speech
        if speech is None:
            return
        row = self._row(speech.id)
        if "agent_audio_at" in row:
            return  # second "speaking" for the same reply (e.g. after a tool call); keep the first
        row["agent_audio_at"] = ev.created_at
        if not self._user_turn_claimed and self._user_stopped_at is not None:
            row["user_stopped_at"] = self._user_stopped_at
            row["voice_to_voice_ms"] = round((ev.created_at - self._user_stopped_at) * 1000, 1)
            self._user_turn_claimed = True

    def _on_metrics(self, ev) -> None:
        m = ev.metrics
        sid = getattr(m, "speech_id", None)
        if sid is None:
            return
        row = self._row(sid)
        if isinstance(m, metrics.EOUMetrics):
            row["transcription_delay_ms"] = round(m.transcription_delay * 1000, 1)
            row["eou_delay_ms"] = round(m.end_of_utterance_delay * 1000, 1)
        elif isinstance(m, metrics.LLMMetrics):
            row["llm_calls"] = row.get("llm_calls", 0) + 1
            row.setdefault("llm_ttft_ms", round(m.ttft * 1000, 1) if m.ttft >= 0 else None)
            row["llm_prompt_tokens"] = row.get("llm_prompt_tokens", 0) + m.prompt_tokens
            row["llm_cached_tokens"] = row.get("llm_cached_tokens", 0) + m.prompt_cached_tokens
            row["llm_completion_tokens"] = row.get("llm_completion_tokens", 0) + m.completion_tokens
            row["llm_cancelled"] = row.get("llm_cancelled", False) or m.cancelled
        elif isinstance(m, metrics.TTSMetrics):
            row.setdefault("tts_ttfb_ms", round(m.ttfb * 1000, 1) if m.ttfb >= 0 else None)
            row["tts_cancelled"] = row.get("tts_cancelled", False) or m.cancelled

    # --- output -------------------------------------------------------------------------------
    def flush(self, all_rows: bool = False) -> None:
        """Write finished rows. A row is finished once its audio started (or at call end)."""
        keep = []
        with self.path.open("a", encoding="utf-8") as f:
            for sid in self._order:
                row = self._turns[sid]
                if all_rows or "agent_audio_at" in row:
                    row["logged_at"] = time.time()
                    f.write(json.dumps(row) + "\n")
                    del self._turns[sid]
                else:
                    keep.append(sid)
        self._order = keep
        if all_rows:
            logger.info("turn metrics written to %s", self.path)
