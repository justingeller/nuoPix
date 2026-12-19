# JGPix 1.7.0

<img src="icons/noupix-256.png" alt="" width="96" align="right">

Free, open-source LED pixel mapping software for LED installations. JGPix is based on [nouPix](https://github.com/nouled-studio/nouPix) 1.7.0 by nouled studio, and adds [Player mode](docs/player.md) for permanent installations, [recording](docs/recording.md) and Syphon and Spout in. It opens and saves the same `.noupix` files. Draw or import your LED fixtures, play effects, shaders, images, video or live streams on them, store looks as scenes and playlists, and send it all out over Art-Net, sACN or DDP.

![JGPix playing a geometric show: rings, triangles and a diamond matrix in four zones; the fixture list, the stage, the scenes of the X-Fader's two zones side by side with their playlists, the X-Fader under them, and the Content panel](docs/images/app-hero.webp)

## What it does

**Map your LEDs.** Strips, matrices, rings, ovals, curved paths and big single lights (Dot), drawn on the stage or imported from SVG or a .mad file (beta). Lock a strip's pitch and its length sets its pixels, as on a real strip.

![The stage with rings, triangles and a diamond matrix turned 45°, one ring selected, the Inspector open](docs/images/feature-map.webp)

**Play content.** 72 built-in effects, Fixture Colors (a colour for each fixture or group, as on a lighting console), your own ISF shaders, images, video, window capture, Syphon (Mac) and Spout (Windows, not yet tried on a real PC), and NDI or OMT streams, in zones with layers and blend modes.

**Follow the music.** JGPix listens to a sound input and finds the beat, or you tap it (from MIDI too). Effects pulse, chase and swell with the beat, the bass or the part of the spectrum you choose. The Fixture Chase lights your groups or fixtures one after another on the beat, on its own or as a mask over any content.

![The Fixture Chase filling the rings, the prism and the diamond with white one fixture after another on the beat, red rings pulsing on the kick behind them; its settings in the Content tab follow the beat at 124 BPM](docs/images/feature-music.webp)

**Touch it.** Interactive effects (blobs, clouds, particles, ripples, smoke) drift by themselves and follow a finger on a pad: in a window on the computer, or full screen on a phone from the Remote page. Several people can play at once. With **Paint**, they paint with light: glow, neon and smoke brushes, a colour wheel and a palette.

![Touch Smoke in white and red: the smoke a finger stirred, curling across the prism and the diamond, with Interact in the effect's Parameters](docs/images/feature-touch.webp)

**Scenes and playlists.** Store looks per zone, with a snapshot of each on its button; the scene playing keeps what you change live. Fade between them, play them in playlists, mix two zones with the X-Fader, their scenes side by side. Keep your show's colours in palettes: change one, and every scene using it follows.

![The Scenes panel: each zone's scenes showing a snapshot of what each plays, then a cue list's and a timeline's tiles in their own rows, each row with its master](docs/images/feature-scenes.webp)

**Colour palettes.** Name your show's colours and keep them in palettes, under Presets in the colour picker: pick one and the effect's colour stays linked to it. Change it once, and every layer and scene using it changes with it. Start from a mood or from colour theory round a hue.

![The colour picker open over the stage: Color 1 linked to Stage red from the Festival palette, with the Festival, Sunset and Ice palettes under the presets](docs/images/feature-palettes.webp)

**Cue lists and a timeline.** Run a show cue by cue with GO: each cue plays or stops scenes, sets levels and effects' controls over its fade, and can go on by itself. Or lay scenes on a timeline, a track per zone, in time with your music on as many audio tracks as you need, with eased fades, lanes, loops, markers and a track per control with keys; its tempo is found in the audio. Both can open in a window of their own, or sit as tiles in the Scenes panel, next to your scenes.

![The Timeline: the audio with markers, a head per zone over scene clips showing their snapshots with their opacity line and fade ramps, one clip unfolded with a track for its speed and a colour band, the ruler in bars and the playhead in red](docs/images/feature-timeline.webp)

**Send it out.** Art-Net, sACN and DDP together (each controller on its own), each controller patched as the device is set up (universes or pixels per output, or every fixture at its own address), automatic addressing, discovery, 8 or 16-bit and tunable white fixtures, dimming curves, a Channel monitor in its own window and test patterns to check the installation on site.

![The Patch panel: two controllers, one on Art-Net and one on DDP with its outputs set by pixels, with their fixtures and channels](docs/images/feature-patch.webp)

**Control it live.** MIDI controllers, OSC apps (TouchOSC, QLab, Resolume, TouchDesigner…) and lighting desks over DMX in (Art-Net or sACN), all learnt the same way, with a patch bay and Flash pads (see [MIDI, OSC and DMX in](docs/midi-mapping.md)); phones and tablets on the network, and HTTP triggers for show control software.

<table>
<tr>
<td width="68%"><img src="docs/images/feature-midi.webp" alt="The Control window's patch bay: OSC addresses and DMX in channels wired to the master, blackout, zone levels, a cue list and a macro"></td>
<td width="32%"><img src="docs/images/feature-phone.webp" alt="The Remote page on a phone: each zone with its level, its playlist and its scenes"></td>
</tr>
</table>

**Black or white.** Black by default, so the light on the stage is the brightest thing on screen; white for daylight, in one click.

![JGPix in its white look, with the same show on the black stage](docs/images/app-white.webp)

## Download

JGPix has no downloads of its own yet: [build the app](docs/user-guide.md#building-the-apps), or run it from the source ([below](#run-from-the-source-linux-raspberry-pi-any-computer)). The downloads on nouPix's page are the original app, without Player mode.

| Computer | File the build makes | Needs |
|---|---|---|
| Windows | `JGPix-…-windows-setup.exe` | Windows 10 or newer |
| Mac with Apple silicon (M1 or newer) | `JGPix-…-macos-apple-silicon.dmg` | macOS 12 or newer |
| Mac with an Intel processor | `JGPix-…-macos-intel.dmg` | macOS 12 or newer |
| Linux (or any computer) | no app: run it from the source | Python 3.8 or newer, and Chrome, Edge or Chromium |

On a Mac, open the `.dmg` and drag JGPix onto Applications. The apps aren't signed, so the first time:

- **Windows:** SmartScreen says it protected your PC. Click **More info → Run anyway**.
- **macOS:** click **Done** on the warning, then **System Settings → Privacy & Security → Open Anyway**.

On Windows, allow JGPix through the firewall on private networks when asked, or node discovery won't work. To follow the music, allow the microphone (or the sound input you choose) the first time you listen, in Settings → Tempo.

JGPix can be installed beside the original nouPix: see [Beside the original nouPix](docs/user-guide.md#beside-the-original-noupix).

## Run from the source (Linux, Raspberry Pi, any computer)

You need Python 3.8 or newer and Chrome, Edge or Chromium. Then run:

```
python3 noupix.py
```

On Windows or macOS you can also double-click `start-noupix.bat` or `start-noupix.command`. Keep the terminal open: closing it stops the output. `python3 noupix.py --help` lists the options, for example `--bind-ip 2.0.0.10` to send from a specific network card.

## Learn it

The PDFs and the pictures come from the original nouPix, so they show its name.

- **[Getting started guide (PDF)](docs/nouPix-getting-started.pdf):** from an empty project to a running show, step by step, with pictures.
- **[MIDI, OSC and DMX in](docs/midi-mapping.md)** ([PDF](docs/JGPix-midi-mapping.pdf)): learn your controller, OSC app or lighting desk, macros for all zones or one zone, how each mapping moves, the patch bay.
- **[User guide](docs/user-guide.md):** everything JGPix does, in detail.
- **[Player mode](docs/player.md):** permanent installations that run by themselves, on a date schedule.
- **[Recording](docs/recording.md):** the output in a file, for Player mode on a small computer for Falcon Player (.fseq) and for Advatek PixLite controllers (.scn).
- To see it working first: **Project ▾ → Load demo layout**, or open one of the [examples](examples/).

## For developers

The interface is a web page (`index.html`, `css/`, plain scripts in `js/`, no build step); `noupix.py` (Python, standard library only) serves it and sends Art-Net, sACN and DDP; `desktop/` is the Electron app around both (`cd desktop && npm install && npm start`). [CLAUDE.md](CLAUDE.md) describes the architecture and the conventions. Tests: `python3 tests/run_tests.py --quick`. Releases are built by GitHub when a `v<VERSION>` tag is pushed.

## Support nouPix

JGPix is built on nouPix, which nouled studio makes in spare time and gives away. If it helps your work, you can support nouPix on **[GitHub Sponsors](https://github.com/sponsors/nouled-studio)**.

## Licence and credits

JGPix is based on [nouPix](https://github.com/nouled-studio/nouPix) by nouled studio, changed since December 2026 (Player mode, recording, Syphon and Spout in, the name, the update check).

GNU Affero General Public License 3.0 (AGPL-3.0, see `LICENSE`), © 2026 nouled studio. Anyone may use, change and share it, and sell it too, but whoever passes it on, changed or not, or lets people use a changed copy over a network, must give them its full source under the same licence. Until 17 October 2026 the code was under GPL-3.0; copies taken before then keep that licence. The look and the logo are described in [docs/brand.md](docs/brand.md) and the [brand guide (PDF)](docs/nouPix-brand-guide.pdf). The fonts are Saira, Chakra Petch and JetBrains Mono (SIL Open Font License, `css/OFL.txt`). The ISF renderer is [interactive-shader-format](https://github.com/Vidvox/interactive-shader-format-js) by VIDVOX (ISC licence).
