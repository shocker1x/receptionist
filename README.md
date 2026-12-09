# Voice receptionist (dental clinic)

A realtime voice agent built on LiveKit Agents (Python) with Claude as the LLM. It answers questions
about the clinic, and books, finds, moves and cancels appointments in SQLite by voice. Every turn's
latency is logged so the numbers in this README are measured, not guessed.

Status: day 1 (talks in the browser), day 2 (per-turn latency logging + report) and day 3
(booking tools) are in. Tool-latency hiding, barge-in tuning, turn detection, phone and evals
come on days 4 to 10.

```
agent/     the LiveKit worker (main.py) and the Claude LLM wrapper (claude_llm.py)
tools/     clinic facts, SQLite schema, booking logic (no LiveKit imports, so evals can reuse it)
metrics/   turn_logger.py writes one JSONL row per reply; report.py prints p50/p95
evals/     simulated-caller eval harness (days 9-10)
tests/     unit tests for the booking logic
```

## Stack

| Layer | Default | Switch with |
|---|---|---|
| Transport | LiveKit Cloud (WebRTC) | `LIVEKIT_URL` |
| VAD | Silero (local) | |
| STT | Deepgram `nova-3` streaming | `DEEPGRAM_MODEL` |
| LLM | Claude Haiku 5.5, thinking off, prompt caching on | `CLAUDE_MODEL`, `CLAUDE_THINKING` |
| TTS | Cartesia `sonic-3` | `TTS_PROVIDER=elevenlabs` |
| Turn detection | VAD silence (baseline) | `TURN_DETECTION=model` |
| Data | SQLite at `data/clinic.db` | `CLINIC_DB` |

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
#   https://cloud.livekit.io  -> your project -> Agents -> Console -> Start a session
# (fallback: https://agents-playground.livekit.io, sign in with the same project, Connect).
```

## Latency report

Each reply is one row in `metrics/turns-YYYYMMDD.jsonl`: STT delay, end-of-turn delay, LLM time to
first token, TTS time to first byte and voice-to-voice (user stops speaking to agent audio starts).

```bash
uv run metrics/report.py                       # p50 / p95 for every stage
uv run metrics/report.py --by llm_model        # compare runs, e.g. Haiku vs Sonnet
RUN_TAG=v1-baseline uv run agent/main.py dev   # tag a run, then --by run_tag
```

## Tests

```bash
uv run --with pytest pytest -q
```

`.env.local` is git-ignored. Never commit keys.
