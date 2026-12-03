# SPDX-License-Identifier: GPL-2.0-or-later
"""Small loopback-only OpenRGB SDK client (wire protocol version 3)."""
import fcntl
import hashlib
import os
import json
import socket
import struct
from dataclasses import dataclass

from i18n import tr
from layout import led_mapping
from model import DATA, dim_color, profile, render, save

HEADER = struct.Struct("<4sIII")
VERSION = 3
EU_TARGET = "cherry keyboard mx board 10.0n fl rgb (eu)"
TARGETS = {
    EU_TARGET,
    "cherry keyboard mx board 10.0n fl rgb (us)",
}


class Reader:
    def __init__(self, data):
        self.data = data
        self.offset = 0

    def take(self, length):
        end = self.offset + length
        if end > len(self.data):
            raise ValueError(tr("Unvollständige OpenRGB-Antwort."))
        part = self.data[self.offset:end]
        self.offset = end
        return part

    def fields(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))

    def number(self, fmt="I"):
        return self.fields(fmt)[0]

    def string(self):
        raw = self.take(self.number("H"))
        return raw.rstrip(b"\0").decode("utf-8", errors="replace")


@dataclass
class Mode:
    name: str
    wire_name: bytes
    fields: tuple
    colors: tuple

    def packet(self, index, brightness, color):
        fields = list(self.fields)
        low, high = fields[4:6]
        if fields[1] & (1 << 4) and high >= low:
            fields[9] = round(low + (high - low) * brightness / 100)
        colors = self.colors
        if self.name != "Custom" and fields[11] == 2 and colors:
            colors = (rgb(color), *colors[1:])
        payload = struct.pack("<I", index) + self.wire_name
        payload += struct.pack("<12IH", *fields, len(colors)) + b"".join(colors)
        return struct.pack("<I", len(payload) + 4) + payload


@dataclass
class Device:
    index: int
    name: str
    serial: str
    location: str
    active: int
    modes: list
    mapping: dict
    colors: list
    led_names: tuple = ()
    fingerprint: str = ""

    @property
    def layout(self):
        return "openrgb-leds" if self.fingerprint else "iso-de"

    def profile_modes(self):
        if not self.fingerprint:
            return {mode.name: (index, mode) for index, mode in enumerate(self.modes)}
        supported = {}
        for index, mode in enumerate(self.modes):
            color_mode = mode.fields[11]
            if color_mode == 1 and self.mapping:
                if "Custom" not in supported or mode.name.casefold() == "direct":
                    supported["Custom"] = (index, mode)
            elif color_mode in (0, 2, 3) and mode.name != "Custom":
                supported.setdefault(mode.name, (index, mode))
        return supported

    def matches_profile(self, data):
        return (data.get("layout") == self.layout
                and (not self.fingerprint or (data.get("device_fingerprint") == self.fingerprint
                     and data.get("led_count") == len(self.led_names))))


def parse_device(index, payload):
    reader = Reader(payload)
    if reader.number() != len(payload):
        raise ValueError(tr("Ungültige Geräteantwort von OpenRGB."))
    device_type = reader.number()
    name, vendor, _, _, serial, location = [reader.string() for _ in range(6)]
    if device_type != 5:
        return None
    known_cherry = name.casefold() in TARGETS and vendor.casefold() == "cherry"
    count, active = reader.fields("Hi")
    modes = []
    for _ in range(count):
        start = reader.offset
        mode_name = reader.string()
        wire_name = payload[start:reader.offset]
        fields = reader.fields("12I")
        colors = tuple(reader.take(4) for _ in range(reader.number("H")))
        modes.append(Mode(mode_name, wire_name, fields, colors))
    zones = []
    for _ in range(reader.number("H")):
        zone_name = reader.string()
        zone_type, _, _, zone_count = reader.fields("4I")
        zone_matrix = reader.take(reader.number("H"))
        zones.append((zone_name, zone_type, zone_count, zone_matrix))
    count = reader.number("H")
    if count > 512:
        return None
    led_names = []
    for _ in range(count):
        led_names.append(reader.string())
        reader.number()
    if reader.number("H") != count:
        raise ValueError(tr("OpenRGB meldet keine vollständige Farbpalette."))
    colors = [reader.take(4) for _ in range(count)]
    if known_cherry:
        if len(zones) != 1:
            raise ValueError(tr("Unerwartete Anzahl von CHERRY-LED-Zonen."))
        _, zone_type, zone_count, zone_matrix = zones[0]
        if zone_type != 2 or zone_count != count:
            raise ValueError(tr("OpenRGB meldet keine CHERRY-Matrixzone."))
        matrix = Reader(zone_matrix)
        if matrix.fields("2I") != (6, 21):
            raise ValueError(tr("Unbekannte CHERRY-LED-Matrix."))
        mapping = led_mapping([matrix.fields("21I") for _ in range(6)], count,
                              mx_10_eu=name.casefold() == EU_TARGET)
        if not any(mode.name == "Custom" and mode.fields[11] == 1 for mode in modes):
            raise ValueError(tr("OpenRGB meldet keinen kompatiblen Einzeltastenmodus."))
        return Device(index, name, serial, location, active, modes, mapping, colors)
    description = json.dumps([vendor, name, led_names, [(z[0], z[1], z[2]) for z in zones]])
    fingerprint = hashlib.sha256(description.encode()).hexdigest()
    mapping = {f"led-{i}": i for i in range(count)}
    device = Device(index, name, serial, location, active, modes, mapping, colors, tuple(led_names), fingerprint)
    return device if device.profile_modes() else None


def rgb(value):
    return bytes.fromhex(value[1:]) + b"\0"


class Client:
    def __init__(self, connection):
        self.connection = connection

    def send(self, packet, device=0, payload=b""):
        self.connection.sendall(HEADER.pack(b"ORGB", device, packet, len(payload)) + payload)

    def receive_exactly(self, count):
        data = bytearray()
        while len(data) < count:
            part = self.connection.recv(count - len(data))
            if not part:
                raise ConnectionError(tr("OpenRGB hat die Verbindung beendet."))
            data.extend(part)
        return bytes(data)

    def request(self, packet, device=0, payload=b""):
        self.send(packet, device, payload)
        for _ in range(32):
            magic, index, kind, size = HEADER.unpack(self.receive_exactly(HEADER.size))
            if magic != b"ORGB" or size > 1_048_576:
                raise ValueError(tr("Ungültiges OpenRGB-Paket."))
            data = self.receive_exactly(size)
            if kind == packet and index == device:
                return data
            if kind == 100:
                raise ValueError(tr("Geräteliste hat sich geändert. Bitte erneut erkennen."))
        raise ValueError(tr("Keine passende OpenRGB-Antwort."))

    def keyboards(self):
        version, = struct.unpack("<I", self.request(40, payload=struct.pack("<I", VERSION)))
        if version < VERSION:
            raise ValueError(tr("OpenRGB SDK 3 oder neuer wird benötigt."))
        self.send(50, payload=b"Per-Key Lighting\0")
        count, = struct.unpack("<I", self.request(0))
        if count > 128:
            raise ValueError(tr("OpenRGB meldet zu viele Geräte."))
        devices = []
        for index in range(count):
            device = parse_device(index, self.request(1, index, struct.pack("<I", VERSION)))
            if device:
                devices.append(device)
        if not devices:
            raise ValueError(tr("OpenRGB meldet keine Tastatur mit unterstütztem Beleuchtungsmodus."))
        return devices

    def device(self, expected=None):
        devices = self.keyboards()
        if expected is not None:
            devices = [device for device in devices if identity(device) == expected]
        if len(devices) != 1:
            raise ValueError(tr("Die Tastatur hat sich geändert. Bitte erneut erkennen."))
        return devices[0]


def detect():
    return run(all_keyboards=True)


def run(action=None, expected=None, *, all_keyboards=False):
    if os.geteuid() == 0:
        raise PermissionError(tr("Per-Key Lighting benötigt ein normales Benutzerkonto."))
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / "hardware.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(tr("Eine andere Beleuchtungsübertragung läuft bereits.")) from exc
        with socket.create_connection(("127.0.0.1", 6742), timeout=2) as connection:
            client = Client(connection)
            if all_keyboards:
                return client.keyboards()
            device = client.device(expected)
            if action is not None:
                if identity(device) != expected:
                    raise ValueError(tr("Die Tastatur hat sich geändert. Bitte erneut erkennen."))
                apply(client, device, profile(action))
            return device


def identity(device):
    return device.name, device.serial, device.location, device.fingerprint


def apply(client, device, data):
    if not device.matches_profile(data):
        raise ValueError(tr("Dieses Profil gehört zu einer anderen Tastatur."))
    try:
        index, mode = device.profile_modes()[data.get("mode", "Custom")]
    except KeyError as exc:
        raise ValueError(tr("Dieser Modus ist auf der Tastatur nicht verfügbar.")) from exc
    mode_packet = mode.packet(index, data["brightness"], data.get("mode_color", "#ffffff"))
    frame = None
    if mode.fields[11] == 1:
        colors = render(data)
        frame = device.colors.copy()
        for key, led in device.mapping.items():
            value = colors.get(key)
            if value is None and device.fingerprint:
                continue
            value = value or "#000000"
            if device.fingerprint and not mode.fields[1] & (1 << 4):
                value = dim_color(value, data["brightness"])
            frame[led] = rgb(value)
    # SDK colors are a server snapshot, not firmware readback.
    save(DATA / "last-openrgb-snapshot.json", {
        "version": 1, "device": device.name, "active_mode_index": device.active,
        "sdk_colors": [color[:3].hex() for color in device.colors],
    })
    client.send(1101, device.index, mode_packet)
    if frame is not None:
        payload = struct.pack("<IH", 6 + 4 * len(frame), len(frame)) + b"".join(frame)
        client.send(1050, device.index, payload)
    result = parse_device(device.index, client.request(1, device.index, struct.pack("<I", VERSION)))
    if result is None or identity(result) != identity(device) or result.active != index:
        raise ValueError(tr("OpenRGB bestätigt den Modus nicht. Beleuchtung am Gerät prüfen."))
    actual_mode = result.modes[index]
    low, high = mode.fields[4:6]
    if mode.fields[1] & (1 << 4) and high >= low and actual_mode.fields[9] != round(low + (high - low) * data["brightness"] / 100):
        raise ValueError(tr("OpenRGB meldet eine abweichende Helligkeit. Beleuchtung am Gerät prüfen."))
    if mode.name != "Custom" and mode.fields[11] == 2 and mode.colors:
        if not actual_mode.colors or actual_mode.colors[0][:3] != rgb(data.get("mode_color", "#ffffff"))[:3]:
            raise ValueError(tr("OpenRGB meldet eine abweichende Effektfarbe. Beleuchtung am Gerät prüfen."))
    if frame is not None and [c[:3] for c in result.colors] != [c[:3] for c in frame]:
        raise ValueError(tr("OpenRGB bestätigt die Farben nicht vollständig. Tastatur prüfen."))
