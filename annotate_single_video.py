#!/usr/bin/env python3
"""Single-video annotation entrypoint with the existing prompt and output shape.

This is a simplified version of the annotation pipeline:
- no multiprocessing
- no cache
- no task splitting/merging
- no hard-coded API key

Input: one video URL
Output: one annotation JSON payload for that video
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import time
from pathlib import Path
from typing import Any, Dict

DEFAULT_BASE_URL = "https://www.amutes.com/"
DEFAULT_MODEL = "gemini-3-flash-preview"
DEFAULT_API_VERSION = "v1beta"
DEFAULT_MIME_TYPE = "video/mp4"
DEFAULT_FPS = 5
DEFAULT_TIMEOUT_MS = 90000
DEFAULT_THINKING_BUDGET = 1024
DEFAULT_MAX_RETRIES = 3
DEFAULT_INVALID_RESPONSE_LOG = Path("./single_video_invalid_response.txt")


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
LOGGER = logging.getLogger(__name__)


PROMPT = """
Work as a video annotation AI specialized in analyzing detailed egocentric hand movements and hand-object interactions.
Please analyze the hand movements and hand-object interactions in the provided video clip.
The video is sampled at 5 fps and is egocentric (first-person perspective).
So, remember that left/right hands must be from the camera wearer’s perspective.

## TASK

Analyze the hand movements and interactions at three granularities:
1.	Per-second level (one entry per second; final entry may be shorter)
2.	Subtask level (auto-segmented goal-oriented subtasks; can repeat)
3.	Overall video level (whole clip)

## TIME FORMAT (STRICT)

•	All timestamps must be strings in the exact format: “SS.YYYY”
•	SS: integer seconds (no leading zeros required)
•	YYYY: 4-digit milliseconds with leading zeros (0000–0999)
•	Examples: “0.0000”, “1.0000”, “12.0450”
•	Never output numeric timestamps. Always output timestamp strings.

## CLIP BOUNDARIES

•	Let T_start be the provided video clip start offset in seconds (e.g., 10).
•	Let T_end be the provided video clip end offset in seconds (e.g., 70).

## VISIBILITY & VALIDITY RULES (CRITICAL)

For each hand (left/right) within a time span (per-second/subtask/overall), return null for that hand’s instruction and caption if ANY is true:
1.	The hand is not visible at any moment in that span.
2.	There is a visible hand belonging another person (not the camera wearer).
3.	The hand is idle/purposeless: hanging near the body, resting, or making meaningless micro-motions not directed at an object/task.
If BOTH hands are null for a span, then:
•	both_instr must be null for that span.
•	summary must be null for that span.

## WHAT COUNTS AS MEANINGFUL

Meaningful includes:
•	Clear object contact (grasp, press, pinch, slide, rotate, lift, insert, pull, align, release).
•	Directed reaching toward an object ONLY if it is clearly purposeful (approaching a target to interact).
Not meaningful:
•	Swinging hands, adjusting clothing, scratching, random hovering, idle resting, gestures without task relevance.

## DESCRIPTION REQUIREMENTS (MUST)

Whenever a hand is not null, you MUST include in BOTH instruction and caption:
1.	Distinctive object features: color/material/shape/position (e.g., “blue rectangular frame in front-center”).
2.	Exact interaction type: grasp/press/pinch/slide/rotate/lift/release/align/insert/pull/etc.
3.	Motion direction/trajectory in first-person coordinates:
    •	up/down/left/right/closer/farther
    •	along edge / around rim / clockwise/counterclockwise if rotation
4.	Contact part of the object: rim/edge/top surface/side wall/hole/handle/button/etc.
5.	Hand parts/fingers if relevant: thumb/index/middle/palm/fingertips/knuckles, and their role.

## STYLE CONSTRAINTS (MUST)

Instructions (both_instr/left_instr/right_instr):
•	Imperative, actionable, imitation-oriented.
•	Specific about hand(s), object features, contact part, motion direction, and order if sequential.
•	Do NOT use vague “hold it / the object” without unique object description in the same sentence.
•	If you use a pronoun, you must first name the object with distinctive features in the same sentence.
•	Length limits:
    •	Overall instructions: max 3 sentences each.
    •	Subtask instructions: max 2–3 sentences each.
    •	Per-second instructions: max 1–2 sentences each (prefer 1).

Captions (left/right):
•	Describe what actually happens in that span.
•	Explicitly state whether the hand is in contact or hovering.
•	Hovering is only allowed if clearly purposeful (moving toward a target). If idle hovering, return null.

## AMBIGUITY HANDLING

If object identity is unclear, describe with best visible attributes and location.
Do not hallucinate brand names or invisible details.

## GRANULARITY REQUIREMENTS

(A) PER-SECOND LEVEL
You must produce “annotations” with one entry per second starting at each integer second.

Per-second time windows:
•	For each integer k = T_start, T_start+1, T_start+2, …
    •	“start_time” = f”{k}.0000”
    •	“end_time” = f”{min(k+1, T_end)}.0000”
    •	Stop when k == T_end.
•	Entries must be consecutive:
    •	annotations[i].end_time == annotations[i+1].start_time

For each per-second entry, output:
•	“both_instr”: only if BOTH hands are meaningful in that second; else null.
•	“left_instr”: imitation instruction for left hand in that second; else null.
•	“right_instr”: imitation instruction for right hand in that second; else null.
•	“left”: factual caption for left hand in that second; else null.
•	“right”: factual caption for right hand in that second; else null.

(B) SUBTASK LEVEL (AUTO-SEGMENTATION)
You must create a “subtasks” list that partitions the entire clip into goal-oriented segments.

Subtask rules (STRICT):
1.	Subtasks must cover the full time range:

•	First subtask starts at f“{T_start}.0000”
•	Last subtask ends exactly at f“{T_end}.0000”
•	Subtasks must be consecutive and non-overlapping:
•	subtask[i].end_time == subtask[i+1].start_time

2.	Each subtask must include:

•	“start_time”: “SS.YYYY”
•	“end_time”: “SS.YYYY” (must be > start_time)
•	“both_instr”/“left_instr”/“right_instr”: imitation instructions for that subtask span (same content rules as overall, but only for that span)
•	“summary”: 1 sentence describing what happens in that subtask, or null if idle/no meaningful activity

3.	Boundary criteria: start a new subtask when ANY changes:

•	Goal changes (align → press → insert, etc.)
•	Primary object changes
•	Hand roles change (supporting vs manipulating swaps)
•	Action pattern changes (pressing → rotating → sliding)
•	A clear idle/pause begins or ends (≥ 1 second of no meaningful activity)

4.	Repetition rule (IMPORTANT):

•	If the same goal-oriented action occurs multiple times separated by another subtask OR by ≥ 1 second idle, create separate subtasks each time (do not merge).

5.	If a subtask contains no meaningful hand activity:

•	name = “Idle / no meaningful hand activity”
•	both_instr/left_instr/right_instr/summary = null

(C) OVERALL VIDEO LEVEL
You must output:
1.	General imitation instructions for the whole clip:

•	“both_instr”: only if both hands are meaningful at least once in the clip; else null.
•	“left_instr”: summarize left-hand typical actions; else null.
•	“right_instr”: summarize right-hand typical actions; else null.

2.	“summary” (1–2 sentences):

•	Describe typical action of each hand (grasp/press/slide/lift/hover).
•	Mention coordination/asymmetry (one manipulates while the other supports).
•	Mention dominant motion patterns (repeated pressing/rotating/sliding).
•	If no meaningful activity throughout the clip, summary must be null.

CONSISTENCY CONSTRAINTS (STRICT)
•	Subtask-level instructions and summary must not contradict per-second facts.
•	If a hand is null for all seconds within a subtask, that hand must be null in that subtask too.
•	Subtask describes dominant pattern across its span; per-second is the exact moment.

OUTPUT FORMAT (STRICT JSON ONLY)
Return pure valid JSON only. No markdown, no extra text, no trailing commas.

Schema (STRICT KEYS):
{
    “annotations”: [
        {
        “start_time”: string,
        “end_time”: string,
        “both_instr”: string | null,
        “left_instr”: string | null,
        “right_instr”: string | null,
        “left”: string | null,
        “right”: string | null
        }
    ],
    “subtasks”: [
        {
        “start_time”: string,
        “end_time”: string,
        “both_instr”: string | null,
        “left_instr”: string | null,
        “right_instr”: string | null,
        “summary”: string | null
        }
    ],
    “both_instr”: string | null,
    “left_instr”: string | null,
    “right_instr”: string | null,
    “summary”: string | null
}

FINAL CHECKLIST (MUST PASS)
•	Carefully verify the right and left hands from the relationship between the thumb and other fingers, and from handback orientation.
•	All times are strings “SS.YYYY” with 4-digit milliseconds and no leading zeros on seconds.
•	Subtasks cover from T_start to T_end consecutively with no overlap/gap.
•	Per-second annotations are consecutive from the T_start offset to T_end with integer-second starts.
•	T_start should be aligned with the provided video clip start offset, if not provided, assume T_start = 0.
•	T_end should be aligned with the provided video clip end offset, if not provided, infer T_end from the video duration.
•	Null rules strictly applied (not visible / other person / idle).
•	Object features + action + direction + contact part included whenever not null.
•	Pure valid JSON only.
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Annotate one video URL with the existing hand-motion prompt and single-video output format.",
    )
    parser.add_argument("video_url", help="Video URL accessible by the current Gemini endpoint.")
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional JSON output path. If omitted, prints JSON to stdout.",
    )
    parser.add_argument(
        "--api-key",
        help="Gemini API key. If omitted, read from GEMINI_API_KEY.",
    )
    parser.add_argument(
        "--start-seconds",
        type=float,
        default=0.0,
        help="Optional clip start offset in seconds. Default: 0",
    )
    parser.add_argument(
        "--end-seconds",
        type=float,
        help="Optional clip end offset in seconds. If omitted, annotate the full video.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Model name. Default: {DEFAULT_MODEL}",
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"Gemini base URL. Default: {DEFAULT_BASE_URL}",
    )
    parser.add_argument(
        "--api-version",
        default=DEFAULT_API_VERSION,
        help=f"Gemini API version. Default: {DEFAULT_API_VERSION}",
    )
    parser.add_argument(
        "--mime-type",
        default=DEFAULT_MIME_TYPE,
        help=f"Video MIME type. Default: {DEFAULT_MIME_TYPE}",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=DEFAULT_FPS,
        help=f"Video fps metadata sent to Gemini. Default: {DEFAULT_FPS}",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=DEFAULT_TIMEOUT_MS,
        help=f"HTTP timeout in ms. Default: {DEFAULT_TIMEOUT_MS}",
    )
    parser.add_argument(
        "--thinking-budget",
        type=int,
        default=DEFAULT_THINKING_BUDGET,
        help=f"Gemini thinking budget. Default: {DEFAULT_THINKING_BUDGET}",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=DEFAULT_MAX_RETRIES,
        help=f"Max retry attempts. Default: {DEFAULT_MAX_RETRIES}",
    )
    parser.add_argument(
        "--invalid-response-log",
        type=Path,
        default=DEFAULT_INVALID_RESPONSE_LOG,
        help=f"Path used to log invalid model responses. Default: {DEFAULT_INVALID_RESPONSE_LOG}",
    )
    return parser.parse_args()


def load_api_key(cli_api_key: str | None) -> str:
    if cli_api_key:
        return cli_api_key

    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        return api_key

    # On Windows, `setx` writes to the user environment in registry but
    # the current shell may not refresh immediately.
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as env_key:
                user_api_key, _ = winreg.QueryValueEx(env_key, "GEMINI_API_KEY")
            if isinstance(user_api_key, str) and user_api_key:
                return user_api_key
        except OSError:
            pass

    raise RuntimeError("Missing API key. Pass --api-key or export GEMINI_API_KEY.")


def import_genai():
    try:
        from google import genai
        from google.genai.types import (
            AutomaticFunctionCallingConfig,
            FileData,
            GenerateContentConfig,
            HttpOptions,
            Part,
            ThinkingConfig,
            VideoMetadata,
        )
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Missing dependency `google-genai`. Install it before running this script."
        ) from exc

    return (
        genai,
        AutomaticFunctionCallingConfig,
        FileData,
        GenerateContentConfig,
        HttpOptions,
        Part,
        ThinkingConfig,
        VideoMetadata,
    )


def parse_time_string(time_str: str) -> float | str:
    if not isinstance(time_str, str):
        return "not a string"
    try:
        if "." not in time_str:
            return "no dot"
        parts = time_str.split(".")
        if len(parts) != 2:
            return "not two parts"
        seconds = int(parts[0])
        millis = parts[1]
        if len(millis) != 4:
            return "millis not 4 digits"
        millis_val = int(millis)
        if millis_val < 0 or millis_val > 9999:
            return "millis out of range"
        return seconds + millis_val / 10000.0
    except (ValueError, IndexError):
        return "exception during parsing"


def format_time(seconds: float) -> str:
    return f"{seconds + 1e-8:.4f}"


def write_invalid_response(
    video_url: str,
    clip_start: float,
    clip_end: float | None,
    reason: str,
    response_text: str,
    log_path: Path,
) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write("\n=== Invalid Response ===\n")
        f.write(f"URL: {video_url}\n")
        f.write(f"Start: {clip_start}\n")
        f.write(f"End: {clip_end}\n")
        f.write(f"Reason: {reason}\n")
        f.write("Response:\n")
        f.write(response_text)
        f.write("\n")


def extract_response_text(response: Any) -> str:
    parts = getattr(response, "parts", None) or []
    for part in parts:
        text = getattr(part, "text", None)
        if text:
            return text.strip()

    text = getattr(response, "text", None)
    if text:
        return text.strip()

    raise ValueError("Gemini response does not contain text parts.")


def strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[len("```json") :].strip()
    elif cleaned.startswith("```"):
        cleaned = cleaned[len("```") :].strip()
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].strip()
    return cleaned


def offset_seconds_literal(seconds: float) -> str:
    if float(seconds).is_integer():
        return f"{int(seconds)}s"
    return f"{seconds}s"


def build_video_part(
    video_url: str,
    mime_type: str,
    fps: int,
    start_seconds: float,
    end_seconds: float | None,
    Part: Any,
    FileData: Any,
    VideoMetadata: Any,
) -> Any:
    metadata_kwargs: Dict[str, Any] = {"fps": fps, "start_offset": offset_seconds_literal(start_seconds)}
    if end_seconds is not None:
        metadata_kwargs["end_offset"] = offset_seconds_literal(end_seconds)

    return Part(
        file_data=FileData(file_uri=video_url, mime_type=mime_type),
        video_metadata=VideoMetadata(**metadata_kwargs),
    )


def validate_string_or_none(value: Any, field_name: str) -> None:
    if not (isinstance(value, str) or value is None):
        raise ValueError(f"Invalid {field_name} type: {type(value)}")


def normalize_result(raw_result: Dict[str, Any], clip_start: float) -> Dict[str, Any]:
    if not isinstance(raw_result, dict):
        raise ValueError("Response is not a dictionary")

    summary = raw_result.get("summary")
    both_instr = raw_result.get("both_instr")
    left_instr = raw_result.get("left_instr")
    right_instr = raw_result.get("right_instr")

    validate_string_or_none(summary, "summary")
    validate_string_or_none(both_instr, "both_instr")
    validate_string_or_none(left_instr, "left_instr")
    validate_string_or_none(right_instr, "right_instr")

    subtasks = raw_result.get("subtasks", [])
    if not isinstance(subtasks, list):
        raise ValueError(f"Subtasks is not a list: {type(subtasks)}")

    structured_subtasks = []
    prev_subtask_end = None
    for idx, subtask in enumerate(subtasks):
        if not isinstance(subtask, dict):
            raise ValueError(f"Subtask {idx} is not a dictionary")

        st_start = parse_time_string(subtask.get("start_time"))
        st_end = parse_time_string(subtask.get("end_time"))
        if isinstance(st_start, str) or isinstance(st_end, str):
            raise ValueError(
                f"Subtask {idx} has invalid time format parsing: start={st_start}, end={st_end}"
            )
        if st_end <= st_start:
            raise ValueError(
                f"Subtask {idx} has invalid time order: start={subtask.get('start_time')}, end={subtask.get('end_time')}"
            )

        rel_start = st_start - clip_start
        rel_end = st_end - clip_start
        if rel_end <= rel_start:
            raise ValueError(f"Subtask {idx} becomes invalid after offset normalization")

        if idx == 0 and abs(st_start - clip_start) > 1e-4:
            LOGGER.warning(
                "First subtask starts at %s instead of clip start %s",
                subtask.get("start_time"),
                format_time(clip_start),
            )
        if prev_subtask_end is not None and abs(rel_start - prev_subtask_end) > 1e-4:
            LOGGER.warning(
                "Subtask %d is not consecutive: prev_end=%s start=%s",
                idx,
                format_time(prev_subtask_end),
                format_time(rel_start),
            )
        prev_subtask_end = rel_end

        validate_string_or_none(subtask.get("both_instr"), f"subtask {idx} both_instr")
        validate_string_or_none(subtask.get("left_instr"), f"subtask {idx} left_instr")
        validate_string_or_none(subtask.get("right_instr"), f"subtask {idx} right_instr")
        validate_string_or_none(subtask.get("summary"), f"subtask {idx} summary")

        structured_subtasks.append(
            {
                "start_time": format_time(rel_start),
                "end_time": format_time(rel_end),
                "both_instr": subtask.get("both_instr"),
                "left_instr": subtask.get("left_instr"),
                "right_instr": subtask.get("right_instr"),
                "summary": subtask.get("summary"),
            }
        )

    annotations = raw_result.get("annotations", [])
    if not isinstance(annotations, list):
        raise ValueError(f"Annotations is not a list: {type(annotations)}")

    structured_annotations = []
    prev_annotation_end = None
    for idx, annotation in enumerate(annotations):
        if not isinstance(annotation, dict):
            raise ValueError(f"Annotation {idx} is not a dictionary")

        start_time = annotation.get("start_time")
        end_time = annotation.get("end_time")
        start_val = parse_time_string(start_time)
        end_val = parse_time_string(end_time)
        if isinstance(start_val, str) or isinstance(end_val, str):
            raise ValueError(f"Annotation {idx} has invalid time format: start={start_val}, end={end_val}")
        if end_val <= start_val:
            raise ValueError(f"Annotation {idx} has invalid time order: start={start_time}, end={end_time}")

        if idx == 0 and abs(start_val - clip_start) > 1e-4:
            raise ValueError(
                f"First annotation starts at {start_time}, expected {format_time(clip_start)}"
            )
        if prev_annotation_end is not None and abs(start_val - prev_annotation_end) > 1e-4:
            raise ValueError(
                f"Annotation {idx} is not consecutive: prev_end={format_time(prev_annotation_end)}, start={start_time}"
            )
        if idx < len(annotations) - 1 and abs(end_val - (start_val + 1.0)) > 1e-4:
            raise ValueError(
                f"Annotation {idx} is not a 1-second window: start={start_time}, end={end_time}"
            )

        validate_string_or_none(annotation.get("left"), f"annotation {idx} left")
        validate_string_or_none(annotation.get("right"), f"annotation {idx} right")
        validate_string_or_none(annotation.get("both_instr"), f"annotation {idx} both_instr")
        validate_string_or_none(annotation.get("left_instr"), f"annotation {idx} left_instr")
        validate_string_or_none(annotation.get("right_instr"), f"annotation {idx} right_instr")

        structured_annotations.append(
            {
                "start_time": format_time(start_val - clip_start),
                "end_time": format_time(end_val - clip_start),
                "description": {
                    "left": annotation.get("left"),
                    "right": annotation.get("right"),
                },
                "instructions": {
                    "both": annotation.get("both_instr"),
                    "left": annotation.get("left_instr"),
                    "right": annotation.get("right_instr"),
                },
            }
        )
        prev_annotation_end = end_val

    return {
        "summary": summary,
        "instructions": {
            "both": both_instr,
            "left": left_instr,
            "right": right_instr,
        },
        "subtasks": structured_subtasks,
        "per-second": structured_annotations,
    }


def annotate_video(args: argparse.Namespace, api_key: str) -> Dict[str, Any]:
    (
        genai,
        AutomaticFunctionCallingConfig,
        FileData,
        GenerateContentConfig,
        HttpOptions,
        Part,
        ThinkingConfig,
        VideoMetadata,
    ) = import_genai()

    video_part = build_video_part(
        video_url=args.video_url,
        mime_type=args.mime_type,
        fps=args.fps,
        start_seconds=args.start_seconds,
        end_seconds=args.end_seconds,
        Part=Part,
        FileData=FileData,
        VideoMetadata=VideoMetadata,
    )

    last_error: Exception | None = None
    for attempt in range(1, args.max_retries + 1):
        response_text = ""
        try:
            if attempt > 1:
                sleep_time = random.uniform(5, 30) * (attempt - 1)
                LOGGER.warning("Retrying after %.1f seconds", sleep_time)
                time.sleep(sleep_time)

            client = genai.Client(
                api_key=api_key,
                http_options=HttpOptions(
                    base_url=args.base_url,
                    api_version=args.api_version,
                    timeout=args.timeout_ms,
                ),
            )
            response = client.models.generate_content(
                model=args.model,
                contents=[video_part, PROMPT],
                config=GenerateContentConfig(
                    automatic_function_calling=AutomaticFunctionCallingConfig(disable=True),
                    thinking_config=ThinkingConfig(thinking_budget=args.thinking_budget),
                ),
            )

            response_text = strip_code_fence(extract_response_text(response))
            raw_result = json.loads(response_text)
            return normalize_result(raw_result, clip_start=args.start_seconds)
        except Exception as exc:
            last_error = exc
            if isinstance(exc, json.JSONDecodeError) or isinstance(exc, ValueError):
                write_invalid_response(
                    video_url=args.video_url,
                    clip_start=args.start_seconds,
                    clip_end=args.end_seconds,
                    reason=str(exc),
                    response_text=response_text,
                    log_path=args.invalid_response_log,
                )
            LOGGER.warning("Attempt %d/%d failed: %s", attempt, args.max_retries, exc)

    assert last_error is not None
    raise RuntimeError(f"Annotation failed after {args.max_retries} attempts: {last_error}") from last_error


def emit_output(result: Dict[str, Any], output_path: Path | None) -> None:
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if output_path is None:
        print(rendered)
        return

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(rendered + "\n", encoding="utf-8")
    LOGGER.info("Annotation written to %s", output_path)


def main() -> int:
    args = parse_args()

    if args.end_seconds is not None and args.end_seconds <= args.start_seconds:
        raise ValueError("--end-seconds must be greater than --start-seconds")
    if args.max_retries <= 0:
        raise ValueError("--max-retries must be greater than 0")

    api_key = load_api_key(args.api_key)
    result = annotate_video(args, api_key)
    emit_output(result, args.output)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        LOGGER.error("%s", exc)
        raise SystemExit(1) from exc


