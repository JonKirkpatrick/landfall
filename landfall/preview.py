"""Pictures of land from above."""

import json

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling

from . import recipe as recipes, roads, tileset

SEA = 45, 85, 140


def relief(land, east_step, south_step):
    """Light from the north-west, as on maps."""
    south, east = np.gradient(land, south_step, east_step)
    return np.clip(150 - 220 * (south + east), 20, 245)[..., None].repeat(3, 2)


def of_tileset(manifest, sea=4.5):
    land, _ = tileset.read(manifest, "height")
    picture = relief(land, recipes.TEXEL, recipes.TEXEL)
    picture[land < sea] = SEA
    if "roads" in json.loads(manifest.read_text())["channels"]:
        road, _ = tileset.read(manifest, "roads")
        picture[road * roads.RANGE < roads.EDGE] = (215, 70, 35)
    return Image.fromarray(picture.astype(np.uint8))


def of_cell(path, size=600):
    """A whole degree, from the small copies inside the file."""
    with rasterio.open(path) as src:
        land = src.read(1, out_shape=(size, size), resampling=Resampling.average)
        lat = (src.bounds.top + src.bounds.bottom) / 2
    north, east = recipes.wgs84(lat)
    picture = relief(land * 2.0, east / size, north / size)  # Steeper, since so much is averaged away
    picture[land <= 0] = SEA
    return Image.fromarray(picture.astype(np.uint8))
