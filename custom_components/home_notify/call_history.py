"""Pure FRITZ!Box call transitions; no Home Assistant dependencies."""
from datetime import datetime
import re

EMPTY = {"", "none", "unknown", "unavailable", "null", "anonymous", "private"}
VALID = {"idle", "ringing", "dialing", "talking"}
HISTORY_LIMIT = 20
# German/international dialling codes; longest match wins.
PREFIXES = {'0201': 'Essen', '0202': 'Wuppertal', '0203': 'Duisburg', '0208': 'Oberhausen oder Mülheim', '0209': 'Gelsenkirchen', '0231': 'Dortmund', '0234': 'Bochum', '02041': 'Bottrop', '02043': 'Gladbeck', '02301': 'Holzwickede', '02302': 'Witten', '02303': 'Unna', '02304': 'Schwerte', '02305': 'Castrop-Rauxel', '02306': 'Lünen', '02307': 'Kamen', '02309': 'Waltrop', '02323': 'Herne', '02324': 'Hattingen', '02330': 'Herdecke', '02331': 'Hagen', '02335': 'Wetter an der Ruhr', '02336': 'Schwelm', '02351': 'Lüdenscheid', '02361': 'Recklinghausen', '02362': 'Dorsten', '02363': 'Datteln', '02364': 'Haltern', '02365': 'Marl', '02371': 'Iserlohn', '02381': 'Hamm', '02921': 'Soest', '02931': 'Arnsberg', '02941': 'Lippstadt', '0211': 'Düsseldorf', '0212': 'Solingen', '0214': 'Leverkusen', '0221': 'Köln', '0228': 'Bonn', '0241': 'Aachen', '0251': 'Münster', '0271': 'Siegen', '0281': 'Wesel', '02102': 'Ratingen', '02131': 'Neuss', '02151': 'Krefeld', '02161': 'Mönchengladbach', '02191': 'Remscheid', '0521': 'Bielefeld', '05241': 'Gütersloh', '05251': 'Paderborn', '030': 'Berlin', '040': 'Hamburg', '069': 'Frankfurt am Main', '089': 'München', '0261': 'Koblenz', '0331': 'Potsdam', '0341': 'Leipzig', '0345': 'Halle', '0351': 'Dresden', '0361': 'Erfurt', '0371': 'Chemnitz', '0381': 'Rostock', '0385': 'Schwerin', '0391': 'Magdeburg', '0421': 'Bremen', '0431': 'Kiel', '0441': 'Oldenburg', '0451': 'Lübeck', '0511': 'Hannover', '0531': 'Braunschweig', '0541': 'Osnabrück', '0551': 'Göttingen', '0561': 'Kassel', '05361': 'Wolfsburg', '0611': 'Wiesbaden', '0621': 'Mannheim oder Ludwigshafen', '0631': 'Kaiserslautern', '0641': 'Gießen', '0651': 'Trier', '0661': 'Fulda', '0681': 'Saarbrücken', '06131': 'Mainz', '06151': 'Darmstadt', '06221': 'Heidelberg', '0711': 'Stuttgart', '0721': 'Karlsruhe', '0731': 'Ulm', '0761': 'Freiburg', '07131': 'Heilbronn', '0821': 'Augsburg', '0841': 'Ingolstadt', '0851': 'Passau', '0911': 'Nürnberg', '0931': 'Würzburg', '0941': 'Regensburg', '0031': 'den Niederlanden', '0032': 'Belgien', '0033': 'Frankreich', '0039': 'Italien', '0041': 'der Schweiz', '0043': 'Österreich', '0044': 'Großbritannien', '0048': 'Polen', '0090': 'der Türkei'}

def clean(value):
    text = " ".join(str(value if value is not None else "").split())[:120]
    return "" if text.lower() in EMPTY else text

def caller(attributes, state, show_number=False):
    key = {"ringing": "from", "dialing": "to", "talking": "with"}[state]
    number = clean(attributes.get(key))
    name = clean(attributes.get(key + "_name"))
    # HA attributes may be missing in a transition; never invent a number.
    normalized = re.sub(r"[^0-9+]", "", number)
    if normalized.startswith("+"):
        normalized = "00" + normalized[1:]
    if normalized.startswith("0049"):
        normalized = "0" + normalized[4:]
    prefix = next((p for p in sorted(PREFIXES, key=len, reverse=True) if normalized.startswith(p)), "")
    location = PREFIXES.get(prefix, "dem Ausland" if normalized.startswith("00") else "")
    label = name or (f"Unbekannt aus {location}" if location else "Unbekannt")
    return {"caller": label, **({"number": number} if show_number and number else {})}

def transition(history, active, old, new, attrs, now, show_number=False):
    """Update a single call record. Unknown/reconnect edges never imply a call."""
    if old == new:
        return history, active, None
    if old not in VALID or new not in VALID:
        if active and history and history[-1]["id"] == active:
            history = [*history[:-1], {**history[-1], "status": "Verbindung unterbrochen", "end": now}]
        return history, None, None
    if new in {"ringing", "dialing"}:
        # A new start is only credible from idle. FRITZ monitor is one active call.
        if old != "idle":
            return history, active, None
        entry = {"id": now, "start": now, "direction": "eingehend" if new == "ringing" else "ausgehend",
                 "status": "Klingelt" if new == "ringing" else "Wählt", **caller(attrs, new, show_number)}
        return [*history, entry][-HISTORY_LIMIT:], now, entry if new == "ringing" else None
    if not active or not history or history[-1]["id"] != active:
        return history, None, None
    entry = dict(history[-1])
    if new == "talking":
        entry["status"] = "Gespräch"
        entry["answered"] = now
        other = caller(attrs, new, show_number)
        if other["caller"] != "Unbekannt":
            entry["caller"] = other["caller"]
        if show_number and other.get("number"):
            entry["number"] = other["number"]
    elif new == "idle":
        entry["status"] = ("Beendet" if entry.get("answered") else
                           "Verpasst" if entry["direction"] == "eingehend" else "Nicht verbunden")
        entry["end"] = now
        active = None
    return [*history[:-1], entry], active, None

def display(entry):
    if not entry:
        return "Keine Anrufe"
    return f"{entry['status']} • {entry['caller']}" + (f" ({entry['number']})" if entry.get("number") else "")
