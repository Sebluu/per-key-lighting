# SPDX-License-Identifier: GPL-2.0-or-later
"""Run inside an isolated graphical session, without opening an SDK connection."""
import sys
from types import SimpleNamespace
from test_project import controller
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
from gi.repository import Gio, GLib, Gtk

if not Gtk.init_check():
    raise SystemExit("GTK display unavailable")

application = app.App(application_id=app.APP_ID + ".Smoke", flags=Gio.ApplicationFlags.NON_UNIQUE)
failures = []


def check():
    try:
        window = application.get_active_window()
        assert len(window.key_buttons) == 105
        assert window.data["name"] == "The Witcher 3: Wild Hunt"
        assert not window.apply_button.get_sensitive()
        window.key_buttons["W"].emit("clicked")
        assert window.action_text.get_text() == ("Bewegen" if app.GERMAN else "Move")
        window.key_buttons["Tab"].emit("clicked")
        window.key_color.set_active_id("#0080ff")
        window.key_level.set_value(50)
        edited = window.snapshot()
        assert edited["keys"]["Tab"]["color"] == "#0080ff"
        assert edited["keys"]["Tab"]["level"] == 50
        assert app.render(edited)["Tab"] == "#004080"
        window.level.set_value(31)
        assert window.snapshot()["brightness"] == 31
        window.profile_list.set_active_id("builtin:crimson-desert")
        window.key_buttons["F"].emit("clicked")
        assert ("Grappling" if app.GERMAN else "grapple") in window.action_text.get_text()
        window.action_text.set_text("Eigene Aktion")
        assert window.snapshot()["keys"]["F"]["action"] == "Eigene Aktion"
        window.icon_response(None, "save", "grapple", Gtk.Entry(text="★"))
        assert window.snapshot()["group_icons"]["grapple"] == "★"
        window.live_active = True
        window.device = SimpleNamespace(matches_profile=lambda data: True, profile_modes=lambda: {}, animation_mode=lambda: None)
        window.live_last = window.frame_signature(window.snapshot())
        writes = []
        window.hardware = writes.append
        window.send_live()
        assert not writes
        window.key_color.set_active_id("#ff0000")
        window.stop_live_timer()
        window.send_live()
        assert writes[0]["keys"]["F"]["color"] == "#ff0000"

        # Switching profiles requests a write even when preview colors match
        # the previous frame signature, such as switching between two copies.
        window.live_last = window.frame_signature(window.profiles["builtin:witcher3"])
        window.profile_list.set_active_id("builtin:witcher3")
        assert window.live_profile_pending and window.live_timer is not None
        window.stop_live_timer()
        window.busy = True
        window.send_live()
        assert len(writes) == 1 and window.live_profile_pending
        window.busy = False
        window.send_live()
        assert len(writes) == 2 and writes[-1]["name"] == "The Witcher 3: Wild Hunt"
        assert not window.live_profile_pending
        window.live_active = False
        mock = app.openrgb.parse_device(1, controller("Mock keyboard"))
        window.select_device(mock)
        assert window.data["layout"] == "openrgb-leds" and len(window.key_buttons) == 126
        assert window.apply_button.get_sensitive()
        window.key_buttons["led-24"].emit("clicked")
        window.key_color.set_active_id("#ff0000")
        assert window.snapshot()["keys"]["led-24"]["color"] == "#ff0000"
        window.effect_list.set_active_id("builtin:neon-mirror")
        assert window.motion_fallback.get_visible()
        confirmations = []
        window.confirm = lambda: confirmations.append(window.data["mode"])
        window.motion_fallback.emit("clicked")
        assert confirmations == ["Wave"]
        window.profile_list.set_active_id("builtin:witcher3")
        assert not window.apply_button.get_sensitive()
        window.effect_list.set_active_id("builtin:prism-rings")
        assert window.motion_panel.get_visible()
        assert not window.motion_play_button.get_sensitive()
        window.toggle_preview()
        assert window.motion_preview_timer is not None
        window.effect_list.set_active_id("")
        assert window.motion_preview_timer is None
        print("GTK smoke test passed")
    except Exception as exc:
        failures.append(exc)
    finally:
        application.quit()
    return GLib.SOURCE_REMOVE


application.connect("activate", lambda *_: GLib.idle_add(check))
application.run([])
if failures:
    raise failures[0]
