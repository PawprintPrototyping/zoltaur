import socket
import threading
import time
import json
import sys
import queue
import random
import readchar
import gpiozero

# Configuration
ARDUINO_PORT = 20001
WLED_PORT = 20002
PRINTER_PORT = 20003

# Segments
SEG_LEFT = 0
SEG_BOTTOM = 1
SEG_RIGHT = 2
SEG_SCONCES = 3
SEG_BALL = 4
SEG_BUTTON = 5

# Arduino Protocol Commands
CMD_READY = "?R"
CMD_HOME_STATUS = "?H"
CMD_GO_HOME = "!H"
CMD_STOP = "!S"
CMD_MOVING_STATUS = "?M"
CMD_MOVE = "!M"
CMD_GET_POS = "?M"
CMD_BUTTON_STATUS = "?B"

class Simulataur:
    def __init__(self):
        self.running = True
            
        # Device State
        self.motor_mouth_pos = 0
        self.motor_mouth_target = 0
        self.motor_arm_pos = 0
        self.motor_arm_target = 0
        self.is_moving = False
        self.is_home = True
        self.button_pattern = 0
        
        # WLED State (Default: Off, Black)
        self.num_leds = 23
        self.wled_state = {
            "on": False, 
            "bri": 128, 
            "seg": [
                {"id": SEG_LEFT, "start": 0, "stop": 5, "col": [[0,0,0]]},
                {"id": SEG_BOTTOM, "start": 5, "stop": 10, "col": [[0,0,0]]},
                {"id": SEG_RIGHT, "start": 10, "stop": 15, "col": [[0,0,0]]},
                {"id": SEG_SCONCES, "start": 15, "stop": 17, "col": [[0,0,0]]},
                {"id": SEG_BALL, "start": 17, "stop": 22, "col": [[0,0,0]]},
                {"id": SEG_BUTTON, "start": 22, "stop": 23, "col": [[0,0,0]]}
            ]
        }
        
        self.print_queue = []
        self.printer_display_lines = []
        self.last_print_time = 0
        
        # Log queue for UI
        self.logs = queue.Queue(maxsize=8)

        self.input_thread = threading.Thread(target=self._handle_input, daemon=True)
        self.input_thread.start()

    def _button_pressed(self):
        self.button_pattern = random.randint(1, 5)
        self.log(f"UI: Button Pattern {self.button_pattern} Detected")

    def _handle_input(self):
        """Dedicated thread to handle blocking terminal input."""
        while self.running:
            try:
                # readkey() is blocking, which is fine in its own thread
                key = readchar.readkey()
                
                if key == readchar.key.SPACE:
                    self._button_pressed()
                elif key == readchar.key.CTRL_C:
                    self.running = False
            except Exception:
                pass

    def log(self, msg):
        """Adds a message to the UI log."""
        if self.logs.full():
            try:
                self.logs.get_nowait()
            except queue.Empty:
                pass
        self.logs.put(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def start(self):
        """Starts servers and UI loop."""
        # Start servers in background
        threading.Thread(target=self.run_server, args=(ARDUINO_PORT, self.handle_arduino_client), daemon=True).start()
        threading.Thread(target=self.run_server, args=(WLED_PORT, self.handle_wled_client), daemon=True).start()
        threading.Thread(target=self.run_server, args=(PRINTER_PORT, self.handle_printer_client), daemon=True).start()
        #self.button = gpiozero.Button(4, bounce_time=0.02)
        #self.button.when_pressed = self._button_pressed
        sys.stdout.write("\033[2J")
        try:
            while self.running:
                self.update_physics()
                self.draw_ui()
                time.sleep(0.1)
        except KeyboardInterrupt:
            pass
        finally:
            self.running = False
            sys.stdout.write("\033[H\033[J")
            print("Simulataur stopped.")

    def run_server(self, port, handler):
        """Generic TCP server runner."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind(('localhost', port))
            server.listen(1)
        except Exception as e:
            self.log(f"Failed to bind {port}: {e}")
            return

        while self.running:
            try:
                server.settimeout(1.0)
                try:
                    conn, addr = server.accept()
                except socket.timeout:
                    continue
                
                handler(conn, addr)
            except Exception as e:
                if self.running:
                    self.log(f"Server error on {port}: {e}")

    def handle_arduino_client(self, conn, addr):
        """Handles the Arduino Serial Protocol."""
        self.log(f"Arduino connected: {addr}")
        buffer = ""
        conn.settimeout(0.1)
        while self.running:
            try:
                data = conn.recv(1024)
                if not data: break
                buffer += data.decode('ascii', errors='ignore')
                
                # Parse <COMMAND> packets
                while '<' in buffer and '>' in buffer:
                    start = buffer.find('<')
                    end = buffer.find('>')
                    if end < start:
                        buffer = buffer[start:]
                        continue
                    
                    cmd = buffer[start:end+1]
                    buffer = buffer[end+1:]
                    
                    resp = self.process_arduino_cmd(cmd)
                    if resp:
                        conn.sendall(resp.encode('ascii'))
            except socket.timeout:
                continue
            except Exception:
                break
        self.log(f"Arduino disconnected")
        conn.close()

    def handle_wled_client(self, conn, addr):
        """Handles the WLED JSON Serial Protocol."""
        self.log(f"WLED connected: {addr}")
        buffer = ""
        conn.settimeout(0.1)
        while self.running:
            try:
                data = conn.recv(1024)
                if not data: break
                buffer += data.decode('ascii', errors='ignore')
                
                # Parse JSON lines
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    if line.strip():
                        self.process_wled_json(line)
            except socket.timeout:
                continue
            except Exception:
                break
        self.log(f"WLED disconnected")
        conn.close()

    def handle_printer_client(self, conn, addr):
        """Handles the Printer ESC/POS Protocol."""
        self.log(f"Printer connected: {addr}")
        conn.settimeout(0.1)
        buffer = b""
        
        while self.running:
            try:
                try:
                    data = conn.recv(1024)
                    if not data: break
                    buffer += data
                except socket.timeout:
                    pass
                
                if not buffer:
                    continue

                while len(buffer) > 0:
                    # Find first command byte (ESC=0x1B, GS=0x1D)
                    idx_esc = buffer.find(b'\x1B')
                    idx_gs = buffer.find(b'\x1D')
                    
                    # Determine start of command
                    cmd_idx = -1
                    if idx_esc != -1 and idx_gs != -1:
                        cmd_idx = min(idx_esc, idx_gs)
                    elif idx_esc != -1:
                        cmd_idx = idx_esc
                    elif idx_gs != -1:
                        cmd_idx = idx_gs
                    
                    # If no command, print all as text
                    if cmd_idx == -1:
                        text = buffer.decode('ascii', errors='ignore')
                        for line in text.split('\n'):
                            if line.strip():
                                self.print_queue.append(line.strip())
                        buffer = b""
                        break
                    
                    # If text before command, print text first
                    if cmd_idx > 0:
                        text = buffer[:cmd_idx].decode('ascii', errors='ignore')
                        for line in text.split('\n'):
                            if line.strip():
                                self.print_queue.append(line.strip())
                        buffer = buffer[cmd_idx:]
                        continue
                    
                    # Process Command at buffer[0]
                    cmd = buffer[0]
                    
                    # ESC Commands
                    if cmd == 0x1B:
                        # ESC @ (Init)
                        if buffer.startswith(b'\x1B\x40'):
                            buffer = buffer[2:]
                            continue
                        # ESC a n (Align)
                        if buffer.startswith(b'\x1B\x61'):
                            if len(buffer) < 3: break # Wait for data
                            buffer = buffer[3:]
                            continue
                        # ESC 2 (Default Line Spacing)
                        if buffer.startswith(b'\x1B\x32'):
                            buffer = buffer[2:]
                            continue
                        # ESC 3 n (Set Line Spacing)
                        if buffer.startswith(b'\x1B\x33'):
                            if len(buffer) < 3: break
                            buffer = buffer[3:]
                            continue
                        # ESC d n (Print and feed n lines)
                        if buffer.startswith(b'\x1B\x64'):
                            if len(buffer) < 3: break
                            buffer = buffer[3:]
                            continue
                        # ESC ! n (Select Print Mode)
                        if buffer.startswith(b'\x1B\x21'):
                            if len(buffer) < 3: break
                            buffer = buffer[3:]
                            continue
                        # ESC t n (Select Character Code Table)
                        if buffer.startswith(b'\x1B\x74'):
                            if len(buffer) < 3: break
                            buffer = buffer[3:]
                            continue
                        # Unknown ESC, skip
                        buffer = buffer[1:]
                        continue

                    # GS Commands
                    if cmd == 0x1D:
                        # GS V m (Cut)
                        if buffer.startswith(b'\x1D\x56'):
                            if len(buffer) < 3: break
                            m = buffer[2]
                            # Function A: GS V m (m=0,1,48,49)
                            if m == 0 or m == 1 or m == 48 or m == 49:
                                self.print_queue.append("<<< CUT >>>")
                                buffer = buffer[3:]
                                continue
                            # Function B: GS V m n (m=65,66)
                            if m == 65 or m == 66:
                                if len(buffer) < 4: break
                                self.print_queue.append("<<< CUT >>>")
                                buffer = buffer[4:]
                                continue
                        
                        # GS v 0 m (Raster)
                        if buffer.startswith(b'\x1D\x76\x30'):
                            if len(buffer) < 8: break
                            # m = buffer[3]
                            xL = buffer[4]
                            xH = buffer[5]
                            yL = buffer[6]
                            yH = buffer[7]
                            
                            width_bytes = xL + (xH * 256)
                            height_dots = yL + (yH * 256)
                            total_len = 8 + (width_bytes * height_dots)
                            
                            if len(buffer) < total_len: break
                            
                            img_data = buffer[8:total_len]
                            self._render_raster(width_bytes, height_dots, img_data)
                            buffer = buffer[total_len:]
                            continue
                            
                        # Unknown GS, skip
                        buffer = buffer[1:]
                        continue

            except Exception:
                break
        self.log(f"Printer disconnected")
        conn.close()

    def _render_raster(self, width_bytes, height_dots, img_data):
        # Improved rendering using Block Elements for better aspect ratio and resolution.
        # We map a 6x12 pixel area to a single character using 2x2 sub-block logic.
        # This preserves the ~1:2 aspect ratio of terminal characters and fits 576 dots into 96 chars.
        
        width_pixels = width_bytes * 8
        step_x = 6
        step_y = 12
        
        # Block Elements Map (TL, TR, BL, BR)
        # 0=Empty, 1=TL, 2=TR, 4=BL, 8=BR
        blocks = [
            " ", "▘", "▝", "▀", "▖", "▌", "▞", "▛",
            "▗", "▚", "▐", "▜", "▄", "▙", "▟", "█"
        ]
        
        for y in range(0, height_dots, step_y):
            line_chars = ""
            for x in range(0, width_pixels, step_x):
                quads = 0
                
                # Helper to check for ANY pixel in a region (preserves thin lines)
                def check_region(rx, ry, rw, rh):
                    for dy in range(rh):
                        if y + ry + dy >= height_dots: continue
                        for dx in range(rw):
                            if x + rx + dx >= width_pixels: continue
                            px, py = x + rx + dx, y + ry + dy
                            byte_idx = (py * width_bytes) + (px // 8)
                            if byte_idx < len(img_data) and (img_data[byte_idx] >> (7 - (px % 8))) & 1:
                                return True
                    return False

                if check_region(0, 0, 3, 6): quads |= 1 # TL
                if check_region(3, 0, 3, 6): quads |= 2 # TR
                if check_region(0, 6, 3, 6): quads |= 4 # BL
                if check_region(3, 6, 3, 6): quads |= 8 # BR
                
                line_chars += blocks[quads]
            self.print_queue.append(line_chars)

    def process_arduino_cmd(self, cmd_full):
        """Parses Arduino commands and updates state."""
        # Strip < >
        cmd = cmd_full[1:-1]
        
        if cmd == CMD_READY:
            return "<R1>"
        elif cmd == CMD_HOME_STATUS:
            return "<H1>" if self.is_home else "<H0>"
        elif cmd == CMD_GO_HOME:
            self.motor_mouth_target = 0
            self.motor_arm_target = 0
            self.log("CMD: Go Home")
            return "<H.>"
        elif cmd == CMD_STOP:
            self.motor_mouth_target = self.motor_mouth_pos
            self.motor_arm_target = self.motor_arm_pos
            self.log("CMD: Stop")
            return "<S!>"
        elif cmd == CMD_MOVING_STATUS:
            return "<M1>" if self.is_moving else "<M0>"
        elif cmd.startswith(CMD_MOVE):
            # Move Command <!MNXXX>
            try:
                motor = int(cmd[len(CMD_MOVE)])
                val = int(cmd[len(CMD_MOVE)+1:], 16)
                if motor == 1:
                    self.motor_mouth_target = val
                elif motor == 2:
                    self.motor_arm_target = val
                self.log(f"CMD: Move M{motor} -> {val}")
                return "<M.>"
            except:
                pass
        elif cmd.startswith(CMD_GET_POS):
            # Get Position <?MN>
            try:
                motor = int(cmd[len(CMD_GET_POS)])
                val = self.motor_mouth_pos if motor == 1 else self.motor_arm_pos
                return f"<M{val:04X}>"
            except:
                pass
        elif cmd == CMD_BUTTON_STATUS:
            resp = f"<B{self.button_pattern}>"
            self.button_pattern = 0
            return resp
        return None

    def process_wled_json(self, json_str):
        """Parses WLED JSON and updates state."""
        try:
            data = json.loads(json_str)
            
            # Update root keys
            for k, v in data.items():
                if k != "seg":
                    self.wled_state[k] = v
            
            # Smart update for segments to preserve start/stop if not provided
            if "seg" in data and isinstance(data["seg"], list):
                current_segs = self.wled_state.setdefault("seg", [])
                for new_seg in data["seg"]:
                    seg_id = new_seg.get("id", 0)
                    existing = next((s for s in current_segs if s.get("id", 0) == seg_id), None)
                    if existing:
                        existing.update(new_seg)
                    else:
                        if "start" not in new_seg: new_seg["start"] = 0
                        if "stop" not in new_seg: new_seg["stop"] = self.num_leds
                        current_segs.append(new_seg)

            self.log("WLED: State Updated")
        except Exception as e:
            self.log(f"WLED Error: {e}")

    def update_physics(self):
        """Simulates motor movement over time."""
        step = 100 # Speed (decidegrees per tick)
        
        # Mouth Motor Logic
        if self.motor_mouth_pos < self.motor_mouth_target:
            self.motor_mouth_pos = min(self.motor_mouth_pos + step, self.motor_mouth_target)
        elif self.motor_mouth_pos > self.motor_mouth_target:
            self.motor_mouth_pos = max(self.motor_mouth_pos - step, self.motor_mouth_target)
            
        # Arm Motor Logic
        if self.motor_arm_pos < self.motor_arm_target:
            self.motor_arm_pos = min(self.motor_arm_pos + step, self.motor_arm_target)
        elif self.motor_arm_pos > self.motor_arm_target:
            self.motor_arm_pos = max(self.motor_arm_pos - step, self.motor_arm_target)
            
        self.is_moving = (self.motor_mouth_pos != self.motor_mouth_target) or \
                         (self.motor_arm_pos != self.motor_arm_target)
        self.is_home = (self.motor_mouth_pos == 0 and self.motor_arm_pos == 0)
        
        # Printer Logic
        current_time = time.time()
        if self.print_queue and (current_time - self.last_print_time > 0.1):
            line = self.print_queue.pop(0)
            self.printer_display_lines.append(line)
            # Keep buffer size reasonable (e.g., 5 lines)
            if len(self.printer_display_lines) > 10:
                self.printer_display_lines.pop(0)
            self.last_print_time = current_time

    def draw_ui(self):
        """Draws the terminal interface."""
        # Build frame buffer to reduce flicker (overwrite from home position)
        lines = []
        lines.append("════════════════════════════════════════════════════════════════════════════════════════════════════════")
        lines.append("                                          ZOLTAUR SIMULATAUR                                            ")
        lines.append("════════════════════════════════════════════════════════════════════════════════════════════════════════")
        lines.append(f" Arduino: {ARDUINO_PORT:<5} (socket://localhost:{ARDUINO_PORT})      ")
        lines.append(f" WLED:    {WLED_PORT:<5} (socket://localhost:{WLED_PORT})      ")
        lines.append(f" Printer: {PRINTER_PORT:<5} (socket://localhost:{PRINTER_PORT})      ")
        lines.append("════════════════════════════════════════════════════════════════════════════════════════════════════════")
        
        # Motors Visualization
        lines.append(f" MOUTH (M1): {self.motor_mouth_pos:04d}")
        mouth_height = 5
        mouth_filled = int((self.motor_mouth_pos / 3600) * mouth_height)
        m2_bar = self.get_bar(self.motor_arm_pos, 3600, width=70)
        
        for i in range(mouth_height - 1, -1, -1):
            char = "█" if i < mouth_filled else "░"
            suffix = f"      ARM (M2): {self.motor_arm_pos:04d} {m2_bar}" if i == 2 else ""
            lines.append(f"      {char}{suffix}")
        
        # Peripherals Visualization
        lines.append("════════════════════════════════════════════════════════════════════════════════════════════════════════")
        lines.append(" PRINTER OUTPUT (downsampled):")
        display_lines = self.printer_display_lines[-10:]
        # Pad with empty lines if needed to maintain height
        while len(display_lines) < 10:
            display_lines.insert(0, "")
        for line in display_lines:
             lines.append(f" {line:<102} ")
        
        # WLED Visualization
        lines.append("════════════════════════════════════════════════════════════════════════════════════════════════════════")
        on = "ON" if self.wled_state.get("on") else "OFF"
        bri = self.wled_state.get("bri", 0)
        lines.append(f" WLED: {on:<3} BRI: {bri:<3}                                 ")
        
        # Calculate LED Colors
        final_colors = [(0,0,0)] * self.num_leds
        if self.wled_state.get("on", False):
            master_bri = self.wled_state.get("bri", 128)
            for seg in self.wled_state.get("seg", []):
                start = seg.get("start", 0)
                stop = seg.get("stop", self.num_leds)
                cols = seg.get("col", [[0,0,0]])
                if not cols: cols = [[0,0,0]]
                base_col = cols[0]
                
                for i in range(start, stop):
                    if 0 <= i < self.num_leds:
                        r = (base_col[0] * master_bri) // 255
                        g = (base_col[1] * master_bri) // 255
                        b = (base_col[2] * master_bri) // 255

                        # Mix in White channel if present (RGBW)
                        if len(base_col) > 3:
                            w = (base_col[3] * master_bri) // 255
                            r = min(255, r + w)
                            g = min(255, g + w)
                            b = min(255, b + w)

                        final_colors[i] = (r, g, b)

        def to_ansi(rgb):
            return f"\033[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m█\033[0m"

        # Render Layout
        left_str = ' '.join([to_ansi(final_colors[i]) for i in range(0, 5)])
        bottom_str = ' '.join([to_ansi(final_colors[i]) for i in range(5, 10)])
        right_str = ' '.join([to_ansi(final_colors[i]) for i in range(10, 15)])
        
        sconces_str = ' '.join([to_ansi(final_colors[i]) for i in range(15, 17)])
        ball_str = ' '.join([to_ansi(final_colors[i]) for i in range(17, 22)])
        button_str = to_ansi(final_colors[22])

        lines.append(f" CABINET:  L:[{left_str}]  B:[{bottom_str}]  R:[{right_str}]")
        lines.append(f" SCONCES:  [{sconces_str}]      BALL: [{ball_str}]      BUTTON: [{button_str}]")

        lines.append("════════════════════════════════════════════════════════════════════════════════════════════════════════")
        # Logs
        logs = list(self.logs.queue)
        for i in range(8):
            if i < len(logs):
                lines.append(f" {logs[i]:<102} ")
            else:
                lines.append(f" {' '*102} ")
        lines.append("════════════════════════════════════════════════════════════════════════════════════════════════════════")
        
        sys.stdout.write("\033[H" + "\n".join([l + "\033[K" for l in lines]) + "\n")
        sys.stdout.flush()

    def get_bar(self, val, max_val, width=20):
        """Helper to create ASCII progress bar."""
        filled = int((val / max_val) * width)
        return "[" + "#"*filled + "."*(width-filled) + "]"

if __name__ == "__main__":
    # Create the simulator file
    with open("simulataur.py", "w") as f:
        pass # This block is just to ensure file creation if run as script, 
             # but the class above is the implementation.
    
    sim = Simulataur()
    sim.start()
