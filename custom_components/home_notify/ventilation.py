"""Ventilation advice for open windows. No Home Assistant imports."""
from dataclasses import dataclass
import math

from .const import DEFAULTS

BAD_WEATHER = {"rainy": "window_rain", "pouring": "window_rain", "lightning-rainy": "window_storm",
               "lightning": "window_storm", "hail": "window_storm", "exceptional": "window_storm",
               "snowy": "window_snow", "snowy-rainy": "window_snow"}

@dataclass(frozen=True)
class Climate:
    """Temperature in °C and relative humidity in %; None when unknown."""
    temperature: float | None = None
    humidity: float | None = None

@dataclass(frozen=True)
class Advice:
    message: str
    image: str
    urgent: bool = False

def limits(outdoor):
    """Shortest and longest sensible ventilation time in minutes."""
    for bound, minutes in ((0, (5, 10)), (8, (7, 15)), (15, (10, 20)), (22, (12, 25))):
        if outdoor <= bound:
            return minutes
    return 15, 30

def saturation(temperature):
    return 6.112 * math.exp(17.62 * temperature / (243.12 + temperature))

def vapour(climate):
    return saturation(climate.temperature) * climate.humidity / 100

def cooling(room, outdoor):
    """Fresh air still cools a warm room without making it damp."""
    if not (room.temperature >= 23 and 15 < outdoor.temperature <= room.temperature - 1):
        return False
    target = max(outdoor.temperature, 23)
    return (vapour(room) >= vapour(outdoor)
            and 100 * vapour(outdoor) / saturation(target) <= 60)

OPEN_ROOM = 24.5
OPEN_DIFFERENCE = 1.5

def opening_helps(room, outdoor, active=False):
    """Warm room and noticeably cooler, not damper air outside; with hysteresis."""
    if room.temperature is None or outdoor.temperature is None:
        return False
    slack = 1 if active else 0
    if room.temperature < OPEN_ROOM - slack or room.temperature - outdoor.temperature < OPEN_DIFFERENCE - slack:
        return False
    return room.humidity is None or outdoor.humidity is None or vapour(outdoor) <= vapour(room) * 1.05

def advise(minutes, condition, outdoor, room, rain_soon=False, frost=None,
           rain_delay_minutes=DEFAULTS["rain_delay_minutes"]):
    """Return Advice when the window should be closed, otherwise None."""
    if condition in BAD_WEATHER:
        return Advice("Wetter ungünstig • Fenster schließen empfohlen!", BAD_WEATHER[condition], True)
    if rain_soon and minutes >= rain_delay_minutes:
        return Advice("Regen zieht auf • Fenster schließen empfohlen!", "window_rain")
    if outdoor.temperature is None:
        return None
    shortest, longest = limits(outdoor.temperature)
    if minutes < shortest:
        return None
    if frost is not None and outdoor.temperature <= frost:
        return Advice("Frost draußen • Fenster schließen empfohlen!", "window_cold", True)
    if room.temperature is not None:
        if room.temperature >= 23 and outdoor.temperature >= room.temperature + 1:
            return Advice("Draußen wärmer als drinnen • Fenster schließen empfohlen!", "window_heat")
        if room.temperature < 17 and outdoor.temperature < room.temperature:
            return Advice("Raum kühlt aus • Fenster schließen empfohlen!", "window_cold")
        if room.humidity is not None and outdoor.humidity is not None:
            if vapour(outdoor) > vapour(room) * 1.05:
                return Advice("Draußen feuchter als drinnen • Fenster schließen empfohlen!", "window_humid")
            if cooling(room, outdoor):
                return None
            if outdoor.temperature <= 15 and 40 <= room.humidity <= 55:
                return Advice("Raumluft ausgewogen • Fenster schließen empfohlen!", "window_good")
    if minutes >= longest:
        return Advice("Lüftungszeit erreicht • Fenster schließen empfohlen!",
                      "window_cold" if outdoor.temperature <= 8 else "windows")
    return None
