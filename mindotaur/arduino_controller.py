from typing import Optional, Dict, Any
import serial
import time

# Arduino Protocol Commands
CMD_READY = "?R"
CMD_HAND_GO_HOME = "!HH"
CMD_HAND_WAVE = "!HW"
CMD_MOUTH_GO_HOME = "!MH"
CMD_MOUTH_TALK = "!MW"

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

    def connect(self) -> bool:
        """Opens the serial connection."""
        try:
            self.ser = serial.serial_for_url(self.port, self.baudrate, timeout=self.timeout)
            # Allow time for Arduino to reset upon connection
            time.sleep(2)
            self.ser.reset_input_buffer()
            self.ser.reset_output_buffer()
            print(f"Connected to Arduino on {self.port}")
            return True
        except serial.SerialException as e:
            print(f"Failed to connect to Arduino: {e}")
            return False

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