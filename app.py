#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-or-later
import copy
import os
import struct
import sys
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from i18n import GERMAN, tr
import openrgb
from layout import KEYS
from motion import effect_modes, grid_points, pattern_device_mode, pattern_frame
from model import BASE, CONFIG, DATA, GROUPS, GROUP_ICONS, SWATCHES, effect, new_profile, profile, read, render, save, validate_icons, write

APP_ID = "io.github.cherryglass.Utility"
AUTOSTART = CONFIG / "autostart" / f"{APP_ID}.desktop"
ERRORS = (OSError, ValueError, RecursionError, struct.error)
CSS = """
.studio { padding: 18px; border-radius: 22px; background: alpha(@accent_color, .075);
          border: 1px solid alpha(@accent_color, .22); }
.editor { padding: 14px; border-radius: 16px; background: alpha(@view_fg_color, .045); }
.deck { padding: 12px; border-radius: 16px; background: alpha(@view_fg_color, .07); }
.key { padding: 0; min-height: 28px; min-width: 24px; border-radius: 7px; font-size: .85em; }
.key:checked { outline: 2px solid @accent_color; outline-offset: -2px; }
.key:focus-visible { outline: 3px solid @view_fg_color; outline-offset: 0px; }
"""


def button(label, callback, css=None):
    item = Gtk.Button(label=label)
    item.connect("clicked", callback)
    if css:
        item.add_css_class(css)
    return item


def line(*widgets):
    box = Gtk.Box(spacing=8)
    for widget in widgets:
        box.append(widget)
    return box


def label(text, css=None):
    item = Gtk.Label(label=text, xalign=0, wrap=True)
    if css:
        item.add_css_class(css)
    return item


class Choice(Gtk.ComboBox):
    """Text choices with an optional color swatch or a group symbol."""
    def __init__(self, title):
        self.items = Gtk.ListStore(str, str)
        super().__init__(model=self.items, id_column=0)
        renderer = Gtk.CellRendererText()
        self.pack_start(renderer, True)
        self.add_attribute(renderer, "markup", 1)
        self.update_property([Gtk.AccessibleProperty.LABEL], [title])

    def remove_all(self):
        self.items.clear()

    def append(self, code, name, *, color=None, symbol=None):
        caption = GLib.markup_escape_text(name)
        if color:
            caption = f'<span background="{color}">   </span>  {caption}'
        if symbol:
            caption = GLib.markup_escape_text(symbol) + "  " + caption
        self.items.append([code, caption])


def show_swatch(widget, value, fallback):
    widget.remove_all()
    widget.append("current", fallback, color=value)
    for code, name in SWATCHES.items():
        widget.append(code, name, color=code)
    widget.set_active_id(value.lower() if value and value.lower() in SWATCHES else "current")


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Per-Key Lighting",
                         default_width=1080, default_height=850)
        self.device = None
        self.busy = False
        self.confirming = False
        self.refreshing = False
        self.selected = None
        self.data = new_profile()
        self.profiles = {}
        self.effects = {}
        self.key_buttons = {}
        self.mode_names = ["Custom"]
        self.palette = {}
        self.motion_preview_timer = None
        self.motion_started = 0.0
        self.pattern_stop = None
        self.live_active = False
        self.live_timer = None
        self.live_profile_pending = False
        self.live_last = None
        self.connect("close-request", self.close_window)

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(self.get_display(), self.css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)
        bar = Adw.HeaderBar()
        menu = Gtk.MenuButton(icon_name="open-menu-symbolic")
        menu.set_tooltip_text(tr("Dateiaktionen"))
        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                          margin_start=6, margin_end=6, margin_top=6, margin_bottom=6)
        files = Gtk.Popover(child=actions)
        menu.set_popover(files)
        for action, title in (("import", tr("Profil importieren")), ("export", tr("Exportieren"))):
            actions.append(button(title, lambda _, operation=action: self.choose_from_menu(files, operation), "flat"))
        bar.pack_start(menu)
        self.apply_button = button(tr("Auf Tastatur anwenden"), lambda *_: self.confirm(), "suggested-action")
        bar.pack_end(self.apply_button)
        root.append(bar)
        self.overlay = Adw.ToastOverlay()
        root.append(self.overlay)
        self.overlay.set_vexpand(True)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.overlay.set_child(scroll)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                       margin_top=18, margin_bottom=18, margin_start=20, margin_end=20)
        scroll.set_child(body)
        self.device_heading = label("CHERRY MX 10.0N RGB", "title-1")
        body.append(self.device_heading)
        self.status = label(tr("Offline · ISO-DE-Vorschau"), "dim-label")
        self.detect = button(tr("Tastatur erkennen"), lambda *_: self.hardware())
        self.live = Gtk.ToggleButton(label=tr("Live"))
        self.live.connect("toggled", self.toggle_live)
        body.append(line(self.status, self.detect, self.live))

        studio = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        studio.add_css_class("studio")
        body.append(studio)
        self.profile_list = Gtk.ComboBoxText()
        self.profile_list.connect("changed", self.load_selected)
        self.name = Gtk.Entry(placeholder_text=tr("Profilname"), max_length=100, hexpand=True)
        self.name.connect("changed", self.changed)
        studio.append(line(label(tr("Profil")), self.profile_list, self.name,
                           button(tr("Speichern"), self.save_local)))

        self.mode = Gtk.ComboBoxText()
        self.mode.connect("changed", self.changed)
        self.level = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.level.set_hexpand(True)
        self.level.set_draw_value(True)
        self.level.update_property([Gtk.AccessibleProperty.LABEL], [tr("Helligkeit")])
        self.level.connect("value-changed", self.changed)
        self.mode_color = Choice(tr("Effektfarbe"))
        self.mode_color.connect("changed", self.changed)
        studio.append(line(label(tr("Modus")), self.mode, self.mode_color, label(tr("Helligkeit")), self.level))
        self.quick_effect = Gtk.ComboBoxText()
        self.quick_effect.connect("changed", self.choose_quick_effect)
        self.speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.speed.set_draw_value(True)
        self.speed.set_hexpand(True)
        self.speed.update_property([Gtk.AccessibleProperty.LABEL], [tr("Tempo")])
        self.speed.connect("value-changed", self.speed_changed)
        self.speed_row = line(label(tr("Tempo")), self.speed)
        self.quick_row = line(label(tr("Effekt-Schnellauswahl")), self.quick_effect, self.speed_row)
        studio.append(self.quick_row)
        self.effect_list = Gtk.ComboBoxText()
        self.effect_list.connect("changed", self.select_effect)
        plus = button("+", lambda *_: self.choose("effect"))
        plus.update_property([Gtk.AccessibleProperty.LABEL], [tr("Effektmanifest importieren")])
        plus.set_tooltip_text(tr("Effektmanifest importieren"))
        studio.append(line(label(tr("Farbeffekt")), self.effect_list, plus))

        self.motion_canvas = Gtk.DrawingArea(content_height=105)
        self.motion_canvas.set_draw_func(self.draw_motion)
        self.motion_preview_button = button(tr("Vorschau starten"), self.toggle_preview)
        self.motion_play_button = button(tr("Muster auf Tastatur starten"), self.toggle_pattern)
        self.motion_fallback = button("", self.confirm_pattern_fallback)
        self.motion_status = label("", "dim-label")
        self.motion_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, visible=False)
        self.motion_panel.append(line(label(tr("Bewegtes Muster"), "title-3"), self.motion_preview_button,
                                      self.motion_play_button, self.motion_fallback))
        self.motion_panel.append(self.motion_canvas)
        self.motion_panel.append(self.motion_status)
        studio.append(self.motion_panel)

        self.keyboard = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                           propagate_natural_height=True, max_content_height=290)
        studio.append(self.keyboard)
        self.deck_layout = None
        self.build_keyboard()

        self.legend = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=9)
        studio.append(self.legend)
        self.preview = label("", "dim-label")
        studio.append(self.preview)

        self.editor = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, css_classes=["editor"])
        body.append(self.editor)
        self.key_heading = label(tr("Taste auswählen"), "title-3")
        self.editor.append(self.key_heading)
        self.group = Choice(tr("Ohne Gruppe"))
        self.group.connect("changed", self.edit_key)
        self.icon_button = button(tr("Symbol ändern"), self.edit_icon, "flat")
        self.key_color = Choice(tr("Tastenfarbe"))
        self.key_color.connect("changed", self.edit_color)
        self.key_level = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.key_level.set_hexpand(True)
        self.key_level.set_draw_value(True)
        self.key_level.update_property([Gtk.AccessibleProperty.LABEL], [tr("Tastenhelligkeit")])
        self.key_level.connect("value-changed", self.edit_level)
        self.action_text = Gtk.Entry(placeholder_text=tr("Aktion, Kombination oder Kontext"), max_length=500,
                                     hexpand=True)
        self.action_text.connect("changed", self.edit_key)
        self.inspector = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.inspector.append(line(self.group, self.icon_button, self.action_text))
        self.inspector.append(line(self.key_color, button(tr("Gruppenfarbe"), self.reset_color, "flat"),
                                   label(tr("Tastenhelligkeit")), self.key_level))
        self.editor.append(self.inspector)
        self.notes = label("", "dim-label")
        self.notes.set_selectable(True)
        expander = Gtk.Expander(label=tr("Quellen und Belegungshinweise"))
        expander.set_child(self.notes)
        body.append(expander)
        launch = Gtk.CheckButton(label=tr("App bei der GNOME-Anmeldung öffnen"), active=AUTOSTART.exists())
        launch.connect("toggled", self.autostart)
        body.append(launch)

        self.fill_profiles()
        self.fill_effects()
        self.profile_list.set_active_id("builtin:witcher3")
        self.update_buttons()

    def build_keyboard(self):
        generic = self.data.get("layout") == "openrgb-leds"
        names = (self.device.led_names if generic and self.device and self.device.matches_profile(self.data)
                 else ("",) * self.data.get("led_count", 0))
        layout = (generic, tuple(names))
        if self.deck_layout == layout:
            return
        self.deck_layout = layout
        self.key_buttons.clear()
        self.key_labels = {}
        self.selected = None
        grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, column_spacing=2, row_spacing=3)
        grid.add_css_class("deck")
        self.keyboard.set_child(grid)
        if generic:
            title = tr("LEDs laut OpenRGB")
            self.device_heading.set_text(self.device.name if self.device and self.device.matches_profile(self.data)
                                         else tr("OpenRGB-Tastatur"))
            grid.attach(label(title, "dim-label"), 0, 0, 8, 1)
            for i, name in enumerate(names):
                label_text = f"{i + 1} · {name.strip()[:20]}" if name.strip() else f"LED {i + 1}"
                self.add_key(grid, f"led-{i}", label_text, i % 8, 1 + i // 8, 1, 1)
        else:
            self.device_heading.set_text("CHERRY MX 10.0N RGB")
            for key_id, key in KEYS.items():
                self.add_key(grid, key_id, key.label, key.x, key.row, key.width, key.height // 4)

    def add_key(self, grid, key_id, title, x, y, width, height):
        cap = Gtk.ToggleButton(label=title)
        cap.add_css_class("key")
        cap.add_css_class(f"cap-{len(self.key_buttons)}")
        cap.connect("clicked", self.select_key, key_id)
        self.key_buttons[key_id] = cap
        self.key_labels[key_id] = title
        grid.attach(cap, x, y, width, height)

    @staticmethod
    def new_device_profile(device):
        data = new_profile()
        mode_ids = device.profile_modes()
        data.update(layout="openrgb-leds", name=tr("Neues Geräteprofil"), brightness=100,
                    device_fingerprint=device.fingerprint, led_count=len(device.led_names),
                    mode="Custom" if "Custom" in mode_ids else next(iter(mode_ids)))
        data["keys"] = {
            key: {"group": "", "color": "#" + device.colors[index][:3].hex()}
            for key, index in device.mapping.items()
        }
        return data

    def hardware_detected(self, devices):
        if len(devices) == 1:
            self.select_device(devices[0])
        else:
            self.confirming = True
            dialog = Adw.MessageDialog.new(self, tr("Tastatur auswählen"),
                                           tr("OpenRGB meldet mehrere Tastaturen."))
            options = Gtk.ComboBoxText()
            for index, device in enumerate(devices):
                options.append(str(index), f"{device.name}  ·  {index + 1}")
            options.set_active(0)
            dialog.set_extra_child(options)
            dialog.add_response("cancel", tr("Abbrechen"))
            dialog.add_response("select", tr("Auswählen"))
            dialog.set_close_response("cancel")
            dialog.set_default_response("select")
            dialog.connect("response", self.device_response, options, devices)
            dialog.present()
        return GLib.SOURCE_REMOVE

    def device_response(self, _dialog, response, options, devices):
        self.confirming = False
        if response == "select":
            self.select_device(devices[options.get_active()])
        else:
            self.hardware_done(None, None, False)

    def select_device(self, device):
        if self.live_active:
            self.live.set_active(False)
        self.device = device
        self.mode_names = list(device.profile_modes())
        selected = self.profile_list.get_active_id()
        if not device.matches_profile(self.data):
            selected = "device:new" if device.fingerprint else "builtin:witcher3"
            self.fill_profiles(selected)
            self.set_profile(copy.deepcopy(self.profiles[selected]))
        else:
            self.fill_profiles(selected)
            self.build_keyboard()
            self.sync_key()
            self.paint()
        self.hardware_done(device, None, False)

    def toast(self, text):
        self.overlay.add_toast(Adw.Toast.new(text))

    def fill_profiles(self, chosen=None):
        self.refreshing = True
        self.profile_list.remove_all()
        self.profiles = {"new": new_profile()}
        if self.device and self.device.fingerprint:
            self.profiles["device:new"] = self.new_device_profile(self.device)
        directories = [("builtin", BASE / "profiles")]
        if not GERMAN:
            directories.append(("builtin", BASE / "profiles-en"))
        directories.append(("local", DATA / "profiles"))
        for prefix, directory in directories:
            for path in sorted(directory.glob("*.json")):
                try:
                    self.profiles[f"{prefix}:{path.stem}"] = read(path, profile)
                except ERRORS as exc:
                    self.toast(f"{path.name}: {exc}")
        for key, data in self.profiles.items():
            self.profile_list.append(key, data["name"])
        if chosen:
            self.profile_list.set_active_id(chosen)
        self.refreshing = False

    def fill_effects(self, chosen=""):
        self.effects = {"": {}}
        self.effect_list.remove_all()
        self.effect_list.append("", tr("Profilfarben"))
        for prefix, directory in (("builtin", BASE / "effects" / "motion"), ("local", DATA / "effects")):
            for path in sorted(directory.glob("*.json")):
                try:
                    data = read(path, effect)
                    effect_id = f"{prefix}:{path.stem}"
                    self.effects[effect_id] = data
                    self.effect_list.append(effect_id, data["name"])
                except ERRORS as exc:
                    self.toast(f"{path.name}: {exc}")
        self.effect_list.set_active_id(chosen)

    def select_effect(self, widget):
        self.stop_preview()
        self.stop_pattern()
        self.palette = self.effects.get(widget.get_active_id(), {})
        self.motion_panel.set_visible("motion" in self.palette)
        self.motion_canvas.queue_draw()
        self.paint()
        self.sync_key()
        self.update_buttons()
        if "motion" not in self.palette:
            self.queue_live()

    def load_selected(self, widget):
        if not self.refreshing and widget.get_active_id() in self.profiles:
            self.set_profile(copy.deepcopy(self.profiles[widget.get_active_id()]))
            self.queue_live(profile_change=True)

    def set_profile(self, data):
        self.stop_pattern()
        self.data = data
        self.build_keyboard()
        self.refreshing = True
        self.name.set_text(data["name"])
        self.level.set_value(data["brightness"])
        show_swatch(self.mode_color, data.get("mode_color", "#ffffff"), tr("Effektfarbe aus Profil"))
        self.notes.set_text("\n\n".join(filter(None, [data.get("notes"), *data.get("sources", [])])))
        self.refreshing = False
        self.fill_modes()
        self.sync_key()
        self.paint()
        self.update_buttons()

    def fill_modes(self):
        self.refreshing = True
        self.mode.remove_all()
        modes = dict.fromkeys([*self.mode_names, self.data.get("mode", "Custom")])
        for name in modes:
            self.mode.append(name, tr("Einzeltasten") if name == "Custom" else name)
        self.mode.set_active_id(self.data.get("mode", "Custom"))
        self.quick_effect.remove_all()
        self.quick_effect.append("", tr("Effekt wählen"))
        presets = effect_modes(self.mode_names)
        for mode, title in presets.items():
            self.quick_effect.append(mode, title)
        self.quick_row.set_visible(bool(presets))
        self.update_effect_controls()
        self.refreshing = False

    def choose_quick_effect(self, widget):
        selected = widget.get_active_id()
        if selected and not self.refreshing:
            self.mode.set_active_id(selected)

    def update_effect_controls(self):
        previous = self.refreshing
        self.refreshing = True
        mode_name = self.data.get("mode", "Custom")
        presets = effect_modes(self.mode_names)
        self.quick_effect.set_active_id(mode_name if mode_name in presets else "")
        modes = self.device.profile_modes() if self.device and self.device.matches_profile(self.data) else {}
        mode = modes[mode_name][1] if mode_name in modes else None
        self.speed_row.set_visible(bool(mode and mode.speed_range))
        if mode and mode.speed_range:
            slow, fast = mode.speed_range
            speed = self.data.get("mode_speed")
            if speed is None:
                speed = round(100 * (mode.fields[8] - slow) / (fast - slow))
            self.speed.set_value(speed)
        self.refreshing = previous

    def speed_changed(self, slider):
        if not self.refreshing:
            self.data["mode_speed"] = int(slider.get_value())
            self.queue_live()

    def changed(self, *_):
        if self.refreshing:
            return
        self.data.update(name=self.name.get_text(), brightness=int(self.level.get_value()),
                         mode=self.mode.get_active_id() or "Custom")
        selected_color = self.mode_color.get_active_id()
        if selected_color in SWATCHES:
            self.data["mode_color"] = selected_color
        self.sync_key()
        self.update_effect_controls()
        self.paint()
        self.motion_canvas.queue_draw()
        self.update_buttons()
        self.queue_live()

    def select_key(self, widget, key_id):
        if self.selected and self.selected != key_id:
            self.key_buttons[self.selected].set_active(False)
        self.selected = key_id
        widget.set_active(True)
        self.sync_key()

    def sync_key(self):
        self.inspector.set_sensitive(self.selected is not None and
                                     self.data.get("mode", "Custom") == "Custom")
        if self.selected is None:
            return
        self.refreshing = True
        self.key_heading.set_text(tr("Taste {key}").format(key=self.key_labels.get(self.selected, self.selected)))
        entry = self.data["keys"].get(self.selected, {})
        group = entry.get("group", "")
        self.group.remove_all()
        self.group.append("", tr("Ohne Gruppe"), symbol="–")
        for group_id, (title, _) in GROUPS.items():
            self.group.append(group_id, title, symbol=self.current_icons()[group_id])
        self.group.set_active_id(group)
        self.icon_button.set_sensitive(bool(group))
        self.action_text.set_text(entry.get("action", ""))
        value = entry.get("color")
        show_swatch(self.key_color, value,
                    tr("Eigene Profilfarbe") if value else tr("Gruppenfarbe"))
        if value is None:
            unscaled = copy.deepcopy(self.data)
            unscaled["keys"].setdefault(self.selected, {}).pop("level", None)
            group_color = render(unscaled, self.palette).get(self.selected, "#000000")
            self.key_color.items[0][1] = (
                f'<span background="{group_color}">   </span>  ' + GLib.markup_escape_text(tr("Gruppenfarbe")))
        self.key_level.set_value(entry.get("level", 100))
        self.refreshing = False

    def edit_key(self, *_):
        if self.refreshing or not self.selected:
            return
        entry = self.data["keys"].setdefault(self.selected, {})
        group = self.group.get_active_id() or ""
        changed_group = entry.get("group", "") != group
        entry.update(group=group, action=self.action_text.get_text())
        if changed_group:
            self.sync_key()
        self.paint()
        self.queue_live()

    def edit_color(self, *_):
        if self.refreshing or not self.selected:
            return
        value = self.key_color.get_active_id()
        if value in SWATCHES:
            entry = self.data["keys"].setdefault(self.selected, {"group": ""})
            entry["color"] = value
            self.paint()
            self.queue_live()

    def edit_level(self, slider):
        if self.refreshing or not self.selected:
            return
        entry = self.data["keys"].setdefault(self.selected, {"group": ""})
        entry["level"] = int(slider.get_value())
        self.paint()
        self.queue_live()

    def reset_color(self, *_):
        entry = self.data["keys"].get(self.selected, {})
        entry.pop("color", None)
        self.sync_key()
        self.paint()
        self.queue_live()

    def current_icons(self):
        return {**GROUP_ICONS, **self.palette.get("icons", {}), **self.data.get("group_icons", {})}

    def edit_icon(self, *_):
        group = self.group.get_active_id()
        if not group:
            return
        dialog = Adw.MessageDialog.new(self, tr("Gruppensymbol"), GROUPS[group][0])
        entry = Gtk.Entry(text=self.current_icons()[group], max_length=12)
        dialog.set_extra_child(entry)
        for response, title in (("cancel", tr("Abbrechen")), ("reset", tr("Standard")), ("save", tr("Speichern"))):
            dialog.add_response(response, title)
        dialog.set_close_response("cancel")
        dialog.set_default_response("save")
        dialog.connect("response", self.icon_response, group, entry)
        dialog.present()

    def icon_response(self, _dialog, response, group, entry):
        icons = self.data.setdefault("group_icons", {})
        if response == "save":
            value = entry.get_text().strip()
            try:
                validate_icons({group: value})
            except ValueError as exc:
                self.toast(str(exc))
                return
            icons[group] = value
        elif response == "reset":
            icons.pop(group, None)
        else:
            return
        self.sync_key()
        self.paint()

    def close_window(self, *_):
        if self.confirming or (self.busy and self.pattern_stop is None):
            return True
        self.stop_preview()
        self.stop_pattern()
        self.stop_live_timer()
        return False

    def draw_motion(self, _widget, canvas, width, height):
        pattern = self.palette.get("motion")
        if not pattern:
            return
        columns, rows = 32, 8
        elapsed = time.monotonic() - self.motion_started if self.motion_preview_timer is not None else 0
        colors = pattern_frame(pattern, grid_points(columns * rows, columns), elapsed, self.data["brightness"])
        tile_width, tile_height = width / columns, height / rows
        for index, rgb in enumerate(colors):
            canvas.set_source_rgb(*(channel / 255 for channel in rgb))
            canvas.rectangle(index % columns * tile_width, index // columns * tile_height,
                             tile_width + 0.5, tile_height + 0.5)
            canvas.fill()

    def refresh_motion_preview(self):
        self.motion_canvas.queue_draw()
        return GLib.SOURCE_CONTINUE

    def toggle_preview(self, *_):
        if self.motion_preview_timer is not None:
            self.stop_preview()
        elif "motion" in self.palette:
            self.motion_started = time.monotonic()
            self.motion_preview_timer = GLib.timeout_add(60, self.refresh_motion_preview)
            self.motion_preview_button.set_label(tr("Vorschau stoppen"))

    def stop_preview(self):
        if self.motion_preview_timer is not None:
            GLib.source_remove(self.motion_preview_timer)
            self.motion_preview_timer = None
            self.motion_preview_button.set_label(tr("Vorschau starten"))
            self.motion_canvas.queue_draw()

    def pattern_fallback_mode(self):
        pattern = self.palette.get("motion")
        if pattern and self.device and self.device.matches_profile(self.data):
            return pattern_device_mode(pattern, self.mode_names)
        return None

    def confirm_pattern_fallback(self, *_):
        mode = self.pattern_fallback_mode()
        if mode and not self.busy and not self.confirming:
            self.live.set_active(False)
            self.mode.set_active_id(mode)
            self.confirm()

    def toggle_pattern(self, *_):
        if self.pattern_stop is not None:
            self.stop_pattern()
            return
        if not self.device or not self.device.animation_mode() or "motion" not in self.palette:
            return
        self.confirming = True
        self.update_buttons()
        dialog = Adw.MessageDialog.new(self, tr("Muster auf Tastatur starten"),
                                      tr("Beim Stoppen bleibt das letzte Bild sichtbar, bis du ein Profil anwendest."))
        dialog.add_response("cancel", tr("Abbrechen"))
        dialog.add_response("play", tr("Übertragen"))
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self.pattern_response)
        dialog.present()

    def pattern_response(self, _dialog, response):
        self.confirming = False
        if response == "play":
            self.live.set_active(False)
            self.pattern_stop = threading.Event()
            self.busy = True
            expected = openrgb.identity(self.device)
            pattern = copy.deepcopy(self.palette["motion"])
            brightness = self.data["brightness"]
            stop = self.pattern_stop

            def worker():
                error = None
                try:
                    openrgb.play_motion(expected, pattern, brightness, stop)
                except ERRORS as exc:
                    error = str(exc)
                GLib.idle_add(self.pattern_finished, error)

            threading.Thread(target=worker, daemon=True).start()
        self.update_buttons()

    def stop_pattern(self):
        if self.pattern_stop is not None:
            self.pattern_stop.set()

    def pattern_finished(self, error):
        self.pattern_stop = None
        self.busy = False
        self.update_buttons()
        self.toast(error or tr("Animation wurde beendet."))
        return GLib.SOURCE_REMOVE

    def stop_live_timer(self):
        if self.live_timer is not None:
            GLib.source_remove(self.live_timer)
            self.live_timer = None

    def toggle_live(self, widget):
        if not widget.get_active():
            self.live_active = False
            self.live_profile_pending = False
            self.stop_live_timer()
            self.paint()
            return
        self.confirming = True
        self.update_buttons()
        dialog = Adw.MessageDialog.new(self, tr("Live-Übertragung einschalten?"),
            tr("Farbänderungen werden automatisch übertragen. CHERRY kann sie bei jeder Übertragung im Gerät speichern."))
        dialog.add_response("cancel", tr("Abbrechen"))
        dialog.add_response("enable", tr("Live"))
        dialog.set_response_appearance("enable", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self.live_response)
        dialog.present()

    def live_response(self, _dialog, response):
        self.confirming = False
        if response == "enable":
            self.live_last = self.frame_signature(self.snapshot())
            self.live_active = True
        else:
            self.live.set_active(False)
        self.update_buttons()
        self.paint()

    @staticmethod
    def frame_signature(data):
        mode = data.get("mode", "Custom")
        colors = ({key: color for key, color in render(data).items() if color != "#000000"}
                  if mode == "Custom" else data.get("mode_color", "#ffffff"))
        return mode, data["brightness"], data.get("mode_speed"), colors

    def queue_live(self, *, profile_change=False):
        if not self.live_active:
            return
        self.live_profile_pending |= profile_change
        self.stop_live_timer()
        delay = 120 if self.live_profile_pending else 950
        self.live_timer = GLib.timeout_add(delay, self.send_live)

    def send_live(self):
        self.live_timer = None
        if not self.live_active or self.busy or self.confirming or self.device is None:
            return GLib.SOURCE_REMOVE
        if not self.device.matches_profile(self.data):
            self.live_profile_pending = False
            return GLib.SOURCE_REMOVE
        try:
            data = self.snapshot()
            profile_pending = self.live_profile_pending
            self.live_profile_pending = False
            if data.get("mode", "Custom") in self.mode_names:
                if profile_pending or self.frame_signature(data) != self.live_last:
                    self.hardware(data)
        except ERRORS as exc:
            self.live.set_active(False)
            self.toast(str(exc))
        return GLib.SOURCE_REMOVE

    def paint(self):
        colors = render(self.data, self.palette)
        mode = self.data.get("mode", "Custom")
        preview = (tr("Bildschirmvorschau · Änderungen mit „Auf Tastatur anwenden“ übertragen")
                   if mode == "Custom" else tr("Effekt läuft auf der Tastatur nach dem Anwenden."))
        self.preview.set_text(tr("Live · Änderungen werden nach einer kurzen Pause übertragen")
                              if self.live_active else preview)
        strength = self.data["brightness"] / 100
        css = [CSS]
        for index, (key, widget) in enumerate(self.key_buttons.items()):
            item = self.data["keys"].get(key, {})
            group = GROUPS.get(item.get("group"), ("", ""))
            text = " · ".join(filter(None, [self.key_labels.get(key, key), group[0], item.get("action")]))
            widget.set_tooltip_text(text)
            widget.update_property([Gtk.AccessibleProperty.LABEL], [text])
            value = colors.get(key, "#000000") if mode == "Custom" else self.data.get("mode_color", "#ffffff")
            if value != "#000000" and strength > 0:
                channels = [round(int(value[i:i + 2], 16) * strength) for i in (1, 3, 5)]
                background = "#" + "".join(f"{channel:02x}" for channel in channels)
                linear = [(channel / 255 / 12.92 if channel <= 10
                           else ((channel / 255 + .055) / 1.055) ** 2.4) for channel in channels]
                luminance = sum(channel * weight for channel, weight in zip(linear, (.2126, .7152, .0722)))
                foreground = "#000000" if luminance >= .179 else "#ffffff"
                css.append(f".cap-{index} {{ background: {background}; "
                           f"color: {foreground}; text-shadow: none; }}")
        self.css.load_from_data("\n".join(css).encode())
        child = self.legend.get_first_child()
        while child:
            self.legend.remove(child)
            child = self.legend.get_first_child()
        group_colors = {**self.data.get("group_colors", {}), **self.palette.get("groups", {})}
        icons = self.current_icons()
        for key, (title, value) in GROUPS.items():
            item = label("")
            symbol = GLib.markup_escape_text(icons[key])
            caption = GLib.markup_escape_text(title)
            item.set_markup(f'<span foreground="{group_colors.get(key, value)}">●</span> {symbol} {caption}')
            self.legend.append(item)

    def snapshot(self):
        data = copy.deepcopy(self.data)
        if self.palette:
            data["group_icons"] = {**self.palette.get("icons", {}), **data.get("group_icons", {})}
            data["group_colors"] = {**data.get("group_colors", {}), **self.palette.get("groups", {})}
            if "gradient" in self.palette and data.get("layout") == "iso-de":
                unscaled = copy.deepcopy(data)
                for item in unscaled["keys"].values():
                    item.pop("level", None)
                colors = render(unscaled, self.palette)
                for key, value in colors.items():
                    item = data["keys"].setdefault(key, {"group": ""})
                    if not item.get("group") and "color" not in item:
                        item["color"] = value
        return profile(data)

    def save_local(self, *_):
        key = self.profile_list.get_active_id() or ""
        path = DATA / "profiles" / (key.split(":", 1)[1] + ".json") if key.startswith("local:") else None
        try:
            data = self.snapshot()
            if key.startswith("builtin:"):
                data["source_profile"] = key.split(":", 1)[1]
                for existing, saved in self.profiles.items():
                    if existing.startswith("local:") and saved.get("source_profile") == data["source_profile"]:
                        path = DATA / "profiles" / (existing.split(":", 1)[1] + ".json")
                        break
            self.store_profile(data, path)
            self.toast(tr("Profil lokal gespeichert"))
        except ERRORS as exc:
            self.toast(str(exc))

    def store_profile(self, data, path=None):
        path = path or DATA / "profiles" / (GLib.uuid_string_random() + ".json")
        save(path, data)
        self.fill_profiles(f"local:{path.stem}")
        self.effect_list.set_active_id("")
        self.set_profile(data)

    def choose_from_menu(self, menu, operation):
        menu.popdown()
        self.choose(operation)

    def choose(self, operation):
        exporting = operation == "export"
        dialog = Gtk.FileChooserNative.new(tr("JSON auswählen") if not exporting else tr("Profil exportieren"),
                                            self, Gtk.FileChooserAction.SAVE if exporting
                                            else Gtk.FileChooserAction.OPEN, tr("Auswählen"), tr("Abbrechen"))
        file_filter = Gtk.FileFilter()
        file_filter.set_name("JSON")
        file_filter.add_pattern("*.json")
        dialog.add_filter(file_filter)
        if exporting:
            dialog.set_current_name("cherry-profil.json")
        dialog.connect("response", self.file_response, operation)
        dialog.show()

    def file_response(self, dialog, response, operation):
        try:
            if response != Gtk.ResponseType.ACCEPT:
                return
            path = dialog.get_file().get_path()
            if path is None:
                raise ValueError(tr("Bitte eine lokale Datei wählen."))
            if operation == "export":
                save(Path(path), self.snapshot())
                self.toast(tr("Profil exportiert"))
            elif operation == "import":
                self.store_profile(read(Path(path), profile))
                self.toast(tr("Profil importiert"))
            else:
                manifest = read(Path(path), effect)
                uid = GLib.uuid_string_random()
                save(DATA / "effects" / f"{uid}.json", manifest)
                self.fill_effects(f"local:{uid}")
                self.toast(tr("Farbeffekt hinzugefügt"))
        except ERRORS as exc:
            self.toast(str(exc))
        finally:
            dialog.destroy()

    def autostart(self, check):
        try:
            if check.get_active():
                # Desktop Exec uses double-quote escaping, not shell quoting.
                target = str(BASE / "app.py").replace("\\", "\\\\\\\\").replace('"', '\\\\"')
                for symbol in ("$", "`"):
                    target = target.replace(symbol, "\\\\" + symbol)
                target = target.replace("%", "%%")
                write(AUTOSTART, "[Desktop Entry]\nType=Application\nName=Per-Key Lighting\n"
                                 f'Exec=/usr/bin/python3 "{target}"\nTerminal=false\n')
            else:
                AUTOSTART.unlink(missing_ok=True)
        except OSError as exc:
            self.toast(str(exc))

    def update_buttons(self):
        self.detect.set_sensitive(not self.busy and not self.confirming)
        compatible = self.device is not None and self.device.matches_profile(self.data)
        self.live.set_sensitive(not self.confirming and self.pattern_stop is None
                                and (self.live_active or compatible))
        can_animate = compatible and bool(self.device.animation_mode())
        self.motion_play_button.set_sensitive(not self.confirming and (
            self.pattern_stop is not None or (not self.busy and can_animate)))
        self.motion_play_button.set_label(tr("Muster stoppen") if self.pattern_stop is not None
                                          else tr("Muster auf Tastatur starten"))
        message = (tr("Animation läuft auf der Tastatur.") if self.pattern_stop is not None
                   else tr("Hardware-Vorschau verfügbar im Direct-Modus ohne automatische Speicherung.")
                   if can_animate else tr("Deine Tastatur unterstützt keine sichere Übertragung eigener Animationen."))
        fallback = self.pattern_fallback_mode() if not can_animate else None
        self.motion_fallback.set_visible(fallback is not None)
        self.motion_fallback.set_sensitive(not self.busy and not self.confirming)
        if fallback:
            title = effect_modes(self.mode_names).get(fallback, fallback)
            self.motion_fallback.set_label(tr("Ähnlichen Geräteeffekt verwenden: {effect}").format(effect=title))
            message = tr("Eigene Muster laufen hier in der Vorschau. Die Tastatur kann einen ähnlichen eingebauten Effekt abspielen.")
        self.motion_status.set_text(message)
        self.apply_button.set_sensitive(not self.busy and not self.confirming and compatible
                                        and self.data.get("mode", "Custom") in self.mode_names)

    def confirm(self):
        try:
            data = self.snapshot()
        except ERRORS as exc:
            self.toast(str(exc))
            return
        self.confirming = True
        self.update_buttons()
        dialog = Adw.MessageDialog.new(
            self, tr("Beleuchtung übertragen?"),
            tr("„{name}“ wird an die Tastatur gesendet. "
              "Die Tastatur kann die Beleuchtung automatisch im Gerät speichern und das bisherige Lichtprofil überschreiben.")
            .format(name=data["name"]))
        dialog.add_response("cancel", tr("Abbrechen"))
        dialog.add_response("apply", tr("Übertragen"))
        dialog.set_response_appearance("apply", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self.confirm_response, data)
        dialog.present()

    def confirm_response(self, _dialog, response, data):
        self.confirming = False
        self.update_buttons()
        if response == "apply":
            self.hardware(data)

    def hardware(self, data=None):
        self.busy = True
        if data is not None:
            self.live_last = self.frame_signature(data)
        self.update_buttons()
        self.status.set_text(tr("Verbinde mit OpenRGB …"))
        expected = openrgb.identity(self.device) if self.device else None

        def worker():
            try:
                if data is None:
                    GLib.idle_add(self.hardware_detected, openrgb.detect())
                else:
                    result = openrgb.run(data, expected)
                    GLib.idle_add(self.hardware_done, result, None, True)
            except ERRORS as exc:
                GLib.idle_add(self.hardware_done, None, str(exc), data is not None)

        threading.Thread(target=worker, daemon=True).start()

    def hardware_done(self, device, error, applied):
        self.device = device
        self.busy = False
        self.mode_names = list(device.profile_modes()) if device else ["Custom"]
        self.fill_modes()
        self.update_buttons()
        if error:
            if self.live_active:
                self.live.set_active(False)
                self.toast(tr("Live-Übertragung wurde beendet."))
            self.status.set_text(tr("Offline · OpenRGB-SDK prüfen"))
            self.toast(error)
        elif device is not None:
            self.status.set_text(tr("Verbunden · {region}").format(region=device.name))
            if applied and not self.live_active:
                self.toast(tr("OpenRGB hat die Übertragung bestätigt"))
            self.queue_live()
        else:
            self.status.set_text(tr("Offline · ISO-DE-Vorschau"))
        return GLib.SOURCE_REMOVE


class App(Adw.Application):
    def do_activate(self):
        window = self.get_active_window() or Window(self)
        window.present()


if __name__ == "__main__":
    if os.geteuid() == 0:
        sys.exit(tr("Per-Key Lighting bitte ohne sudo starten."))
    sys.exit(App(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS).run(sys.argv))
