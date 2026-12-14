# Player mode: permanent installations

Player mode is JGPix without the editor. It opens one show, plays the preset its schedule asks for, and carries on by itself after a power cut. A small status page shows on the computer and on any phone on the same network.

The original nouPix doesn't have it. Build the app from this repository ([Building the apps](user-guide.md#building-the-apps)), or run it from the source. Use the app for an installation: it also recovers by itself when the bridge stops or the page hangs.

## Set it up

1. In the normal JGPix, make the show. Give each look the same scene name in every zone (see [Presets](#presets)).
2. Make a folder for the player, for example `JGPix Player` in your home folder.
3. Save the show there as `show.noupix`. If it uses images, videos or audio, export a package instead: `show.noupixpkg`.
4. Start it. From the source:

   ```bash
   python3 noupix.py --player "$HOME/JGPix Player"
   ```

5. Press **Edit schedule** and choose what plays every night. Until there is a schedule, the lights stay off.

On a Mac with the app, the **JGPix Player** icon starts it. It uses the `JGPix Player` folder in your home folder (or `nouPix Player`, the name from before). If there is none, it asks for the folder once and remembers it. Hold **Option** while it opens to choose another. Quit JGPix first: the editor and the player can't run at the same time.

The player's screen shows your fixtures live, in the colours they get. When the schedule has them off, they show as faint grey dots. The picture never holds the lights up: on a slow computer it updates less often instead.

To change the show, replace its file and start the player again. The player never writes to it. To get out, press **Quit player** on its screen. Run from the source, the player opens its window again when you only close it. Don't run the normal nouPix at the same time: both would send to the lights.

| Option | What it does |
|---|---|
| `--player=FOLDER` | Player mode, with this folder |
| `--status-port=8090` | The status page's port on the network; 0 for none |
| `--bind-ip=2.0.0.10` | The network card to send from, as in the normal app |

## Presets

A preset is one look for the whole installation. Preset `Holiday` plays the scene named `Holiday` in every zone that has one, with that scene's fade. A zone without that scene plays its playlist of that name. A zone with neither goes dark. Capitals don't matter.

`OFF` fades every zone to black and keeps sending black, so controllers don't hold the last frame.

### Recordings

A weak computer can play recordings instead of drawing. Put a recording named `Holiday` in a folder named `recordings` inside the player's folder, and it plays whenever the schedule asks for `Holiday`. The schedule stays as it is, and presets without a recording play live. [Recording](recording.md) says how to make them.

## The schedule

**Edit schedule**, on the player's own screen, has everything:

- **Every night:** the preset, and when it goes on and off. Leave both times empty for all day.
- **Exceptions:** a date, a day every year or a holiday, for one night or through a last night. Empty times are the same as every night's. Where two exceptions cover the same night, the lower one plays; drag one by its handle to move it.
- **The month:** what plays each night, as you edit. Click a night to see which row decides it. **+ Exception** then starts on that night.

Presets to choose from are the ones in the show. Nothing changes on the lights until you press Save. Mistakes are told at their row.

### The file

The rules are kept in `schedule.csv`, in the player's folder. The editor writes it, and it is also what Import reads and Export writes. [`examples/schedule.csv`](../examples/schedule.csv) is one to start from.

```csv
rule,start,end,preset,on,off,note
default,,,Warm White,16:30,23:00,Every day unless a lower row matches
range,*-12-01,*-12-26,Holiday,16:00,00:30,Every year
range,thanksgiving+1,*-11-30,Winter,,,Empty times are the default's
holiday,july-4,,Fireworks,20:00,01:00,
range,2027-02-01,2027-02-05,OFF,,,Maintenance
```

- **The lowest row that covers a date wins.** Put exceptions at the bottom. Sorting the rows in a spreadsheet changes what plays.
- **`default`** is every other day. There must be exactly one.
- **Dates** are one day (`2027-02-01`), a day every year (`*-12-01`), or a holiday, with days added or taken away if you like (`thanksgiving+1`, `easter-2`). Leave `end` empty for a single day.
- **Times** are the computer's local time. Leave them empty for the default's. A default with no times plays all day.
- **A night belongs to the date it starts on.** With `20:00` to `01:00` on July 4, the lights go off at 01:00 on July 5.
- **`note`** shows on the status page and in the log.

Excel may rewrite dates and times when it saves. `2/1/2027` and `4:30 PM` work too.

Holidays (US): `new-year`, `mlk-day`, `valentines-day`, `presidents-day`, `st-patricks-day`, `easter`, `mothers-day`, `memorial-day`, `juneteenth`, `fathers-day`, `july-4`, `labor-day`, `indigenous-peoples-day`, `halloween`, `veterans-day`, `thanksgiving`, `christmas-eve`, `christmas`, `new-years-eve`. They are the days themselves, not the weekdays they are observed on. Give any other holiday its dates.

### Import and export

Both are on the player's own screen, not on the phone. Import shows any mistakes by line, or the next 30 nights, before it replaces anything.

You can also change `schedule.csv` in the folder with another program; it is read again at once. If it has a mistake, the last good schedule goes on and the status page says which line is wrong.

## After a power cut or a clock change

The player works out what should play from the rules and the clock, every half second. It remembers nothing, so it doesn't matter when it starts, or whether the clock is set right a minute later. When daylight saving ends, the hour that comes twice counts once.

## The status page

Open `http://<the computer's address>:8090/` on a phone on the same network. It shows the preset, the next change and whether frames go out. It can't change anything, and needs no password.

The line beside Output is white when all is well, orange for something to look at, red when the lights are probably wrong. JGPix can tell that it sends frames, not that the LEDs light up.

## The log

`logs/presets-<year>.csv` gets a line for every preset change: the time with its offset from UTC, the preset before and after, the rule, and the reason (`start`, `schedule`, `schedule edited`, `clock changed`, `recordings changed` or `recording stopped`). Technical messages are in `.noupix/noupix.log` in your home folder, from the last start only.

## Start with the computer

The player needs a desktop to draw on, so the computer has to log in by itself. Use an account with nothing else in it.

### macOS

1. **Power:** System Settings → Energy: turn on starting up automatically after a power failure, and stop the Mac from sleeping by itself.
2. **Login:** System Settings → Users & Groups: choose the account under "Automatically log in as". This needs FileVault off, so anyone with the Mac can read its disk.
3. **Start JGPix:** save this as `~/Library/LaunchAgents/jgpix.player.plist`, with your own user name in the folder:

   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
   <plist version="1.0"><dict>
     <key>Label</key><string>jgpix.player</string>
     <key>ProgramArguments</key><array>
       <string>/Applications/JGPix.app/Contents/MacOS/JGPix</string>
       <string>--player=/Users/YOU/JGPix Player</string>
     </array>
     <key>RunAtLoad</key><true/>
     <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
   </dict></plist>
   ```

   It starts at login, and again if it crashes, but not after you quit it. Turn it on now:

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/jgpix.player.plist
   ```

4. **Permissions:** the first time, macOS may ask whether JGPix may use the local network. Allow it, or no frames reach the controllers.

### Windows

1. **Power:** in the computer's BIOS or UEFI, set what happens after a power loss to "On" (often "Restore on AC Power Loss"). In Settings → System → Power, set sleep to Never.
2. **Login:** run `netplwiz`, untick "Users must enter a user name and password", and type the password once. If the tick box isn't there, first turn off "only allow Windows Hello sign-in" in Settings → Accounts → Sign-in options.
3. **Start JGPix:** copy the JGPix shortcut, open the copy's Properties, and add the folder at the end of Target, after the closing quote if there is one:

   ```text
   --player="C:\Users\YOU\JGPix Player"
   ```

   Press Win+R, type `shell:startup`, and put the shortcut in that folder.
4. **Firewall:** the first time, allow JGPix on private networks, so phones can open the status page.

### Before you leave

Pull the plug, put it back, and touch nothing. The right preset should play, and the log should have a new `start` line.
