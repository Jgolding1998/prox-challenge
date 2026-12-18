"""Regression and integration checks for cases beyond the three example prompts."""
import pytest
import claude_agent_sdk as sdk
from fastapi.testclient import TestClient
from app import agent, knowledge as K, manual, reference
from app.server import app


@pytest.fixture(scope="module", autouse=True)
def index():
    manual.ensure_index()


@pytest.mark.parametrize("q,expected", [
    ("My stick welds have excessive spatter", 40),
    ("I keep burning through with stick at 90 amps", 40),
    ("Crooked stick weld", 40),
    ("Poor penetration with stick", 39),
    ("Porosity in TIG welds", 25),
    ("How do I use the left knob for MIG on the display?", 20),
    ("What size breaker do I need at 240 V?", 16),
    ("Can I weld aluminum with the spool gun on a 120 VAC outlet?", 7),
    ("Gas flow for self-shielded flux core?", 13),
])
def test_process_specific_sources(q, expected):
    r = reference.answer(q)
    assert r["cites"][0]["page"] == expected, r
    if "TIG" in q:
        assert not any(t.get("id") == "stick-porosity" for t in r["artifacts"])


@pytest.mark.parametrize("process,page", [("mig",19),("stick",29),("tig",29),("flux",19)])
def test_matching_clock(process,page):
    r = reference.answer(f"{process} 175 A 240 V duty cycle")
    assert r["cites"][-1]["page"] == r["artifacts"][1]["page"] == page
    assert K.duty_lookup("mig" if process=="flux" else process, "240",175)["cites"][-1]["page"] == page


@pytest.mark.parametrize("q", ["porosity", "200A MIG duty at 120V or 240V?", "TIG 175A duty at 230 V",
                               "MIG duty 100A or 200A 240V", "MIG duty 120/240V", "200A duty?", "duty cycle MIG at 480 V"])
def test_no_assumed_setup(q):
    r=reference.answer(q)
    assert r["kind"] == "clarify" and not r["artifacts"]


def test_all_integer_currents():
    for process, source in K.DUTY.items():
        for volts in ("120", "240"):
            spec = source[volts]
            expected = {a:p for p,a in spec["points"]}
            for amps in range(0, 251):
                r = K.duty_lookup(process, volts, amps)
                assert r["duty"] == expected.get(amps)
                if amps not in expected:
                    assert r["weld_min"] is None and r["rest_min"] is None


def test_plate_verification_catches_number_from_another_process(monkeypatch):
    points = K.DUTY["mig"]["240"]["points"].copy()
    points[1] = (60,125)  # Printed on the plate, but only for TIG.
    monkeypatch.setitem(K.DUTY["mig"]["240"], "points", points)
    assert any("mig/240" in f for f in K.verify(manual.page_text))


@pytest.mark.parametrize("value", ["NaN","inf",False,-2,1001])
def test_bad_artifact(value):
    with pytest.raises(ValueError):
        agent.validate_artifact({"type":"duty","process":"tig","volts":"240","amps":value})


@pytest.mark.parametrize("ending", ["success", "error", "missing", "blank"])
def test_sdk_turn_without_model(monkeypatch, ending):
    """Run the real turn parser and SDK message classes, replacing only the client."""
    monkeypatch.setattr(agent, "api_key", lambda: "offline-placeholder")
    class Local:
        def __init__(self, options):
            assert options.tools == [] and options.strict_mcp_config
            assert set(options.allowed_tools) == set(agent.ALLOWED)
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def query(self,prompt):
            assert "TIG" in prompt and "work clamp" in prompt
        async def receive_response(self):
            yield sdk.AssistantMessage(content=[sdk.ToolUseBlock("1","mcp__manual__lookup_polarity",{"process":"tig"})], model="offline")
            if ending=="missing": return
            yield sdk.ResultMessage(subtype="success" if ending!="error" else "error_max_turns", duration_ms=1,
                duration_api_ms=0, is_error=ending=="error", num_turns=1, session_id="offline",
                result=" " if ending=="blank" else "Positive socket (p.24).")
    monkeypatch.setattr(sdk,"ClaudeSDKClient",Local)
    with TestClient(app) as c:
        res=c.post("/api/chat",json={"question":"Which socket for the work clamp?", "history":[{"role":"user","text":"TIG"}]})
        assert "offline-placeholder" not in res.text
        if ending=="success":
            assert res.status_code==200 and res.json()["tools_used"]==["lookup_polarity"]
            assert "Positive socket" in res.json()["text"]
        else:
            assert res.status_code==502 and res.json()["error"]=="agent_failed"


def test_no_cross_site_post_or_nonexistent_page():
    with TestClient(app) as c:
        assert c.post("/api/reference",json={"question":"TIG"}, headers={"Origin":"https://example.org"}).status_code==403
        assert c.get("/pages/owner-manual/49.png").status_code==404
        for p in manual.load():
            r=c.get(f"/pages/{p['doc']}/{p['page']}.png")
            assert r.status_code==200 and r.content.startswith(b"\x89PNG\r\n\x1a\n")
