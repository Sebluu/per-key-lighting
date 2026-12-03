# SPDX-License-Identifier: GPL-2.0-or-later
"""Small loopback-only OpenRGB SDK client (wire protocol version 3)."""
import fcntl
import os
import socket
import struct
from dataclasses import dataclass

from i18n import tr
from layout import led_mapping
from model import DATA, profile, render, save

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
        if high >= low:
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


def parse_device(index, payload):
    reader = Reader(payload)
    if reader.number() != len(payload):
        raise ValueError(tr("Ungültige Geräteantwort von OpenRGB."))
    device_type = reader.number()
    name, vendor, _, _, serial, location = [reader.string() for _ in range(6)]
    if device_type != 5 or name.casefold() not in TARGETS or vendor.casefold() != "cherry":
        return None
    count, active = reader.fields("Hi")
    modes = []
    for _ in range(count):
        start = reader.offset
        mode_name = reader.string()
        wire_name = payload[start:reader.offset]
        fields = reader.fields("12I")
        colors = tuple(reader.take(4) for _ in range(reader.number("H")))
        modes.append(Mode(mode_name, wire_name, fields, colors))
    if reader.number("H") != 1:
        raise ValueError(tr("Unerwartete Anzahl von CHERRY-LED-Zonen."))
    reader.string()
    zone_type, _, _, count = reader.fields("4I")
    if zone_type != 2:
        raise ValueError(tr("OpenRGB meldet keine CHERRY-Matrixzone."))
    matrix = Reader(reader.take(reader.number("H")))
    if matrix.fields("2I") != (6, 21):
        raise ValueError(tr("Unbekannte CHERRY-LED-Matrix."))
    mapping = led_mapping([matrix.fields("21I") for _ in range(6)], count,
                          mx_10_eu=name.casefold() == EU_TARGET)
    if reader.number("H") != count:
        raise ValueError(tr("LED-Anzahl stimmt nicht mit der Matrix überein."))
    for _ in range(count):
        reader.string()
        reader.number()
    if reader.number("H") != count:
        raise ValueError(tr("OpenRGB meldet keine vollständige Farbpalette."))
    colors = [reader.take(4) for _ in range(count)]
    if not any(mode.name == "Custom" and mode.fields[11] == 1 for mode in modes):
        raise ValueError(tr("OpenRGB meldet keinen kompatiblen Einzeltastenmodus."))
    return Device(index, name, serial, location, active, modes, mapping, colors)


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

    def device(self):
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
        if len(devices) != 1:
            raise ValueError(tr("Genau eine CHERRY MX 10.0N RGB muss in OpenRGB sichtbar sein."))
        return devices[0]


def run(action=None, expected=None):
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
            device = client.device()
            if action is not None:
                if identity(device) != expected:
                    raise ValueError(tr("Die Tastatur hat sich geändert. Bitte erneut erkennen."))
                apply(client, device, profile(action))
            return device


def identity(device):
    return device.name, device.serial, device.location


def apply(client, device, data):
    try:
        index, mode = next((i, m) for i, m in enumerate(device.modes)
                           if m.name == data.get("mode", "Custom"))
    except StopIteration as exc:
        raise ValueError(tr("Dieser Modus ist auf der Tastatur nicht verfügbar.")) from exc
    mode_packet = mode.packet(index, data["brightness"], data.get("mode_color", "#ffffff"))
    frame = None
    if mode.name == "Custom":
        colors = render(data)
        frame = device.colors.copy()
        for key, led in device.mapping.items():
            frame[led] = rgb(colors.get(key, "#000000"))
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
    if high >= low and actual_mode.fields[9] != round(low + (high - low) * data["brightness"] / 100):
        raise ValueError(tr("OpenRGB meldet eine abweichende Helligkeit. Beleuchtung am Gerät prüfen."))
    if mode.name != "Custom" and mode.fields[11] == 2 and mode.colors:
        if not actual_mode.colors or actual_mode.colors[0][:3] != rgb(data.get("mode_color", "#ffffff"))[:3]:
            raise ValueError(tr("OpenRGB meldet eine abweichende Effektfarbe. Beleuchtung am Gerät prüfen."))
    if frame is not None and [c[:3] for c in result.colors] != [c[:3] for c in frame]:
        raise ValueError(tr("OpenRGB bestätigt die Farben nicht vollständig. Tastatur prüfen."))
