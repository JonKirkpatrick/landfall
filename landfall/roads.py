"""How far it is to the edge of the nearest road, from OpenStreetMap."""

import re
from dataclasses import dataclass

import numpy as np
import osmium

from .recipe import TEXEL

# What the game's shader makes of a road tile: a value of 1 is RANGE metres, and a road is painted wherever
# that comes to less than EDGE. See sampleRoadSDF and roadWidth in bin/shaders/paperTerrain.frag.
RANGE = 50.0
EDGE = 12.0

LANE = 3.5  # Metres

# Metres of road, and metres of shoulder to add when OpenStreetMap knows the number of lanes.
# Each half of a divided road is a way of its own.
KINDS = {
    "motorway": (10.0, 3.0), "trunk": (9.0, 2.0), "primary": (8.5, 1.0), "secondary": (8.0, 1.0),
    "tertiary": (7.5, 0.5), "unclassified": (6.5, 0.0), "residential": (7.0, 0.0), "living_street": (6.0, 0.0),
    "motorway_link": (6.0, 2.0), "trunk_link": (6.0, 2.0), "primary_link": (5.5, 1.0),
    "secondary_link": (5.0, 1.0), "tertiary_link": (5.0, 0.5),
}


@dataclass(frozen=True)
class Road:
    points: np.ndarray  # Metres east and south of the first texel's corner, one row each
    width: float


def width_of(tags):
    """Metres, or None for what is not a road to paint."""
    kind = tags.get("highway")
    if kind not in KINDS or tags.get("tunnel", "no") != "no" or tags.get("area") == "yes":
        return None
    usual, shoulder = KINDS[kind]
    measured = re.fullmatch(r"(\d+(?:\.\d+)?)(?: ?m)?", tags.get("width", ""))
    if measured and 2.0 <= float(measured[1]) <= 60.0:
        return float(measured[1])
    lanes = tags.get("lanes", "")
    if lanes.isdecimal() and 1 <= int(lanes) <= 12:
        return max(int(lanes) * LANE + shoulder, 4.0)
    return usual


def read(recipe, path):
    """The roads in and near the region."""
    corner = np.array(recipe.grid)
    size = np.array(recipe.shape[::-1]) * TEXEL
    roads = []
    ways = osmium.FileProcessor(str(path)).with_locations().with_filter(osmium.filter.KeyFilter("highway"))
    for way in ways:
        if not way.is_way():
            continue
        width = width_of(dict(way.tags))
        if width is None:
            continue
        points = np.array([recipe.frame.to_metres(n.lat, n.lon) for n in way.nodes if n.location.valid()])
        if len(points) < 2:
            continue
        points -= corner
        if (points.max(0) > -RANGE).all() and (points.min(0) < size + RANGE).all():
            roads.append(Road(points, width * recipe.width_scale))
    return roads


def build(shape, roads):
    """The game's road value for every texel of the region, as one array.

    Measured from the lines themselves instead of from painted texels, so roads are as smooth as the
    data, and the region is only cut into tiles afterwards, so nothing changes at the edge of a tile.
    """
    nearest = np.full(shape, RANGE - EDGE, np.float32)  # Metres to the edge of a road, below 0 on it
    for road in roads:
        half = road.width / 2
        reach = half + RANGE - EDGE
        for a, b in zip(road.points[:-1], road.points[1:]):
            # Texel i is measured at its middle, as the height is
            low = np.maximum(np.floor((np.minimum(a, b) - reach) / TEXEL - 0.5).astype(int), 0)
            high = np.minimum(np.ceil((np.maximum(a, b) + reach) / TEXEL + 0.5).astype(int), shape[::-1])
            if (low >= high).any():
                continue
            x = (np.arange(low[0], high[0]) + 0.5) * TEXEL - a[0]
            z = ((np.arange(low[1], high[1]) + 0.5) * TEXEL - a[1])[:, None]
            dx, dz = b - a
            length = dx * dx + dz * dz
            along = np.clip((x * dx + z * dz) / length, 0.0, 1.0) if length > 0 else 0.0
            distance = np.hypot(x - along * dx, z - along * dz) - half
            part = nearest[low[1]:high[1], low[0]:high[0]]
            np.minimum(part, distance, out=part, casting="same_kind")
    return np.clip((nearest + EDGE) / RANGE, 0.0, 1.0)
