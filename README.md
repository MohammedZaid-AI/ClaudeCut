# ClaudeCut

ClaudeCut lets Claude run a real CNC router.

You give Claude a prompt with the job values. Claude designs the signboard and writes a G-code `.tap` file. An ESP32-S3 acts like a USB pen drive and holds the file. The machine reads it from its USB socket. An Arduino with an LCD screen shows the live status. A person still presses the green start key, so a human always gives the final yes.

Target machine: a 1325 CNC router with an 8 by 4 feet bed and a Weihong NK105 G2 handheld controller.

## How it works

```
Prompt with job values
        |
Claude runs signboard_cnc.py
        |
JOB.TAP  (ArtCAM style G-code)
        |
ESP32-S3  shows up as a pen drive named CLAUDECN
        |
NK105 controller reads JOB.TAP
        |
Arduino Mission Control screen shows the status
        |
Operator sets XY zero and Z zero, then presses start
```

## What is in this repo

| Folder or file | What it does |
|---|---|
| `signboard_cnc.py` | Makes the signboard design, the `.tap` G-code file and a preview image |
| `esp32-drive/esp32_drive/` | ESP32-S3 firmware that pretends to be a USB pen drive with JOB.TAP on it |
| `esp32-drive/make_disk.py` | Puts a `.tap` file into a small disk image for the ESP32 |
| `mission-control/mission_control/` | Arduino Uno sketch for the LCD Keypad Shield status screen |
| `mission-control/test_mission_control.py` | Tests the Arduino screen from a laptop over USB serial |
| `examples/` | A hand sized test job and its preview |

## 1. Make a job file

Install the two Python packages:

```
pip install -r requirements.txt
```

Every job value comes from the admin. Nothing about the board is fixed in the code.

```
python signboard_cnc.py --text ZAID --width 150 --height 100 \
  --sheet-width 300 --sheet-height 200 --thickness 8 --carve-depth 1 \
  --border --border-inset 6 --margin 15 --name test_small
```

Or let it ask for each value one by one:

```
python signboard_cnc.py --ask
```

The script checks the values before it writes anything. The board must fit on the sheet, the sheet must fit on the bed, and the carve depth must be less than the thickness. It shows a summary and asks for a yes.

Main options:

| Option | Meaning | Default |
|---|---|---|
| `--text` | Signboard text | asked |
| `--width`, `--height` | Board size in mm | asked |
| `--sheet-width`, `--sheet-height` | Size of the sheet loaded on the machine in mm | same as board |
| `--thickness` | Material thickness in mm | 18 |
| `--carve-depth` | Engrave depth in mm | 3 |
| `--border`, `--border-inset` | Engraved border and its gap from the edge | off, 15 |
| `--profile-cut`, `--pass-depth` | Cut the board out, and depth per pass | off, 4 |
| `--feed-xy`, `--feed-z` | Cutting and plunge speed in mm per minute | 1200, 600 |
| `--spindle-rpm` | Spindle speed | 11000 |
| `--center` | Put the design in the middle of the sheet | off |
| `--yes` | Skip the final yes question | off |

The design always starts at the bottom left zero, X0 Y0, unless `--center` is used. The output follows the same style as ArtCAM files for the NK105: `T1M6`, safe height Z50, spindle start, the moves, and `M30` at the end.

## 2. ESP32-S3 pen drive

Put the job into the firmware:

```
cd esp32-drive
python make_disk.py ../examples/test_small.tap JOB.TAP > esp32_drive/disk_image.h
```

Upload `esp32_drive/esp32_drive.ino` with Arduino IDE:

| Setting | Value |
|---|---|
| Board package | esp32 by Espressif, version 3.3.11 |
| Board | ESP32S3 Dev Module |
| USB Mode | USB OTG (TinyUSB) |
| USB CDC On Boot | Disabled |
| Flash Size | 4MB |
| PSRAM | QSPI PSRAM |
| CPU Frequency | 80MHz |

In pen drive mode the board has no COM port. To upload again, hold the BOOT button while you plug it in, then pick the new port.

LED colours: blue means waiting, green means a host is connected, a white flash means the file is being read, purple means START came from the Arduino.

## 3. Arduino Mission Control

Upload `mission-control/mission_control/mission_control.ino` to an Arduino Uno with an LCD Keypad Shield. Pick Arduino UNO as the board for this one.

Wiring:

| ESP32-S3 pin | Arduino shield socket |
|---|---|
| TX | A1 |
| GND | GND, the socket next to VIN |

Do not put the ground wire in RST. That holds the Arduino in reset and the screen goes blank.

Messages from the ESP32 at 9600 baud:

| Message | Screen shows |
|---|---|
| `STATUS:line1\|line2` | Work in progress |
| `READY:line1\|line2` | Job is ready |
| `DONE:line1\|line2` | Job finished |

When the state is READY, the SELECT button sends `START`.

## Safety

The ESP32 only hands over a file. It never presses start. The operator sets XY zero and Z zero on the NK105, checks the job, and presses the green start key. Test new files with the spindle off first, on a small offcut, with a hand on the stop button.

## Status

Done: G-code in ArtCAM style, ESP32 pen drive with JOB.TAP, Arduino status screen linked to the ESP32.

Next: test on the NK105 with the spindle off, send new files from the laptop to the ESP32 without uploading firmware again, and add cutter size handling for through cuts.

## Author

Mohammed Zaid ([MohammedZaid-AI](https://github.com/MohammedZaid-AI))
