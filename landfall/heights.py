"""The height of the land, from Copernicus GLO-30."""

import math

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from rasterio.windows import Window

from .recipe import TEXEL

PER_DEGREE = 3600   # Pixels from north to south in one degree
MARGIN = 8          # Pixels around the region that the resampling may look at


def cell_name(lat, lon):
    """The Copernicus file of the degree with this south-west corner."""
    return (f"Copernicus_DSM_COG_10_{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_"
            f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00_DEM.tif")


def cells(recipe):
    """South-west corners of the degrees that the region touches."""
    east, south = recipe.corner
    rows, cols = recipe.shape
    north, west = recipe.frame.to_degrees(east, south)
    bottom, right = recipe.frame.to_degrees(east + cols * TEXEL, south + rows * TEXEL)
    half = 0.5 / PER_DEGREE  # Each file starts half a pixel north and west of its degree
    return [(lat, lon) for lat in range(math.floor(north - half - 1e-9), math.floor(bottom - half) - 1, -1)
            for lon in range(math.floor(west + half + 1e-9), math.floor(right + half) + 1)]


def wider(land, width):
    """Stretches the rows of a degree to more pixels. Further from the equator, Copernicus has fewer."""
    if land.shape[1] == width:
        return land
    x = np.clip((np.arange(width) + 0.5) * land.shape[1] / width - 0.5, 0, land.shape[1] - 1)
    left = np.minimum(x.astype(int), land.shape[1] - 2)
    part = (x - left).astype(np.float32)
    return land[:, left] * (1 - part) + land[:, left + 1] * part


def build(recipe, folder, sea=frozenset()):
    """Metres above the sea for every texel of the region, as one array. Texels are measured at their middle.

    `sea` are the degrees that Copernicus leaves out because there is no land in them.
    """
    needed = cells(recipe)
    missing = [cell_name(*c) for c in needed if c not in sea and not (folder / cell_name(*c)).exists()]
    if missing:
        raise FileNotFoundError(f"Not in {folder}: {', '.join(missing)}")
    land = {}
    transform = crs = None
    top, left = max(lat for lat, _ in needed), min(lon for _, lon in needed)
    for lat, lon in needed:
        if (lat, lon) in sea:
            continue
        with rasterio.open(folder / cell_name(lat, lon)) as src:
            if transform is None or src.width > width:
                width, height, crs = src.width, src.height, src.crs
                transform = from_origin(src.bounds.left - (lon - left), src.bounds.top + (top - lat), *src.res)
            land[lat, lon] = src.read(1)
    if not land:
        raise ValueError("There is only sea in this region")

    down, across = top - min(lat for lat, _ in needed) + 1, max(lon for _, lon in needed) - left + 1
    mosaic = np.zeros((down * height, across * width), np.float32)
    for (lat, lon), part in land.items():
        y, x = (top - lat) * height, (lon - left) * width
        mosaic[y:y + height, x:x + width] = wider(part, width)
    mosaic = np.pad(mosaic, MARGIN, mode="edge")
    transform = transform * rasterio.Affine.translation(-MARGIN, -MARGIN)

    # Where the region is among the pixels
    east, south = recipe.corner
    rows, cols = recipe.shape
    lat, lon = recipe.frame.to_degrees(east, south)
    end_lat, end_lon = recipe.frame.to_degrees(east + cols * TEXEL, south + rows * TEXEL)
    x, y = ~transform * (lon, lat)
    end_x, end_y = ~transform * (end_lon, end_lat)
    x0, y0 = max(int(x) - MARGIN, 0), max(int(y) - MARGIN, 0)
    part = mosaic[y0:math.ceil(end_y) + MARGIN, x0:math.ceil(end_x) + MARGIN]

    profile = dict(driver="GTiff", width=part.shape[1], height=part.shape[0], count=1, dtype="float32", crs=crs,
                   transform=transform * rasterio.Affine.translation(x0, y0))
    with MemoryFile() as memory:
        with memory.open(**profile) as dst:
            dst.write(part, 1)
        with memory.open() as src:
            result = src.read(1, window=Window(x - x0, y - y0, end_x - x, end_y - y),
                              out_shape=(rows, cols), resampling=Resampling.cubic_spline)
    return np.maximum(result.astype(np.float32), 0.0)
