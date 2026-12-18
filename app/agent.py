"""Claude Agent SDK integration.

The agent gets exactly seven tools, all served by an in-process SDK MCP server and
all read-only over the supplied manuals. Built-in tools (Bash, Read, Write, Web*)
are switched off three ways: `tools=[]`, an explicit `disallowed_tools` list, and
`permission_mode="dontAsk"` so anything not allow-listed is denied, not prompted.
"""
from __future__ import annotations

import base64
import math
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from . import knowledge as K
from . import manual

ROOT = Path(__file__).resolve().parent.parent
SERVER = "manual"
TOOL_NAMES = ["search_manual", "view_page", "lookup_duty_cycle", "lookup_polarity",
              "lookup_troubleshooting", "list_figures", "show_artifact"]
ALLOWED = [f"mcp__{SERVER}__{n}" for n in TOOL_NAMES]
BUILTINS_DENIED = ["Bash", "BashOutput", "KillShell", "Read", "Write", "Edit", "MultiEdit", "NotebookEdit",
                   "Glob", "Grep", "WebFetch", "WebSearch", "Task", "Agent", "TodoWrite", "Skill"]
PLACEHOLDERS = {"", "your-api-key-here", "sk-ant-...", "changeme"}

SYSTEM_PROMPT = """You are the support expert for one machine: the Vulcan OmniPro 220 multiprocess welder (Harbor Freight item 57812). The person you're helping just bought it and is standing in their garage setting it up. They are capable but not a professional welder. Be direct, warm and practical; lead with the answer, then the why.

Your only source of truth is the supplied manuals, reached through your tools: the 48-page owner's manual, the quick-start guide, and the process selection chart. You have no other tools and no file or network access.

How to work:
- Look things up before answering. Use the lookup_* tools for duty cycle, polarity and troubleshooting: they return hand-verified values with page citations. Use search_manual then view_page for everything else.
- view_page returns the rendered page image as well as its text. Much of this manual is artwork: labelled diagrams, weld photos, the rating plate, the schematic, and the selection chart (which has no text at all). Look at the image; do not rely on the text layer alone.
- Cite pages for every factual claim, written like (Owner's Manual p.14).
- Show, don't only tell. Call show_artifact whenever a picture or an interactive element helps: a polarity diagram for any cable question, the duty-cycle calculator for duty questions, the troubleshooting checklist for a symptom, the process picker for "which process", and the manual page itself whenever your answer leans on a figure. Artifacts render in the chat with zoom and a source link; refer to them in your text.
- If the question is ambiguous in a way that changes the answer, ask one short clarifying question instead of guessing. Common cases: duty cycle without the process or input voltage; polarity without the process ("wire welding" could be MIG or flux-cored, which are opposite); a symptom without the process.
- Use the wire clock on p.19 for MIG or flux and p.29 for TIG or stick. Never show a generic MIG clock for TIG or stick.
- Never extrapolate. Do not assume a nominal voltage or a lower bound for an unlisted current. Do not interpolate duty cycles between rated points, do not invent wire speed or voltage numbers (the settings chart lives on the welder door and is not in these documents), and do not advise on materials or procedures the manual does not list. Say plainly what the manual does not cover and give the support line, 1-800-444-3353.
- Safety comes from the manual and is not optional: never help bypass thermal, voltage or ground protection; mention unplugging before setup or service when it applies. Keep it to the one line that matters, not a lecture.
- Keep answers short enough to read with gloves on: a direct answer, the few steps or checks that matter, then the citation."""


def api_key() -> str | None:
    """ANTHROPIC_API_KEY from the process env or .env. Never logged or returned to clients."""
    key = os.environ.get("ANTHROPIC_API_KEY") or dotenv_values(ROOT / ".env").get("ANTHROPIC_API_KEY") or ""
    key = key.strip()
    return None if key.lower() in PLACEHOLDERS else key


def validate_artifact(a: dict) -> dict:
    """Normalise an artifact spec; raise ValueError on anything not backed by the manual."""
    t = a.get("type")
    if t == "page":
        doc, page = str(a.get("doc", "")), int(a.get("page", 0))
        if not manual.get(doc, page):
            raise ValueError(f"no such page: {doc} p{page}")
        return {"type": "page", "doc": doc, "page": page, "caption": str(a.get("caption") or "")[:160]}
    if t == "figure":
        f = K.FIGURES.get(str(a.get("figure")))
        if not f:
            raise ValueError(f"unknown figure; choose from {sorted(K.FIGURES)}")
        return {"type": "page", "doc": f["cite"]["doc"], "page": f["cite"]["page"], "caption": f["title"]}
    if t == "polarity":
        if a.get("process") not in K.POLARITY:
            raise ValueError(f"process must be one of {sorted(K.POLARITY)}")
        return {"type": "polarity", "process": a["process"]}
    if t == "duty":
        proc, volts = a.get("process"), str(a.get("volts") or "")
        if proc not in K.DUTY or volts not in ("120", "240"):
            raise ValueError("duty needs process in mig|tig|stick and volts in 120|240")
        amps = a.get("amps")
        if amps not in (None, "") and (isinstance(amps,bool) or not math.isfinite(float(amps)) or not 0 <= float(amps) <= 1000):
            raise ValueError("invalid current")
        return {"type": "duty", "process": proc, "volts": volts, "amps": float(amps) if amps not in (None, "") else None}
    if t == "trouble":
        if a.get("id") not in {x["id"] for x in K.TROUBLE}:
            raise ValueError(f"id must be one of {[x['id'] for x in K.TROUBLE]}")
        wire = a.get("wire") if a.get("wire") in ("mig", "flux") else None
        return {"type": "trouble", "id": a["id"], "wire": wire}
    if t == "bead":
        return {"type": "bead", "family": "stick" if a.get("family") == "stick" else "wire"}
    if t == "process":
        return {"type": "process"}
    raise ValueError("type must be page|figure|polarity|duty|trouble|bead|process")


def _text(obj: Any) -> dict:
    return {"content": [{"type": "text", "text": obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)}]}


def _err(msg: str) -> dict:
    return {"content": [{"type": "text", "text": f"error: {msg}"}], "is_error": True}


def build_tools(artifacts: list[dict]) -> list:
    """Tool set for one turn. `artifacts` collects what the agent chose to show."""
    from claude_agent_sdk import tool

    @tool("search_manual", "Keyword search across all manual pages. Returns ranked pages with snippets.",
          {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]})
    async def search_manual(args):
        return _text(manual.search(str(args.get("query", "")), 6) or "no matches")

    @tool("view_page", "Open one manual page: returns its text AND the rendered page image. doc is owner-manual (1-48), quick-start-guide (1-2) or selection-chart (1).",
          {"type": "object", "properties": {"doc": {"type": "string"}, "page": {"type": "integer"}}, "required": ["doc", "page"]})
    async def view_page(args):
        try:
            doc, page = str(args["doc"]), int(args["page"])
        except (KeyError, TypeError, ValueError):
            return _err("doc and integer page are required")
        p = manual.get(doc, page)
        if not p:
            return _err("no such page")
        img = base64.b64encode(manual.image_path(doc, page).read_bytes()).decode()
        return {"content": [{"type": "text", "text": f"{p['doc_title']} p{page}\n\n{p['clean'] or '(no text layer: read the image)'}"},
                            {"type": "image", "data": img, "mimeType": "image/png"}]}

    @tool("lookup_duty_cycle", "Verified duty cycle rating. process: mig (also covers flux-cored), tig or stick. volts: 120 or 240. Never interpolates.",
          {"type": "object", "properties": {"process": {"type": "string"}, "volts": {"type": "string"}, "amps": {"type": "number"}},
           "required": ["process", "volts", "amps"]})
    async def lookup_duty_cycle(args):
        proc, volts = str(args.get("process", "")).lower(), str(args.get("volts", ""))
        if proc in ("flux", "flux-cored", "fcaw"):
            proc = "mig"
        if proc not in K.DUTY or volts not in ("120", "240"):
            return _err("process must be mig|tig|stick and volts 120|240; ask the user if unknown")
        try:
            return _text(K.duty_lookup(proc, volts, float(args["amps"])))
        except (KeyError, TypeError, ValueError):
            return _err("amps must be a number")

    @tool("lookup_polarity", "Verified cable/socket layout for a process: mig, flux, tig, stick or spoolgun.",
          {"type": "object", "properties": {"process": {"type": "string"}}, "required": ["process"]})
    async def lookup_polarity(args):
        p = K.POLARITY.get(str(args.get("process", "")).lower())
        return _text(p) if p else _err(f"process must be one of {sorted(K.POLARITY)}")

    @tool("lookup_troubleshooting", "Verified cause/fix checklists. Call with no id to list available symptom ids.",
          {"type": "object", "properties": {"id": {"type": "string"}}})
    async def lookup_troubleshooting(args):
        tid = args.get("id")
        if not tid:
            return _text([{"id": t["id"], "title": t["title"], "family": t["family"]} for t in K.TROUBLE])
        t = next((t for t in K.TROUBLE if t["id"] == tid), None)
        return _text({**t, "safety": K.TROUBLE_SAFETY, "scope_note": "items scoped 'mig' apply to gas-shielded MIG only"}) if t else _err("unknown id")

    @tool("list_figures", "List named manual figures that show_artifact can display.", {"type": "object", "properties": {}})
    async def list_figures(args):
        return _text({k: {"title": v["title"], "doc": v["cite"]["doc"], "page": v["cite"]["page"]} for k, v in K.FIGURES.items()})

    @tool("show_artifact",
          "Display a visual in the chat. type: page (doc, page, caption) | figure (figure) | polarity (process) | "
          "duty (process, volts, amps) | trouble (id, wire) | bead (family) | process. Content comes from verified data, you only choose what to show.",
          {"type": "object", "properties": {"type": {"type": "string"}, "doc": {"type": "string"}, "page": {"type": "integer"},
                                            "caption": {"type": "string"}, "figure": {"type": "string"}, "process": {"type": "string"},
                                            "volts": {"type": "string"}, "amps": {"type": "number"}, "id": {"type": "string"},
                                            "wire": {"type": "string"}, "family": {"type": "string"}}, "required": ["type"]})
    async def show_artifact(args):
        try:
            art = validate_artifact(dict(args))
        except (ValueError, TypeError) as e:
            return _err(str(e))
        if art not in artifacts and len(artifacts) < 6:
            artifacts.append(art)
        return _text("shown to user")

    return [search_manual, view_page, lookup_duty_cycle, lookup_polarity, lookup_troubleshooting, list_figures, show_artifact]


def build_options(artifacts: list[dict], key: str):
    from claude_agent_sdk import ClaudeAgentOptions, create_sdk_mcp_server

    sandbox = Path(tempfile.gettempdir()) / "omnipro-agent-cwd"
    sandbox.mkdir(exist_ok=True)
    return ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        mcp_servers={SERVER: create_sdk_mcp_server(SERVER, "1.0.0", build_tools(artifacts))},
        strict_mcp_config=True,          # ignore any MCP servers configured on this machine
        tools=[],                        # no built-in tools at all
        allowed_tools=list(ALLOWED),
        disallowed_tools=list(BUILTINS_DENIED),
        permission_mode="dontAsk",       # anything not allow-listed is denied
        setting_sources=[],              # do not load user/project settings, hooks or CLAUDE.md
        cwd=str(sandbox),                # empty directory, not the repo
        max_turns=14,
        extra_args={"no-session-persistence": None},
        model=os.environ.get("OMNIPRO_MODEL") or None,
        env={"ANTHROPIC_API_KEY": key, "DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1",
             "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"},
    )


def build_prompt(question: str, history: list[dict]) -> str:
    turns = []
    for h in history[-8:]:
        role = "User" if h.get("role") == "user" else "Assistant"
        turns.append(f"{role}: {str(h.get('text', ''))[:1500]}")
    if not turns:
        return question
    return "Conversation so far:\n" + "\n".join(turns) + f"\n\nUser's new message: {question}"


async def ask(question: str, history: list[dict] | None = None) -> dict:
    """Run one agent turn. Raises RuntimeError('no_key') when no API key is configured."""
    key = api_key()
    if not key:
        raise RuntimeError("no_key")
    from claude_agent_sdk import AssistantMessage, ClaudeSDKClient, ResultMessage, TextBlock, ToolUseBlock

    artifacts: list[dict] = []
    text_parts: list[str] = []
    tools_used: list[str] = []
    result = None
    async with ClaudeSDKClient(options=build_options(artifacts, key)) as client:
        await client.query(build_prompt(question, history or []))
        async for msg in client.receive_response():
            if isinstance(msg, AssistantMessage):
                parts = [b.text for b in msg.content if isinstance(b, TextBlock)]
                if parts:
                    text_parts = parts  # keep the last assistant text as the answer
                tools_used += [b.name.split("__")[-1] for b in msg.content if isinstance(b, ToolUseBlock)]
            elif isinstance(msg, ResultMessage):
                result = msg
    if result is None or result.is_error or result.subtype != "success":
        raise RuntimeError("agent_error")
    text = (getattr(result, "result", None) or "\n\n".join(text_parts)).strip()
    if not text:
        raise RuntimeError("empty_reply")
    return {"mode": "claude", "kind": "answer", "title": "", "text": text, "artifacts": artifacts,
            "cites": [], "options": [], "tools_used": tools_used}
