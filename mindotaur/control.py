import serial
import json
import time
import gpiozero
import os
import subprocess
import random
from typing import Optional, Dict, Any

import sentry_sdk
sentry_sdk.init("https://68d0734dc68a488686e602fdcc9f24c6@glitchtip.pawprintprototyping.org/1")

from arduino_controller import ArduinoController
from printer_controller import PrinterController
from fortune_retriever import FortuneRetriever, Vibe, Fortune

def env_bool(key: str):
    return os.environ.get(key, "false").lower() in ("true", "t", "1", "yes")

DEBUG = env_bool("DEBUG")

# Ambiences
AMBIENCE_ATTRACT = "attract"
# TODO: add fortune ambience
AMBIENCE_NEUTRAL_FORTUNE= "neutral_fortune"
AMBIENCE_BAD_FORTUNE= "bad_fortune"
AMBIENCE_GOOD_FORTUNE= "good_fortune"

PRESET_ATTRACT = 1
PRESET_GOOD_FORTUNE = 2
PRESET_BAD_FORTUNE = 3
PRESET_NEUTRAL_FORTUNE = 4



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
    
    def set_preset(self, id: int):
        """
        Sets a preset in the WLED controller
        
        :param id: The preset ID configured in the WLED interface.
        :type id: int
        """
        self.send_json({"ps": id})


    def set_ambience(self, mode: str):
        """
        Sets the lighting ambience.
        """

        if mode == AMBIENCE_ATTRACT:
            self.set_preset(PRESET_ATTRACT)
        elif mode == AMBIENCE_GOOD_FORTUNE:
            self.set_preset(PRESET_GOOD_FORTUNE)
        elif mode == AMBIENCE_BAD_FORTUNE:
            self.set_preset(PRESET_BAD_FORTUNE)
        else:
            self.set_preset(PRESET_NEUTRAL_FORTUNE)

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
        elif mode == AMBIENCE_GOOD_FORTUNE:
            self.wled.set_ambience(AMBIENCE_BAD_FORTUNE)
        elif mode == AMBIENCE_BAD_FORTUNE:
            self.wled.set_ambience(AMBIENCE_BAD_FORTUNE)
        else: 
            self.wled.set_ambience(AMBIENCE_NEUTRAL_FORTUNE)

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
    # Hardware ports
    ARDUINO_PORT = '/dev/arduino'
    WLED_PORT = '/dev/esp32_wled'
    PRINTER_PORT = f'usb://0x{VENDOR_ID:x}:0x{PRODUCT_ID:x}' # Linux
    #PRINTER_PORT = 'COM17' # Windows

    if DEBUG:
        # Simulataur Ports
        ARDUINO_PORT = 'socket://localhost:20001'
        WLED_PORT = 'socket://localhost:20002'
        PRINTER_PORT = 'socket://localhost:20003'

    arduino = ArduinoController(ARDUINO_PORT)
    wled = WLEDController(WLED_PORT)
    printer = PrinterController(PRINTER_PORT)
    ambience = AmbienceController(arduino, wled, printer)
    fortune_manager = FortuneRetriever()
    if not DEBUG:
        button = gpiozero.Button(4, bounce_time=0.02)
    else:
        button = object()
        button.is_active = False


    try:
        counter = 0;
        print("Waiting for Arduino...")

        is_arduino_ready = False
        is_arduino_connected = arduino.connect()
        while not arduino.is_ready() and counter < 20:
            time.sleep(0.5)
            counter = counter + 1
        if counter >= 20:
            print("Arduino could not be initialized.")
        else:
            is_arduino_ready = True
            print("Arduino is ready.")

        # Initial State
        arduino.hand_go_home()
        arduino.mouth_go_home()
        ambience.set_ambience(AMBIENCE_ATTRACT)
        audio = AudioController()
        print("Zoltaur is listening...")

        # 3) poll until there is a button press
        while True:
            if not is_arduino_connected:
                arduino.connect()
            if not is_arduino_ready:
                arduino.is_ready()

            # 1% chance of playing an atttraction sound
            # 1% * 20 (poll every 0.2s) = once every ~20s on average
            if random.random() < 0.01:
                print(">> Playing Attraction Sound...")
                audio.miami_sound_machine('attractions')

                # Keep the printer alive by querying its status
                print("Printer online:", printer.is_online())

            if button.is_active:
                print(f"Input Detected!")

                # a) play a sound
                print(">> Playing Sound...")
                # Play an announcement and then prelude
                audio.miami_sound_machine('announcements')

                # b) wave arm over crystal ball
                print(">> Waving Arm...")
                arduino.hand_wave()

                audio.miami_sound_machine('preludes')

                # c) Get Fortune
                print(">> Retrieving Fortune...")
                fortune = fortune_manager.get_random_fortune()
                # d) create ambience for music + lights
                print(">> Setting Ambience...")
                if (fortune.vibe == Vibe.GOOD):
                    ambience.set_ambience(AMBIENCE_GOOD_FORTUNE)
                elif(fortune.vibe == Vibe.BAD):
                    ambience.set_ambience(AMBIENCE_BAD_FORTUNE)
                else:
                    ambience.set_ambience(AMBIENCE_NEUTRAL_FORTUNE)

                # e) print fortune and play completion audio
                print(">> Printing Fortune...")
                printer.print_fortune(fortune.text)
                audio.miami_sound_machine('completions')

                # e) move back to idle mode
                print(">> Returning to Idle...")
                arduino.hand_go_home()
                ambience.set_ambience(AMBIENCE_ATTRACT)

            time.sleep(0.2)

    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        arduino.close()
        wled.close()
        printer.close()
