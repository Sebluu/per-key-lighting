# SPDX-License-Identifier: GPL-2.0-or-later
import json
import os
import re
import tempfile
from pathlib import Path

from i18n import tr
from layout import KEYS
from motion import PATTERNS

BASE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
DATA = CONFIG / "cherry-glass"
GROUPS = {
    "movement": (tr("Bewegung"), "#4ed8c8"),
    "combat": (tr("Kampf"), "#fb747c"),
    "grapple": ("Grappling", "#c993ff"),
    "interact": (tr("Interaktion"), "#82aaff"),
    "mount": (tr("Reittier"), "#f7b76b"),
    "wheel": (tr("Auswahlrad"), "#f4dd76"),
    "food": (tr("Proviant"), "#a9dd7b"),
    "magic": (tr("Zeichen / Elemente"), "#f297cd"),
    "menu": (tr("Menü"), "#aab9cf"),
}
GROUP_ICONS = {
    "movement": "↗", "combat": "⚔", "grapple": "✊", "interact": "✋",
    "mount": "♞", "wheel": "◉", "food": "🍎", "magic": "✦", "menu": "≡",
}
SWATCHES = {
    "#ff0000": tr("Rot"), "#ff8000": tr("Orange"), "#ffff00": tr("Gelb"),
    "#80ff00": tr("Limette"), "#00ff00": tr("Grün"), "#00ff80": tr("Mint"),
    "#00ffff": tr("Türkis"), "#0080ff": tr("Azurblau"), "#0000ff": tr("Blau"),
    "#8000ff": tr("Violett"), "#ff00ff": tr("Magenta"), "#ff0080": tr("Pink"),
    "#ffffff": tr("Weiß"),
}
COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def color(value):
    require(isinstance(value, str) and COLOR.fullmatch(value), tr("Farbe als #RRGGBB angeben."))


def string(value, limit):
    require(isinstance(value, str) and len(value) <= limit and "\x00" not in value,
            tr("Ungültiger oder zu langer Text."))


def header(data, kind):
    require(isinstance(data, dict) and data.get("schema") == kind
            and type(data.get("version")) is int and data["version"] == 1,
            tr("Dateityp oder Schema-Version wird nicht unterstützt."))
    string(data.get("name"), 100)


def validate_icons(icons):
    require(isinstance(icons, dict) and icons.keys() <= GROUPS.keys(),
            tr("Ungültige Gruppensymbole."))
    for value in icons.values():
        string(value, 12)
        require(bool(value.strip()) and all(char.isprintable() or char == "\u200d" for char in value),
                tr("Bitte ein kurzes sichtbares Symbol eingeben."))


def profile(data):
    header(data, "cherry-glass.profile")
    layout = data.get("layout")
    require(layout in ("iso-de", "openrgb-leds"), tr("Unbekanntes Profil-Layout."))
    allowed_keys = KEYS.keys()
    if layout == "openrgb-leds":
        count = data.get("led_count")
        fingerprint = data.get("device_fingerprint")
        require(type(count) is int and 0 <= count <= 512 and isinstance(fingerprint, str)
                and re.fullmatch(r"[a-f0-9]{64}", fingerprint), tr("Ungültige Gerätekennung im Profil."))
        allowed_keys = {f"led-{i}" for i in range(count)}
    level = data.get("brightness")
    require(type(level) is int and 0 <= level <= 100, tr("Helligkeit außerhalb von 0–100."))
    mode = data.get("mode", "Custom")
    string(mode, 100)
    speed = data.get("mode_speed")
    require(speed is None or (type(speed) is int and 0 <= speed <= 100), tr("Ungültiges Effekttempo."))
    color(data.get("mode_color", "#ffffff"))
    palette = data.get("group_colors", {})
    require(isinstance(palette, dict) and palette.keys() <= GROUPS.keys(), tr("Ungültige Profilpalette."))
    for value in palette.values():
        color(value)
    validate_icons(data.get("group_icons", {}))
    keys = data.get("keys")
    require(isinstance(keys, dict) and keys.keys() <= allowed_keys, tr("Unbekannte Taste im Profil."))
    for item in keys.values():
        require(isinstance(item, dict), tr("Ungültiger Tasteneintrag."))
        group = item.get("group")
        require(isinstance(group, str) and (not group or group in GROUPS), tr("Unbekannte Farbgruppe."))
        string(item.get("action", ""), 500)
        level = item.get("level", 100)
        require(type(level) is int and 0 <= level <= 100, tr("Tastenhelligkeit außerhalb von 0–100."))
        if "color" in item:
            color(item["color"])
    string(data.get("notes", ""), 6000)
    sources = data.get("sources", [])
    require(isinstance(sources, list) and len(sources) <= 20, tr("Ungültige Quellenliste."))
    for source in sources:
        string(source, 1000)
    return data


def effect(data):
    header(data, "cherry-glass.effect")
    require(set(data) <= {"schema", "version", "name", "groups", "gradient", "icons", "motion"},
            tr("Unbekanntes Feld im Effektmanifest."))
    require(any(key in data for key in ("groups", "gradient", "icons", "motion")), tr("Der Effekt enthält keine Farben."))
    validate_icons(data.get("icons", {}))
    groups = data.get("groups", {})
    require(isinstance(groups, dict) and groups.keys() <= GROUPS.keys(),
            tr("Ungültige Effektpalette."))
    for value in groups.values():
        color(value)
    if "gradient" in data:
        gradient = data["gradient"]
        require(isinstance(gradient, dict) and set(gradient) == {"axis", "start", "end"}
                and gradient["axis"] in ("horizontal", "vertical"), tr("Ungültiger Farbverlauf."))
        color(gradient["start"])
        color(gradient["end"])
    if "motion" in data:
        validate_motion(data["motion"])
    return data


def validate_motion(pattern):
    require(isinstance(pattern, dict) and pattern.keys() <= {"kind", "colors", "speed", "density"}
            and pattern.get("kind") in PATTERNS, tr("Ungültiges Bewegungsmuster."))
    colors = pattern.get("colors")
    require(isinstance(colors, list) and 2 <= len(colors) <= 8, tr("Ein Muster braucht 2 bis 8 Farben."))
    for value in colors:
        color(value)
    speed = pattern.get("speed", 0.25)
    density = pattern.get("density", 3)
    require(type(speed) in (float, int) and 0.05 <= speed <= 0.5
            and type(density) is int and 1 <= density <= 8, tr("Ungültiges Bewegungsmuster."))
    return pattern


def gradient_color(gradient, key):
    position = KEYS[key]
    fraction = (position.x + position.width / 2) / 92 if gradient["axis"] == "horizontal" else position.row / 5
    start, end = [bytes.fromhex(gradient[edge][1:]) for edge in ("start", "end")]
    return "#" + "".join(f"{round(a + (b - a) * fraction):02x}" for a, b in zip(start, end))


def dim_color(value, lightness):
    channels = bytes.fromhex(value[1:])
    return "#" + "".join(f"{round(channel * lightness / 100):02x}" for channel in channels)


def render(data, manifest=None):
    manifest = manifest or {}
    palette = {**data.get("group_colors", {}), **manifest.get("groups", {})}
    gradient = manifest.get("gradient") if data.get("layout") == "iso-de" else None
    result = {}
    for key in KEYS if gradient else data["keys"]:
        entry = data["keys"].get(key, {})
        group = entry.get("group", "")
        if "color" in entry:
            result[key] = entry["color"]
        elif group:
            result[key] = palette.get(group, GROUPS.get(group, ("", "#000000"))[1])
        elif gradient:
            result[key] = gradient_color(gradient, key)
        else:
            result[key] = "#000000"
        result[key] = dim_color(result[key], entry.get("level", 100))
    return result


def read(path, validator):
    with path.open("rb") as stream:
        raw = stream.read(131073)
    require(len(raw) <= 131072, tr("JSON-Datei ist größer als 128 KiB."))
    return validator(json.loads(raw.decode("utf-8")))


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def save(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def new_profile():
    return dict(schema="cherry-glass.profile", version=1, name=tr("Eigenes Profil"),
                layout="iso-de", brightness=75, mode="Custom", keys={})
