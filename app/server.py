"""Loopback-only web server for the OmniPro 220 assistant."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import agent, manual, reference
from . import knowledge as K

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "[::1]", "testserver"}
log = logging.getLogger("omnipro")


@asynccontextmanager
async def lifespan(_: FastAPI):
    manual.ensure_index()
    fails = K.verify(manual.page_text)
    if fails:
        raise RuntimeError("Manual verification failed. Rebuild the index and check citations: " + str(fails))
    yield


app = FastAPI(title="OmniPro 220 Assistant", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def loopback_only(request: Request, call_next):
    # Refuse anything not addressed to loopback (blocks DNS-rebinding) or not from it.
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    client = request.client.host if request.client else ""
    if host not in LOOPBACK_HOSTS or client not in {"127.0.0.1", "::1", "testclient"}:
        return JSONResponse({"error": "loopback only"}, status_code=403)
    origin = request.headers.get("origin")
    if request.method == "POST" and (
        request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}
        or (origin and origin != str(request.base_url).rstrip("/"))
    ):
        return JSONResponse({"error": "cross-site request refused"}, status_code=403)
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                               "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "max-age=3600" if request.url.path.startswith(("/pages/", "/product/")) else "no-store"
    return resp


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(max_length=6000)


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = Field(default_factory=list, max_length=20)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/static/{name}")
async def static_file(name: str):
    if name not in {"app.js", "app.css"}:
        raise HTTPException(404)
    return FileResponse(STATIC / name, headers={"Cache-Control": "no-store"})


@app.get("/product/{name}")
async def product(name: str):
    if name not in {"product.webp", "product-inside.webp"}:
        raise HTTPException(404)
    return FileResponse(ROOT / name)


@app.get("/api/status")
async def status():
    fails = K.verify(manual.page_text)
    return {"claude_available": agent.api_key() is not None,   # boolean only; the key never leaves the server
            "pages": len(manual.load()), "knowledge_verified": not fails, "knowledge_failures": len(fails),
            "agent_tools": agent.TOOL_NAMES}


@app.get("/api/knowledge")
async def knowledge():
    return K.public()


@app.get("/api/pages")
async def pages():
    return [manual.summary(p) for p in manual.load()]


@app.get("/api/page/{doc}/{page}")
async def page_meta(doc: str, page: int):
    p = manual.get(doc, page)
    if not p:
        raise HTTPException(404, "no such page")
    return {**manual.summary(p), "text": p["clean"]}


@app.get("/pages/{doc}/{page}.png")
async def page_image(doc: str, page: int):
    path = manual.image_path(doc, page)   # looked up in the index; never built from user input
    if not path or not path.is_file():
        raise HTTPException(404, "no such page")
    return FileResponse(path, media_type="image/png")


@app.get("/api/search")
async def search(q: str = ""):
    return manual.search(q[:300], 8)


@app.get("/api/duty")
async def duty(process: str, volts: str, amps: float):
    if process not in K.DUTY or volts not in ("120", "240") or not (0 <= amps <= 1000):
        raise HTTPException(422, "process: mig|tig|stick, volts: 120|240")
    return K.duty_lookup(process, volts, amps)


@app.post("/api/reference")
async def ask_reference(body: Ask):
    return reference.answer(body.question)


@app.post("/api/chat")
async def ask_claude(body: Ask):
    if agent.api_key() is None:
        # Never substitute a canned answer for Claude: say so and let the client offer reference mode.
        return JSONResponse({"error": "no_key", "message": "No ANTHROPIC_API_KEY in .env, so the Claude agent is off. "
                             "Offline reference mode still works."}, status_code=503)
    try:
        return await asyncio.wait_for(agent.ask(body.question, [t.model_dump() for t in body.history]), timeout=120)
    except Exception as e:  # noqa: BLE001 - report a generic failure; details may contain request context
        log.error("agent turn failed: %s", type(e).__name__)
        return JSONResponse({"error": "agent_failed", "message": f"The Claude agent call failed ({type(e).__name__}). "
                             "Check the API key and network, or use offline reference mode."}, status_code=502)
