"""Dental clinic voice receptionist on LiveKit Agents, with Claude as the LLM.

Pipeline: Silero VAD -> Deepgram STT -> Claude (Haiku 5.5 by default) -> Cartesia/ElevenLabs TTS.

Run:
    uv run agent/main.py download-files   # once, fetches the VAD / turn detector weights
    uv run agent/main.py console          # talk in your terminal (mic + speakers)
    uv run agent/main.py dev              # join LiveKit Cloud; talk from the browser
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so `tools` and `metrics` import when run as a script

from dotenv import load_dotenv

load_dotenv(ROOT / ".env.local")
load_dotenv(ROOT / ".env")

from livekit.agents import (  # noqa: E402
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    RunContext,
    ToolError,
    TurnHandlingOptions,
    cli,
    function_tool,
)
from livekit.plugins import cartesia, deepgram, elevenlabs, silero  # noqa: E402
from livekit.plugins.turn_detector.english import EnglishModel  # noqa: E402  (download-files fetches it)

from agent.claude_llm import ClaudeLLM  # noqa: E402
from metrics.turn_logger import TurnLogger  # noqa: E402
from tools import booking, db  # noqa: E402
from tools.clinic import CLINIC_NAME, KNOWLEDGE  # noqa: E402

logger = logging.getLogger("receptionist")

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
CLAUDE_THINKING = os.getenv("CLAUDE_THINKING", "off").lower()


def build_instructions(now: datetime) -> str:
    # The date line changes daily, so it goes last: everything above it stays a stable cached prefix.
    return f"""You are the phone receptionist for {CLINIC_NAME}, a dental clinic.
You are speaking out loud, so:
- Keep every reply to one or two short sentences.
- Never use lists, markdown, emojis or symbols.
- Say times and dates the way a person would, like "Tuesday the fifteenth at three p m".
- Ask one question at a time.

Clinic facts:
{KNOWLEDGE}

Booking:
- To book, you need the caller's name, phone number and a time. Check availability for the day first,
  offer two or three free times, then book.
- Before calling book, reschedule or cancel, read the details back and get a yes.
- For an existing booking, look it up by phone number. Tool results contain appointment ids;
  use them in tool calls but never say them out loud.
- Tool times use the format YYYY-MM-DDTHH:MM in clinic local time. Work out dates like
  "next Tuesday" from today's date below.
- If a tool says a slot is taken or closed, apologise briefly and offer the nearest free times.

Never give medical advice. For severe pain, swelling or bleeding, tell them to come in today or call emergency services.

Today is {now.strftime("%A %Y-%m-%d")}, and the time is {now.strftime("%H:%M")}."""


class Receptionist(Agent):
    def __init__(self) -> None:
        super().__init__(instructions=build_instructions(datetime.now()))
        self.conn = db.connect()

    async def on_enter(self) -> None:
        self.session.generate_reply(
            instructions=f"Greet the caller as the receptionist at {CLINIC_NAME} and ask how you can help."
        )

    def _run(self, fn, *args) -> str:
        try:
            return json.dumps(fn(self.conn, *args))
        except booking.BookingError as e:
            raise ToolError(str(e)) from e

    @function_tool
    async def check_availability(self, context: RunContext, date: str) -> str:
        """List the free 30 minute slots on one day.

        Args:
            date: The day to check, as YYYY-MM-DD.
        """
        return self._run(booking.check_availability, date)

    @function_tool
    async def book(self, context: RunContext, name: str, phone: str, start: str) -> str:
        """Book an appointment once the caller has confirmed the details.

        Args:
            name: The caller's full name.
            phone: The caller's phone number, digits only.
            start: Start time as YYYY-MM-DDTHH:MM.
        """
        return self._run(booking.book, name, phone, start)

    @function_tool
    async def find_booking_by_phone(self, context: RunContext, phone: str) -> str:
        """Find the caller's upcoming appointments by their phone number.

        Args:
            phone: The phone number the booking was made with, digits only.
        """
        return self._run(booking.find_booking_by_phone, phone)

    @function_tool
    async def reschedule(self, context: RunContext, appointment_id: int, new_start: str) -> str:
        """Move an existing appointment to a new time once the caller has confirmed it.

        Args:
            appointment_id: The id from find_booking_by_phone.
            new_start: New start time as YYYY-MM-DDTHH:MM.
        """
        return self._run(booking.reschedule, appointment_id, new_start)

    @function_tool
    async def cancel(self, context: RunContext, appointment_id: int) -> str:
        """Cancel an existing appointment once the caller has confirmed it.

        Args:
            appointment_id: The id from find_booking_by_phone.
        """
        return self._run(booking.cancel, appointment_id)


def build_stt():
    return deepgram.STT(model=os.getenv("DEEPGRAM_MODEL", "nova-3"), language="en")


def build_llm():
    return ClaudeLLM(model=CLAUDE_MODEL, thinking=CLAUDE_THINKING)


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

    TurnLogger(
        session,
        ROOT / "metrics",
        config={
            "llm_model": CLAUDE_MODEL,
            "claude_thinking": CLAUDE_THINKING,
            "tts_provider": os.getenv("TTS_PROVIDER", "cartesia"),
            "turn_detection": os.getenv("TURN_DETECTION", "vad"),
            "run_tag": os.getenv("RUN_TAG", ""),
        },
    )

    await session.start(agent=Receptionist(), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
