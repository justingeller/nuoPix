# nouPix: MIDI, OSC and DMX in

Play a project from a MIDI controller, an OSC app or a lighting desk: faders on zone levels and macros, pads and buttons on scenes. This page covers nouPix 1.7.0.

![The Control window: the controllers and the macros with a tab per zone on the left, the mappings in the middle, each with how it moves](images/midi-list.webp)

## 1. Turn it on

1. Click the **MIDI** button in the top bar: the **Control** window opens. Choose **Turn MIDI on**, **Turn OSC on** or
   **Turn DMX in on** (any or all of them). For MIDI the browser may ask whether nouPix can use your MIDI devices: allow
   it. MIDI works in the nouPix app, Chrome and Edge.
2. Your MIDI controllers show under **MIDI**. Untick one to ignore it. They can be plugged in or out at any time.
3. No controller at hand? Open the **Virtual controller** at the foot of the window: on-screen faders and pads that send
   MIDI, OSC or DMX in, as chosen at its head.

**OSC.** In OSC's section: its **Port** (8000 at first). It says where to send: this computer's address and the port.
Point your OSC app (TouchOSC, QLab, Resolume, TouchDesigner…) there.

**DMX in.** In DMX in's section: **Art-Net** or **sACN**, and the **Universe** as your desk counts it. It says when it is
receiving and from where. DMX arriving on another universe is said, with a button to listen there. Another program on
this computer (QLC+ sending to 127.0.0.1) works too.

## 2. Learn a mapping

![Learning: the control just moved waits at the top of the list for what it should move](images/midi-learn.webp)

1. Click **Learn** (the button turns yellow).
2. Move a control on your controller, send an OSC address, or move a channel on your desk.
3. Click what it should move: a slider, a scene, a button, in the Control window or in the main window. Or choose it from
   the control's list, **Choose what it moves…**
4. Press **Esc** or **Stop learning** when you are done.

It works the other way round too: click the target first, then move the control.

- A control can drive several things: learning it onto something new adds to what it drives. **Alt**-click replaces
  them instead.
- Learning a control onto something another control drives takes it over from that control.
- What a control drives shows a thin yellow line and a tag with its name, such as `CC 7`.

## 3. What a control can drive

| Target | What it does |
|---|---|
| Master, a zone's level, a group's dimmer, the X-Fader | A fader sets it |
| Blackout | On or off |
| A scene | A press plays it, with its fade |
| Next scene | A press plays the zone's next scene |
| A playlist | Play and pause |
| A playlist's next step | Each press plays the next step (and starts it) |
| A cue list | A press is its GO, or Back |
| Scene, cue or step by value | The value picks which one: Value = number, or Steps of 5 |
| A timeline | A press plays it from the start |
| Cue lists master, Timelines master | A fader dims the zones that row plays now |
| Tap tempo | Each press is a tap |
| A macro | Speed, Intensity, Saturation, the shared controls: for all zones or one zone (see 4) |
| A colour macro's part | Hue, Saturation or Value (or Red, Green, Blue in RGB mode) |
| A control of an effect | That control in every zone that plays the effect |

## 4. Macros, for all zones or one zone

Every zone has its own macros. The tabs over the macros choose which ones you see and map: **All zones**, or a zone.

- **On a zone's tab**, a control learnt on a macro drives that zone's macro only.
- **On All zones**, it sets that macro in every zone.
- If both are mapped, whichever moved last sets the zone. nouPix says so when you make the second mapping.
- A small **≠** on an All zones slider means some zone has its own value now.
- Macros and controls mapped onto an effect act on **stored scenes only**. Content you put in a zone but haven't stored
  as a scene keeps its own values, so you can prepare a look without the controller moving it.
- A colour picked for one layer in the Content tab stays that layer's until its macro moves again. The small link
  next to its name makes it follow the macro again at once.

## 5. How each mapping moves

Each mapping has its options in its row (or on its wire in the patch bay).

| Control | On | Options |
|---|---|---|
| A fader or knob | Anything with a level | **Pickup**: it takes over once the fader reaches the value (a mark shows where). **Jump**: it goes where the fader is at once. |
| A fader or knob | Something on or off | **Follow**: on while the fader is past the middle. **Toggle**, **Flash**. |
| A button or pad | A scene, next scene | **Press**: plays it. **Flash**: plays while held, and what played before comes back when let go. |
| A button or pad | Something on or off | **Toggle**: each press. **Hold**: on while held. **Flash**: on while held, back as it was when let go. |
| A button or pad | A level | **Toggle**: full, then off. **Hold**: full while held. **Flash**: full while held, back where it was. |

Remove a mapping with its **×**. Every change is a step of undo.

## 6. OSC without learning

Any OSC address can be learnt. These work without learning (**Addresses…** lists them for your project); a zone, scene,
playlist, cue list or timeline by its name or its number from 1:

| Address | Does |
|---|---|
| `/noupix/master 0.8` | The master, 0 to 1 |
| `/noupix/blackout 1` | Blackout on (0 off; nothing: in turn) |
| `/noupix/xfade 0.5` | The X-Fader |
| `/noupix/tap` | Tap tempo |
| `/noupix/zone/Rings/level 1` | A zone's level |
| `/noupix/zone/Rings/scene 2` | A zone's scene (or its name); `/next`, `/stop` |
| `/noupix/zone/Rings/playlist/Show/next` | A playlist's next step (or starts it) |
| `/noupix/cue/Main/go` | A cue list's GO; `/back`, `/stop` |
| `/noupix/group/Rings/level 0.5` | A group's dimmer |
| `/noupix/macro/speed 0.5` | A macro |
| `/noupix/timeline/Show/play` | A timeline from the start; `/pause`, `/stop` |

A number from 0 to 1 moves a fader; a message with no number, or true and false, is a press.

## 7. DMX in on things played

A desk's channel on a fader follows it, with Pickup or Jump. On something played or switched (a scene, GO, Blackout…)
it fires when the channel reaches **at** (128 at first, typed in its row; 255 only at full), and again once it has gone
back down below it. When the desk connects, nothing moves: each channel starts from where it is.

## 8. The patch bay

![The patch bay: controls on the left, wired in yellow to the output, zones and macros in the middle, effects on the right](images/midi-bay.webp)

Switch between **List** and **Patch bay** at the top of the Control window. Both show the same mappings.

- Three columns: your **controls**; what they can drive (**Output**, **Groups**, **Zones** with their scenes and
  playlists, **Macros** with the same tabs); and the **effects** with their controls.
- **Draw a wire** by dragging from a dot to a row, either way round. A yellow wire is a mapping.
- **Click a wire** for its settings (Pickup or Jump, Toggle, Hold or Flash) and **Remove** (or press **Delete**).
- Point at or click a macro to see, in thin wires, which effect controls follow it. Draw one from a macro's dot to
  an effect's control to make that control follow it.
- Drag a control up or down to put your controls in order (the list follows). **×** forgets a control.

## Good to know

- Mappings are saved with the project. **Mappings** in the window's top bar saves them to a file, loads one (in their
  place or as well) or removes them all.
- MIDI's controls are yellow, OSC's cyan, DMX in's violet. With two kinds in use, the head shows **All** or one kind.
- Whether MIDI, OSC and DMX in are on, and which controllers are ignored, belong to the computer.
- On Windows a MIDI port works in one program at a time: close other MIDI software first.
- **Monitor**, on the right of the Control window, shows each message as it arrives: handy to find a control's number.
- The main window listens. Phones and tablets on remote control don't take MIDI, OSC or DMX in.
