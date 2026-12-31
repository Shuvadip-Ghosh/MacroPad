# Stream Deck

A DIY stream deck built with an Arduino Nano: 14 programmable buttons and a rotary volume knob, configured through a desktop app called **MacroPad**. Works on Windows and Arch Linux.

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
- Website logos fetched and cached automatically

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

## Upload the sketch

Open `stream_deck_arduino/stream_deck.ino` in the Arduino IDE, select **Arduino Nano** and your port, then upload. Some clone boards need **ATmega328P (Old Bootloader)**.

## Run on Windows

Install Python, then:

```
pip install pyserial pynput PySide6
cd windows
python main_windows.py
```

Some Nano clones also need the CH340 driver.

## Run on Arch Linux

```
cd arch
python main_arch.py
```

On first run, the app installs missing packages and adds you to the `uucp` group for serial access. **Log out and back in once** afterwards. Use the system Python, not a virtual environment.

## Usage

1. Select the Nano's port and click **Connect**.
2. Pick a button and choose Website, App or Media control.
3. Click **Test**, then **Save**.

Close the Arduino Serial Monitor first, as only one program can use the port.

## Testing the connection

Close the app, then run `test_windows.py` or `test_arch.py` from its folder to check what the Nano sends.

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
│   ├── main_windows.py
│   ├── test_windows.py
│   └── ui.py
├── screen_arch.png
├── screen_windows.png
└── README.md
```
