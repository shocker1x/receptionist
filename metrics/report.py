"""Print p50/p95 per pipeline stage from the per-turn JSONL logs.

    uv run metrics/report.py                     # every metrics/turns-*.jsonl
    uv run metrics/report.py metrics/turns-20261209.jsonl --by llm_model
    uv run metrics/report.py --since 2026-12-09T10:00 --by turn_detection

--by groups rows by a config field (llm_model, tts_provider, turn_detection, run_tag ...)
so you can compare runs side by side.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

STAGES = [
    ("transcription_delay_ms", "STT final (after speech end)"),
    ("eou_delay_ms", "end-of-turn decision"),
    ("llm_ttft_ms", "LLM first token"),
    ("tts_ttfb_ms", "TTS first byte"),
    ("voice_to_voice_ms", "VOICE-TO-VOICE"),
]


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def load(paths: list[Path], since: float | None) -> list[dict]:
    rows = []
    for p in paths:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if since is None or r.get("logged_at", 0) >= since:
                    rows.append(r)
    return rows


def report(rows: list[dict], title: str) -> None:
    calls = len({r.get("call_id") for r in rows})
    print(f"\n== {title}  ({len(rows)} turns, {calls} calls)")
    print(f"{'stage':32} {'n':>4} {'p50 ms':>8} {'p95 ms':>8} {'mean ms':>8}")
    for key, label in STAGES:
        vals = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        if not vals:
            print(f"{label:32} {0:>4} {'-':>8} {'-':>8} {'-':>8}")
            continue
        print(f"{label:32} {len(vals):>4} {pct(vals, 50):>8.0f} {pct(vals, 95):>8.0f} {sum(vals)/len(vals):>8.0f}")
    prompt = sum(r.get("llm_prompt_tokens", 0) for r in rows)
    cached = sum(r.get("llm_cached_tokens", 0) for r in rows)
    if prompt:
        print(f"prompt cache hit: {cached}/{prompt} tokens ({100*cached/prompt:.0f}%)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--by", help="group by this config field, e.g. llm_model")
    ap.add_argument("--since", help="only rows logged at or after this ISO time")
    args = ap.parse_args()

    files = args.files or sorted((Path(__file__).parent).glob("turns-*.jsonl"))
    if not files:
        raise SystemExit("no metrics/turns-*.jsonl yet: run the agent and talk to it first")
    since = datetime.fromisoformat(args.since).timestamp() if args.since else None
    rows = load(files, since)
    if not args.by:
        report(rows, "all turns")
        return
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[str(r.get(args.by))].append(r)
    for k in sorted(groups):
        report(groups[k], f"{args.by} = {k}")


if __name__ == "__main__":
    main()
