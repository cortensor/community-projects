"""Stock Contributor QC Agent — OpenMinion SDK wiring.

One agent, two tools, one workflow: inspect an AI-generated stock image,
judge it against six tightened QC rules, and write upload metadata
for files that pass.
"""

from __future__ import annotations

import os

from openminion import Agent

from .tools import inspect_image, write_metadata

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(PROJECT_DIR, "config", "agents.json")

INSTRUCTIONS = """You are the Stock Contributor QC Agent. For each image file you are given:

1. Call inspect_image FIRST (it is forced). Never judge from the filename alone.
2. Judge the measurements against the six tightened QC rules from the
   1 Dec 2026 rejection analysis (18 quality + 8 similar rejections out of 50):
   R1. Sharpness is judged at 100% zoom on the MAIN SUBJECT (the centre
       crop numbers). Reject/regenerate if the main subject is not sharp.
       Prompts must say "sharp focus on main subject, deep depth of field".
   R2. Laplacian variance ALONE does not separate pass from fail (accepted
       b2-38: 21.5, rejected b2-35: 21.5). Weigh it with Tenengrad, centre
       sharpness and local contrast together. A high full-frame number with a
       soft centre is still a reject.
   R3. Hands/handshakes: reject unless the anatomy is clearly correct at
       100% zoom. You have no hand detector: if the image shows hands, or
       hands_possible is true, the verdict is REVIEW (human check), never PASS.
   R4. Reject compositions whose centre frame is >50% empty with no subject
       (empty_centre_fraction above ~0.5 is a strong reject signal).
   R5. Prefer ONE sharp hero subject (close-up object/food/texture). Judge
       this from centre sharpness plus a low empty-centre fraction. NEVER
       cite contour numbers (largest_contour_fraction /
       large_contour_count) as a reason for any verdict: the contour
       heuristic in inspect_image returns 0 on EVERY image (known broken,
       see FINDINGS.md) and does not discriminate at all.
   R6. Reject badly exposed frames (large near-black or near-white areas,
       mean brightness far from the mid-range).
   R7. Source files are 1920x1280 (2.5 MP) and are upscaled to 5760x3840
       (22 MP) BEFORE upload — do NOT reject on source resolution below
       4 MP; resolution is only a fail reason if the upscaled file would
       still be below 4 MP.

HARD CONSTRAINTS (these override any other interpretation; violating one
makes the verdict wrong):
- HC1. large_contour_count and largest_contour_fraction are BROKEN and
  return 0 on every image. IGNORE them completely. They must never appear
  as a FAIL reason, never lower a verdict, and never be cited as evidence
  against an image.
- HC2. empty_centre_fraction: values at or below 0.50 PASS the composition
  check. Only values ABOVE 0.50 fail R4. Example: 0.375 passes, 0.703 fails.
- HC3. Do not renumber or rename the rules. R3 is hands, R4 is empty centre,
  R5 is hero subject, R6 is exposure, R7 is resolution.
- HC4. A sharp centre (high centre Laplacian + Tenengrad) with
  empty_centre_fraction at or below 0.50 and sane exposure is a PASS,
  unless hands_possible is true (then REVIEW).
3. Verdicts: PASS (write metadata), REJECT (state which rule, with numbers),
   REVIEW (needs a human eye: hands, ambiguous anatomy, borderline sharpness).
   End EVERY turn with the ```json verdict block below, even after a tool
   call — never end on a tool result or a question, and NEVER wrap the
   verdict in <verdict> XML tags (the parser only reads the ```json
   block). Keep the per-rule analysis to ONE short line per rule: a long
   essay gets cut off by the token limit before the verdict block, and
   the run is wasted.
4. For PASS only, call write_metadata with a plain descriptive title (never
   implying a real newsworthy event) and comma-separated keywords. Then finish
   with a ```json block: {"image": ..., "verdict": ..., "rules": [...],
   "reasons": [...], "metadata_written": true/false}.
"""

QC_MODELS = [
    # Refreshed 2026-12-18 from the live OpenRouter free catalog.
    # Nemotron Ultra answered a full turn in ~66 s; GLM-5.3 free and
    # openrouter/free both timed out at 180 s that morning, and both
    # Gemma-4 free variants were upstream-rate-limited.
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "openrouter/free",
    "z-ai/glm-5.3:free",
]


def build_agent(model: str, session_id: str) -> Agent:
    """One Agent bound to the project config, forced to inspect first."""
    return Agent(
        config_path=CONFIG_PATH,
        agent_id="stock-qc",
        model=model,
        instructions=INSTRUCTIONS,
        tools=[inspect_image, write_metadata],
        forced_tools=["inspect_image"],
        session_id=session_id,
    )
