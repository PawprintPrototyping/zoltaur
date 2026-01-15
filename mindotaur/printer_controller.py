import csv
import hashlib
import os
import random
from typing import Any
import logging

from escpos.printer import Network, Usb, Serial
from PIL import Image, ImageFont, ImageDraw
from pilmoji import Pilmoji
import requests
from io import BytesIO

from fortune_retriever import Fortune, FortuneRetriever

# USB Printer IDs
VENDOR_ID = 0x04b8
PRODUCT_ID = 0x0202

def env_bool(key: str):
    return os.environ.get(key, "false").lower() in ("true", "t", "1", "yes")

DEBUG = env_bool("DEBUG")

logger = logging.getLogger(__name__)
ch = logging.StreamHandler()
formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
ch.setFormatter(formatter)
if DEBUG:
    logger.setLevel(logging.DEBUG)
    ch.setLevel(logging.DEBUG)
logger.addHandler(ch)

class PrinterController(object):
    """
    Controller for Thermal Printer via ESC/POS commands.
    """

    MAX_WIDTH = 512 # Pixel width limit
    FONT_SIZE = 48

    def __init__(self, port: str, baudrate: int = 9600):
        self.port = port
        self.baudrate = baudrate
        self.printer = None
        self.connect()
        self.fortune_manager = FortuneRetriever()

    def connect(self):
        try:
            if self.port.startswith("socket://"):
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
            logger.info(f"Connected to Printer on {self.port}")
        except Exception as e:
            logger.error(e)
            logger.error(f"Failed to connect to Printer: {e}")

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

    def is_online(self):
        return self.printer.is_online()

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

            # Check if the current line fits within the maximum width
            if line_width <= max_pixel_width:
                current_line.append(word)
            else:
                # Commit the current line and start a new one
                if current_line:
                    lines.append(' '.join(current_line))
                    current_line = []
                
                # If the single word is too long, split it
                if line_width > max_pixel_width:
                    for i in range(len(word)):
                        test_line = word[:i+1]
                        bbox = ImageDraw.Draw(Image.new('1', (1, 1))).textbbox((0, 0), test_line, font=font)
                        line_width = bbox[2] - bbox[0]
                        if line_width > max_pixel_width:
                            if i > 0:
                                lines.append(word[:i])
                            current_line = [word[i:]]
                            break
                    else:
                        # Add the whole word if it fits
                        current_line = [word]
                else:
                    # Start a new line with the current word
                    current_line = [word]
        
        lines.append(' '.join(current_line))
        return lines
        
    def print_emoji_text(self, text: str):
            font = ImageFont.truetype('Roboto-VariableFont_wdth,wght.ttf', self.FONT_SIZE)
            wrapped_lines = self.get_wrapped_text(text, font, self.MAX_WIDTH)

            # create a canvas and pad it (value determined by testing)
            line_height = self.FONT_SIZE + 10
            canvas_height = len(wrapped_lines) * line_height
            canvas = Image.new('RGBA', (self.MAX_WIDTH, canvas_height), (255, 255, 255, 255))

            with Pilmoji(canvas) as pilmoji:
                for i, line in enumerate(wrapped_lines):
                    # draw each line centered
                    bbox = ImageDraw.Draw(canvas).textbbox((0, 0), line, font=font)
                    line_width = bbox[2] - bbox[0]
                    x = int((self.MAX_WIDTH - line_width) // 2)
                    pilmoji.text((x, i * line_height), line, fill=(0, 0, 0), font=font)

            # convert to black and white, then print it
            bw_canvas = canvas.convert('L').convert('1', dither=Image.Dither.NONE)
            bw_canvas.save("bw_canvas.bmp")
            with Image.open("bw_canvas.bmp") as img:
                self.print_graphic(img)

    @staticmethod
    def contains_url(text: str) -> bool:
        url_indicators = ['http://', 'https://', 'www.']
        return any(indicator in text for indicator in url_indicators)

    @staticmethod
    def extract_urls(text: str) -> list[str]:
        words = text.split()
        urls = [word for word in words if PrinterController.contains_url(word)]
        return urls

    @staticmethod
    def is_image_url(url: str) -> bool:
        image_extensions = ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp']
        return any(url.lower().endswith(ext) for ext in image_extensions)

    @staticmethod
    def get_cached_image(url: str):
        md5_hash = hashlib.md5(url).hexdigest()
        try:
            with open(os.path.join("cache", md5_hash)) as f:
                image = f.read()
            return image
        except FileNotFoundError:
            return None

    def print_fortune(self, fortune=None):
        """
        Prints a random fortune from the CSV file and then cuts the fortune.
        """
        try:
            self.printer = Usb(VENDOR_ID, PRODUCT_ID, profile="TM-L90")
            self.printer.open()
            # sanity check
            if self.printer.profile.profile_data['media']['width']['pixels'] != self.MAX_WIDTH:
                logger.warning("Warning: Printer max width does not match expected width.")
            logger.info("USB printer initialized successfully.")
            self.printer.set(align="center", double_height=True, double_width=True, bold=True, underline=True)
            self.print_line("Your Fortune Is\n")
            self.printer.set(normal_textsize=True, bold=False, underline=False)

            with Image.open("branch-left.png") as img:
                self.print_graphic(img)

            if not fortune:
                fortune = self.fortune_manager.get_random_fortune()
            logger.info(f"Printing fortune: {fortune}")
            self.print_emoji_text(fortune.text)
            if self.contains_url(fortune.text):
                urls = self.extract_urls(fortune.text)
                for url in urls:
                    logger.debug(f"Processing fortune URL: {url}")
                    if self.is_image_url(url):
                        logger.debug(f"Cache hit for {url}")
                        from_cache = PrinterController.get_cached_image(url)
                        if from_cache:
                            img = Image.open(from_cache)
                        else:
                            try:
                                response = requests.get(url)
                                img = Image.open(BytesIO(response.content))
                            except Exception as e:
                                logger.error(e)
                                logger.error(f"Failed to fetch or print image from URL {url}: {e}")
                        self.print_graphic(img)

                    self.printer.qr(url)
            with Image.open("branch-right.png") as img:
                self.print_graphic(img)

            self.print_text("\n\n")

            self.printer.image("zoltaur-small.png", impl='graphics')

            self.print_text("https://pawprintprototyping.org/\nFurther Confusion 2026\n\n")
            self.cut()
            self.printer.close()
        except Exception as e:
            print(f"Failed to initialize USB printer: {e}")
