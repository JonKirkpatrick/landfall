"""Roads from OpenStreetMap: how high they lie, the ground along them, and the tiles the game draws them from."""

from dataclasses import dataclass

import numpy as np
import osmium
from scipy.ndimage import distance_transform_edt
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import splu

from . import features
from .recipe import TEXEL
from .water import NONE, at

# The tiles. All of this must match kRoad... in the game's WorldCoordinates.hpp and roadAt in common/terrain.glsl
FINENESS = 2       # Texels along each side of a texel of height
RANGE = 8.0        # Metres from the edge of a road, inwards and outwards, that fit in a byte

LANE = 3.5         # Metres
NARROWEST = 2.4    # Metres. What is narrower would fall between the texels

# Metres of road, metres of shoulder to add when OpenStreetMap knows the number of lanes, and over how many metres
# its height is evened out: 0 leaves the ground as it is. Each half of a divided road is a way of its own.
KINDS = {
    "motorway": (10.0, 3.0, 40), "trunk": (9.0, 2.0, 35), "primary": (8.5, 1.0, 25), "secondary": (8.0, 1.0, 25),
    "tertiary": (7.5, 0.5, 20), "unclassified": (6.5, 0.0, 15), "residential": (7.0, 0.0, 15),
    "living_street": (6.0, 0.0, 15), "motorway_link": (6.0, 2.0, 30), "trunk_link": (6.0, 2.0, 25),
    "primary_link": (5.5, 1.0, 20), "secondary_link": (5.0, 1.0, 20), "tertiary_link": (5.0, 0.5, 15),
    "service": (4.5, 0.0, 12), "track": (3.0, 0.0, 10), "pedestrian": (5.0, 0.0, 12),
    "path": (2.4, 0.0, 0), "footway": (2.4, 0.0, 0), "cycleway": (3.0, 0.0, 0), "bridleway": (2.4, 0.0, 0),
}
NATURAL = {"track", "path", "footway", "bridleway"}  # Not paved, unless it is known that they are
UNPAVED = {"unpaved", "gravel", "fine_gravel", "compacted", "dirt", "earth", "ground", "grass", "mud", "sand",
           "pebblestone", "rock", "woodchips"}
MINOR = {"service": {"driveway", "parking_aisle", "drive-through", "emergency_access"}, "footway": {"sidewalk", "crossing"}}

STEP = 8.0         # Metres between points along a road
SHOULDER = 1.0     # Metres of level ground beside it
LEVEL = 4.0        # Metres to each side of the middle that are level at least: less would fall between the texels
BANK = 0.4         # Metres that a bank rises or falls per metre, at first
BANK_BEND = 0.03   # How much more with every metre from there
BANK_REACH = 24.0
CULVERT = 25.0     # Metres. A bridge up to so long, with no road below it, becomes a bank with the water led through


@dataclass(frozen=True)
class Road:
    nodes: list         # Ids
    points: np.ndarray  # Metres east and south of the first texel's corner, one row each
    width: float
    paved: bool = True
    even: float = 0.0   # Metres over which its height is evened out
    bridge: bool = False
    name: str = ""


def width_of(tags):
    """Metres, or None for what is not a road to paint."""
    kind = tags.get("highway")
    if (kind not in KINDS or tags.get("tunnel", "no") != "no" or tags.get("area") == "yes"
            or tags.get("indoor", "no") != "no" or tags.get(kind) in MINOR.get(kind, ())):
        return None
    usual, shoulder, _ = KINDS[kind]
    measured = features.number(tags.get("width"))
    if measured and 1.0 <= measured <= 60.0:
        return max(measured, NARROWEST)
    lanes = tags.get("lanes", "")
    if lanes.isdecimal() and 1 <= int(lanes) <= 12:
        return max(int(lanes) * LANE + shoulder, 4.0)
    return usual


def is_paved(tags):
    surface = tags.get("surface")
    return tags["highway"] not in NATURAL if surface is None else surface.split(":")[0] not in UNPAVED


def read(recipe, path):
    """The roads in and near the region."""
    corner = np.array(recipe.grid)
    size = np.array(recipe.shape[::-1]) * TEXEL
    roads = []
    ways = osmium.FileProcessor(str(path)).with_locations().with_filter(osmium.filter.KeyFilter("highway"))
    for way in ways:
        if not way.is_way():
            continue
        tags = dict(way.tags)
        width = width_of(tags)
        if width is None:
            continue
        nodes = [n for n in way.nodes if n.location.valid()]
        if len(nodes) < 2:
            continue
        points = np.array([recipe.frame.to_metres(n.lat, n.lon) for n in nodes]) - corner
        if (points.max(0) > -BANK_REACH).all() and (points.min(0) < size + BANK_REACH).all():
            roads.append(Road([n.ref for n in nodes], points, width * recipe.width_scale, is_paved(tags),
                              KINDS[tags["highway"]][2], tags.get("bridge", "no") != "no", tags.get("name", "")))
    return roads


@dataclass(frozen=True)
class Course:
    """A road as short straight pieces, with the height at each point."""
    road: Road
    points: np.ndarray
    heights: np.ndarray


def courses(roads, ground):
    """How high each road lies: near the ground, but even, and the same for all that meet in a point.

    `ground` gives the height of the land at points. Bridges take no notice of it, only of what they join."""
    places, index, chains = [], {}, []

    def point(key, place):
        if key not in index:
            index[key] = len(places)
            places.append(place)
        return index[key]

    for n, road in enumerate(roads):
        chain = [point(road.nodes[0], road.points[0])]
        for k, (a, b) in enumerate(zip(road.points[:-1], road.points[1:])):
            pieces = max(int(np.ceil(np.hypot(*(b - a)) / STEP)), 1)
            chain += [point((n, k, j), a + (b - a) * j / pieces) for j in range(1, pieces)]
            chain.append(point(road.nodes[k + 1], b))
        chains.append(np.array(chain))
    if not places:
        return []
    places = np.array(places)
    land = ground(places)

    # The least squares of: how far it is from the ground, and how much its slope changes
    weight = np.zeros(len(places))
    first, middle, last, even = [], [], [], []
    ends = {}
    for road, chain in zip(roads, chains):
        if not road.even:
            continue
        lengths = np.hypot(*np.diff(places[chain], axis=0).T)
        if not road.bridge:
            np.add.at(weight, chain[:-1], lengths / 2)
            np.add.at(weight, chain[1:], lengths / 2)
        first.append(chain[:-2]), middle.append(chain[1:-1]), last.append(chain[2:])
        even.append(np.full(max(len(chain) - 2, 0), max(road.even, 1.0)))
        ends.setdefault(chain[0], []).append((chain[1], road.even))
        ends.setdefault(chain[-1], []).append((chain[-2], road.even))
    for here, meeting in ends.items():
        if len(meeting) == 2:  # One road that is drawn in two parts
            (a, one), (b, two) = meeting
            first.append([a]), middle.append([here]), last.append([b]), even.append([max(min(one, two), 1.0)])
    a, b, c, even = (np.concatenate(part) for part in (first, middle, last, even))
    before, after = (np.maximum(np.hypot(*(places[p] - places[b]).T), 0.5) for p in (a, c))
    strength = even.astype(float) ** 2 / np.sqrt((before + after) / 2)
    row = np.arange(len(a))
    bend = csr_matrix((np.concatenate([strength / before, -strength / before - strength / after, strength / after]),
                       (np.concatenate([row, row, row]), np.concatenate([a, b, c]))), (len(a), len(places)))
    weight = np.maximum(weight, 1e-4)  # Paths have no other: they are as high as the ground, or the road they join
    system = bend.T @ bend + csr_matrix((weight, (np.arange(len(places)),) * 2), (len(places),) * 2)
    height = splu(system.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0,
                  options={"SymmetricMode": True}).solve(weight * land)
    return [Course(road, places[chain], height[chain]) for road, chain in zip(roads, chains)]


def paint(found, shape):
    """Numbers the pieces of roads, and says which one the middle of a road at each texel belongs to, from 0, or -1."""
    parts = [np.column_stack([c.points[:-1], c.heights[:-1], c.points[1:], c.heights[1:],
                              np.full(len(c.points) - 1, c.road.width / 2)]) for c in found]
    pieces = np.concatenate(parts) if parts else np.zeros((0, 7))
    painted = np.full(shape, -1, np.int32)
    for share in np.linspace(0, 1, int(STEP / 2) + 1):
        x, y = np.floor((pieces[:, 0:2] + (pieces[:, 3:5] - pieces[:, 0:2]) * share) / TEXEL).astype(int).T
        good = (x >= 0) & (y >= 0) & (x < shape[1]) & (y < shape[0])
        painted[y[good], x[good]] = np.flatnonzero(good)
    return pieces, painted


def split(found, shape):
    """Those that lie on the ground, and the bridges that need to be built."""
    _, below = paint([c for c in found if not c.road.bridge], shape)
    ground, bridges = [], []
    for course in found:
        lengths = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(course.points, axis=0).T))])
        if not course.road.bridge:
            ground.append(course)
            continue
        inner = course.points[(lengths > 5) & (lengths < lengths[-1] - 5)]
        x, y = np.floor(inner / TEXEL).astype(int).T
        good = (x >= 0) & (y >= 0) & (x < shape[1]) & (y < shape[0])
        crosses = (below[y[good], x[good]] >= 0).any()
        (ground if lengths[-1] <= CULVERT and not crosses else bridges).append(course)
    return ground, bridges


def grade(land, surface, wet, lakes, found):
    """Levels the ground across roads, with banks beside them. Streams go through below them.

    `surface` is the height of the water, `wet` the sea and `lakes` what else must not be filled in."""
    pieces, painted = paint([c for c in found if c.road.even > 0], land.shape)
    if not (painted >= 0).any():
        return land, surface
    away, nearest = distance_transform_edt(painted < 0, return_indices=True)
    close = away * TEXEL < BANK_REACH + pieces[:, 6].max() + SHOULDER + TEXEL
    rows, cols = np.nonzero(close)
    near = pieces[painted[nearest[0][close], nearest[1][close]]]
    x, y = (cols + 0.5) * TEXEL - near[:, 0], (rows + 0.5) * TEXEL - near[:, 1]
    dx, dy = near[:, 3] - near[:, 0], near[:, 4] - near[:, 1]
    along = np.clip((x * dx + y * dy) / np.maximum(dx * dx + dy * dy, 1e-6), 0, 1)
    height = near[:, 2] + along * (near[:, 5] - near[:, 2])
    away = np.maximum(np.hypot(x - along * dx, y - along * dy) - np.maximum(near[:, 6] + SHOULDER, LEVEL), 0)

    ground, water = land[close], surface[close]
    stream = (water != NONE) & ~wet[close] & ~lakes[close]
    rise = away * (BANK + BANK_BEND * away)
    banked = np.clip(ground, height - rise, height + rise)
    change = (away < BANK_REACH) & (water == NONE) & ~wet[close] | (away <= 0) & stream
    land, surface = land.copy(), surface.copy()
    land[close] = np.where(change, banked, ground).astype(np.float32)
    surface[close] = np.where(change, NONE, water)
    return land, surface


def build(shape, found):
    """The road tiles as one array: for every texel of 2 m, the metres to the edge of the nearest road, from -RANGE
    on it to RANGE, and whether that is paved. Both as bytes.

    Measured from the lines themselves instead of from painted texels, so roads are as smooth as the data."""
    fine = TEXEL / FINENESS
    shape = tuple((n - 1) * FINENESS + 1 for n in shape)
    nearest = np.full(shape, RANGE, np.float32)
    paved = np.zeros(shape, np.uint8)
    for course in sorted(found, key=lambda c: c.road.paved):
        half = course.road.width / 2
        reach = half + RANGE
        # The first texel is where the first one of the heights is
        points = course.road.points - TEXEL / 2
        for a, b in zip(points[:-1], points[1:]):
            low = np.maximum(np.floor((np.minimum(a, b) - reach) / fine).astype(int), 0)
            high = np.minimum(np.ceil((np.maximum(a, b) + reach) / fine).astype(int) + 1, shape[::-1])
            if (low >= high).any():
                continue
            x = np.arange(low[0], high[0]) * fine - a[0]
            z = (np.arange(low[1], high[1]) * fine - a[1])[:, None]
            dx, dz = b - a
            length = dx * dx + dz * dz
            along = np.clip((x * dx + z * dz) / length, 0.0, 1.0) if length > 0 else 0.0
            distance = np.hypot(x - along * dx, z - along * dz) - half
            window = slice(low[1], high[1]), slice(low[0], high[0])
            closer = distance < nearest[window]
            nearest[window][closer] = distance[closer]
            paved[window][closer] = 255 if course.road.paved else 0
    value = np.round((np.clip(nearest, -RANGE, RANGE) + RANGE) / (2 * RANGE) * 255).astype(np.uint8)
    return np.stack([value, paved], axis=-1)
