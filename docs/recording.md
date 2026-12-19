# Recording: the output in a file

JGPix can record what it sends to the lights, frame by frame, every universe. A recording plays back with nothing to draw: no effects, no video, no graphics card. Use one so a small computer can run an installation in [Player mode](player.md), or export it for Falcon Player (FPP) or an Advatek PixLite.

Patch your fixtures first. Without a controller in the Patch tab nothing goes out, so there is nothing to record.

## Record

Press **Rec** in the top bar, or choose **Project → Record…**. While one is made, the same button shows its time. Press it to stop.

**A video.** Plays the video from its first frame, records the lights with it, and stops when the video ends. It is also on the video itself: **Record this video…** in the Content tab, and in its right-click menu under Sources. The recording is as long as the video, to the frame, with its start and end trims and its speed. If the video isn't playing, the selected zone shows it meanwhile and then goes back to what it played. Other zones are recorded as they play.

**Live.** Records what goes out, whatever you do meanwhile, until you press Stop. It ends by itself after an hour. Use this for anything that follows music, a camera, a stream or a finger.

**Render.** Draws a scene frame by frame, each in its own time. Nothing is dropped, even on a slow computer. The lights hold still until it is done. How it loops:

- **Find the perfect loop.** Give the shortest time you want (**At least**, 10 seconds at first). JGPix draws the scene until it comes back to its first frame after that time, then records exactly that much, so the end runs straight into the start. It compares two seconds of frames, not one: a pulse shows the same brightness on its way up and on its way down. When the pattern's length falls between two frames, it plays very slightly faster or slower so that it fits.
- Many effects never repeat exactly: noise, clouds, fire, rain, twinkles. After **Look up to** (120 seconds at first) JGPix takes the place that came closest and fades the last second into the first. The message at the end says which of the two you got. Looking can take a minute; **Stop** in the top bar ends it.
- **Set the length.** Exactly the length you give. **Loop blend** fades the last seconds into the first. Use 0 for a look that already loops, or a whole video.

Only Render finds the loop. What is recorded live has the small irregularities of real time, so no two rounds are quite alike. To get a perfect loop, store the look as a scene and render that.

The frame rate is 20, 25, 40 (the usual) or 50 a second. The master's level is part of the recording, and so are dimmers, gamma and white.

If JGPix stops in the middle, the file is kept up to its last second. It shows in the list as cut short: press **Recover**. JGPix won't record with less than 2 GB free on the disk.

## Trigger another recorder (ENTTEC S-Play)

An S-Play can't import a show. It records the Art-Net or sACN it hears, and can start and stop when a DMX channel passes a threshold. JGPix can send that channel for you, so its recording starts with the video and stops when the video ends.

1. In the Record window, choose **A video** (or **Live**) and tick **Trigger another recorder**.
2. Set **Universe** and **Channel** to the ones the S-Play watches. Choose a channel with no pixels on it. It starts as Art-Net universe 31, channel 1: the 32nd and last universe of an S-Play.
3. **Value** is what the channel goes to while recording: 255 at first. It is 0 for a moment before, and 0 again after.
4. On the S-Play, set the start and stop threshold anywhere between, such as 128. Press **Test** to check: the channel is 0 for a second, 255 for a second, then 0.
5. Press **Record**. JGPix makes its own recording at the same time.

- **To** is the S-Play's address. Leave it empty to send the trigger to the same addresses as your controllers.
- **Start early** sends the trigger before the video plays, with its first picture held meanwhile. Use it if the S-Play misses the beginning.
- Art-Net counts universes from 0, and some devices show them one higher. If Test does nothing, try the next universe up or down. sACN counts from 1.
- Pressing Stop, or closing JGPix, also sends 0.
- **Render** has no trigger: it isn't played in real time.

## Check a recording

Press **Play** on a recording in the Record window. It shows one universe at a time, a square for each pixel in the order of its channels, in the colours the lights get. Choose the universe, pause, or drag the slider to any moment. This is on the screen only: nothing goes to the lights.

## Where recordings go

The folder is in the Record window. At first it is `JGPix/Recordings` in your Documents folder. Type another, or press the folder button beside it to choose one. A recording replaces the one with the same name. To play a recording in Player mode, copy it into the player's `recordings` folder (below), or choose that folder here.

## Play them in Player mode

1. Put the recording in a folder named `recordings` inside the player's folder.
2. Name it like the preset it stands for. A recording named `Holiday` plays whenever the schedule asks for `Holiday`.

The schedule doesn't change. Presets with no recording still play live. A recording can also be a preset of its own: its name is in the schedule editor's list, whether the show has such a scene or not.

Recordings loop, and fade over one second from one to the next. The player's bridge plays them itself, so the lights go on even when its window is closed. You can add, replace or remove one while the player runs.

A recording belongs to the patch and layout it was made with. It plays to the controllers as they were then. Change either in the show, and the status page tells you to record again.

A recording that can't be read is left out: its preset plays live, and the status page names the file.

## Export for Falcon Player (.fseq)

In the Record window, press **Export** on a recording and choose **Falcon Player (.fseq)**. Tick the controllers that FPP drives. The `.fseq` goes in the folder under **Exports to**, with a table, `<name> channels.csv`. At first that is `JGPix/Exports` in your Documents folder; type another, or press the folder button beside it to choose one.

Every universe takes 512 channels in the file, one after another from channel 1: the controllers in their order, then each one's universes in theirs. In FPP, give each universe in **Channel Outputs** the start channel from the table, and 512 channels. The table counts sACN universes from 1 and Art-Net from 0, as the controllers do.

The file is plain by default, the kind every FPP version reads. **Compress** makes it smaller (zlib).

## Export for a PixLite (.scn)

Advatek's PixLite Mk3 controllers play scenes from a microSD card by themselves. The feature is called SHOWTime. Press **Export** on a recording, choose **PixLite (.scn)** and pick the controller. Each controller gets a file of its own, in the folder under **Exports to**. Upload it on the PixLite's own page.

- Patch the controller as the PixLite is: the same outputs, with the same pixels on each. The window lists what is on each output before you export.
- Pixels have to be 8-bit RGB, at most 1,020 on an output, and patched by universes or pixels (not Man).
- Colours are saved in the order JGPix sends them.

Advatek doesn't publish this format. It was worked out from a file made by their SHOWTime Studio, and JGPix makes that file again byte for byte. That file has four full outputs of RGB pixels. Try other set-ups on your controller before you count on them.

## The file (.npxrec)

One file, with the pixel map it was made for. All numbers are little endian.

| Part | What is in it |
|---|---|
| Start, 40 bytes | `NPXREC` and the bytes 0 and 1, then five numbers: the header's length, a frame's length, frames in a block, frames in all (32 bits each), and where the index is (64 bits). The last 8 bytes are 0. |
| Header | JSON: the name, `fps`, `universes` (address, number from 0, protocol, controller, how many channels, and where they start in a frame), and `fixtures`, each with its pixels' places on the canvas (`points`), their colour order, and the channel where each pixel starts (`ch`, −1 unpatched). `outputs` has the same channels by controller and output |
| Blocks | One second each: two 32-bit numbers (frames, length), then the frames, zlib |
| Index | How many blocks, then for each: where it is (64 bits), its first frame and its frames (32 bits each) |

A frame is every universe's channels, one after another, as they went out. `python3 recording.py FILE` prints what a recording holds.
