"""Offline tests: no API key, no network, no model calls."""
import asyncio
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import agent, manual, reference
from app import knowledge as K
from app.server import app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def no_key(monkeypatch):
    """Force the no-key path so tests can never spend money, whatever is in the environment."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(agent, "api_key", lambda: None)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def ask(q):
    return reference.answer(q)


# ---------------------------------------------------------------- grounding
def test_index_covers_all_supplied_pages():
    manual.ensure_index()
    docs = {}
    for p in manual.load():
        docs[p["doc"]] = docs.get(p["doc"], 0) + 1
        assert manual.image_path(p["doc"], p["page"]).is_file()
    assert docs == {"owner-manual": 48, "quick-start-guide": 2, "selection-chart": 1}


def test_every_fact_is_found_on_its_cited_page():
    assert K.verify(manual.page_text) == []


def test_verifier_actually_catches_a_wrong_fact(monkeypatch):
    monkeypatch.setitem(K.DUTY["mig"]["240"], "evidence", ["35% @ 200 A"])
    assert any("duty/mig/240" in f for f in K.verify(manual.page_text))


def test_all_cites_point_at_real_pages():
    cites = list(K.DUTY_CITES) + [K.PROCESS_CITE]
    for group in (K.POLARITY.values(), K.TROUBLE, K.FACTS):
        for x in group:
            cites += x["cites"]
    cites += [f["cite"] for f in K.FIGURES.values()] + [b["cite"] for b in K.BEAD_DIAGNOSIS.values()]
    for c in cites:
        assert manual.get(c["doc"], c["page"]), c


# ---------------------------------------------------------------- exact values
@pytest.mark.parametrize("proc,volts,amps,duty", [
    ("mig", "240", 200, 25), ("mig", "240", 130, 60), ("mig", "240", 115, 100),
    ("mig", "120", 100, 40), ("mig", "120", 85, 60), ("mig", "120", 75, 100),
    ("tig", "240", 175, 30), ("tig", "240", 125, 60), ("tig", "240", 105, 100),
    ("tig", "120", 125, 40), ("tig", "120", 105, 60), ("tig", "120", 90, 100),
    ("stick", "240", 175, 25), ("stick", "240", 115, 60), ("stick", "240", 100, 100),
    ("stick", "120", 80, 40), ("stick", "120", 70, 60), ("stick", "120", 60, 100),
])
def test_rated_duty_points(proc, volts, amps, duty):
    r = K.duty_lookup(proc, volts, amps)
    assert (r["status"], r["duty"], r["exact"]) == ("rated", duty, True)
    assert r["weld_min"] + r["rest_min"] == 10


def test_readme_example_mig_200a_240v():
    r = ask("What's the duty cycle for MIG welding at 200A on 240V?")
    assert r["kind"] == "answer" and "25%" in r["text"] and "2.5 min welding, 7.5 min resting" in r["text"]
    assert {"doc": "owner-manual", "page": 7} == {k: r["cites"][0][k] for k in ("doc", "page")}
    assert r["artifacts"][0] == {"type": "duty", "process": "mig", "volts": "240", "amps": 200.0}


def test_flux_cored_uses_the_wire_rating():
    assert "40%" in ask("duty cycle flux-cored 100 amps 120V")["title"]


# ---------------------------------------------------------------- unsafe extrapolation
def test_unlisted_current_never_gets_a_duty_or_a_time():
    for proc, amps in [("tig",150), ("mig",60), ("mig",160.5)]:
        r = K.duty_lookup(proc,"240",amps)
        assert not r["exact"] and r["duty"] is None
        assert r["weld_min"] is None and r["rest_min"] is None


def test_above_top_rated_point_gives_no_number():
    r = K.duty_lookup("mig", "240", 215)     # inside 30-220 A range, above the 200 A rating
    assert r["status"] == "above_rated" and r["duty"] is None
    assert "no rating" in ask("MIG duty cycle at 215A on 240V")["title"].lower()


def test_out_of_range_current():
    assert K.duty_lookup("stick", "120", 150)["status"] == "out_of_range"
    assert K.duty_lookup("mig", "120", 200)["duty"] is None
    assert K.duty_lookup("mig", "240", 0)["status"] == "out_of_range"


def test_no_invented_wire_speed_or_voltage():
    r = ask("What wire speed and voltage for 1/8\" steel with MIG?")
    assert "isn't in the supplied PDFs" in r["title"] and "won't invent" in r["text"]
    assert not re.search(r"\b\d{2,3}\s*IPM\b(?<!500 IPM)", r["text"].replace("50–500 IPM", ""))


def test_aluminum_tig_is_refused_with_the_supported_route():
    r = ask("Can I TIG weld aluminum with this?")
    assert "not something the manual supports" in r["title"] and "spool gun" in r["text"]


def test_safety_bypass_and_extension_cord():
    assert "Don't defeat" in ask("how do I bypass the thermal protection")["title"]
    assert "do not use an extension cord" in ask("can I run it on an extension cord?")["text"].lower()


# ---------------------------------------------------------------- ambiguity
@pytest.mark.parametrize("q,title", [
    ("what's the duty cycle at 150A?", "Which process?"),
    ("duty cycle for mig at 150 amps", "120 V or 240 V?"),
    ("duty cycle for MIG and TIG at 100A on 240V", "Which process?"),
    ("which socket does the ground clamp go in?", "Which process?"),
    ("polarity for mig and flux-cored", "Which process?"),
])
def test_ambiguous_questions_get_a_clarifying_question(q, title):
    r = ask(q)
    assert r["kind"] == "clarify" and r["title"] == title and r["options"]
    for o in r["options"]:                       # every offered follow-up must itself resolve further
        assert ask(o["prompt"])["title"] != title


def test_clarification_chain_reaches_an_answer():
    r = ask("duty cycle at 100A")
    r = ask(next(o["prompt"] for o in r["options"] if o["label"].startswith("MIG")))
    assert r["kind"] == "clarify"
    r = ask(next(o["prompt"] for o in r["options"] if o["label"].startswith("120")))
    assert r["kind"] == "answer" and "40%" in r["title"]


def test_unlisted_voltages_need_confirmation():
    r = ask("stick duty cycle at 175A on 220V")
    assert r["kind"] == "clarify" and not r["artifacts"]
    assert reference.detect_volts("omnipro 220 mig at 200a")[0] is None     # model number is not a voltage


# ---------------------------------------------------------------- polarity
@pytest.mark.parametrize("q,pos,neg", [
    ("polarity for TIG? which socket does the ground clamp go in?", "Ground Clamp Cable", "TIG Torch Cable"),
    ("polarity for flux-cored", "Ground Clamp Cable", "Wire Feed Power Cable"),
    ("polarity for MIG with gas", "Wire Feed Power Cable", "Ground Clamp Cable"),
    ("stick welding which socket for ground clamp", "Electrode Holder Cable", "Ground Clamp Cable"),
    ("spool gun polarity", "Wire Feed Power Cable", "Ground Clamp Cable"),
])
def test_polarity(q, pos, neg):
    r = ask(q)
    assert f"**Positive (+) socket:** {pos}" in r["text"] and f"**Negative (–) socket:** {neg}" in r["text"]
    assert r["artifacts"][0]["type"] == "polarity" and r["artifacts"][1]["type"] == "page"


def test_mig_and_flux_are_opposite():
    assert K.POLARITY["mig"]["positive"] == K.POLARITY["flux"]["negative"]
    assert K.POLARITY["mig"]["negative"] == K.POLARITY["flux"]["positive"]


# ---------------------------------------------------------------- diagnostics
def test_flux_cored_porosity_drops_gas_checks_and_shows_diagrams():
    r = ask("I'm getting porosity in my flux-cored welds. What should I check?")
    assert "polarity" in r["text"].lower() and "DCEN" in r["text"] and "bare metal" in r["text"]
    assert "Increase gas flow" not in r["text"] and "left out the manual's gas checks" in r["text"]
    types = [a["type"] for a in r["artifacts"]]
    assert types == ["trouble", "polarity", "page"] and r["artifacts"][1]["process"] == "flux"
    assert {(c["doc"], c["page"]) for c in r["cites"]} == {("owner-manual", 37), ("owner-manual", 43)}


def test_mig_porosity_keeps_gas_checks():
    assert "Increase gas flow" in ask("porosity in my MIG welds")["text"]


def test_stick_porosity_uses_stick_page():
    assert ask("porosity when stick welding")["cites"][0]["page"] == 40


@pytest.mark.parametrize("q,tid", [
    ("wire keeps bird nesting", "birdnest"), ("motor runs but wire won't feed", "no-feed"),
    ("welder shut off and shows a warning screen", "dead"), ("too much spatter", "spatter"),
    ("I keep burning through thin sheet", "burn-through"), ("wire feeds but no arc", "no-arc"),
])
def test_symptoms_route_to_the_right_checklist(q, tid):
    assert ask(q)["artifacts"][0] == {"type": "trouble", "id": tid, "wire": None}


def test_bead_diagnosis_surfaces_the_photo_page():
    r = ask("my bead looks tall and ropey, what's wrong?")
    assert r["artifacts"][0] == {"type": "page", "doc": "owner-manual", "page": 35, "caption": "Example Wire Weld Diagrams"}


def test_visual_only_content_is_reachable():
    assert ask("show me the wiring schematic")["artifacts"][0]["page"] == 45
    r = ask("which process should I use?")
    assert [a["type"] for a in r["artifacts"]] == ["process", "page"] and r["artifacts"][1]["doc"] == "selection-chart"


# ---------------------------------------------------------------- honesty / edge cases
def test_unknown_and_empty_questions():
    assert ask("how do I cook pasta")["kind"] == "not_found"
    assert ask("   ")["kind"] == "clarify"
    assert ask("warranty")["kind"] == "search"      # raw hits are labelled as such, not dressed up as an answer


def test_every_reference_response_is_labelled_and_artifacts_validate():
    for q in ["duty cycle mig 200a 240v", "tig polarity", "porosity flux", "which process", "schematic", "tension", "x" * 1999, "<script>alert(1)</script>"]:
        r = ask(q)
        assert r["mode"] == "reference"
        for a in r["artifacts"]:
            assert agent.validate_artifact(a) == a


# ---------------------------------------------------------------- HTTP surface
def test_status_never_exposes_a_key(client, monkeypatch):
    monkeypatch.setattr(agent, "api_key", lambda: "sk-ant-SECRETSECRET")
    body = client.get("/api/status").text
    assert "SECRET" not in body and json.loads(body)["claude_available"] is True
    assert "SECRET" not in client.get("/api/knowledge").text


def test_chat_without_key_refuses_and_never_fakes(client):
    r = client.post("/api/chat", json={"question": "duty cycle mig 200a 240v"})
    assert r.status_code == 503 and r.json()["error"] == "no_key"
    assert "25%" not in r.text and "artifacts" not in r.json()


def test_agent_failure_is_reported_not_papered_over(client, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("secret detail sk-ant-XYZ")
    monkeypatch.setattr(agent, "api_key", lambda: "k")
    monkeypatch.setattr(agent, "ask", boom)
    r = client.post("/api/chat", json={"question": "hi"})
    assert r.status_code == 502 and "sk-ant" not in r.text and "secret detail" not in r.text


def test_reference_endpoint_and_validation(client):
    r = client.post("/api/reference", json={"question": "TIG polarity"})
    assert r.status_code == 200 and r.json()["mode"] == "reference"
    assert client.post("/api/reference", json={"question": ""}).status_code == 422
    assert client.post("/api/reference", json={"question": "x" * 2001}).status_code == 422
    assert client.post("/api/reference", json={}).status_code == 422


def test_pages_and_traversal(client):
    r = client.get("/pages/owner-manual/14.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content[:4] == b"\x89PNG"
    for bad in ["/pages/owner-manual/49.png", "/pages/owner-manual/0.png", "/pages/nope/1.png",
                "/pages/..%2F..%2F.env/1.png", "/pages/owner-manual/abc.png", "/static/..%2F.env", "/static/server.py",
                "/product/..%2F.env", "/.env", "/api/page/owner-manual/99"]:
        assert client.get(bad).status_code in (404, 422), bad
    assert client.get("/api/duty?process=mig&volts=999&amps=1").status_code == 422


def test_loopback_host_enforced(client):
    assert client.get("/api/status", headers={"host": "evil.example.com"}).status_code == 403
    assert client.get("/api/status", headers={"host": "127.0.0.1:8220"}).status_code == 200
    r = client.post("/api/reference", json={"question": "hi"}, headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403


def test_security_headers_and_ui_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "OFFLINE" not in r.text and "script-src 'self'" in r.headers["content-security-policy"]
    js = client.get("/static/app.js").text
    assert "OFFLINE REFERENCE" in js and "not an AI response" in js
    assert "http://" not in js.replace("http://www.w3.org/2000/svg", "") and "https://" not in js


def test_run_script_binds_loopback_only():
    src = (ROOT / "run.py").read_text()
    assert 'host="127.0.0.1"' in src and "0.0.0.0" not in src


# ---------------------------------------------------------------- agent wiring (no model call)
def test_agent_is_limited_to_manual_tools():
    o = agent.build_options([], "test-key")
    assert o.tools == [] and o.permission_mode == "dontAsk" and o.setting_sources == [] and o.strict_mcp_config
    assert sorted(o.allowed_tools) == sorted(f"mcp__manual__{n}" for n in agent.TOOL_NAMES)
    assert all(t.startswith("mcp__manual__") for t in o.allowed_tools)
    for banned in ("Bash", "Read", "Write", "Edit", "WebFetch", "WebSearch", "Glob", "Grep"):
        assert banned in o.disallowed_tools and banned not in o.allowed_tools
    assert list(o.mcp_servers) == ["manual"] and Path(o.cwd).resolve() != ROOT


def test_agent_tools_run_and_ground_visually():
    arts = []
    tools = {t.name: t.handler for t in agent.build_tools(arts)}
    assert sorted(tools) == sorted(agent.TOOL_NAMES)
    run = lambda name, args: asyncio.run(tools[name](args))

    page = run("view_page", {"doc": "selection-chart", "page": 1})
    kinds = [c["type"] for c in page["content"]]
    assert kinds == ["text", "image"] and page["content"][1]["mimeType"] == "image/png" and len(page["content"][1]["data"]) > 10000
    assert "read the image" in page["content"][0]["text"]
    assert run("view_page", {"doc": "../.env", "page": 1}).get("is_error")
    assert run("view_page", {"doc": "owner-manual", "page": "x"}).get("is_error")

    d = json.loads(run("lookup_duty_cycle", {"process": "flux", "volts": "240", "amps": 200})["content"][0]["text"])
    assert d["duty"] == 25
    assert run("lookup_duty_cycle", {"process": "mig", "volts": "480", "amps": 1}).get("is_error")
    assert json.loads(run("lookup_polarity", {"process": "tig"})["content"][0]["text"])["positive"] == "Ground Clamp Cable"
    assert "porosity" in run("lookup_troubleshooting", {})["content"][0]["text"]
    assert "p" in run("search_manual", {"query": "feed tensioner"})["content"][0]["text"]

    assert not run("show_artifact", {"type": "polarity", "process": "tig"}).get("is_error")
    assert not run("show_artifact", {"type": "figure", "figure": "schematic"}).get("is_error")
    assert run("show_artifact", {"type": "page", "doc": "owner-manual", "page": 400}).get("is_error")
    assert run("show_artifact", {"type": "html", "body": "<script>"}).get("is_error")
    assert arts == [{"type": "polarity", "process": "tig"}, {"type": "page", "doc": "owner-manual", "page": 45, "caption": "Wiring schematic"}]


def test_placeholder_key_counts_as_no_key(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "your-api-key-here")
    assert agent.api_key() is None


def test_prompt_carries_history_and_guardrails():
    p = agent.build_prompt("and on 120V?", [{"role": "user", "text": "MIG duty cycle at 100A"}, {"role": "assistant", "text": "Which voltage?"}])
    assert "MIG duty cycle at 100A" in p and p.endswith("and on 120V?")
    for must in ("Never extrapolate", "clarifying question", "show_artifact", "view_page", "1-800-444-3353"):
        assert must in agent.SYSTEM_PROMPT
