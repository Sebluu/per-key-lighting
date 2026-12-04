# SPDX-License-Identifier: GPL-2.0-or-later
import copy
from contextlib import nullcontext
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openrgb
from motion import effect_modes, pattern_device_mode, pattern_frame
from layout import KEYS, led_mapping
from model import BASE, effect, profile, read, render, save

# OpenRGB CHERRY driver matrix. A missing cell is 0xffffffff.
MISSING = {(0, 1), (2, 20), (3, 14), (3, 15), (3, 16), (4, 12), (4, 14),
           (4, 16), (4, 20), (5, 3), (5, 4), (5, 5), (5, 7), (5, 8), (5, 9), (5, 18)}
MATRIX = [
    [0xffffffff if (row, col) in MISSING else
     {(3, 20): 122, (5, 17): 113, (5, 20): 124}.get((row, col), col * 6 + row)
     for col in range(21)]
    for row in range(6)
]


def string(text):
    value = text.encode("ascii") + b"\0"
    return struct.pack("<H", len(value)) + value


def mode(name, color_mode, brightness=4):
    colors = b"\x00" * 4 if color_mode == 2 else b""
    return string(name) + struct.pack("<12IH", 8, 48, 0, 4, 0, 4, 0, 1, 2, brightness,
                                     0, color_mode, len(colors) // 4) + colors


def controller(name="Cherry Keyboard MX BOARD 10.0N FL RGB (EU)", active=1, colors=None, modes=None):
    data = struct.pack("<I", 2 if name == "Other keyboard" else 5)
    data += b"".join(map(string, [name, "Cherry", "Keyboard", "", "Serial", "HID: /dev/hidraw1"]))
    data += struct.pack("<Hi", 2, active) + b"".join(modes or [mode("Custom", 1), mode("Wave", 2)])
    matrix = struct.pack("<II126I", 6, 21, *(item for row in MATRIX for item in row))
    data += struct.pack("<H", 1) + string("Keyboard")
    data += struct.pack("<4IH", 2, 126, 126, 126, len(matrix)) + matrix
    data += struct.pack("<H", 126)
    data += b"".join(string(f"Keyboard LED {i}") + bytes(4) for i in range(126))
    data += struct.pack("<H", 126) + (colors if colors is not None else bytes(504))
    return struct.pack("<I", len(data) + 4) + data


def packet(kind, data, index=0):
    return openrgb.HEADER.pack(b"ORGB", index, kind, len(data)) + data


class FakeConnection:
    def __init__(self, keyboard_name="Cherry Keyboard MX BOARD 10.0N FL RGB (EU)"):
        self.pending = bytearray()
        self.writes = []
        self.active = 1
        self.colors = None
        self.modes = [mode("Custom", 1), mode("Wave", 2)]
        self.keyboard_name = keyboard_name

    def recv(self, count):
        count = min(count, 7)
        data = bytes(self.pending[:count])
        del self.pending[:count]
        return data

    def sendall(self, data):
        magic, index, kind, size = openrgb.HEADER.unpack_from(data)
        assert magic == b"ORGB" and len(data) == 16 + size
        payload = data[16:]
        self.writes.append((index, kind, payload))
        if kind == 40:
            assert payload == struct.pack("<I", 3)
            self.pending += packet(kind, struct.pack("<I", 6))
        elif kind == 0:
            self.pending += packet(kind, struct.pack("<I", 2))
        elif kind == 1:
            name = "Other keyboard" if index == 0 else self.keyboard_name
            self.pending += packet(kind, controller(name, self.active, self.colors, self.modes), index)
        elif kind == 1101:
            assert index == 1 and struct.unpack_from("<I", payload)[0] == len(payload)
            self.active = struct.unpack_from("<I", payload, 4)[0]
            self.modes[self.active] = payload[8:]
        elif kind == 1050:
            assert index == 1 and struct.unpack_from("<IH", payload) == (510, 126)
            self.colors = payload[6:]


class ProjectTests(unittest.TestCase):
    def test_matrix_has_iso_keys_and_known_coordinates(self):
        mapping = led_mapping(MATRIX, 126)
        self.assertEqual(len(KEYS), 105)
        self.assertEqual(len(set(mapping.values())), 105)
        self.assertEqual({key: mapping[key] for key in ("W", "A", "S", "D", "Z", "Y", "<", "NumEnter")},
                         {"W": 14, "A": 9, "S": 15, "D": 21, "Z": 38, "Y": 16, "<": 10, "NumEnter": 124})
        with self.assertRaises(ValueError):
            led_mapping(MATRIX, 125)

    def test_eu_function_row_is_offset_without_moving_other_keys(self):
        generic = led_mapping(MATRIX, 126)
        eu = led_mapping(MATRIX, 126, mx_10_eu=True)
        for key in ("Esc", "W", "^", "NumEnter"):
            self.assertEqual(eu[key], generic[key])
        self.assertEqual([eu[f"F{i}"] for i in range(1, 13)], list(range(18, 85, 6)))
        self.assertEqual([eu[k] for k in ("Druck", "Rollen", "Pause")], [90, 96, 102])

    def test_game_profiles(self):
        witcher = read(BASE / "profiles" / "witcher3.json", profile)
        crimson = read(BASE / "profiles" / "crimson-desert.json", profile)
        for data in (witcher, crimson):
            keys = data["keys"]
            for key in ("W", "A", "S", "D", "Alt"):
                self.assertEqual(keys[key]["group"], "movement")
            self.assertTrue({"1", "2", "3", "4", "Q", "E"} <= keys.keys())
            self.assertNotIn("F4", keys)
        self.assertEqual(crimson["keys"]["F"]["group"], "grapple")
        self.assertEqual(crimson["keys"]["F3"]["group"], "food")
        self.assertEqual(witcher["keys"]["X"]["group"], "mount")

    def test_profile_and_manifest_accept_safe_group_icons(self):
        data = read(BASE / "profiles" / "crimson-desert.json", profile)
        data["group_icons"] = {"food": "★"}
        self.assertEqual(profile(data)["group_icons"]["food"], "★")
        data["group_icons"]["food"] = "\n"
        with self.assertRaises(ValueError):
            profile(data)
        manifest = {"schema": "cherry-glass.effect", "version": 1, "name": "Icons",
                    "icons": {"grapple": "✊"}}
        self.assertEqual(effect(manifest)["icons"]["grapple"], "✊")

    def test_key_brightness_preserves_channel_ratios(self):
        data = read(BASE / "profiles" / "crimson-desert.json", profile)
        data["keys"]["Tab"].update(color="#0080ff", level=50)
        self.assertEqual(render(profile(data))["Tab"], "#004080")
        data["keys"]["Tab"]["level"] = 0
        self.assertEqual(render(profile(data))["Tab"], "#000000")
        data["keys"]["Tab"]["level"] = 101
        with self.assertRaises(ValueError):
            profile(data)

    def test_json_round_trip_and_bad_input(self):
        data = read(BASE / "profiles" / "witcher3.json", profile)
        with tempfile.TemporaryDirectory() as working:
            path = Path(working) / "p.json"
            save(path, data)
            self.assertEqual(data, read(path, profile))
            invalid = copy.deepcopy(data)
            invalid["keys"]["Q"]["color"] = "red; background: url(x)"
            with self.assertRaises(ValueError):
                profile(invalid)
        palette = read(BASE / "effects" / "winter.json", effect)
        self.assertEqual(render(data, palette)["W"], "#7decfa")
        self.assertNotEqual(render(data, palette)["Esc"], "#000000")
        with self.assertRaises(ValueError):
            effect(dict(palette, command="no"))

    def test_sdk_detects_without_writes_and_applies_one_frame(self):
        connection = FakeConnection()
        client = openrgb.Client(connection)
        device = client.device()
        self.assertEqual(device.index, 1)
        self.assertEqual([kind for _, kind, _ in connection.writes], [40, 50, 0, 1, 1])
        data = read(BASE / "profiles" / "witcher3.json", profile)
        with tempfile.TemporaryDirectory() as working, patch.object(openrgb, "DATA", Path(working)):
            openrgb.apply(client, device, data)
            self.assertTrue((Path(working) / "last-openrgb-snapshot.json").exists())
            self.assertEqual([kind for _, kind, _ in connection.writes[-3:]], [1101, 1050, 1])
            self.assertEqual(connection.colors[14 * 4:15 * 4], bytes.fromhex("00dfff00"))
            device = client.device()
            connection.writes.clear()
            data["mode"] = "Wave"
            data["mode_color"] = "#224466"
            openrgb.apply(client, device, data)
            self.assertEqual([kind for _, kind, _ in connection.writes], [1101, 1])
            self.assertTrue(connection.writes[0][2].endswith(bytes.fromhex("22446600")))

    def test_crimson_f3_is_sent_as_white_in_its_own_matrix_cell(self):
        connection = FakeConnection()
        client = openrgb.Client(connection)
        device = client.device()
        data = read(BASE / "profiles" / "crimson-desert.json", profile)
        with tempfile.TemporaryDirectory() as working, patch.object(openrgb, "DATA", Path(working)):
            openrgb.apply(client, device, data)
        self.assertEqual(device.mapping["F3"], 30)
        self.assertEqual(connection.colors[30 * 4:31 * 4], bytes.fromhex("ffffff00"))
        self.assertEqual(connection.colors[24 * 4:25 * 4], bytes.fromhex("ffd50000"))
        self.assertEqual(connection.colors[36 * 4:37 * 4], bytes(4))

    def test_generic_keyboard_uses_device_bound_raw_led_ids(self):
        device = openrgb.parse_device(3, controller("Mock keyboard"))
        self.assertEqual(device.layout, "openrgb-leds")
        self.assertEqual(device.mapping["led-24"], 24)
        self.assertEqual(device.led_names[24], "Keyboard LED 24")
        classic = read(BASE / "profiles" / "crimson-desert.json", profile)
        self.assertFalse(device.matches_profile(classic))
        generic = dict(classic, layout="openrgb-leds", device_fingerprint=device.fingerprint,
                       led_count=len(device.led_names), keys={"led-24": {"group": "", "color": "#12abff"}})
        self.assertTrue(device.matches_profile(profile(generic)))
        self.assertEqual(render(generic)["led-24"], "#12abff")
        generic["keys"]["W"] = {"group": "movement"}
        with self.assertRaises(ValueError):
            profile(generic)

    def test_generic_sdk_write_preserves_unedited_leds(self):
        connection = FakeConnection("Mock keyboard")
        connection.colors = bytes.fromhex("11223300") * 126
        client = openrgb.Client(connection)
        device = client.device()
        data = read(BASE / "profiles" / "crimson-desert.json", profile)
        data.update(layout="openrgb-leds", device_fingerprint=device.fingerprint,
                    led_count=len(device.led_names), keys={"led-24": {"group": "", "color": "#12abff"}})
        with tempfile.TemporaryDirectory() as working, patch.object(openrgb, "DATA", Path(working)):
            openrgb.apply(client, device, profile(data))
        self.assertEqual(connection.colors[24 * 4:25 * 4], bytes.fromhex("12abff00"))
        self.assertEqual(connection.colors[25 * 4:26 * 4], bytes.fromhex("11223300"))
        data["device_fingerprint"] = "0" * 64
        before = len(connection.writes)
        with self.assertRaises(ValueError):
            openrgb.apply(client, device, data)
        self.assertEqual(len(connection.writes), before)

    def test_effect_aliases_and_reversed_driver_speed(self):
        presets = effect_modes(["Custom", "Spectrum", "Breathing", "Rainbow Wave"])
        self.assertEqual(list(presets), ["Spectrum", "Rainbow Wave", "Breathing"])
        driver = openrgb.Mode("Wave", string("Wave"), (0, 1, 4, 0, 0, 4, 0, 1, 2, 4, 0, 2), ())
        self.assertEqual([driver.speed_value(level) for level in (0, 50, 100)], [4, 2, 0])
        packet = driver.packet(1, 100, "#ffffff", 100)
        fields = struct.unpack_from("<12I", packet, 8 + len(driver.wire_name))
        self.assertEqual(fields[8], 0)

    def test_motion_fallback_uses_only_advertised_related_modes(self):
        modes = ["Custom", "Wave", "Radiation", "Vortex", "Spectrum"]
        self.assertEqual(pattern_device_mode({"kind": "rings"}, modes), "Radiation")
        self.assertEqual(pattern_device_mode({"kind": "mirror"}, modes), "Wave")
        self.assertEqual(pattern_device_mode({"kind": "kaleidoscope"}, modes), "Vortex")
        self.assertIsNone(pattern_device_mode({"kind": "rings"}, ["Custom", "Static"]))

    def test_motion_is_symmetric_animated_and_validated(self):
        points = [(.15, .3), (.85, .3), (.15, .7), (.85, .7)]
        for path in (BASE / "effects" / "motion").glob("*.json"):
            manifest = read(path, effect)
            pattern = manifest["motion"]
            first = pattern_frame(pattern, points, 0, 100)
            self.assertEqual(len(set(first)), 1)
            self.assertNotEqual(first, pattern_frame(pattern, points, 1, 100))
            self.assertEqual(pattern_frame(pattern, points, 0, 0), [(0, 0, 0)] * 4)
            pattern["speed"] = 100
            with self.assertRaises(ValueError):
                effect(manifest)

    def test_motion_requires_direct_and_rejects_autosave(self):
        device = openrgb.parse_device(1, controller("Mock keyboard"))
        self.assertIsNone(device.animation_mode())
        direct = list(device.modes[0].fields)
        device.modes[0] = openrgb.Mode("Direct", string("Direct"), tuple(direct), ())
        self.assertEqual(device.animation_mode()[0], 0)
        direct[1] |= 1 << 9
        device.modes[0].fields = tuple(direct)
        self.assertIsNone(device.animation_mode())

    def test_streaming_changes_frames_and_stops_without_saving(self):
        class TwoFrames:
            frames = 0

            def is_set(self):
                return self.frames == 2

            def wait(self, _delay):
                self.frames += 1

        connection = FakeConnection("Mock keyboard")
        connection.modes[0] = mode("Direct", 1)
        client = openrgb.Client(connection)
        device = client.device()
        pattern = read(BASE / "effects" / "motion" / "prism-rings.json", effect)["motion"]
        with patch.object(openrgb, "session", return_value=nullcontext(client)), \
                patch.object(openrgb.time, "monotonic", side_effect=[0, 0, 1]):
            openrgb.play_motion(openrgb.identity(device), pattern, 100, TwoFrames())
        writes = [(kind, payload) for _, kind, payload in connection.writes if kind >= 1000]
        self.assertEqual([kind for kind, _ in writes], [1101, 1050, 1050])
        self.assertNotEqual(writes[1][1], writes[2][1])

    def test_rejects_malformed_controller(self):
        with self.assertRaises(ValueError):
            openrgb.parse_device(0, controller()[:-2])


if __name__ == "__main__":
    unittest.main()
