import time
import streamlit as st
import usb.core

def startup_control():
    # this runs control.py in mindotaur
    import subprocess
    subprocess.Popen(['python3', 'mindotaur/control.py'])
    time.sleep(2)  # give it a moment to start

def shutdown_control():
    # this stops control.py in mindotaur
    import psutil
    for proc in psutil.process_iter(['name', 'cmdline']):
        if proc.info['name'] == 'python3' or proc.info['name'] == 'python':
            cmdline = proc.info['cmdline']
            if len(cmdline) > 1 and 'mindotaur/control.py' in cmdline[1]:
                proc.terminate()
                proc.wait()
                break

def get_usb_details(device: usb.core.Device) -> str:
    if device is None:
        return "Device not found."
    
    details = []
    details.append(f"Vendor ID: {hex(device.idVendor)}")
    details.append(f"Product ID: {hex(device.idProduct)}")
    details.append(f"Bus: {device.bus}")
    details.append(f"Address: {device.address}")
    details.append(f"Port Numbers: {device.port_numbers}")
    details.append(f"Speed: {device.speed}")
    
    return "\n".join(details)   

st.title("Zoltaur Control Panel")
# Live graph of the system temperature
with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
    temp_degC = int(f.read().strip()) / 1000
st.metric("System Temperature", f"{temp_degC:.1f} °C")

# see if the control process is running
process_running = False
try:
    import psutil
    for proc in psutil.process_iter(['name']):
        if proc.info['name'] == 'python3' or proc.info['name'] == 'python':
            cmdline = proc.cmdline()
            if len(cmdline) > 1 and 'mindotaur/control.py' in cmdline[1]:
                process_running = True
                break
except ImportError:
    st.warning("psutil module not installed; cannot check process status.")
if process_running:
    st.success("Zoltaur Control Process is running.")
    st.button("Stop Control Process", on_click=shutdown_control)
else:
    st.error("Zoltaur Control Process is NOT running.")
    st.button("Start Control Process", on_click=startup_control)

usbdevs = [
    [0x04b8, 0x0202, "USB Printer"],
    [0x0d8c, 0x0014, "Audio Interface"],
    [0x10c4, 0xea60, "WLED Controller"],
    # add arduino here
]

for vid, pid, name in usbdevs:
    device = usb.core.find(idVendor=vid, idProduct=pid)
    if device:
        st.success(f"{name}: Connected! {get_usb_details(device)}")
    else:
        st.error(f"{name}: Not Connected")

# See how many fortunes there are in the CSV file
import os
from csv import reader
fortune_file_path = "Zoltaur Content - Fortunes.csv"
fortune_count = 0
if os.path.exists(fortune_file_path):
    with open(fortune_file_path, "r") as file:
        csv_reader = reader(file)
        csv_reader.__next__()  # Skip header row
        for row in csv_reader:
            fortune_count += 1
    st.info(f"Number of fortunes available: {fortune_count}")
else:
    st.error(f"Fortune file '{fortune_file_path}' not found.")

# See how many audios in each category we have
audio_categories = ['attractions', 'announcements', 'preludes', 'completions']
for category in audio_categories:
    sound_library_path = os.path.join("sounds", category)
    if os.path.exists(sound_library_path):
        sound_files = [f for f in os.listdir(sound_library_path)
                       if os.path.isfile(os.path.join(sound_library_path, f))
                       and f.lower().endswith('.wav')]
        st.info(f"Number of audio files in '{category}': {len(sound_files)}")
    else:
        st.error(f"Audio category folder '{sound_library_path}' not found.")

time.sleep(1)
st.rerun()