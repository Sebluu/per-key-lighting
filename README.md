# Per-Key Lighting

**RGB keyboard control over OpenRGB**

Set per-key RGB colors and brightness, preview a profile, and switch lighting live from a Linux desktop app. The supported model is the **CHERRY MX 10.0N RGB** with a German ISO layout. Editable lighting profiles for The Witcher 3 and Crimson Desert are included. [Deutsche Anleitung](README.de.md)

Per-Key Lighting is a standalone GTK 4 and libadwaita client. It connects to a running OpenRGB instance through the local SDK. OpenRGB provides the device driver and communicates with the keyboard. English and German follow the desktop locale.

## Screenshots

![Witcher 3 profile in Per-Key Lighting](docs/screenshots/witcher-profile.webp)

![Crimson Desert key editor with the Grappling group selected](docs/screenshots/crimson-key-editor.webp)

## Run on Ubuntu

Ubuntu 24.04 or newer is recommended. Install GTK and libadwaita's Python bindings if needed.

```bash
sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

Install OpenRGB using its own distribution instructions. Use the existing OpenRGB instance or start a single local SDK server. In OpenRGB, use the **SDK Server** tab and bind it to **127.0.0.1**, port **6742**. For the Flatpak, you can start a single instance with this command after closing any existing instance.

```bash
flatpak run --branch=stable org.openrgb.OpenRGB --gui --server --server-host 127.0.0.1 --server-port 6742
```

From this project's directory, run:

```bash
/usr/bin/python3 app.py
# Force English or German regardless of the desktop language:
CHERRY_GLASS_LANG=en /usr/bin/python3 app.py
CHERRY_GLASS_LANG=de /usr/bin/python3 app.py
```

The editor opens in preview mode. Click **Detect keyboard** to connect. OpenRGB handles USB device permissions. Follow [OpenRGB's udev setup](https://openrgb.org/udev.html) if it cannot see the keyboard.

**OpenRGB driver compatibility:** The original OpenRGB 1.1 CHERRY driver can transfer only part of the per-key colors on a board previously configured by CHERRY Utility. Use an OpenRGB build that includes the [CHERRY color-transfer fix](https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/1b5cb463003010e0e8532e6c71dc28633876b81c/Controllers/CherryKeyboardController/RGBController_CherryKeyboard.cpp#L358). The pipeline build from December 2, 2026 was tested with an EU MX 10.0N. [Official OpenRGB downloads](https://openrgb.org/releases.html)

## Edit and apply

- Choose a profile and select a key. The key editor shows saturated color swatches, action groups with icons, an editable action description, and a per-key brightness slider. Brightness scales the red, green, and blue channels together.
- Choose **Change icon** beside the group to set a short symbol for that group. Save the profile to keep the symbol.
- **Apply to keyboard** asks before sending the preview. Use **Live** to explicitly enable automatic updates for the current session. Live applies the selected profile when you switch profiles and sends edits after a short pause. It stops after a connection error. It always starts off when you reopen the app.
- A CHERRY firmware mode may automatically save each update to onboard memory. Export or back up any lighting you want to keep before applying a change. The app stores an OpenRGB cache snapshot for diagnosis. This snapshot does not recover the complete onboard state.
- The built-in profiles are editable lighting guides. The game still controls its own bindings. See the sources and notes in each profile for preset, version, and contextual differences.

## JSON profiles and mods

Profile schema `cherry-glass.profile`, version `1`, uses physical `iso-de` key identifiers even in the English UI. Per-key entries accept `group`, optional `action`, `color` and `level` (0–100). The profile may also define `group_colors` and `group_icons`. See the [English Crimson Desert profile](profiles-en/crimson-desert.json).

Use the **+** button beside **Color effect** to import [the example effect](effects/winter.json). A manifest can set group colors, group icons, or a gradient for unassigned keys. A custom icon is a short Unicode symbol. Per-key colors override the palette. Saving or exporting preserves the appearance in the profile.

```json
{
  "schema": "cherry-glass.effect",
  "version": 1,
  "name": "Frostlight",
  "groups": {"movement": "#7decfa"},
  "icons": {"movement": "❄"},
  "gradient": {"axis": "horizontal", "start": "#12233c", "end": "#3f2453"}
}
```

## Compatibility and security

- Tested on one EU MX 10.0N via the corrected OpenRGB driver. The EU function-row offset is based on device observations. F10 and Pause follow the neighboring sequence. The US controller can be detected, but its physical layout and mapping are unverified. Only the German ISO layout is provided.
- Run the app and OpenRGB as a regular user. The SDK endpoint is fixed to IPv4 loopback. Keep the OpenRGB server bound to localhost. Local users or processes with access to that endpoint may also send SDK commands. Use a single OpenRGB instance and pause other RGB effects or SDK clients while applying changes.
- Profile and effect imports are size-limited, validated JSON. They contain data only. Custom symbols are rendered as text. No external binaries, firmware, drivers, game assets, or user configuration are included in this repository.
- The on-screen preview and SDK acknowledgement confirm RGB values, while the actual appearance depends on the LEDs, firmware, and keycaps.

## Tests

```bash
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 tests/gui_smoke.py
```

The GUI test needs a graphical session. Both tests run without writing to a keyboard.

## License and credits

Per-Key Lighting is distributed under **GPL-2.0-or-later**. See [LICENSE](LICENSE). The client uses the published [OpenRGB SDK protocol](https://github.com/CalcProgrammer1/OpenRGB/blob/master/Documentation/OpenRGBSDK.md). The CHERRY LED positioning was derived from the [OpenRGB CHERRY driver](https://github.com/CalcProgrammer1/OpenRGB/blob/master/Controllers/CherryKeyboardController/RGBController_CherryKeyboard.cpp) by Sebastian Kraus and OpenRGB contributors, with separately observed EU function-row corrections. Game-binding references are listed in the respective profiles. CHERRY identifies the supported hardware. OpenRGB identifies the separate software it connects to. Game names identify the games covered by the included lighting profiles. The project is independently maintained and is not affiliated with or endorsed by the respective owners.
