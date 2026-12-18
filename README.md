# OmniPro 220 Bench Assistant

A local support agent for the Vulcan OmniPro 220 welder, built on the Claude Agent SDK and grounded in the three supplied manuals. It answers with diagrams, calculators, checklists and the manual's own pages, each linked to its source.

The original challenge brief is preserved in [CHALLENGE.md](CHALLENGE.md).

<img src="product.webp" alt="Vulcan OmniPro 220" width="260" />

## Run it

Needs Python 3.10 or newer. Use a virtual environment.

```bash
cp .env.example .env            # put your Anthropic API key in it
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # macOS/Linux: .venv/bin/pip
.venv/Scripts/python run.py                        # macOS/Linux: .venv/bin/python
```

Open <http://127.0.0.1:8220>. The first start renders 51 manual pages to `data/`. Subsequent starts reuse them.

`.env` holds one value, `ANTHROPIC_API_KEY`. The SDK ships its own Claude Code binary, so there is no Node install.

**No key?** The app still starts, in **offline reference mode**. See below.

## Answer sources

| | Claude agent | Offline reference |
|---|---|---|
| What answers | Claude, through the Agent SDK, using manual-only tools | A deterministic keyword router over hand-verified data |
| Needs a key | Yes | No |
| Label in the UI | Green `CLAUDE AGENT` | Amber `OFFLINE REFERENCE · not an AI response`, plus a banner |

Offline reference exists so an evaluator can exercise the grounding, the visuals and the edge cases without spending anything. It is not a mock of Claude. If the key is missing or a model call fails, the chat says so and offers a button to look the question up in reference mode; it never substitutes an answer silently.

## What it does

- **Polarity diagram.** A drawn socket layout for MIG, flux-cored, TIG, stick and spool gun, beside the manual's own figure.
- **Duty cycle calculator.** Process, input voltage and a current slider, with a 10-minute clock. It shows the manual's rated points and refuses to interpolate between them.
- **Troubleshooting checklist.** Tick-off causes and fixes from the manual's tables. Gas checks drop out for flux-cored, because the manual marks them MIG only.
- **Process picker.** The selection chart as filters (no gas bottle, outdoors, aluminum, and so on).
- **Manual viewer.** Every page, with scroll zoom, drag pan and keyboard paging. Every citation and figure in an answer opens here.

Questions worth trying (they are also the example chips in the UI):

| Question | What should happen |
|---|---|
| What's the duty cycle for MIG welding at 200A on 240V? | 25%, 2.5 min on and 7.5 min off, calculator, p.7 and p.19 |
| I'm getting porosity in my flux-cored welds. | Checklist without the gas items, DCEN diagram, p.37 and p.43 |
| What polarity for TIG? Which socket for the ground clamp? | Ground clamp in positive, torch in negative, diagram, p.24 |
| Which socket does the ground clamp go in? | Asks which process, because MIG and flux-cored are opposite |
| Duty cycle for TIG at 150A on 240V | No published time. Show the three rated points. |
| What wire speed and voltage for 1/8" steel? | Says the settings chart is on the welder door and not in the PDFs; gives no numbers |
| Can I TIG weld aluminum with this? | No: not in the manual's TIG materials; points to the spool gun |

## How it works

```
files/*.pdf ──scripts/build_index.py──> data/pages.json (text) + data/pages/*.png (rendered)
                                              │
              app/knowledge.py  hand-verified facts, each with a page cite and evidence strings
                                              │
   browser ── FastAPI on 127.0.0.1 ──┬── /api/reference   app/reference.py  (no model)
   static/                           └── /api/chat        app/agent.py      (Claude Agent SDK)
                                                               └ in-process MCP server "manual", 7 tools
```

### Knowledge extraction

There are two layers, because the manual has two kinds of content.

1. **Page index.** PyMuPDF extracts the text of every page and renders every page to PNG. Search is BM25 over 51 pages; with three short documents, literal matches for terms like CTWD are easy to inspect.
2. **Verified fact base** (`app/knowledge.py`). The numbers a person could get hurt by, or burn out a machine by, are transcribed by hand: duty cycles, polarity, troubleshooting tables, tensioner and gas settings. Each fact carries its page and one or more literal strings from that page. `knowledge.verify()` checks every string against the extracted text at startup and in the tests, and blocks startup if an evidence string goes missing. The plate test compares all three amperages with the ordered percentage row. Matching text cannot establish that every paraphrase is correct.

Some content has no text layer at all. The selection chart is pure artwork, and the 60% duty points appear only on the rating plate drawing. The chart was transcribed by reading the rendered page and is marked `visual` and labelled as such in the UI. For the agent, `view_page` returns the **page image** along with the text, so Claude reads diagrams, weld photos and the schematic directly.

### The agent

`app/agent.py` runs one `ClaudeSDKClient` turn per question.

- **Tools:** `search_manual`, `view_page`, `lookup_duty_cycle`, `lookup_polarity`, `lookup_troubleshooting`, `list_figures`, `show_artifact`. All are read-only and defined in-process with `@tool` and `create_sdk_mcp_server`.
- **No general access.** Built-in tools are off three ways: `tools=[]`, an explicit `disallowed_tools` list (Bash, Read, Write, Edit, Web*, ...), and `permission_mode="dontAsk"` with an allow-list of only the seven manual tools. `setting_sources=[]` and `strict_mcp_config=True` keep the host machine's Claude settings, hooks and MCP servers out. The working directory is an empty temp folder.
- **Artifacts are typed, not free HTML.** The brief suggests reverse-engineering Claude artifacts, where the model writes arbitrary code that runs in a sandbox. I chose the opposite trade: the agent picks *which* visual to show and with what parameters, and the browser draws it from the verified fact base. The model cannot put a wrong number inside a calculator, and no model-written code runs. The cost is that the agent cannot invent a new kind of visual.
- **Behaviour** is set in the system prompt: look up before answering, cite pages, show rather than tell, ask one clarifying question when the answer depends on it, and never extrapolate.

### Safety decisions

- Unlisted currents get no time or percentage. The calculator shows only the published points. Unknown input voltages require clarification.
- Wire speed and voltage by thickness are not in the supplied PDFs (the manual refers to a chart on the welder door), so neither mode gives numbers. Both point to the synergic LCD setup on p.20.
- Requests to bypass thermal or electrical protection, to use an extension cord, or to TIG weld aluminum get the manual's position and the supported alternative.

### Local only

- The server binds `127.0.0.1` and rejects requests whose `Host` is not loopback, which blocks DNS rebinding. Cross-site POSTs are refused.
- The API key is read from `.env` server-side and passed only to the SDK subprocess. `/api/status` returns a boolean. Error responses carry the exception type, not its message.
- No CDN, fonts, analytics or telemetry: the CSP is `default-src 'self'`, and the SDK subprocess is started with telemetry and non-essential traffic disabled. The model path requires internet access. The offline assistant uses local files.
- Page images are served by index lookup, never from a path built out of the URL.

## Tests

```bash
.venv/Scripts/pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest -q
```

Tests run offline with the model disabled or a simulated SDK client. They cover every rated duty point, fact-to-page verification (including a check that the verifier catches a planted error), ambiguous questions and their follow-up chains, extrapolation refusals, polarity for all five setups, symptom routing, path traversal, loopback enforcement, key non-disclosure, the agent's tool allow-list, and each agent tool handler including the image returned by `view_page`.

## What changed after testing

- A TIG question at 175 A on 240 V returned the correct 30% with the wrong picture. Page 19 shows MIG. Both the calculator and the answer now cite page 29 for TIG and stick. A regression test checks the number and the source together.
- A first pass inferred a lower bound between ratings. There is no such guarantee in these documents. The lookup now withholds timing for every unlisted current. A sweep checks 0 through 250 A for all six process and voltage combinations.
- A slow lookup could paint an old result after a slider change. The widget clears the old time immediately and only renders the most recent request.
- Offline checks use real SDK message types and a simulated client for success, empty, interrupted and failed turns. They cannot establish live model quality.

Codex and Claude Code assisted with the implementation, independent review and regression tests.

## Known limits

- **The live Claude path has not been run.** This was built without an API key, by design. The SDK options, tool handlers and error paths are tested; a real model turn is not. Expect to adjust if the installed SDK's behaviour differs (`tools=[]` and `dontAsk` are the first things to check if tools are denied).
- Verified in Chrome in offline mode. Try the three quick tasks and compare the diagrams with the source pages.
- Offline reference is keyword routing. It handles the question types above and falls back to labelled raw search hits; it does not reason.
- The model is the SDK default. Set `OMNIPRO_MODEL` in the environment to pin one.
- The SDK runs with session persistence disabled. Only Claude turns are included in follow-up prompts. Keep confidential material out of questions.
- Selection chart facts were read from the image by eye and cannot be machine-checked.
- Not hosted, no video, no voice.

## Layout

```
app/knowledge.py   verified facts + verify()
app/manual.py      page index, search, image lookup
app/reference.py   offline reference router
app/agent.py       Claude Agent SDK options, tools, prompt
app/server.py      FastAPI app, loopback guard
static/            index.html, app.css, app.js (no build step)
scripts/build_index.py   PDF -> text + PNG
tests/test_app.py, tests/test_regressions.py
```
