"""Hand-verified facts for the Vulcan OmniPro 220, each tied to a manual page.

Every fact carries `cite` (document + PDF page) and, where the fact is printed as
text, `evidence`: literal strings that must appear on the cited page.
`verify()` re-checks every evidence string against the extracted manual text, so a
typo here fails the test-suite instead of reaching a user standing next to a welder.

Facts that live only in artwork (the selection chart PDF has no text layer) are
marked `visual: True` -- they were transcribed by reading the rendered page and
cannot be machine-checked.
"""
from __future__ import annotations

import math
import re

OM = "owner-manual"
CHART = "selection-chart"


def cite(page: int, doc: str = OM, label: str = "") -> dict:
    return {"doc": doc, "page": page, "label": label}


# --------------------------------------------------------------------------- duty cycle
# points are (duty %, amps). 25/30/40% and 100% points: Specifications p7.
# 60% points: rating-plate artwork reproduced on p14 (text layer present).
DUTY = {
    "mig": {
        "label": "MIG / Flux-Cored (wire)",
        "240": {"range": (30, 220), "points": [(25, 200), (60, 130), (100, 115)],
                "evidence": ["25% @ 200 A", "100% @ 115 A", "30 –220 A"]},
        "120": {"range": (30, 140), "points": [(40, 100), (60, 85), (100, 75)],
                "evidence": ["40% @ 100 A", "100% @ 75 A", "30 –140 A"]},
    },
    "tig": {
        "label": "TIG",
        "240": {"range": (10, 175), "points": [(30, 175), (60, 125), (100, 105)],
                "evidence": ["30% @ 175 A", "100% @ 105 A", "10 A –175 A"]},
        "120": {"range": (10, 125), "points": [(40, 125), (60, 105), (100, 90)],
                "evidence": ["40% @ 125 A", "100% @ 90 A", "10 A –125 A"]},
    },
    "stick": {
        "label": "Stick",
        "240": {"range": (10, 175), "points": [(25, 175), (60, 115), (100, 100)],
                "evidence": ["25% @ 175 A", "100% @ 100 A", "10 A –175 A"]},
        "120": {"range": (10, 80), "points": [(40, 80), (60, 70), (100, 60)],
                "evidence": ["40% @ 80 A", "100% @ 60 A", "10 A – 80 A"]},
    },
}
DUTY_CITES = [cite(7, label="Specifications table"),
              cite(14, label="Rating plate (60% points)"),
              cite(19, label="Duty Cycle (Duration of Use)")]
DUTY_RULE = ("Duty cycle is the number of minutes within a 10 minute period the welder "
             "can produce a given current without overheating.")
DUTY_RULE_EVIDENCE = ["number of minutes, within a 10 minute", "automatically shuts down"]


def duty_cites(process):
    if process == "mig":
        return DUTY_CITES
    return DUTY_CITES[:2] + [cite(29, label="Stick and TIG duty cycles")]


def duty_lookup(process: str, volts: str, amps: float) -> dict:
    """Return the manual's rating for an amperage. Never interpolates."""
    spec = DUTY[process][volts]
    lo, hi = spec["range"]
    pts = sorted(spec["points"], key=lambda p: p[1])  # ascending amps
    out = {"process": process, "process_label": DUTY[process]["label"], "volts": volts,
           "amps": amps, "range": [lo, hi], "points": [list(p) for p in spec["points"]],
           "cites": duty_cites(process), "exact": False, "duty": None, "weld_min": None, "rest_min": None}
    if amps < lo or amps > hi:
        out["status"] = "out_of_range"
        out["note"] = (f"{amps:g} A is outside this machine's {DUTY[process]['label']} output "
                       f"range on {volts} V ({lo}–{hi} A). The manual gives no rating there.")
        return out
    if not math.isfinite(amps):
        raise ValueError("a finite current is required")
    for pct, a in pts:
        if amps == a:
            out.update(status="rated", exact=True, duty=pct)
            break
    else:
        out["status"] = "above_rated" if amps > pts[-1][1] else "between"
        out["note"] = (f"No rated time is published for {amps:g} A at {volts} V. "
                       "The published points are " +
                       ", ".join(f"{p}% at {x} A" for p, x in pts) +
                       ". Choose a rated point to see its timing. Do not assume a value between points.")
        return out
    out["weld_min"] = round(out["duty"] / 10, 2)
    out["rest_min"] = round(10 - out["duty"] / 10, 2)
    return out


# --------------------------------------------------------------------------- polarity
POLARITY = {
    "mig": {
        "label": "MIG — solid wire, gas shielded", "mode": "DCEP (electrode positive)",
        "positive": "Wire Feed Power Cable", "negative": "Ground Clamp Cable",
        "gas": "Shielding gas required; set flow 20–30 SCFH.",
        "note": "Twist both cables clockwise all the way to lock.",
        "cites": [cite(14, label="DCEP polarity setup"), cite(20, label="Gas flow setting")],
        "evidence": ["Plug Ground Clamp Cable into Negative (–) Socket. Plug Wire Feed Power Cable into Positive (+) Socket",
                     "DCEP Direct Current Electrode Positive"],
    },
    "flux": {
        "label": "Flux-cored — gasless", "mode": "DCEN (electrode negative)",
        "positive": "Ground Clamp Cable", "negative": "Wire Feed Power Cable",
        "gas": "No shielding gas.",
        "note": "This is the reverse of MIG. Twist both cables clockwise all the way to lock.",
        "cites": [cite(13, label="DCEN polarity setup")],
        "evidence": ["Plug Ground Clamp Cable into Positive (+) Socket. Plug Wire Feed Power Cable into Negative (–) Socket",
                     "DCEN Direct Current Electrode Negative"],
    },
    "tig": {
        "label": "TIG", "mode": "Torch negative, work positive",
        "positive": "Ground Clamp Cable", "negative": "TIG Torch Cable",
        "gas": "100% Argon. The TIG torch gas hose goes to the regulator outlet.",
        "note": "TIG torch and foot pedal are sold separately; the foot pedal plugs into "
                "the Foot Pedal Socket inside the machine.",
        "cites": [cite(24, label="TIG Setup — Connect Cables"), cite(25, label="Connect Shielding Gas")],
        "evidence": ["Plug Ground Clamp Cable into Positive Socket", "into Negative Socket", "TIG Torch Cable"],
    },
    "stick": {
        "label": "Stick", "mode": "Electrode positive, work negative",
        "positive": "Electrode Holder Cable", "negative": "Ground Clamp Cable",
        "gas": "No shielding gas.",
        "note": "Twist both cables clockwise all the way to lock.",
        "cites": [cite(27, label="Stick Setup — Connect Cables")],
        "evidence": ["Plug Ground Clamp Cable into Negative Socket", "Plug Electrode Holder Cable into Positive Socket"],
    },
    "spoolgun": {
        "label": "Spool gun (optional, aluminum)", "mode": "Same as MIG (DCEP)",
        "positive": "Wire Feed Power Cable", "negative": "Ground Clamp Cable",
        "gas": "Shielding gas; spool gun gas hose goes to the Spool Gun Gas Outlet on the front.",
        "note": "Spool gun is sold separately.",
        "cites": [cite(17, label="Optional Spool Gun Setup")],
        "evidence": ["plug Ground Clamp Cable into Negative (–) Socket. Plug Wire Feed Power Cable into Positive (+) Socket",
                     "Spool Gun Gas Outlet"],
    },
}

# --------------------------------------------------------------------------- troubleshooting
# items: (cause, fix, scope) where scope is "all" or "mig" (gas-shielded only).
TROUBLE = [
    {"id": "porosity", "title": "Porosity (small holes in the bead)", "family": "wire",
     "keywords": ["porosity", "porous", "holes in", "pinhole", "cavities", "bubbles"],
     "items": [
         ("Incorrect polarity", "Check polarity for the process: DCEP for MIG, DCEN for flux-cored.", "all"),
         ("Dirty workpiece or welding wire", "Clean the workpiece to bare metal; wire must be clean, free of oil, rust, coatings and residue.", "all"),
         ("CTWD too long (gun too far from the work)", "Reduce contact-tip-to-work distance; keep it within 1/2\".", "all"),
         ("Inconsistent travel speed", "Maintain a steady travel speed.", "all"),
         ("Insufficient shielding gas", "Increase gas flow, clean the nozzle, maintain proper CTWD.", "mig"),
         ("Shielding gas bottle empty, or too little / too much gas", "Check the bottle and the regulator flow.", "mig"),
         ("Incorrect shielding gas", "Use the gas recommended by the wire supplier.", "mig"),
     ],
     "cites": [cite(37, label="Wire Weld — Porosity"), cite(43, label="Troubleshooting — Porosity in the Weld Metal")],
     "evidence": ["Wire Weld – Porosity", "Insufficient shielding gas (MIG only)", "CTWD too long"]},
    {"id": "spatter", "title": "Excessive spatter", "family": "wire",
     "keywords": ["spatter", "splatter"],
     "items": [
         ("Dirty workpiece or welding wire", "Clean to bare metal; keep wire free of oil and residue.", "all"),
         ("Incorrect polarity", "Check polarity is set correctly for the type of welding.", "all"),
         ("Wire feeding too fast", "Reduce wire feed speed.", "all"),
         ("CTWD too long", "Reduce CTWD.", "all"),
         ("Insufficient shielding gas", "Increase gas flow, clean nozzle, maintain proper CTWD.", "mig"),
     ],
     "note": "Fine spatter is normal. Grainy, large spatter is the problem.",
     "cites": [cite(37, label="Wire Weld — Excessive Spatter")],
     "evidence": ["Wire Weld – Excessive Spatter", "Wire feeding too fast", "Fine spatter is normal"]},
    {"id": "burn-through", "title": "Burn-through (hole melted in the work)", "family": "wire",
     "keywords": ["burn through", "burn-through", "burning through", "blowing holes", "blow through", "hole in"],
     "items": [
         ("Workpiece overheating", "Reduce current and/or wire feed speed.", "all"),
         ("Travel speed too slow", "Increase travel speed and keep it steady.", "all"),
         ("Excessive material at weld", "Reduce wire feed speed.", "all"),
     ],
     "cites": [cite(37, label="Wire Weld — Burn-Through"), cite(35, label="Heat control diagram")],
     "evidence": ["Wire Weld – Burn-Through", "Reduce current and/or wire feed speed"]},
    {"id": "penetration", "title": "Weld sits on the surface (inadequate penetration)", "family": "wire",
     "keywords": ["penetration", "penetrate", "sits on top", "cold weld", "not fusing", "not sticking", "adhering"],
     "items": [
         ("Incorrect welding technique", "Keep CTWD at 1/2\" or less, keep the arc on the leading edge of the puddle, hold the gun at proper angles.", "all"),
         ("Insufficient weld heat", "Reduce travel speed; increase weld current.", "all"),
         ("Workpieces too thick / too close", "Bevel thick workpieces, allow a slight gap, weld in several passes.", "all"),
         ("Insufficient weld material", "Increase wire feed speed.", "all"),
     ],
     "cites": [cite(36, label="Wire Weld Penetration"), cite(35, label="Heat control diagram")],
     "evidence": ["INADEQUATE PENETRATION", "Bevel thick workpieces, allow slight gap, and weld in several passes"]},
    {"id": "wavy", "title": "Crooked / wavy bead", "family": "wire",
     "keywords": ["wavy", "crooked", "uneven bead", "wandering"],
     "items": [
         ("Inaccurate welding", "Use two hands or rest your hand on a steady surface.", "all"),
         ("Inconsistent travel speed", "Maintain steady travel speed.", "all"),
         ("CTWD too long", "Reduce CTWD.", "all"),
     ],
     "cites": [cite(37, label="Wire Weld — Crooked/Wavy Bead")],
     "evidence": ["Wire Weld – Crooked/Wavy Bead", "Use two hands or rest hand on steady surface"]},
    {"id": "no-feed", "title": "Motor runs but wire does not feed properly", "family": "wire",
     "keywords": ["not feed", "won't feed", "wont feed", "doesn't feed", "not feeding", "wire feed problem", "feed motor"],
     "items": [
         ("Insufficient wire feed pressure", "Increase feed pressure: feed wire at a wood block 2–3\" away; tighten until the wire bends instead of stopping (step 27, p17).", "all"),
         ("Incorrect feed roller size", "Flip the roller to the groove matching the wire (Feed Roller instructions, p12).", "all"),
         ("Damaged gun, cable or liner", "Have a qualified technician inspect and replace as necessary.", "all"),
         ("Feed Tensioner too tight", "Loosen so it applies only enough pressure to stop the spool spinning on after the trigger is released.", "all"),
     ],
     "cites": [cite(42, label="Troubleshooting — MIG / Flux-Cored"), cite(17, label="Drive tension check"), cite(12, label="Feed roller grooves")],
     "evidence": ["Insufficient wire feed pressure", "Incorrect wire feed roller size", "Feed Tensioner is too tight"]},
    {"id": "birdnest", "title": "Wire bird's-nests at the feeder", "family": "wire",
     "keywords": ["bird", "nest", "tangle", "tangled", "bunching"],
     "items": [
         ("Excess wire feed pressure", "Re-set feed pressure (step 27, p17).", "all"),
         ("Incorrect Contact Tip size", "Fit the proper tip for the wire used.", "all"),
         ("Gun Cable Connector not fully inserted", "Insert it fully into the Wire Feed mechanism (steps 13–14, p13).", "all"),
         ("Damaged liner", "Have a qualified technician inspect and repair/replace.", "all"),
     ],
     "cites": [cite(42, label="Troubleshooting — MIG / Flux-Cored"), cite(13, label="Gun connector seating")],
     "evidence": ["Excess wire feed pressure", "Incorrect Contact Tip size", "Damaged liner"]},
    {"id": "wire-stops", "title": "Wire stops during welding", "family": "wire",
     "keywords": ["wire stops", "stops feeding", "wire stopped"],
     "items": [
         ("Gun cable severely bent", "Straighten the gun cable.", "all"),
         ("Liner clogged, worn, or too small for the wire", "Check for obstruction and correct size; replace if necessary.", "all"),
         ("Wire tangled on the spool", "Check for cross-winding.", "all"),
         ("Wire not in the feed roller groove", "Check the rollers and use the correct groove for the wire diameter.", "all"),
         ("Roller slipping, or crushing flux-cored wire", "Check the Feed Tensioner setting (3–5 solid, 2–3 flux-cored).", "all"),
     ],
     "cites": [cite(42, label="Troubleshooting — MIG / Flux-Cored"), cite(15, label="Tensioner settings")],
     "evidence": ["Gun cable is severely bent", "Wire is tangled on the spool", "crushing flux-cored wire"]},
    {"id": "unstable-arc", "title": "Arc not stable", "family": "wire",
     "keywords": ["unstable", "not stable", "sputter", "erratic", "arc wander", "stutter"],
     "items": [
         ("Wire not feeding properly", "Work through the wire-feed checks first.", "all"),
         ("Wrong / worn Contact Tip or liner", "Replace with the proper size for the wire.", "all"),
         ("Incorrect wire feed speed", "Adjust wire feed speed for a more stable arc.", "all"),
         ("Loose gun cable or ground cable", "Check that all connections are tight.", "all"),
         ("Incorrect polarity", "DCEP for MIG, DCEN for flux-cored self-shielded.", "all"),
         ("Poor connection with workpiece", "Check the ground clamp at the workpiece and the machine.", "all"),
         ("Gas coverage insufficient or too high", "Set flow per the Settings Chart; make sure the gun connector is fully inserted with no O-rings exposed.", "mig"),
     ],
     "cites": [cite(42, label="Troubleshooting — Welding Arc Not Stable")],
     "evidence": ["Welding Arc Not Stable", "no O-Rings exposed", "DCEP for MIG welding and DCEN for Flux-Cored self-shielded welding"]},
    {"id": "no-arc", "title": "Wire feeds but arc does not ignite", "family": "wire",
     "keywords": ["no arc", "arc does not", "won't arc", "wont arc", "doesn't ignite", "not ignite", "won't strike", "no spark"],
     "items": [
         ("Improper ground connection", "Clamp to clean bare metal; clean the work near the clamp and the weld.", "all"),
         ("Improperly sized Contact Tip", "Verify the tip matches the wire; replace if needed.", "all"),
         ("Excessively worn Contact Tip", "Check the hole is not deformed or enlarged; replace if needed.", "all"),
         ("Dirty Contact Tip", "Clean the Contact Tip.", "all"),
     ],
     "cites": [cite(43, label="Troubleshooting — Wire Feeds, but Arc Does Not Ignite"), cite(41, label="Tip & nozzle cleaning")],
     "evidence": ["Arc Does Not Ignite", "Improper ground connection", "Excessively worn Contact Tip"]},
    {"id": "dead", "title": "Welder does not function / shut itself off", "family": "any",
     "keywords": ["won't turn on", "wont turn on", "not turn on", "does not function", "dead", "shut down", "shut off",
                  "shuts off", "stopped working", "overheat", "thermal shutdown", "warning screen", "nothing happens", "tripped", "breaker trip", "display blank", "blank display", "display dark", "dark display"],
     "items": [
         ("Thermal protection tripped (warning screen on the LCD)", "Leave the Power Switch ON so the fan cools it; it returns to service by itself. Then weld shorter, rest longer.", "all"),
         ("Circuit supplies insufficient voltage or amperage", "Verify the circuit can supply what the Specifications table requires.", "all"),
         ("Low- or over-voltage protection", "Check input voltage is in range; if it is, press the Reset Button on the back.", "all"),
         ("LCD dark: outlet unpowered, breaker/GFCI tripped, or power cord not seated", "Check outlet and breaker/GFCI (find the cause before resetting); make sure the twist-lock input cord is fully secured.", "all"),
         ("Wrong process selected", "Ensure the correct process is selected.", "all"),
         ("Faulty or improperly connected trigger", "Seat the gun connection properly; a qualified technician must check the trigger.", "all"),
     ],
     "cites": [cite(43, label="Troubleshooting — Welder Does Not Function"), cite(19, label="Thermal protection")],
     "evidence": ["Tripped thermal protection device", "press Reset Button on back of machine", "twist lock input Power Cord"]},
    {"id": "weak-arc", "title": "Weak arc strength", "family": "any",
     "keywords": ["weak arc", "weak", "low power", "extension cord", "extension lead"],
     "items": [
         ("Incorrect line voltage", "Check line voltage; if insufficient, have a licensed electrician remedy it.", "all"),
         ("Improper gauge or length of cord", "Do not use an extension cord on this Welder. Use only a supplied power cord or an identical replacement.", "all"),
         ("Not enough current", "Set current properly for the metal thickness.", "all"),
     ],
     "cites": [cite(42, label="Troubleshooting — Weak Arc Strength")],
     "evidence": ["Weak Arc Strength", "Do not use an extension cord on this Welder"]},
    {"id": "stick-spatter", "title": "Stick weld spatter", "family": "stick",
     "keywords": ["spatter", "splatter"], "cites": [cite(40, label="Stick weld spatter")],
     "items": [("Large, grainy spatter", "Fine spatter is normal. Clean the work to bare metal and check the electrode and fill material for oil and residue.", "all")],
     "evidence": ["Fine spatter is normal", "Dirty workpiece or fill material"]},
    {"id": "stick-burn-through", "title": "Stick burn-through", "family": "stick",
     "keywords": ["burn-through", "burn through", "burning through", "excess penetration"],
     "items": [("Overheating", "Reduce current.", "all"), ("Travel too slow", "Increase welding speed and keep it steady.", "all"), ("Excess material", "Reduce fill material.", "all")],
     "cites": [cite(40, label="Stick burn-through")], "evidence": ["Reduce current", "Reduce amount of fill material"]},
    {"id": "stick-wavy", "title": "Crooked stick bead", "family": "stick",
     "keywords": ["wavy", "crooked"], "items": [("Inaccurate travel", "Steady your hand and keep a consistent speed.", "all")],
     "cites": [cite(40, label="Stick bead shape")], "evidence": ["Crooked/Wavy Bead"]},
    {"id": "stick-penetration", "title": "Stick weld penetration", "family": "stick",
     "keywords": ["penetration", "not adhering", "doesn't adhere"],
     "items": [("Identify the profile first", "Compare the cross sections on page 39. Excess and inadequate penetration need opposite adjustments.", "all"),
               ("Inadequate penetration", "Keep the arc on the leading edge of the puddle and check joint preparation and travel speed.", "all"),
               ("Gaps or poor adhesion", "Clean the workpiece to bare metal and check electrode angle and bead placement.", "all")],
     "cites": [cite(39, label="Stick penetration")], "evidence": ["INADEQUATE PENETRATION", "Weld Not Adhering Properly"]},
    {"id": "stick-porosity", "title": "Stick weld porosity", "family": "stick",
     "keywords": ["porosity", "porous", "holes in", "pinhole"],
     "items": [
         ("Dirty workpiece or fill material", "Clean to bare metal; electrode and fill material must be clean, free of oil, coatings, residue.", "all"),
         ("Inconsistent welding speed", "Maintain a steady weld speed.", "all"),
     ],
     "cites": [cite(40, label="Stick Weld — Porosity")],
     "evidence": ["Stick Weld – Porosity", "Dirty workpiece or fill material"]},
    {"id": "tig-stick-arc", "title": "TIG / Stick arc not stable", "family": "stick",
     "keywords": ["unstable", "not stable", "erratic"],
     "items": [
         ("Loose electrode cable or ground cable", "Check that all connections are tight.", "all"),
         ("Damaged electrode holder", "Have a qualified technician inspect and repair/replace.", "all"),
         ("Current setting off", "Match the recommended setting on the chart.", "all"),
         ("Shielding gas getting low (TIG)", "Replace the shielding gas cylinder.", "all"),
     ],
     "cites": [cite(44, label="Troubleshooting — TIG / Stick")],
     "evidence": ["Troubleshooting – TIG / Stick Welding", "Shielding gas getting low"]},
]
TROUBLE_SAFETY = ("Before adjusting, cleaning or repairing anything: switch the welder off, "
                  "unplug it, and discharge the gun/electrode to ground.")

# --------------------------------------------------------------------------- weld diagnosis (visual)
BEAD_DIAGNOSIS = {
    "wire": {"cite": cite(35, label="Example Wire Weld Diagrams"), "rows": [
        ("Voltage too low or wire feed too slow", "Increase output voltage or increase wire feed speed"),
        ("Voltage too high or wire feed too fast", "Decrease output voltage or decrease wire feed speed"),
        ("Travel speed too fast", "Travel slower"),
        ("Travel speed too slow", "Travel faster"),
        ("CTWD too long or wrong polarity", "Check polarity and keep CTWD under 1/2\""),
    ], "evidence": ["Example Wire Weld Diagrams", "Wrong Polarity", "Travel Speed"]},
    "stick": {"cite": cite(38, label="Example Stick Weld Diagrams"), "rows": [
        ("Current too low", "Increase the current"),
        ("Current too high", "Decrease the current"),
        ("Weld speed too fast", "Weld slower"),
        ("Weld speed too slow", "Weld faster"),
        ("Arc length too short", "Increase distance"),
        ("Arc length too long", "Decrease distance"),
    ], "evidence": ["Example Stick Weld Diagrams", "Arc Length", "Current"]},
}

# --------------------------------------------------------------------------- process selection chart (image only)
PROCESSES = [
    {"id": "flux", "name": "Flux-Cored / FCAW", "skill": "Low", "gas": "No gas required",
     "materials": ["Steel", "Stainless steel"], "thickness": "18 gauge to 5/16\"", "finish": "More spatter",
     "traits": ["Ideal for outdoor or windy conditions", "Forgiving on rusty or dirty steels",
                "Good out-of-position capability", "High deposition rates"]},
    {"id": "mig", "name": "MIG / GMAW", "skill": "Low", "gas": "Gas required (indoor welding recommended)",
     "materials": ["Steel", "Stainless steel", "Aluminum (spool gun required)"], "thickness": "22 gauge to 3/8\"",
     "finish": "Clean / minimal spatter",
     "traits": ["Fast production", "Easiest to learn", "Clean welds with no slag", "Better control on thin materials"]},
    {"id": "stick", "name": "Stick / SMAW", "skill": "Moderate", "gas": "No gas required",
     "materials": ["Steel", "Stainless steel", "Castings"], "thickness": "10 gauge to 1/2\"", "finish": "More spatter",
     "traits": ["Ideal for outdoor or windy conditions", "Forgiving on rusty or dirty steels",
                "Deep penetration", "Good choice for thicker materials"]},
    {"id": "tig", "name": "TIG / GTAW", "skill": "High", "gas": "Gas required (indoor welding recommended)",
     "materials": ["Steel", "Stainless steel", "Chrome moly (DC TIG)"], "thickness": "24 gauge to 3/16\"",
     "finish": "Extremely clean",
     "traits": ["Highest quality welds", "Extremely aesthetic weld appearance",
                "Can be used on a variety of materials", "Precise control"]},
]
PROCESS_CITE = cite(1, CHART, "How to Choose a Welder")
PROCESS_NOTE = ("Transcribed from the selection chart, which is artwork with no text layer. "
                "The chart says aluminum and magnesium alloys need AC TIG; the owner's manual lists "
                "this machine's TIG materials as mild steel, stainless steel and chrome moly only.")

# --------------------------------------------------------------------------- misc. exact values
FACTS = [
    {"id": "lcd-wire", "q": ["knob", "wire diameter on the display", "display setting"], "title": "Wire setup on the LCD",
     "text": "At the wire setup step, the left knob sets wire diameter and the right sets material thickness. On the next adjustment screen, left changes feed speed and right changes voltage. A white line marks the recommended value.",
     "cites": [cite(20, label="Wire settings, step 4")], "evidence": ["Turn Left Knob to set wire diameter", "Turn Right Knob to set material thickness"]},
    {"id": "tension", "q": ["tension", "tensioner"], "title": "Feed Tensioner setting",
     "text": "3–5 for solid wire, 2–3 for flux-cored wire. Too much force on flux-cored wire crushes it and causes feeding issues.",
     "cites": [cite(15, label="Wire setup, step 20")], "evidence": ["3 – 5 for solid wire and 2 – 3 for flux-cored wire"]},
    {"id": "gasflow", "q": ["scfh", "gas flow", "flow rate", "regulator setting"], "title": "Shielding gas flow",
     "text": "Set the flow between 20 and 30 SCFH (the LCD shows the gas type for your selection).",
     "cites": [cite(20, label="Settings, step 4a")], "evidence": ["Set SCFH between 20-30"]},
    {"id": "stickout", "q": ["stickout", "stick out", "stick-out", "ctwd", "contact tip to work"], "title": "Stickout and CTWD",
     "text": "Trim the wire to 1/2\" past the tip (1/2\" stickout). While welding keep the Contact Tip within 1/2\" of the work (CTWD).",
     "cites": [cite(17, label="Step 31"), cite(22, label="Technique, step 6")],
     "evidence": ["1/2\" stickout"]},
    {"id": "wire", "q": ["wire size", "wire diameter", "what wire", "wire capacity", "spool size", "roller", "groove"], "title": "Wire sizes and feed roller grooves",
     "text": "Solid core: 0.025\" / 0.030\" / 0.035\" (V-groove roller). Flux-cored: 0.030\" / 0.035\" / 0.045\" (knurled roller). Spools up to 12 lb; wire speed 50–500 IPM. The number showing on the roller must match the wire diameter on the spool.",
     "cites": [cite(7, label="Specifications"), cite(12, label="Feed Roller instructions")],
     "evidence": ["Solid Core: 0.025\" / 0.030\" / 0.035\"", "Flux Cored: 0.030\" / 0.035\" / 0.045\"", "50 – 500 IPM"]},
    {"id": "outlet", "q": ["outlet", "breaker", "circuit", "receptacle", "gfci", "plug in", "amp circuit", "input current"], "title": "Power requirements",
     "text": "Use a properly grounded, GFCI-protected 120 VAC (20 amp rated) or 240 VAC receptacle that matches the plug, on a circuit with a delayed-action breaker or fuses. MIG draws 20.8 A at 100 A output on 120 V and 25.5 A at 200 A output on 240 V. The draw is not a breaker recommendation. No 240 V breaker size is specified here. Consult a licensed electrician. No extension cords.",
     "cites": [cite(16, label="Step 25"), cite(7, label="Specifications"), cite(42, label="No extension cord")],
     "evidence": ["GFCI protected", "delayed"]},
    {"id": "tungsten", "q": ["tungsten", "sharpen", "electrode grind", "electrode stick out", "protrud"], "title": "Tungsten prep (TIG)",
     "text": "Grind parallel to the electrode's length to a blunt point; the cone should be 2-1/2 times as long as the electrode diameter. The tip protrudes 1/8\"–1/4\" beyond the ceramic nozzle. Use a dedicated fine-grit wheel; wear a respirator and safety goggles.",
     "cites": [cite(26, label="Sharpen Tungsten Electrode")], "evidence": ["2-1/2 times as long", "1/8\"-1/4\" beyond the Ceramic"]},
    {"id": "angles", "q": ["angle", "push or pull", "push or drag", "drag", "push"], "title": "Gun angles",
     "text": "Solid wire with gas: push, 0–15° away from the direction of travel. Flux-cored without gas: drag, 0–15° toward the direction of travel. Point the wire straight into the joint: 90° for butt welds, 45° for fillet welds.",
     "cites": [cite(22, label="Basic Wire Welding Technique")], "evidence": ["push angle", "drag angle", "45° for fillet"]},
    {"id": "ocv", "q": ["ocv", "open circuit"], "title": "Open-circuit voltage",
     "text": "Maximum OCV is 86 VDC in every process.",
     "cites": [cite(7, label="Specifications")], "evidence": ["86 VDC"]},
]

# Figures the UI/agent can surface: manual artwork with a short, verified caption.
FIGURES = {
    "front-panel": {"title": "Front panel controls", "cite": cite(8), "evidence": ["Front Panel Controls", "Negative"]},
    "interior": {"title": "Interior controls & wire feed mechanism", "cite": cite(9), "evidence": ["Interior Controls", "Feed Tensioner"]},
    "feed-roller": {"title": "Feed roller grooves", "cite": cite(12), "evidence": ["Feed Roller Instructions"]},
    "polarity-flux": {"title": "DCEN flux-cored polarity", "cite": cite(13), "evidence": ["Polarity Setup"]},
    "polarity-mig": {"title": "DCEP MIG polarity, gas hookup", "cite": cite(14), "evidence": ["Polarity Setup"]},
    "tension-test": {"title": "Drive tension test", "cite": cite(17), "evidence": ["drive tension"]},
    "tig-stick-duty": {"title": "TIG and stick duty cycles", "cite": cite(29), "evidence": ["30% Use at 175 A", "25% Use at 175 A"]},
    "duty-cycle": {"title": "Duty cycle clocks", "cite": cite(19), "evidence": ["Duty Cycle (Duration of Use)"]},
    "lcd-settings": {"title": "LCD settings walkthrough", "cite": cite(20), "evidence": ["Auto Weld Settings"]},
    "gun-angles": {"title": "Gun angles and CTWD", "cite": cite(22), "evidence": ["Push Angle"]},
    "tig-setup": {"title": "TIG cable setup", "cite": cite(24), "evidence": ["TIG Setup"]},
    "stick-setup": {"title": "Stick cable setup", "cite": cite(27), "evidence": ["Stick Setup"]},
    "wire-diagnosis": {"title": "Wire weld diagnosis", "cite": cite(35), "evidence": ["Example Wire Weld Diagrams"]},
    "wire-penetration": {"title": "Penetration profiles", "cite": cite(36), "evidence": ["PROFILE VIEWS"]},
    "wire-defects": {"title": "Porosity, spatter, burn-through", "cite": cite(37), "evidence": ["Wire Weld – Porosity"]},
    "stick-diagnosis": {"title": "Stick weld diagnosis", "cite": cite(38), "evidence": ["Example Stick Weld Diagrams"]},
    "schematic": {"title": "Wiring schematic", "cite": cite(45), "evidence": ["Wiring Schematic"]},
    "parts": {"title": "Parts list", "cite": cite(46), "evidence": ["Parts List"]},
    "selection-chart": {"title": "Process selection chart", "cite": PROCESS_CITE, "visual": True},
}


def norm(s: str) -> str:
    s = s.replace("‑", "-").replace("’", "'").replace("″", '"').replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def verify(page_text) -> list[str]:
    """Check every evidence string against the manual. `page_text(doc, page) -> str`.

    Returns a list of human-readable failures (empty == all verified).
    """
    fails: list[str] = []

    def check(name: str, cites: list[dict], evidence: list[str]) -> None:
        hay = " ".join(norm(page_text(c["doc"], c["page"])) for c in cites)
        for ev in evidence:
            if norm(ev) not in hay:
                fails.append(f"{name}: {ev!r} not found on {[(c['doc'], c['page']) for c in cites]}")

    for proc, d in DUTY.items():
        for volts in ("120", "240"):
            check(f"duty/{proc}/{volts}", [DUTY_CITES[0]], d[volts]["evidence"])
            plate = norm(page_text(OM, 14))
            pct, amps = d[volts]["points"][1]
            # The same amp value can appear in another process. Check the entire ordered row.
            points = d[volts]["points"]
            ratings = " ".join(f"{p}%" for p, _ in points)
            currents = " ".join(f"{a}a" for _, a in points)
            if not re.search(re.escape(ratings) + r" u0 = 86v i2 " + re.escape(currents) + r" u2", plate):
                fails.append(f"duty/{proc}/{volts}: 60% point {amps}A not on rating plate p14")
    check("duty/rule", [DUTY_CITES[2]], DUTY_RULE_EVIDENCE)
    for k, p in POLARITY.items():
        check(f"polarity/{k}", p["cites"], p["evidence"])
    for t in TROUBLE:
        check(f"trouble/{t['id']}", t["cites"], t["evidence"])
    for k, b in BEAD_DIAGNOSIS.items():
        check(f"bead/{k}", [b["cite"]], b["evidence"])
    for f in FACTS:
        check(f"fact/{f['id']}", f["cites"], f["evidence"])
    for k, f in FIGURES.items():
        if not f.get("visual"):
            check(f"figure/{k}", [f["cite"]], f["evidence"])
    return fails


def public() -> dict:
    """Everything the browser widgets need (already-verified data only)."""
    return {"duty": DUTY, "duty_cites": DUTY_CITES, "duty_sources": {k: duty_cites(k) for k in DUTY}, "duty_rule": DUTY_RULE, "polarity": POLARITY,
            "trouble": [{**t, "items": [list(i) for i in t["items"]]} for t in TROUBLE],
            "trouble_safety": TROUBLE_SAFETY, "bead": BEAD_DIAGNOSIS, "processes": PROCESSES,
            "process_cite": PROCESS_CITE, "process_note": PROCESS_NOTE, "facts": FACTS, "figures": FIGURES}
