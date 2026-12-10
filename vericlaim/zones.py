"""Where the damage is: vocabulary shared by the specialists.

Zones are precise car parts named in the French estimates and image
descriptions. Areas (front, rear, left, right) are coarse enough to compare a
zone with the free-text incident description.
"""

import re

# French phrase -> (zone id, areas of the car it belongs to)
ZONES = {
    "portiere avant gauche": ("front_left_door", {"left"}),
    "portiere avant droite": ("front_right_door", {"right"}),
    "portiere arriere gauche": ("rear_left_door", {"left"}),
    "portiere arriere droite": ("rear_right_door", {"right"}),
    "aile avant gauche": ("front_left_fender", {"front", "left"}),
    "aile avant droite": ("front_right_fender", {"front", "right"}),
    "pare-chocs avant": ("front_bumper", {"front"}),
    "pare-chocs arriere": ("rear_bumper", {"rear"}),
    "capot": ("bonnet", {"front"}),
    "coffre": ("boot", {"rear"}),
    "phare avant": ("front_light", {"front"}),
    "feu arriere": ("rear_light", {"rear"}),
}
ZONE_AREAS = {zone: areas for zone, areas in ZONES.values()}

# Words in an incident description (English or French) -> area.
# "side" means left or right: the description often does not say which.
AREA_WORDS = {
    "front": ["front", "head-on", "bonnet", "hood", "avant"],
    "rear": ["rear", "rear-end", "back", "behind", "boot", "trunk", "arriere"],
    "left": ["left", "gauche"],
    "right": ["right", "droit", "droite"],
    "side": ["side", "lateral", "door", "laterale", "portiere"],
}


def find_zones(text: str) -> list[str]:
    text = text.lower()
    return [zone for phrase, (zone, _) in ZONES.items() if phrase in text]


def zone_areas(zones: list[str]) -> list[str]:
    return sorted({area for zone in zones for area in ZONE_AREAS[zone]})


def description_areas(text: str) -> list[str]:
    """Areas a free-text description points to; empty if it names none.

    An extra word (for example "left" meaning "went away") can only add areas,
    so it hides a contradiction rather than inventing one.
    """
    text = text.lower()
    found = {
        area for area, words in AREA_WORDS.items()
        if any(re.search(rf"\b{re.escape(word)}\b", text) for word in words)
    }
    if "side" in found:
        found = (found - {"side"}) | {"left", "right"}
    return sorted(found)
