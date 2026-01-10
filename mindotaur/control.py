import serial
import json
import time
import gpiozero
import os
import subprocess
import random
import csv
from typing import Optional, Dict, Any
from PIL import Image, ImageFont, ImageDraw
from pilmoji import Pilmoji
import escpos
import escpos.printer

import sentry_sdk
sentry_sdk.init("https://68d0734dc68a488686e602fdcc9f24c6@glitchtip.pawprintprototyping.org/1")

# Arduino Protocol Commands
CMD_READY = "?R"
CMD_HAND_GO_HOME = "!HH"
CMD_HAND_WAVE = "!HW"
CMD_MOUTH_GO_HOME = "!MH"
CMD_MOUTH_TALK = "!MW"


# Ambiences
AMBIENCE_ATTRACT = "attract"
# TODO: add fortune ambience
AMBIENCE_NEUTRAL_FORTUNE= "neutral_fortune"
AMBIENCE_BAD_FORTUNE= "bad_fortune"

#Segments
SEG_BOTTOM = 0
SEG_LEFT = 1
SEG_TOP = 2
SEG_RIGHT = 3
SEG_BUTTON = 4
SEG_BALL = 5
SEG_SCONCES = 6

# USB Printer IDs
VENDOR_ID = 0x04b8
PRODUCT_ID = 0x0202

class ArduinoController:
    """
    Controller for the Arduino device using a custom serial protocol.
    Protocol format: Command[Data]\n
    Data is typically Hex encoded.
    """
    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 1.0):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.ser: Optional[serial.Serial] = None
        self.connect()

    def connect(self):
        """Opens the serial connection."""
        try:
            self.ser = serial.serial_for_url(self.port, self.baudrate, timeout=self.timeout)
            # Allow time for Arduino to reset upon connection
            time.sleep(2)
            self.ser.reset_input_buffer()
            self.ser.reset_output_buffer()
            print(f"Connected to Arduino on {self.port}")
        except serial.SerialException as e:
            print(f"Failed to connect to Arduino: {e}")

    def close(self):
        """Closes the serial connection."""
        if self.ser and self.ser.is_open:
            self.ser.close()

    def _send_command(self, cmd_body: str) -> None:
        if not self.ser or not self.ser.is_open:
            print("Error: Serial port not open")
            return
        
        full_cmd = f"{cmd_body}\n"
        try:
            self.ser.write(full_cmd.encode('ascii'))
            self.ser.flush()
        except serial.SerialException as e:
            print(f"Error sending command: {e}")

    def _read_response(self) -> Optional[str]:
        """Reads from serial, then strips delimiters."""
        if not self.ser or not self.ser.is_open:
            return None

        try:
            response = self.ser.readline()
            if not response:
                return None
            
            response_str = response.decode('ascii', errors='ignore').strip()
            return response_str
            
        except serial.SerialException as e:
            print(f"Error reading response: {e}")
            return None

    def is_ready(self) -> bool:
        """Checks if device is ready. Command: ?R -> ?R X"""
        self._send_command(CMD_READY)
        resp = self._read_response()
        return resp == CMD_READY  + " 1"

    def hand_go_home(self) -> bool:
        """Sends hand to home. Command: !HH -> !HH"""
        self._send_command(CMD_HAND_GO_HOME)
        resp = self._read_response()
        return resp == CMD_HAND_GO_HOME
    
    def hand_wave(self) -> bool:
        """Starts hand waving. Command: !HW -> !HW"""
        self._send_command(CMD_HAND_WAVE)
        resp = self._read_response()
        return resp == CMD_HAND_WAVE
    
    def mouth_go_home(self) -> bool:
        """Sends mouth to home. Command: !MH -> !MH"""
        self._send_command(CMD_MOUTH_GO_HOME)
        resp = self._read_response()
        return resp == CMD_HAND_GO_HOME
    
    def mouth_talk(self) -> bool:
        """Start mouth talking. Command: !MH -> !MH"""
        self._send_command(CMD_MOUTH_TALK)
        resp = self._read_response()
        return resp == CMD_MOUTH_TALK

class WLEDController:
    """
    Controller for WLED via Serial JSON API.
    """
    def __init__(self, port: str, baudrate: int = 115200):
        self.port = port
        self.baudrate = baudrate
        self.ser: Optional[serial.Serial] = None
        self.connect()

    def connect(self):
        try:
            self.ser = serial.serial_for_url(self.port, self.baudrate, timeout=1.0)
            print(f"Connected to WLED on {self.port}")
            # FIXME: this does work, but it might be a coincidence because I haven't dug into how our esp32 board is wired
            if hasattr(self.ser, "setDTR"):
                self.ser.setDTR(False)  # Prevent WLED reset on connect # type: ignore
            if hasattr(self.ser, "setRTS"):
                self.ser.setRTS(False)  # type: ignore
                time.sleep(6) # Wait for WLED to be ready
        except serial.SerialException as e:
            print(f"Failed to connect to WLED: {e}")

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

    def send_json(self, data: Dict[str, Any]):
        """Sends a JSON dictionary to WLED."""
        if not self.ser or not self.ser.is_open:
            return
        
        json_str = json.dumps(data)
        # WLED serial API expects JSON followed by newline
        self.ser.write(json_str.encode('ascii') + b'\n')
        self.ser.flush()

    def setup_segments(self):
        """Configures the WLED segments for the cabinet layout."""
        # TODO: MAP final segments
        payload = {
            "seg": [
                {"id": SEG_BOTTOM, "start": 0, "stop": 11, "n": "Bottom"},
                {"id": SEG_LEFT, "start": 11,  "stop": 29, "n": "Left"},
                {"id": SEG_TOP, "start": 29,  "stop": 40, "n": "Top"},
                {"id": SEG_RIGHT, "start": 40,  "stop": 58, "n": "Right"},
                {"id": SEG_BUTTON, "start": 58, "stop": 62, "n": "Button"},
                {"id": SEG_BALL, "start": 62, "stop": 74, "n": "Ball"},
                {"id": SEG_SCONCES, "start": 74, "stop": 76, "n": "Sconces"}
            ]
        }
        self.send_json(payload)

    def set_ambience(self, mode: str):
        """
        Sets the lighting ambience.
        Modes: 'idle', 'mystical', 'bad_fortune', 'good_fortune'
        """
        # Colors [R, G, B, W]
        WARM_WHITE = [0, 0, 0, 255]
        RED = [255, 0, 0, 0]
        DARK_RED = [100, 0, 0, 0]
        PURPLE = [128, 0, 128, 0]
        CYAN = [0, 255, 255, 0]
        GOLD = [255, 215, 0, 0]
        GREEN = [0, 255, 0, 0]
        OFF = [0, 0, 0, 0]
        WHITE = [0, 0, 0, 255]

        if mode == AMBIENCE_ATTRACT:
            self.send_json({
                "on": True, "bri": 128,
                "seg": [
                    {"id": SEG_BOTTOM, "fx": 0, "col": [WARM_WHITE]}, # Bottom
                    {"id": SEG_LEFT, "fx": 0, "col": [WARM_WHITE]}, # Left
                    {"id": SEG_TOP, "fx": 0, "col": [WARM_WHITE]}, # Top
                    {"id": SEG_RIGHT, "fx": 42, "sx": 128, "ix": 128, "col": [WARM_WHITE]}, # Right
                    {"id": SEG_SCONCES,  "fx": 42, "sx": 128, "ix": 128, "col": [WARM_WHITE]}, # Sconces (Candle)
                    {"id": SEG_BALL,"fx": 2, "sx": 100, "ix": 100, "col": [PURPLE]},           # Ball (Breathe)
                    {"id": SEG_BUTTON, "fx": 0, "col": [GREEN]}                                # Button (Solid Green)
                ]
            })
        elif mode == AMBIENCE_BAD_FORTUNE:
            # Lightning, dark, underlit
            self.send_json({
                "on": True, "bri": 255,
                "seg": [
                    {"id": SEG_BOTTOM, "fx": 0, "col": [RED]}, # Bottom
                    {"id": SEG_LEFT, "fx": 0, "col": [RED]}, # Left
                    {"id": SEG_TOP, "fx": 0, "col": [RED]}, # Top
                    {"id": SEG_RIGHT, "fx": 42, "sx": 128, "ix": 128, "col": [RED]}, # Right
                    {"id": SEG_SCONCES,  "fx": 42, "sx": 128, "ix": 128, "col": [DARK_RED]}, # Sconces (Candle)
                    {"id": SEG_BALL,"fx": 2, "sx": 100, "ix": 100, "col": [PURPLE]},           # Ball (Breathe)
                    {"id": SEG_BUTTON, "fx": 0, "col": [RED]}                                # Button (Solid Green)
                ]   
            })    
        # Add more modes as needed

class PrinterController:
    """
    Controller for Thermal Printer via ESC/POS commands.
    """

    MAX_WIDTH = 576 # Pixel width limit
    FONT_SIZE = 48

    def __init__(self, port: str, baudrate: int = 9600):
        self.port = port
        self.baudrate = baudrate
        self.printer = None
        self.connect()

    def connect(self):
        try:
            if self.port.startswith("socket://"):
                from escpos.printer import Network
                # Parse socket://host:port
                parts = self.port.replace("socket://", "").split(":")
                self.printer = Network(host=parts[0], port=int(parts[1]), profile="TM-L90")
            elif self.port.startswith("usb://"):
                from escpos.printer import Usb
                # Parse usb://vendor:product
                parts = self.port.replace("usb://", "").split(":")
                self.printer = Usb(int(parts[0], 16), int(parts[1], 16), profile="TM-L90")
            else:
                from escpos.printer import Serial
                # DTR/RTS are often needed for printers to ensure buffer doesn't overflow
                self.printer = Serial(devfile=self.port, baudrate=self.baudrate, 
                                      dsrdtr=True, rtscts=True, timeout=1.0, profile="TM-L90")
            print(f"Connected to Printer on {self.port}")
        except Exception as e:
            print(f"Failed to connect to Printer: {e}")

    def close(self):
        if self.printer:
            self.printer.close()

    def print_text(self, text: str):
        if self.printer:
            self.printer.text(text)

    def print_line(self, text: str):
        if self.printer:
            self.printer.text(text + "\n")

    def cut(self):
        """Cuts the paper."""
        if self.printer:
            self.printer.cut()

    def print_graphic(self, image):
        """
        Converts a PIL Image to ESC/POS raster format and prints it.
        """
        if not self.printer:
            return

        max_width = self.MAX_WIDTH
        if image.width > max_width:
            ratio = max_width / image.width
            new_height = int(image.height * ratio)
            image = image.resize((max_width, new_height), Image.Resampling.LANCZOS)

        self.printer.image(image, impl='bitImageRaster')

    def get_wrapped_text(self, text: str, font: ImageFont.FreeTypeFont, max_pixel_width: int) -> list[str]:
        """Wrap text to fit within a specified pixel width when rendered with the given font."""
        words = text.split(' ')
        lines = []
        current_line = []

        for word in words:
            # Measure line width if this word is added
            test_line = ' '.join(current_line + [word])
            # Use a temporary image to measure text size
            bbox = ImageDraw.Draw(Image.new('1', (1, 1))).textbbox((0, 0), test_line, font=font)
            line_width = bbox[2] - bbox[0]

            if line_width <= max_pixel_width:
                current_line.append(word)
            else:
                lines.append(' '.join(current_line))
                current_line = [word]
        
        lines.append(' '.join(current_line))
        return lines

    def print_fortune(self):
        """
        Prints a random fortune from the CSV file and then cuts the fortune.
        """

        try:
            self.printer = escpos.printer.Usb(VENDOR_ID, PRODUCT_ID, profile="TM-L90")
            self.printer.open()
            # sanity check
            if self.printer.profile.profile_data['media']['width']['pixels'] != self.MAX_WIDTH:
                print("Warning: Printer max width does not match expected width.")
            print("USB printer initialized successfully.")
            self.printer.set(align="center", double_height=True, double_width=True, bold=True, underline=True)
            self.print_line("Your Fortune Is\n")

            self.printer.image("laurels-small.png")
            # read in the fortunes
            fortunes = []
            with open("Zoltaur Content - Fortunes.csv", "r") as file:
                csv_reader = csv.reader(file)
                csv_reader.__next__()  # Skip header row
                for row in csv_reader:
                    fortunes.append(row[0])
            fortune = random.choice(fortunes)
            self.printer.set(normal_textsize=True, bold=False, underline=False)
            font = ImageFont.truetype('Roboto-VariableFont_wdth,wght.ttf', self.FONT_SIZE)
            wrapped_lines = self.get_wrapped_text(fortune, font, self.MAX_WIDTH)

            # create a canvas and pad it (value determined by testing)
            line_height = self.FONT_SIZE + 10
            canvas_height = len(wrapped_lines) * line_height
            canvas = Image.new('RGBA', (self.MAX_WIDTH, canvas_height), (255, 255, 255, 255))

            with Pilmoji(canvas) as pilmoji:
                for i, line in enumerate(wrapped_lines):
                    pilmoji.text((0, i * line_height), line, fill=(0, 0, 0), font=font)

            # convert to black and white, then print it
            bw_canvas = canvas.convert('L').convert('1', dither=Image.Dither.NONE)
            bw_canvas.save("bw_canvas.bmp")
            self.printer.image("bw_canvas.bmp")
            self.printer.image("laurels-small.png")

            self.printer.image("zoltaur-small.jpg")

            self.print_text("\n\nhttps://pawprintprototyping.org/\nFurther Confusion 2026\n\n")
            self.cut()
            self.printer.close()
        except Exception as e:
            print(f"Failed to initialize USB printer: {e}")

class AmbienceController:
    """
    Manages the overall ambience of the Zoltaur machine, coordinating Arduino, WLED, and Printer.
    """
    def __init__(self, arduino: ArduinoController, wled: WLEDController, printer: PrinterController):
        self.arduino = arduino
        self.wled = wled
        self.printer = printer

    def set_ambience(self, mode: str):
        """Sets the overall ambience based on predefined modes."""
        if mode == AMBIENCE_ATTRACT:
            self.wled.set_ambience(AMBIENCE_ATTRACT)
        elif mode == AMBIENCE_BAD_FORTUNE:
            self.wled.set_ambience(AMBIENCE_BAD_FORTUNE)

class AudioController:
    """
    This class manages audio playback for the Zoltaur.
    """
    def __init__(self):
        self.last_sounds = {}

    def pick_random_sound(self, category: str) -> str:
        """
        Picks a random sound file from the specified category.  The sound library
        is located at ../sounds relative to this script.
        """
        # Get the sound library path
        sound_library_path = os.path.join(os.path.dirname(__file__), '..', 'sounds',
                                            category)
        if not os.path.isdir(sound_library_path):
            print(f"Sound library category path does not exist: {sound_library_path}")
            return ""

        sound_files = [f for f in os.listdir(sound_library_path)
                        if os.path.isfile(os.path.join(sound_library_path, f))
                        and f.lower().endswith('.wav')]
        if not sound_files:
            print(f"No sound files found in category: {category}")
            return ""

        # Don't pick the last sound that we played:
        if len(sound_files) == 1:
            sound_choice = sound_files[0]
        else:
            sound_choice = random.choice(sound_files)
            if not category in self.last_sounds:
                self.last_sounds[category] = ""
            while sound_choice == self.last_sounds.get(category, sound_choice):
                sound_choice = random.choice(sound_files)
            self.last_sounds[category] = sound_choice
        return os.path.join(sound_library_path, sound_choice)

    def miami_sound_machine(self, category: str):
        """
        Pick random sounds from the sound library and play them in sequence:
        announcements, then preludes, then completions.

        Note:
            The rhythm is going to get you.
        """
        sound_file = self.pick_random_sound(category)
        if sound_file:
            self.play_sound(sound_file)

    def play_sound(self, sound_file: str):
        """Plays a sound file synchronously."""
        # aplay -D plughw:CARD=HC6,DEV=0
        subprocess.run(["aplay", "-D", "plughw:CARD=HC6,DEV=0", sound_file])

if __name__ == "__main__":
    # Simulataur Ports
    # ARDUINO_PORT = 'socket://localhost:20001'
    # WLED_PORT = 'socket://localhost:20002'
    # PRINTER_PORT = 'socket://localhost:20003'

    # Hardware ports
    ARDUINO_PORT = '/dev/arduino'
    WLED_PORT = '/dev/esp32_wled'
    PRINTER_PORT = f'usb://0x{VENDOR_ID:x}:0x{PRODUCT_ID:x}' # Linux
    #PRINTER_PORT = 'COM17' # Windows

    arduino = ArduinoController(ARDUINO_PORT)
    wled = WLEDController(WLED_PORT)
    printer = PrinterController(PRINTER_PORT)
    ambience = AmbienceController(arduino, wled, printer)
    button = gpiozero.Button(4, bounce_time=0.02)

    try:
        print("Waiting for Arduino...")
        while not arduino.is_ready():
            time.sleep(0.5)
        print("Arduino is ready.")

        # Initial State
        arduino.hand_go_home()
        arduino.mouth_go_home()
        wled.setup_segments()
        ambience.set_ambience(AMBIENCE_ATTRACT)
        audio = AudioController()
        pattern = 0
        print("Zoltaur is listening...")

        # 3) poll until there is a button press
        while True:
            # 1% chance of playing an atttraction sound
            # 1% * 20 (poll every 0.2s) = once every ~20s on average
            if random.random() < 0.01:
                print(">> Playing Attraction Sound...")
                audio.miami_sound_machine('attractions')

            if button.is_active:
                pattern = button_pattern = 1

            if pattern > 0:
                print(f"Input Detected! Pattern: {pattern}")

                # a) play a sound
                print(">> Playing Sound...")
                # Play an announcement and then prelude
                audio.miami_sound_machine('announcements')
                audio.miami_sound_machine('preludes')

                # b) wave arm over crystal ball
                print(">> Waving Arm...")
                arduino.hand_wave()

                # c) create ambience for music + lights
                print(">> Setting Ambience...")
                ambience.set_ambience(AMBIENCE_BAD_FORTUNE)

                # d) print fortune and play completion audio
                print(">> Printing Fortune...")
                printer.print_fortune()
                audio.miami_sound_machine('completions')

                # e) move back to idle mode
                print(">> Returning to Idle...")
                arduino.hand_go_home()
                ambience.set_ambience(AMBIENCE_ATTRACT)

                pattern = 0

            time.sleep(0.2)

    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        arduino.close()
        wled.close()
        printer.close()
