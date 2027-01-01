<p align="center">
  <img src="MacroPad.png" width="140" alt="MacroPad logo">
</p>

# Stream Deck

A DIY stream deck built with an Arduino Nano: 14 programmable buttons and a rotary volume knob, configured through a desktop app called **MacroPad**. Works on Windows and Arch Linux (GNOME and Caelestia).

## Screenshots

### Arch Linux
![MacroPad on Arch Linux](screen_arch.png)

### Windows
![MacroPad on Windows](screen_windows.png)

## Features

- 14 buttons, each set from the app with no config editing
- Open a website in the default browser or a chosen browser profile
- Launch installed apps, detected automatically with their icons
- Media controls: play/pause, next, previous, mute and volume
- Knob: turn for volume, press to mute
- Runs in the system tray, with an option to pause the buttons
- Start on login, auto-connect and disconnect notifications
- Website logos fetched and cached automatically

| Supported browsers | |
|---|---|
| Windows | Chrome, Edge, Brave, Firefox |
| Arch | Chrome, Chromium, Edge, Brave, Firefox, Zen |

## Hardware

- Arduino Nano
- Rotary encoder module with push switch (such as KY-040)
- Up to 14 push buttons
- USB data cable and jumper wires

### Wiring

| Nano pin | Connects to |
|---|---|
| D2 | Encoder SW |
| D3 | Encoder DT |
| D4 | Encoder CLK |
| 5V | Encoder + |
| GND | Encoder GND and one leg of every button |
| D5 to D12 | Buttons 1 to 8 |
| A0 to A5 | Buttons 9 to 14 |

No resistors are needed for the buttons, as the sketch uses internal pull-ups.

### Upload the sketch

Open `stream_deck_arduino/stream_deck.ino` in the Arduino IDE, select **Arduino Nano** and your port, then upload. Some clone boards need **ATmega328P (Old Bootloader)**.

## Windows

### Install

Download `MacroPad_Setup.exe` from the **Releases** page and run it. Python is not required. Windows may warn about an unknown publisher, as the installer is not code-signed. Some Nano clones also need the CH340 driver.

The app starts hidden in the tray by default. Double-click the tray icon to open it.

### Run from source

```
cd windows
pip install -r requirements.txt
python main_windows.py
```

### Build the installer

Requires [Inno Setup](https://jrsoftware.org/isinfo.php) 6.3 or newer.

```
cd windows
python -m PyInstaller --noconfirm --windowed --name MacroPad --icon MacroPad.ico --add-data "../MacroPad.png;." main_windows.py
```

Then open `installer.iss` in Inno Setup and press **Compile**. The installer is created in `windows/installer/`.

## Arch Linux

```
cd arch
python main_arch.py
```

Use the system Python, not a virtual environment. On first run, the app installs missing packages, adds you to the `uucp` group and creates a launcher entry. **Log out and back in once** afterwards.

- **GNOME:** the tray uses the AppIndicator extension, which the app installs.
- **Caelestia:** enabling **Start on login** adds a block to `~/.config/caelestia/hypr-user.lua`.

If you move the project folder, run the app again and toggle **Start on login** off and on.

## Usage

1. The app connects to the Nano automatically. You can also pick a port and click **Connect**.
2. Pick a button and choose Website, App or Media control.
3. Click **Test**, then **Save**.
4. Open **Settings** to change startup, tray, notification and volume step options.

## Testing the connection

Quit MacroPad from the tray and close the Arduino Serial Monitor, then run `test_windows.py` or `test_arch.py` from its folder.

| Message | Meaning |
|---|---|
| `1` to `14` | Button pressed |
| `M` | Knob pressed |
| `V_<number>` | Knob turned |

## Settings location

- Windows: `%APPDATA%\MacroPad\`
- Arch: `~/.config/MacroPad/`

## Privacy

Website logos are downloaded from Google's favicon service, so Google receives the domain names you assign.

## Project structure

```
├── arch/
│   ├── main_arch.py
│   ├── test_arch.py
│   └── ui.py
├── stream_deck_arduino/
│   └── stream_deck.ino
├── windows/
│   ├── installer.iss
│   ├── MacroPad.ico
│   ├── main_windows.py
│   ├── requirements.txt
│   ├── test_windows.py
│   └── ui.py
├── .gitignore
├── MacroPad.png
├── screen_arch.png
├── screen_windows.png
└── README.md
```