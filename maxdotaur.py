import hashlib
import time
import random
from io import BytesIO

import requests
import subprocess
import streamlit as st
import usb.core
import sentry_sdk
import os
from csv import reader

import sys
sys.path.append(os.path.join(os.path.dirname(__file__), "mindotaur"))

from mindotaur.printer_controller import PrinterController

sentry_sdk.init("https://68d0734dc68a488686e602fdcc9f24c6@glitchtip.pawprintprototyping.org/1")

def sync_fortunes():
    # download url without the api and save it as "Zoltaur Content - Fortunes.csv"
    # https://docs.google.com/spreadsheets/d/1RKZ2DiraWJRNGdbQQWyh1Wfb_7i5DOR7HRSeDCfzJOo/export?format=csv
    url = "https://docs.google.com/spreadsheets/d/1RKZ2DiraWJRNGdbQQWyh1Wfb_7i5DOR7HRSeDCfzJOo/export?format=csv"
    response = requests.get(url)
    if response.status_code == 200:
        with open("Zoltaur Content - Fortunes.csv", "wb") as file:
            file.write(response.content)
        st.success("Fortunes CSV file downloaded successfully.")
    else:
        st.error("Failed to download fortunes CSV file.")

def reset_wled():
    """Set RTS high then low to reset the WLED controller"""
    import serial
    try:
        ser = serial.Serial('/dev/esp32_wled')  # adjust as necessary
        ser.setRTS(True) # type: ignore
        time.sleep(1.0)
        ser.setRTS(False) # type: ignore
        ser.close()
    except serial.SerialException:
        st.error("Could not open serial port to reset WLED controller.")

def startup_control():
# run systemctl to start the control process
    subprocess.run(["systemctl", "--user", "start", "control.service"])

def shutdown_control():
    subprocess.run(["systemctl", "--user", "stop", "control.service"])

def get_usb_details(device: usb.core.Device) -> str:
    if device is None:
        return "Device not found."
    
    details = []
    details.append(f"Vendor ID: {hex(device.idVendor)}") # type: ignore
    details.append(f"Product ID: {hex(device.idProduct)}") # type: ignore
    details.append(f"Bus: {device.bus}")
    details.append(f"Address: {device.address}")
    details.append(f"Port Numbers: {device.port_numbers}") # type: ignore
    details.append(f"Speed: {device.speed}")
    
    return "\n".join(details)

def cache_image(row):
    fortune = row[0]
    if fortune != "":
        if PrinterController.contains_url(fortune):
            urls = PrinterController.extract_urls(fortune)
            for url in urls:
                if PrinterController.is_image_url(url):
                    try:
                        response = requests.get(url)
                        img_content = BytesIO(response.content)
                        md5_hash = hashlib.md5(url.encode('utf8')).hexdigest()
                        with open(os.path.join("cache", md5_hash), 'wb') as f:
                            f.write(img_content.read())
                    except Exception as e:
                        st.error(f"Failed to fetch image from URL {url}: {e}")

st.title("Zoltaur Control Panel")
# Live graph of the system temperature
with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
    temp_degC = int(f.read().strip()) / 1000
st.metric("System Temperature", f"{temp_degC:.1f} °C")
if temp_degC > 85:
    st.error("Critical: System temperature is too high, CPU will be very throttled!")
elif temp_degC > 80:
    st.warning("Warning: System temperature is high, CPU will be throttled")

# see if the control process is running
process_running = subprocess.run(["systemctl", "--user", "is-active", "--quiet", "control.service"]).returncode == 0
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
    [0x2341, 0x0042, "Arduino Uno"]
]

for vid, pid, name in usbdevs:
    device = usb.core.find(idVendor=vid, idProduct=pid)
    if device:
        st.success(f"{name}: Connected! {get_usb_details(device)}") # type: ignore
    else:
        st.error(f"{name}: Not Connected")

st.button("Reset WLED Controller", on_click=reset_wled) 

# See how many fortunes there are in the CSV file
fortune_file_path = "Zoltaur Content - Fortunes.csv"
if os.path.exists(fortune_file_path):
    mtime = os.path.getmtime(fortune_file_path)
    # only refresh the fortunes if the file has changed
    if 'fortune_file_mtime' not in st.session_state or st.session_state.fortune_file_mtime != mtime:
        st.session_state.fortune_file_mtime = mtime
        st.session_state.fortunes = []
        st.session_state.fortune_count = 0
        with open(fortune_file_path, "r") as file:
            csv_reader = reader(file)
            st.session_state.fortune_column_names = csv_reader.__next__()
            csv_reader.__next__()
            for row in csv_reader:
                cache_image(row)
                st.session_state.fortunes.append(row)
                st.session_state.fortune_count += 1
    random_fortune = random.choice(st.session_state.fortunes) if st.session_state.fortunes else ""
    st.info(f"Number of fortunes available: {st.session_state.fortune_count}")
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

# create a searchable table of the fortunes
if 'fortunes' in st.session_state and st.session_state.fortunes:
    import pandas as pd

    df = pd.DataFrame(st.session_state.fortunes, columns=st.session_state.fortune_column_names)
    st.dataframe(df)

st.button("Sync Fortunes from Google Sheets", on_click=sync_fortunes)

printer = PrinterController(port="usb://0x04b8:0x0202")
st.button("Print random fortune", on_click=printer.print_fortune)
ti = st.text_input("Enter text to print:", value=None, key="print_text_input")
if st.session_state.get("print_text_input"):
    printer.print_emoji_text(st.session_state.print_text_input)
    st.success("Text sent to printer.")
    printer.cut()

if os.path.isfile("bw_canvas.bmp"):
    st.image("bw_canvas.bmp", caption="Last printed image preview")

printer.close()

st.info(f"Random fortune example: {random_fortune[0] if random_fortune else 'No fortunes available.'}")
time.sleep(5)
st.rerun()
