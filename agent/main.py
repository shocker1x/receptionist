"""Day 1: a dental clinic voice receptionist that talks in the browser.

Pipeline: Silero VAD -> Deepgram STT -> fast LLM (Groq or OpenAI) -> Cartesia/ElevenLabs TTS,
all running inside a LiveKit Agents worker.

Run:
    uv run agent/main.py download-files   # once, fetches the VAD / turn detector weights
    uv run agent/main.py console          # talk in your terminal (mic + speakers)
    uv run agent/main.py dev              # join LiveKit Cloud; talk from the browser
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    MetricsCollectedEvent,
    TurnHandlingOptions,
    cli,
    metrics,
)
from livekit.plugins import cartesia, deepgram, elevenlabs, groq, openai, silero
from livekit.plugins.turn_detector.english import EnglishModel  # imported here so download-files fetches it

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env.local")
load_dotenv(ROOT / ".env")

logger = logging.getLogger("receptionist")

CLINIC_NAME = os.getenv("CLINIC_NAME", "Bright Smile Dental")

INSTRUCTIONS = f"""You are the phone receptionist for {CLINIC_NAME}, a dental clinic.
You are speaking out loud, so:
- Keep every reply to one or two short sentences.
- Never use lists, markdown, emojis or symbols.
- Say times and dates the way a person would, like "Tuesday at three p m".
- Ask one question at a time.
You can help with opening hours, prices, location, and booking, moving or cancelling appointments.
You do not have booking tools yet. If someone wants to book, collect their name, phone number
and preferred day and time, read it back to confirm, and say the clinic will confirm by text.
Never give medical advice. For pain or an emergency, tell them to come in or call emergency services."""


class Receptionist(Agent):
    def __init__(self) -> None:
        super().__init__(instructions=INSTRUCTIONS)

    async def on_enter(self) -> None:
        self.session.generate_reply(
            instructions=f"Greet the caller as the receptionist at {CLINIC_NAME} and ask how you can help."
        )


def build_stt():
    return deepgram.STT(model=os.getenv("DEEPGRAM_MODEL", "nova-3"), language="en")


def build_llm():
    provider = os.getenv("LLM_PROVIDER", "groq").lower()
    if provider == "openai":
        return openai.LLM(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
    if provider == "groq":
        # gpt-oss on Groq is a reasoning model; the plugin sets reasoning_effort="low" for it.
        return groq.LLM(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"))
    raise ValueError(f"Unknown LLM_PROVIDER={provider!r} (use groq or openai)")


def build_tts():
    provider = os.getenv("TTS_PROVIDER", "cartesia").lower()
    if provider == "cartesia":
        voice = os.getenv("CARTESIA_VOICE")
        return cartesia.TTS(model="sonic-3", **({"voice": voice} if voice else {}))
    if provider == "elevenlabs":
        return elevenlabs.TTS()
    raise ValueError(f"Unknown TTS_PROVIDER={provider!r} (use cartesia or elevenlabs)")


def build_turn_detection():
    mode = os.getenv("TURN_DETECTION", "vad").lower()
    if mode == "model":
        return EnglishModel()
    return "vad"  # silence-based baseline; day 6 compares this against the model


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer()
server.setup_fnc = prewarm


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    ctx.log_context_fields = {"room": ctx.room.name}

    session: AgentSession = AgentSession(
        vad=ctx.proc.userdata["vad"],
        stt=build_stt(),
        llm=build_llm(),
        tts=build_tts(),
        turn_handling=TurnHandlingOptions(
            turn_detection=build_turn_detection(),
            # Barge-in is on by default; day 5 tunes min duration/words for backchannels.
            interruption={"resume_false_interruption": True, "false_interruption_timeout": 1.0},
            preemptive_generation={"enabled": True},
        ),
    )

    # Day 2 replaces this with a per-turn JSONL logger; for now just print LiveKit's metrics.
    @session.on("metrics_collected")
    def _on_metrics(ev: MetricsCollectedEvent) -> None:
        metrics.log_metrics(ev.metrics)

    await session.start(agent=Receptionist(), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
