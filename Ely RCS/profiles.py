"""Movement-profile compatibility with Azec v1 JSON backups."""
from __future__ import annotations
import copy
import json
import math
import os
import tempfile
from pathlib import Path
from dataclasses import dataclass

NAMES = ("Ace Alibi Amaru Aruni Ash Azami Bandit Blackbeard Blitz Brava Buck Capitao Castle Caveira "
         "Clash Deimos Doc Dokkaebi Echo Ela Fenrir Finka Flores Frost Fuze Glaz Goyo Gridlock Grim Hibana "
         "Iana IQ Jackal Jager Kaid Kali Kapkan Lesion Lion Maestro Maverick Melusi Mira Montagne Mozzie "
         "Mute Nokk Osa Oryx Pulse Ram Rook Sens Sentry Skopos Smoke Solis Striker Sledge Tachanka Thatcher "
         "Thermite Thorn Thunderbird Tubarao Twitch Valkyrie Vigil Wamai Warden Ying Noor Nomad Zofia Zero "
         "Rauora").split() + ["Solid Snake", "Denari"]

def number(value, lo, hi, label):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"Invalid {label}: expected {lo}–{hi}.")
    return float(value)

def integer(value, lo, hi, label):
    result = number(value, lo, hi, label)
    if int(result) != result:
        raise ValueError(f"Invalid {label}: expected a whole number.")
    return int(result)

def flag(value, label):
    if not isinstance(value, bool):
        raise ValueError(f"Invalid {label}.")
    return value

def profile(vertical=10, horizontal=0):
    return {"vertical": vertical, "horizontal": horizontal,
            "adsDelay": {"enabled": False, "delayMs": 200},
            "recoilCutoff": {"enabled": False, "durationMs": 0},
            "stages": {"enabled": False, "thirdEnabled": False,
                       "second": {"delayMs": 700, "vertical": vertical, "horizontal": horizontal},
                       "third": {"delayMs": 500, "vertical": vertical, "horizontal": horizontal}}}

def validate_profile(p):
    if not isinstance(p, dict):
        raise ValueError("Profile must be an object.")
    out = profile(number(p.get("vertical"), 0, 500, "vertical"),
                  number(p.get("horizontal"), -50, 50, "horizontal"))
    ads = p.get("adsDelay", out["adsDelay"])
    cut = p.get("recoilCutoff", out["recoilCutoff"])
    stages = p.get("stages", out["stages"])
    if not all(isinstance(x, dict) for x in (ads, cut, stages)):
        raise ValueError("Invalid movement timing.")
    out["adsDelay"] = {"enabled": flag(ads["enabled"], "ADS delay"),
                       "delayMs": integer(ads["delayMs"], 100, 600, "ADS delay")}
    duration = integer(cut["durationMs"], 0, 60000, "cutoff")
    enabled = flag(cut["enabled"], "cutoff")
    if enabled and not duration:
        raise ValueError("Enabled cutoff cannot be zero.")
    out["recoilCutoff"] = {"enabled": enabled, "durationMs": duration}
    for key in ("enabled", "thirdEnabled"):
        out["stages"][key] = flag(stages[key], f"stage {key}")
    for key in ("second", "third"):
        if key not in stages:
            if out["stages"]["enabled" if key == "second" else "thirdEnabled"]:
                raise ValueError(f"Missing {key} stage.")
            continue
        s = stages[key]
        out["stages"][key] = {"delayMs": integer(s["delayMs"], 1, 60000, f"{key} stage delay"),
                              "vertical": number(s["vertical"], 0, 500, f"{key} stage vertical"),
                              "horizontal": number(s["horizontal"], -50, 50, f"{key} stage horizontal")}
    return out

def defaults():
    return {name: {"primary": profile(), "secondary": profile(), "secondaryEnabled": False,
                   "secondaryInitialized": False} for name in NAMES}

def import_backup(path, existing):
    with Path(path).open("rb") as f:
        data = f.read(1024*1024 + 1)
    if len(data) > 1024*1024:
        raise ValueError("Backup exceeds 1 MiB.")
    root = json.loads(data)
    if not isinstance(root, dict) or root.get("application") != "Azec" or root.get("version") != 1:
        raise ValueError("Choose a version 1 Azec profile backup.")
    records = root.get("operators")
    if not isinstance(records, list) or not 71 <= len(records) <= 78:
        raise ValueError("Expected 71–78 operator records.")
    result = copy.deepcopy(existing)
    seen = set()
    for record in records:
        name = record["name"]
        if name not in result or name in seen:
            raise ValueError("Unknown or repeated operator.")
        seen.add(name)
        enabled = flag(record["secondaryEnabled"], "secondary enabled")
        initialized = flag(record["secondaryInitialized"], "secondary initialized")
        if enabled and not initialized:
            raise ValueError("Invalid secondary state.")
        result[name] = {"primary": validate_profile(record["primary"]),
                        "secondary": validate_profile(record["secondary"]),
                        "secondaryEnabled": enabled,
                        "secondaryInitialized": initialized}
    return result

def save_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

@dataclass
class Accumulator:
    x: float = 0.
    y: float = 0.
    def reset(self):
        self.x = self.y = 0.
    def step(self, dx, dy):
        self.x += dx
        self.y += dy
        x, y = int(self.x), int(self.y)
        self.x -= x
        self.y -= y
        return x, y

def movement_at(p, elapsed_ms):
    stages = p["stages"]
    s = p
    if stages["enabled"] and elapsed_ms >= stages["second"]["delayMs"]:
        s = stages["second"]
        if stages["thirdEnabled"] and elapsed_ms >= s["delayMs"] + stages["third"]["delayMs"]:
            s = stages["third"]
    return s["horizontal"], s["vertical"]
