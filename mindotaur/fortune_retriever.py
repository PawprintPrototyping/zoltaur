import csv
import random

from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto

class Vibe(Enum):
    NEUTRAL = ""
    GOOD = "good"
    BAD = "bad" 

@dataclass
class Fortune:
    text: str
    vibe: Vibe

class FortuneRetriever:

    def get_random_fortune(self) -> Fortune:
        """
        Retrieves a random fortune from the CSV file.
        """
        default_fortune = Fortune("No fortune available", Vibe.NEUTRAL)
        now = datetime.now()
        current_hour = now.hour
        # True if between 10 PM (22) and 6 AM (6)
        is_nsfw_time = current_hour >= 22 or current_hour < 6
        fortunes = []
        try:
            with open("Zoltaur Content - Fortunes.csv", "r") as file:
                csv_reader = csv.reader(file)
                csv_reader.__next__()  # Skip header row
                for row in csv_reader:
                    is_nsfw_val = bool(row[3].strip())
                    # If the fortune IS nsfw, but it IS NOT nsfw time, skip it.
                    if is_nsfw_val and not is_nsfw_time:
                        continue
                    fortunes.append(Fortune(row[0].strip(), Vibe(row[1].strip().lower())))
            return random.choice(fortunes) if fortunes else default_fortune
        except Exception as e:
            print(f"Error reading fortunes: {e}")
            return default_fortune