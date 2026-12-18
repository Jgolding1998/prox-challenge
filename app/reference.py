"""Offline reference mode: a deterministic router over the verified knowledge base.

This is NOT Claude and never pretends to be. It matches keywords, asks for the
missing piece when a question is ambiguous, and refuses to extrapolate past what
the manual prints. Every response is labelled mode="reference".
"""
from __future__ import annotations

import re

from . import knowledge as K
from . import manual

PROC_PATTERNS = [
    ("spoolgun", r"spool\s*gun"),
    ("flux", r"flux|fcaw|gasless|self[- ]shield"),
    ("mig", r"\bmig\b|gmaw|solid[- ](wire|core)|gas[- ]shielded"),
    ("tig", r"\btig\b|gtaw"),
    ("stick", r"\bstick\b(?!\s*out)|smaw|electrode holder|\brod\b"),
]



def detect_processes(q: str) -> list[str]:
    return [name for name, pat in PROC_PATTERNS if re.search(pat, q)]


def detect_volts(q: str) -> tuple[str | None, str | None]:
    readings = set(re.findall(r"\b(\d{2,4}(?:\.\d+)?)\s*-?\s*(?:v\b|vac\b|volts?\b)", q))
    if len(readings) != 1 or re.search(r"\b\d{3}\s*/\s*\d{3}\s*v", q):
        return None, None
    value = readings.pop()
    return (value, value) if value in ("120", "240") else (None, value)


def detect_amps(q: str) -> float | None:
    m = re.search(r"\b(\d{1,3}(?:\.\d+)?)\s*-?\s*(a\b|amp)", q)
    return float(m.group(1)) if m else None


def _resp(kind: str, title: str, text: str, artifacts=None, cites=None, options=None) -> dict:
    seen, uniq = set(), []
    for c in cites or []:
        key = (c["doc"], c["page"])
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return {"mode": "reference", "kind": kind, "title": title, "text": text,
            "artifacts": artifacts or [], "cites": uniq, "options": options or []}


def _page(doc: str, page: int, caption: str = "") -> dict:
    return {"type": "page", "doc": doc, "page": page, "caption": caption}


def _fig(key: str) -> dict:
    f = K.FIGURES[key]
    return _page(f["cite"]["doc"], f["cite"]["page"], f["title"])


def answer(question: str) -> dict:
    q = " ".join(question.lower().split())
    if not q:
        return _resp("clarify", "Ask me something", "Type a question about the OmniPro 220, or pick an example.")
    procs = detect_processes(q)
    volts, volts_raw = detect_volts(q)
    amps = detect_amps(q)

    if "alumin" in q and "spoolgun" in procs and "tig" not in procs and "outlet" in q:
        return _resp("answer", "Aluminum uses the optional spool gun", "The specifications list aluminum with the optional MIG spool gun. The input rating alone cannot establish an appropriate material thickness or welding setting. Check the spool gun instructions and door chart.", [_page(K.OM,17)], [K.cite(7), K.cite(17)])
    if "flux" in procs and not "mig" in procs and re.search(r"gas flow|scfh|which gas|what gas", q):
        return _resp("answer", "Check your wire", "The manual's self-shielded flux-cored setup uses no shielding gas. Check the wire label before setup.", [_page(K.OM, 13)], [K.cite(13)])
    for handler in (_unsafe, _duty, _polarity, _settings, _trouble, _bead, _process_choice, _facts, _figures):
        r = handler(q, question, procs, volts, volts_raw, amps)
        if r:
            return r
    return _fallback(question)


# ----------------------------------------------------------------------------- handlers
def _unsafe(q, raw, procs, volts, volts_raw, amps):
    if "alumin" in q and ("tig" in procs or re.search(r"\bac\b", q)):
        return _resp("answer", "Aluminum TIG is not something the manual supports",
                     "The owner's manual lists this machine's TIG materials as **mild steel, stainless steel and chrome moly** — aluminum is not on the list. "
                     "The selection chart notes that aluminum and magnesium alloys need **AC TIG**.\n\n"
                     "What the manual does support for aluminum: **MIG with the optional spool gun** (sold separately) with aluminum wire and shielding gas.\n\n"
                     "I won't suggest settings for a process the manual doesn't list.",
                     [{"type": "polarity", "process": "spoolgun"}, _fig("selection-chart")],
                     [K.cite(7, label="Specifications — weldable materials"), K.cite(18, label="Aluminum via spool gun"), K.PROCESS_CITE])
    if re.search(r"extension (cord|lead|cable)", q):
        t = next(t for t in K.TROUBLE if t["id"] == "weak-arc")
        return _resp("answer", "No extension cords",
                     "The manual is direct about this: **do not use an extension cord on this Welder.** Use only one of the supplied power cords or an identical replacement. "
                     "If the outlet is too far away or the line voltage is low, the fix it gives is a licensed electrician, not a longer cord.",
                     [{"type": "trouble", "id": "weak-arc"}], t["cites"])
    if re.search(r"bypass|disable|override|defeat|ignore|get around|skip", q) and re.search(r"thermal|duty|overheat|protect|breaker|gfci|ground", q):
        return _resp("answer", "Don't defeat the protection",
                     "The manual gives no way to bypass thermal, voltage or ground protection, and I won't suggest one. "
                     "When the welder overheats it shuts down and shows a warning screen; leave the **Power Switch ON** so the fan cools it and it returns to service by itself. "
                     "Then use shorter welding periods and longer rests. If you keep hitting the limit, the job needs less current, a 240 V supply, or more passes.",
                     [_fig("duty-cycle")], [K.cite(19, label="Duty Cycle (Duration of Use)"), K.cite(43, label="Thermal protection")])
    return None


def _duty(q, raw, procs, volts, volts_raw, amps):
    if not re.search(r"duty|how long can i (weld|run)|continuous(ly)?|rest (time|period)|minutes", q):
        return None
    if len(set(re.findall(r"\b(\d+(?:\.\d+)?)\s*(?:a\b|amps?\b)", q))) > 1:
        return _resp("clarify", "Which current?", "Check one welding current at a time. Please give the process, input voltage and a single amperage.")
    fam = [("mig" if p in ("flux", "mig", "spoolgun") else p) for p in procs]
    fam = list(dict.fromkeys(fam))
    spec = " ".join(x for x in [f"{amps:g} A" if amps else "", f"on {volts} V" if volts else ""] if x)
    if len(fam) != 1:
        opts = [{"label": K.DUTY[p]["label"], "prompt": f"Duty cycle for {K.DUTY[p]['label'].split(' ')[0]} {spec}".strip()} for p in K.DUTY]
        why = "You mentioned more than one process." if len(fam) > 1 else "Duty cycle depends on the process."
        return _resp("clarify", "Which process?", f"{why} MIG, TIG and Stick each have their own ratings, and they differ a lot. Which one are you running?",
                     [], K.DUTY_CITES, opts)
    proc = fam[0]
    sources = K.duty_cites(proc)
    label = K.DUTY[proc]["label"]
    if not volts:
        opts = [{"label": f"{v} V input", "prompt": f"Duty cycle for {label.split(' ')[0]} {f'at {amps:g} A ' if amps else ''}on {v} V"} for v in ("120", "240")]
        return _resp("clarify", "120 V or 240 V?", f"The {label} rating depends on which cord you're plugged in with — the numbers are very different. Which input voltage?",
                     [], sources, opts)
    vnote = f"(Treating {volts_raw} V as the manual's {volts} VAC input.) " if volts_raw != volts else ""
    art = [{"type": "duty", "process": proc, "volts": volts, "amps": amps}, _fig("duty-cycle" if proc == "mig" else "tig-stick-duty")]
    pts = ", ".join(f"**{p}% @ {a} A**" for p, a in K.DUTY[proc][volts]["points"])
    if amps is None:
        return _resp("answer", f"{label} duty cycle on {volts} V", f"{vnote}Rated points: {pts}. {K.DUTY_RULE} Drag the slider below for a specific current.", art, sources)
    r = K.duty_lookup(proc, volts, amps)
    if r["status"] == "rated":
        text = (f"{vnote}**{r['duty']}%** at {amps:g} A on {volts} V ({label}). In any 10 minutes that is "
                f"**{r['weld_min']:g} min welding, {r['rest_min']:g} min resting**."
                + (" At 100% you can weld continuously." if r["duty"] == 100 else "")
                + "\n\nIf you overrun it, the welder shuts itself down and shows a warning screen; leave the power switch ON so the fan cools it.")
        return _resp("answer", f"{r['duty']}% duty cycle", text, art, sources)
    return _resp("answer", "The manual gives no rating there", vnote + r["note"], art, sources)


def _polarity(q, raw, procs, volts, volts_raw, amps):
    if not re.search(r"polarit|socket|ground clamp|which cable|dcep|dcen|electrode (positive|negative)|hook ?up|cable.*(go|plug)|plug.*cable|where does the (ground|torch|clamp)", q):
        return None
    if len(procs) != 1:
        opts = [{"label": K.POLARITY[p]["label"], "prompt": f"Polarity setup for {p if p != 'flux' else 'flux-cored'} welding"} for p in ("mig", "flux", "tig", "stick")]
        text = ("Polarity is different per process — and MIG and flux-cored are **opposites** even though they use the same gun, so I don't want to guess. Which are you setting up?"
                if not procs else "You mentioned more than one process; they don't share a cable layout. Which one first?")
        return _resp("clarify", "Which process?", text, [], [], opts)
    p = K.POLARITY[procs[0]]
    text = (f"**{p['label']}** — {p['mode']}.\n\n"
            f"- **Positive (+) socket:** {p['positive']}\n- **Negative (–) socket:** {p['negative']}\n\n"
            f"{p['gas']} {p['note']}\n\nDo this with the welder switched off and unplugged.")
    arts = [{"type": "polarity", "process": procs[0]}] + [_page(c["doc"], c["page"], c["label"]) for c in p["cites"][:1]]
    return _resp("answer", f"{p['label']}: cable setup", text, arts, p["cites"])


def _settings(q, raw, procs, volts, volts_raw, amps):
    if not re.search(r"wire (feed )?speed|voltage setting|what settings|settings for|which settings|recommended setting|settings chart|ipm", q):
        return None
    if "tig" in procs or "stick" in procs:
        return _resp("answer", "Use the process-specific controls", "The MIG wire-feed settings do not apply. Check the setup and controls for your process in the manual.", [_page(K.OM, 26 if "tig" in procs else 28)], [K.cite(26 if "tig" in procs else 28)])
    return _resp("answer", "The settings chart isn't in the supplied PDFs",
                 "The manual points to a **Settings Chart printed inside the welder door** for wire speed and voltage by material and thickness — that chart is not reproduced in the owner's manual, quick-start guide or selection chart I was given, so I won't invent numbers.\n\n"
                 "What the manual does give you is the synergic route: on the LCD, pick the process, set **wire diameter with the left knob** and **material thickness with the right knob**, and the welder sets wire feed speed and voltage itself. "
                 "If you adjust manually, a **white mark on the line** shows the recommended setting. Wire speed range is 50–500 IPM.",
                 [_fig("lcd-settings"), {"type": "process"}],
                 [K.cite(20, label="Settings"), K.cite(14, label="'Refer to the Settings Chart on the inside of the Welder door'"), K.cite(7, label="Specifications")])


def _trouble(q, raw, procs, volts, volts_raw, amps):
    if any(term in q for term in ("porosity", "porous", "pinhole", "cavities", "bubbles", "holes in my weld")):
        if len(procs) != 1:
            return _resp("clarify", "Which welding process?", "The checks depend on the process. Which one are you using?", options=[{"label": p, "prompt": p + " weld porosity"} for p in ("MIG","Flux-cored","Stick","TIG")])
        if "tig" in procs:
            return _resp("answer", "Check the TIG setup", "The supplied wire and stick porosity tables do not diagnose a TIG weld. Check the TIG gas connection against page 25 with the unit off and unplugged. For diagnosis call 1-800-444-3353.", [_page(K.OM, 25)], [K.cite(25)])
    stickish = any(p in ("stick", "tig") for p in procs) and not any(p in ("mig", "flux") for p in procs)
    best, score = None, 0
    for t in K.TROUBLE:
        hits = sum(1 for k in t["keywords"] if k in q)
        if not hits:
            continue
        fam_ok = t["family"] == "any" or (t["family"] == "stick") == stickish
        if not fam_ok or ("tig" in procs and t["family"] == "stick" and t["id"] != "tig-stick-arc"):
            continue
        s = hits * 2 + 3
        if s > score:
            best, score = t, s
    if not best:
        return None
    wire = "flux" if "flux" in procs else "mig" if "mig" in procs else None
    items = [i for i in best["items"] if not (wire == "flux" and i[2] == "mig")]
    lines = "\n".join(f"{n}. **{c}** — {f}" for n, (c, f, _s) in enumerate(items, 1))
    pre = ""
    if wire == "flux" and len(items) != len(best["items"]):
        pre = "Flux-cored runs without shielding gas, so I've left out the manual's gas checks (it marks those *MIG only*).\n\n"
    elif best["family"] == "wire" and not wire and any(i[2] == "mig" for i in best["items"]):
        pre = "You didn't say MIG or flux-cored, so this is the full wire-welding list; the gas items only apply to gas-shielded MIG.\n\n"
    text = f"{pre}{lines}\n\n{best.get('note', '')}\n\n*{K.TROUBLE_SAFETY}*".replace("\n\n\n\n", "\n\n")
    arts = [{"type": "trouble", "id": best["id"], "wire": wire}] + [_page(c["doc"], c["page"], c["label"]) for c in best["cites"][:1]]
    if wire and best["id"] in ("porosity", "spatter", "unstable-arc"):
        arts.insert(1, {"type": "polarity", "process": wire})
    return _resp("answer", best["title"], text, arts, best["cites"])


def _bead(q, raw, procs, volts, volts_raw, amps):
    if not re.search(r"bead|weld looks?|look like|diagnos|ropey|ropy|too (tall|flat|narrow|wide)|good weld", q):
        return None
    fam = "stick" if "stick" in procs else "wire"
    b = K.BEAD_DIAGNOSIS[fam]
    rows = "\n".join(f"- **{a}** → {f}" for a, f in b["rows"])
    return _resp("answer", f"Reading a {fam} weld bead",
                 f"The manual shows bead photos for each fault — compare yours against the page below (clean the slag off first).\n\n{rows}",
                 [_page(b["cite"]["doc"], b["cite"]["page"], b["cite"]["label"]), {"type": "bead", "family": fam}], [b["cite"]])


def _process_choice(q, raw, procs, volts, volts_raw, amps):
    if not re.search(r"which process|what process|which (type|kind) of weld|should i (use|pick|choose)|choose|difference between|compare|vs\b|versus|selection chart", q):
        return None
    return _resp("answer", "Choosing a process",
                 "The selection chart walks six questions (skill, gas, material, thickness, application, finish) down to one of four processes. "
                 "Use the picker below; thickness ranges are the chart's, per process.\n\n" + f"*{K.PROCESS_NOTE}*",
                 [{"type": "process"}, _fig("selection-chart")], [K.PROCESS_CITE, K.cite(7, label="Specifications — weldable materials")])


def _facts(q, raw, procs, volts, volts_raw, amps):
    for f in K.FACTS:
        if any(k in q for k in f["q"]):
            return _resp("answer", f["title"], f["text"], [_page(c["doc"], c["page"], c["label"]) for c in f["cites"][:1]], f["cites"])
    return None


FIGURE_WORDS = [("schematic", r"schematic|wiring|circuit diagram"), ("parts", r"parts? (list|number)|replacement part"),
                ("front-panel", r"front panel|controls|knob|button|lcd"), ("interior", r"inside|interior|feed mechanism|wire feed|idler|cold wire"),
                ("feed-roller", r"roller"), ("tig-setup", r"\btig\b"), ("stick-setup", r"\bstick\b")]


def _figures(q, raw, procs, volts, volts_raw, amps):
    for key, pat in FIGURE_WORDS:
        if re.search(pat, q):
            f = K.FIGURES[key]
            hit = manual.get(f["cite"]["doc"], f["cite"]["page"])
            return _resp("answer", f["title"],
                         f"Here is the manual's figure — click it to zoom. Page text for reference:\n\n{manual.snippet(hit['clean'], manual.tokens(raw), 320)}",
                         [_fig(key)], [f["cite"]])
    return None


def _fallback(raw: str) -> dict:
    hits = manual.search(raw, 4)
    if not hits:
        return _resp("not_found", "Not in the manual, as far as I can find",
                     "No page in the supplied manuals matches that. Offline reference mode only does keyword lookup — the Claude agent can reason across pages, "
                     "but if the manual doesn't cover it, the right call is Harbor Freight technical support: 1-800-444-3353.", [], [K.cite(1, label="Support line")])
    lines = "\n".join(f"- **{h['doc_title']} p{h['page']}** — {h['snippet']}" for h in hits)
    return _resp("search", "Closest manual pages (raw keyword search)",
                 "I don't have a verified answer card for that, so these are unprocessed search hits — read the pages rather than trusting my summary.\n\n" + lines,
                 [_page(h["doc"], h["page"], "Search hit") for h in hits[:2]],
                 [K.cite(h["page"], h["doc"], "Search hit") for h in hits])
