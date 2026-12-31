# pip install pyserial
import serial
from serial.tools import list_ports

print("Available ports:")
for p in list_ports.comports():
    print(f"  {p.device} - {p.description}")

port = input("Enter the Nano's port (e.g. COM3): ").strip()

with serial.Serial(port, 9600, timeout=1) as ser:
    print("Connected. Press buttons or turn the knob. Ctrl+C to stop.")
    try:
        while True:
            line = ser.readline().decode(errors="replace").strip()
            if line:
                print("Received:", line)
    except KeyboardInterrupt:
        print("\nStopped.")