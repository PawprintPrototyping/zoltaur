import serial
import json
import time
from typing import Optional, Dict, Any
from PIL import Image, ImageDraw, ImageOps

class ArduinoController:
    """
    Controller for the Arduino device using a custom serial protocol.
    Protocol format: <Command[Data]>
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
        """Wraps the command body in < > and sends it."""
        if not self.ser or not self.ser.is_open:
            print("Error: Serial port not open")
            return
        
        full_cmd = f"<{cmd_body}>"
        try:
            self.ser.write(full_cmd.encode('ascii'))
            self.ser.flush()
        except serial.SerialException as e:
            print(f"Error sending command: {e}")

    def _read_response(self) -> Optional[str]:
        """Reads from serial until '>', then strips delimiters."""
        if not self.ser or not self.ser.is_open:
            return None

        try:
            # Read until the closing bracket '>'
            response = self.ser.read_until(b'>')
            if not response:
                return None
            
            response_str = response.decode('ascii', errors='ignore').strip()
            
            # Validate framing
            if response_str.startswith('<') and response_str.endswith('>'):
                return response_str[1:-1] # Remove < and >
            return None
        except serial.SerialException as e:
            print(f"Error reading response: {e}")
            return None

    def is_ready(self) -> bool:
        """Checks if device is ready. Command: <?R> -> <RX>"""
        self._send_command("?R")
        resp = self._read_response()
        return resp == "R1"

    def is_home(self) -> bool:
        """Checks if device is at home. Command: <?H> -> <HX>"""
        self._send_command("?H")
        resp = self._read_response()
        return resp == "H1"

    def go_home(self) -> bool:
        """Sends device to home. Command: <!H> -> <H.>"""
        self._send_command("!H")
        resp = self._read_response()
        return resp == "H."

    def stop(self) -> bool:
        """Stops operation. Command: <!S> -> <S!>"""
        self._send_command("!S")
        resp = self._read_response()
        return resp == "S!"

    def start_pattern(self, pattern_id: int) -> bool:
        """Starts pattern X. Command: <PX> -> <PX>"""
        # pattern_id is uint8 (0-255), formatted as 2 hex chars
        cmd = f"P{pattern_id:02X}"
        self._send_command(cmd)
        resp = self._read_response()
        return resp == cmd

    def is_moving(self) -> bool:
        """Checks if device is moving. Command: <?M> -> <MX>"""
        self._send_command("?M")
        resp = self._read_response()
        return resp == "M1"

    def move_to_position(self, motor_num: int, decidegrees: int) -> bool:
        """
        Move motor N to angle (0-3600 decidegrees).
        Command: <!MNXXX> where XXX is 2 bytes hex.
        """
        decidegrees = max(0, min(3600, decidegrees))
        # Format: !M + MotorNum + 4-char Hex (16-bit)
        cmd = f"!M{motor_num}{decidegrees:04X}"
        self._send_command(cmd)
        resp = self._read_response()
        return resp == "M."

    def get_motor_position(self, motor_num: int) -> int:
        """
        Get position of motor N.
        Command: <?MN> -> <MXXX>
        """
        cmd = f"?M{motor_num}"
        self._send_command(cmd)
        resp = self._read_response()
        
        if resp and resp.startswith('M') and len(resp) > 1:
            try:
                # Parse hex data after 'M'
                return int(resp[1:], 16)
            except ValueError:
                pass
        return -1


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
        # Segment 0: Ceiling (0-20)
        # Segment 1: Bottom (20-40)
        # Segment 2: Sconces (40-42)
        # Segment 3: Crystal Ball (42-43)
        payload = {
            "seg": [
                {"id": 0, "start": 0,  "stop": 20, "n": "Ceiling"},
                {"id": 1, "start": 20, "stop": 40, "n": "Bottom"},
                {"id": 2, "start": 40, "stop": 42, "n": "Sconces"},
                {"id": 3, "start": 42, "stop": 43, "n": "Ball"}
            ]
        }
        self.send_json(payload)

    def set_ambience(self, mode: str):
        """
        Sets the lighting ambience.
        Modes: 'idle', 'mystical', 'bad_fortune', 'good_fortune'
        """
        # Colors [R, G, B]
        WARM_WHITE = [255, 160, 50]
        RED = [255, 0, 0]
        DARK_RED = [100, 0, 0]
        PURPLE = [128, 0, 128]
        CYAN = [0, 255, 255]
        GOLD = [255, 215, 0]
        GREEN = [0, 255, 0]
        OFF = [0, 0, 0]
        WHITE = [255, 255, 255]

        if mode == "idle":
            self.send_json({
                "on": True, "bri": 128,
                "seg": [
                    {"id": 0, "fx": 0, "col": [WARM_WHITE]}, # Ceiling
                    {"id": 1, "fx": 0, "col": [WARM_WHITE]}, # Bottom
                    {"id": 2, "fx": 42, "sx": 128, "ix": 128, "col": [WARM_WHITE]}, # Sconces (Candle)
                    {"id": 3, "fx": 2, "sx": 100, "ix": 100, "col": [PURPLE]}       # Ball (Breathe)
                ]
            })
        elif mode == "bad_fortune":
            # Lightning, dark, underlit
            self.send_json({
                "on": True, "bri": 255,
                "seg": [
                    {"id": 0, "fx": 41, "sx": 255, "ix": 255, "col": [WHITE, OFF]}, # Ceiling (Lightning)
                    {"id": 1, "fx": 0, "col": [RED]},        # Bottom (Underlit Red)
                    {"id": 2, "fx": 0, "col": [DARK_RED]},   # Sconces (Dim Red)
                    {"id": 3, "fx": 0, "col": [RED]}         # Ball (Red)
                ]
            })
        # Add more modes as needed


class PrinterController:
    """
    Controller for Thermal Printer via ESC/POS commands.
    """
    def __init__(self, port: str, baudrate: int = 9600):
        self.port = port
        self.baudrate = baudrate
        self.ser: Optional[serial.Serial] = None
        self.connect()

    def connect(self):
        try:
            # DTR/RTS are often needed for printers to ensure buffer doesn't overflow
            self.ser = serial.serial_for_url(self.port, self.baudrate, dsrdtr=True, rtscts=True, timeout=1.0)
            print(f"Connected to Printer on {self.port}")
        except serial.SerialException as e:
            print(f"Failed to connect to Printer: {e}")

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

    def print_text(self, text: str):
        if self.ser and self.ser.is_open:
            self.ser.write(text.encode('ascii', errors='ignore'))

    def print_line(self, text: str):
        self.print_text(text + "\n")

    def cut(self):
        """Cuts the paper."""
        if self.ser and self.ser.is_open:
            # GS V 66 0 (Feed paper and cut)
            self.ser.write(b'\x1D\x56\x42\x00')

    def print_graphic(self, image):
        """
        Converts a PIL Image to ESC/POS raster format and prints it.
        """
        if not self.ser or not self.ser.is_open:
            return

        # 1. Resize to fit standard 58mm printer (approx 384 dots wide)
        max_width = 384
        if image.width > max_width:
            ratio = max_width / image.width
            new_height = int(image.height * ratio)
            image = image.resize((max_width, new_height), Image.Resampling.LANCZOS)

        # 2. Convert to 1-bit black and white
        # Invert because PIL 1=White/0=Black, but we want 1=Ink(Black) for the printer logic below
        image = image.convert('L')
        image = ImageOps.invert(image)
        image = image.convert('1')

        # 3. Construct ESC/POS Command: GS v 0 m xL xH yL yH d1...dk
        width_bytes = (image.width + 7) // 8
        header = b'\x1D\x76\x30\x00' + \
                 width_bytes.to_bytes(2, 'little') + \
                 image.height.to_bytes(2, 'little')

        # 4. Get packed binary data
        data = image.tobytes()
        self.ser.write(header + data)


if __name__ == "__main__":
    # Simulataur Ports
    ARDUINO_PORT = 'socket://localhost:10001'
    WLED_PORT = 'socket://localhost:10002'
    PRINTER_PORT = 'socket://localhost:10003'

    # Hardware ports
    # ARDUINO_PORT = '/dev/ttyUSB0'
    # WLED_PORT = '/dev/ttyUSB1'
    # PRINTER_PORT = '/dev/ttyUSB2'

    arduino = ArduinoController(ARDUINO_PORT)
    wled = WLEDController(WLED_PORT)
    printer = PrinterController(PRINTER_PORT)

    try:
        # 1. Check Arduino Status
        if arduino.is_ready():
            print("Arduino is ready.")
            
            # 2. Move Motor 1 to 180 degrees (1800 decidegrees)
            print("Moving Motor 1 to 180 degrees...")
            arduino.move_to_position(1, 1800)

            # 3. Setup WLED
            print("Setting up WLED Ambience...")
            wled.setup_segments()
            wled.set_ambience("idle")

            # 4. Monitor position for a few seconds
            for _ in range(5):
                pos = arduino.get_motor_position(1)
                print(f"Current Motor 1 Position: {pos}")
                time.sleep(0.5)

            # 5. Return Home
            print("Going Home...")
            arduino.go_home()

            # 6. Print Fortune
            print("Setting Bad Fortune Ambience...")
            wled.set_ambience("bad_fortune")
            time.sleep(1)
            
            print("Printing Fortune...")
            
            # Create a "Vector" Graphic on the fly
            # Canvas: 384px wide (standard), 200px tall
            img = Image.new('1', (384, 200), 1) # 1 = White background
            draw = ImageDraw.Draw(img)
            
            # Draw Vector Shapes (Black ink = 0)
            draw.rectangle([10, 10, 374, 190], outline=0, width=3) # Border
            draw.ellipse([160, 40, 224, 104], outline=0, width=2)  # Crystal Ball
            
            # Draw Text
            # (Using default font for simplicity, load .ttf for better results)
            draw.text((192, 120), "ZOLTAUR SPEAKS", fill=0, anchor="mm")
            draw.text((192, 150), "Your future is bright!", fill=0, anchor="mm")
            
            printer.print_graphic(img)
            
            printer.cut()
            
            # 7. Turn off WLED
            wled.send_json({"on": False})

    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        arduino.close()
        wled.close()
        printer.close()
