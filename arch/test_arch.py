import glob, grp, importlib.util, os, shutil, subprocess, time

def check(name, ok, fix=""):
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + ("" if ok else f"  ->  {fix}"))

print("--- Dependencies ---")
for module, package in (("PySide6", "pyside6"), ("serial", "python-pyserial")):
    check(module, importlib.util.find_spec(module), f"sudo pacman -S {package}")
for tool, package in (("playerctl", "playerctl"), ("pactl", "libpulse"), ("xdg-open", "xdg-utils")):
    check(tool, shutil.which(tool), f"sudo pacman -S {package}")

print("\n--- Audio ---")
if shutil.which("pactl"):
    result = subprocess.run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
                            capture_output=True, text=True)
    check("Volume readable", result.returncode == 0, "check that PipeWire or PulseAudio is running")

print("\n--- Browsers found ---")
for exe in ("google-chrome-stable", "chromium", "microsoft-edge-stable", "brave", "firefox"):
    if shutil.which(exe):
        print("  ", exe)

print("\n--- Serial ---")
ports = glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")
check("Nano detected", ports, "replug it or try another USB cable (it must carry data)")
if not ports:
    raise SystemExit

port = ports[0]
allowed = os.access(port, os.R_OK | os.W_OK)
group = grp.getgrgid(os.stat(port).st_gid).gr_name
check(f"Access to {port}", allowed, f"sudo usermod -aG {group} $USER, then log in again")
if not allowed or not importlib.util.find_spec("serial"):
    raise SystemExit

import serial
try:
    with serial.Serial(port, 9600, timeout=1) as ser:
        time.sleep(2)  # the Nano restarts when the port opens
        print("\nPress buttons and turn the knob. Ctrl+C to stop.")
        while True:
            line = ser.readline().decode(errors="replace").strip()
            if line:
                print("Received:", line)
except serial.SerialException as e:
    print("Serial error:", e)
except KeyboardInterrupt:
    print("\nStopped.")
