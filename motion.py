# SPDX-License-Identifier: GPL-2.0-or-later
"""Declarative, smoothly animated RGB palettes."""
import math
import re

from i18n import tr

PRESETS = (
    ("Regenbogen", ("spectrum", "rainbow", "colorcycle", "colourcycle", "spectrumcycling")),
    ("Welle", ("wave", "rainbowwave", "colorwave", "colourwave")),
    ("Atmen", ("breathing", "breathe", "breath", "pulse")),
    ("Wirbel", ("vortex", "spiral")),
    ("Radial", ("radiation", "radar")),
    ("Reaktiv", ("singlekey", "reactive", "keypress", "ripple", "ripples")),
    ("Dauerlicht", ("static", "solid", "solidcolor", "fixed")),
)

PATTERNS = ("mirror", "rings", "kaleidoscope")


def names_by_alias(modes):
    return {re.sub(r"[^a-z0-9]", "", mode.lower()): mode for mode in modes if mode != "Custom"}


def effect_modes(modes):
    available = names_by_alias(modes)
    result = {}
    for title, aliases in PRESETS:
        for alias in aliases:
            if alias in available:
                result[available[alias]] = tr(title)
                break
    return result


def pattern_device_mode(pattern, modes):
    aliases = {
        "mirror": ("wave", "rainbowwave", "colorwave", "colourwave"),
        "rings": ("radiation", "radar", "ripple", "ripples"),
        "kaleidoscope": ("vortex", "spiral", "spectrum", "rainbow"),
    }
    available = names_by_alias(modes)
    return next((available[alias] for alias in aliases.get(pattern["kind"], ()) if alias in available), None)


def pattern_frame(pattern, points, seconds, brightness):
    colors = [tuple(bytes.fromhex(value[1:])) for value in pattern["colors"]]
    travel = seconds * pattern.get("speed", 0.25)
    density = pattern.get("density", 3)
    scale = brightness / 100
    kind = pattern["kind"]

    def sample(x, y):
        dx, dy = abs(x - 0.5) * 2, abs(y - 0.5) * 2
        if kind == "mirror":
            distance = dx
        elif kind == "rings":
            distance = math.hypot(dx, dy) / math.sqrt(2)
        else:
            distance = (dx + dy) / 2 + math.sin(2 * math.pi * abs(dx - dy)) * 0.12
        cycle = (distance * density - travel) % 1
        position = cycle * len(colors)
        index = int(position)
        mix = position - index
        start, end = colors[index], colors[(index + 1) % len(colors)]
        return tuple(round((a + (b - a) * mix) * scale) for a, b in zip(start, end))

    return [sample(x, y) for x, y in points]


def grid_points(count, columns=8):
    rows = (count + columns - 1) // columns
    return [((i % columns + 0.5) / columns, (i // columns + 0.5) / rows)
            for i in range(count)]
