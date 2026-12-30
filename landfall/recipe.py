"""What to build: a region file, and where its land lies on the globe."""

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

TEXEL = 4.0        # Metres. These four must agree with src/core/WorldCoordinates.hpp in the game.
RESOLUTION = 256   # Texels along a tile
APRON = 1          # Texels repeated from the next tile
TILE = TEXEL * RESOLUTION

METRES_PER_DEGREE = 111320.0


@dataclass(frozen=True)
class Frame:
    """A flat map: metres east and south of the north-west corner of tile 0, 0."""

    north: float
    west: float
    scale_latitude: float

    @property
    def metres_per_degree_east(self):
        return METRES_PER_DEGREE * math.cos(math.radians(self.scale_latitude))

    def to_metres(self, lat, lon):
        return (lon - self.west) * self.metres_per_degree_east, (self.north - lat) * METRES_PER_DEGREE

    def to_degrees(self, east, south):
        return self.north - south / METRES_PER_DEGREE, self.west + east / self.metres_per_degree_east


@dataclass(frozen=True)
class Recipe:
    name: str
    frame: Frame
    rows: tuple[int, int]  # First and last, both included
    cols: tuple[int, int]
    osm: str | None = None
    width_scale: float = 1.0

    @property
    def shape(self):
        """Texels from north to south and from west to east, with one apron at the far edges."""
        return tuple((last - first + 1) * RESOLUTION + APRON for first, last in (self.rows, self.cols))

    @property
    def corner(self):
        """Metres east and south of the frame's origin."""
        return self.cols[0] * TILE, self.rows[0] * TILE


def load(path):
    data = tomllib.loads(Path(path).read_text())
    roads = data.get("roads", {})
    recipe = Recipe(
        name=data["name"],
        frame=Frame(**data["frame"]),
        rows=tuple(data["tiles"]["rows"]),
        cols=tuple(data["tiles"]["cols"]),
        osm=roads.get("osm"),
        width_scale=roads.get("width_scale", 1.0),
    )
    if not recipe.name.isalnum():
        raise ValueError(f"The name {recipe.name!r} becomes a folder: use letters and digits only")
    for what, span in ("rows", recipe.rows), ("cols", recipe.cols):
        if len(span) != 2 or span[0] > span[1] or span[0] < 0:
            raise ValueError(f"{what} must be the first and the last tile, not {list(span)}")
    return recipe
