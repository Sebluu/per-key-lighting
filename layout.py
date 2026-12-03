# SPDX-License-Identifier: GPL-2.0-or-later
"""ISO-DE key positions and CHERRY matrix coordinates."""
from dataclasses import dataclass

from i18n import tr


@dataclass(frozen=True)
class Key:
    label: str
    row: int
    column: int
    x: int
    width: int
    height: int = 4


KEYS = {}


def row(y, labels, widths=None, *, x=0, column=0):
    for index, label in enumerate(labels.split()):
        width = widths[index] if widths else 4
        KEYS[label] = Key(label, y, column + index, x, width)
        x += width


row(0, "Esc")
for x, column, keys in [(7, 2, "F1 F2 F3 F4"), (25, 6, "F5 F6 F7 F8"),
                        (43, 10, "F9 F10 F11 F12")]:
    row(0, keys, x=x, column=column)
row(0, "Druck Rollen Pause", x=62, column=14)
row(1, "^ 1 2 3 4 5 6 7 8 9 0 ß ´ ⌫", [4]*13 + [8])
row(2, "Tab Q W E R T Z U I O P Ü +", [6] + [4]*12)
row(3, "Fest A S D F G H J K L Ö Ä #", [7] + [4]*12)
KEYS["Enter"] = Key("Enter", 2, 13, 55, 5, 8)
row(4, "Shift < Y X C V B N M , . -", [5] + [4]*11)
KEYS["ShiftR"] = Key("Shift rechts", 4, 13, 49, 11)
for label, column, x, width in [
    ("Strg", 0, 0, 5), ("Super", 1, 5, 5), ("Alt", 2, 10, 5),
    ("Leertaste", 6, 15, 25), ("AltGr", 10, 40, 5), ("Fn", 11, 45, 5),
    ("Menü", 12, 50, 5), ("StrgR", 13, 55, 5),
]:
    KEYS[label] = Key(label, 5, column, x, width)
row(1, "Einfg Pos1 Bild↑", x=62, column=14)
row(2, "Entf Ende Bild↓", x=62, column=14)
row(4, "↑", x=66, column=15)
row(5, "← ↓ →", x=62, column=14)
row(1, "Num Num/ Num* Num-", x=76, column=17)
row(2, "Num7 Num8 Num9", x=76, column=17)
row(3, "Num4 Num5 Num6", x=76, column=17)
row(4, "Num1 Num2 Num3", x=76, column=17)
KEYS["Num+"] = Key("+", 2, 20, 88, 4, 8)
KEYS["NumEnter"] = Key("Enter", 4, 20, 88, 4, 8)
KEYS["Num0"] = Key("0", 5, 17, 76, 8)
KEYS["Num,"] = Key(",", 5, 19, 84, 4)


def led_mapping(matrix, count, *, mx_10_eu=False):
    if len(matrix) != 6 or any(len(line) != 21 for line in matrix) or count != 126:
        raise ValueError(tr("Unbekannte CHERRY-LED-Matrix."))
    mapping = {}
    for name, key in KEYS.items():
        cell = (key.row, key.column)
        # On the MX 10.0N EU, the function/navigation LEDs follow one
        # matrix column later than the generic CHERRY matrix visualization.
        if mx_10_eu and key.row == 0 and key.column >= 2:
            cell = (0, key.column + 1)
        # OpenRGB anchors the tall numpad keys at their lower cells.
        if name == "Num+":
            cell = (3, 20)
        elif name == "NumEnter":
            cell = (5, 20)
        index = matrix[cell[0]][cell[1]]
        if index < 0 or index >= count or index in mapping.values():
            raise ValueError(tr("Unbekannter oder doppelter LED-Index für {name}.").format(name=name))
        mapping[name] = index
    return mapping
