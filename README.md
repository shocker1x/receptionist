# Voice receptionist (dental clinic)

A realtime voice agent built on LiveKit Agents (Python). Day 1 status: it greets you and holds a
conversation in the browser or terminal. Tools, latency logging, barge-in tuning and evals come
on days 2 to 10.

```
agent/     the LiveKit worker (agent/main.py)
tools/     booking / lookup tools (day 3)
metrics/   per-turn latency logs and report.py (day 2)
evals/     simulated-caller eval harness (days 9-10)
```

## Stack (day 1)

| Layer | Default | Switch with |
|---|---|---|
| Transport | LiveKit Cloud (WebRTC) | `LIVEKIT_URL` |
| VAD | Silero (local) | |
| STT | Deepgram `nova-3` streaming | `DEEPGRAM_MODEL` |
| LLM | Groq `openai/gpt-oss-20b` | `LLM_PROVIDER=openai`, `GROQ_MODEL`, `OPENAI_MODEL` |
| TTS | Cartesia `sonic-3` | `TTS_PROVIDER=elevenlabs` |
| Turn detection | VAD silence (baseline) | `TURN_DETECTION=model` |

## Run it

Needs Python 3.11 to 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env.local        # then paste your keys
uv run agent/main.py download-files

# 1) quickest check: talk through your laptop mic in the terminal
uv run agent/main.py console

# 2) browser: register the worker with LiveKit Cloud...
uv run agent/main.py dev
# ...then open the Agent Console for your project
#   https://cloud.livekit.io/projects/p_/agents/console  -> Start a session
# (fallback: https://agents-playground.livekit.io, sign in with the same project, Connect).
# The agent joins the room and greets you.
```

`.env.local` is git-ignored. Never commit keys.
