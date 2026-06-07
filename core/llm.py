"""
LLM runtime adapter.

The deterministic stages (2 & 4) are pure Python. The LLM stages (1 & 3) need
Claude to reason + search the web. This adapter abstracts HOW that happens so
the orchestrator doesn't care:

  mode = "max"  -> prints a ready-to-run prompt for you to execute on your
                   Claude Max plan (paste into the Claude app, or run via
                   Claude Code against this repo). You then drop the JSON
                   reply into the state store. No API key, no per-token cost.

  mode = "api"  -> calls the Anthropic API with web search enabled, parses the
                   JSON automatically, fully unattended. Needs ANTHROPIC_API_KEY
                   and bills per token. Drop-in: flip config llm_runtime.mode.

IMPORTANT (billing footgun): when mode == "max" and you run the LLM stages via
Claude Code, make sure ANTHROPIC_API_KEY is NOT set in your environment —
otherwise Claude Code authenticates with the key and bills the API instead of
drawing on your Max subscription.
"""

from __future__ import annotations
import json
import os
import re
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"


def _fill(template: str, **kw) -> str:
    for k, v in kw.items():
        template = template.replace("{{" + k + "}}", str(v))
    return template


def build_prompt(stage: str, **kw) -> str:
    fname = {"stage1": "stage1_sector_scout.md", "stage3": "stage3_company_analyst.md"}[stage]
    return _fill((PROMPTS / fname).read_text(), **kw)


def _extract_json(text: str) -> dict:
    """Tolerate stray prose / code fences around the JSON."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in LLM output")
    return json.loads(text[start:end + 1])


def run_llm(stage: str, mode: str, **kw) -> dict | None:
    """
    Returns parsed JSON in api mode; in max mode prints the prompt and
    returns None (you supply the result via cli_ingest).
    """
    prompt = build_prompt(stage, **kw)

    if mode == "max":
        print("\n" + "=" * 70)
        print(f"  RUN THIS PROMPT ON YOUR MAX PLAN  (stage: {stage})")
        print("  Paste into the Claude app, or run via Claude Code in this repo.")
        print("  Then save the JSON reply with:  python -m cli ingest", stage, *[f'{k}={v}' for k, v in kw.items()])
        print("=" * 70 + "\n")
        print(prompt)
        return None

    if mode == "api":
        try:
            import anthropic
        except ImportError:
            raise RuntimeError("pip install anthropic, or use mode=max")
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY not set; required for api mode")
        client = anthropic.Anthropic()
        resp = client.messages.create(
            model=os.environ.get("MB_MODEL", "claude-opus-4-1"),
            max_tokens=4000,
            tools=[{"type": "web_search_20250305", "name": "web_search"}],
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        return _extract_json(text)

    raise ValueError(f"unknown mode {mode!r}")
