"""Tiles on disk, laid out as the game reads them."""

import json
import shutil
from pathlib import Path

import numpy as np

from .recipe import APRON, RESOLUTION

SIDE = RESOLUTION + APRON
MAKER = "landfall"

CREDITS = {
    "height": "Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
              "2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved",
    "roads": "© OpenStreetMap contributors, available under the Open Database License",
    "water": "Depth of the sea from NOAA National Centers for Environmental Information",
}
STEPS = {"height": 256, "roads": 1024, "water": 256}  # In a metre, or in the whole range of a road's value
PREFIX = {"height": "tile", "roads": "road", "water": "water"}


def manifest_path(folder, name=None):
    if name:
        return folder / f"{name.lower()}_manifest.json"
    found = sorted(Path(folder).glob("*_manifest.json"))
    if len(found) != 1:
        raise FileNotFoundError(f"There should be one *_manifest.json in {folder}, not {len(found)}")
    return found[0]


def write(recipe, channels, out):
    """Writes the whole set or nothing, and leaves nothing else behind."""
    target = Path(out) / recipe.name
    if target.exists() and not is_ours(target):
        raise FileExistsError(f"{target} was not made by {MAKER}, so it stays")
    partial = Path(out) / f".{recipe.name}.partial"
    if partial.exists():
        shutil.rmtree(partial)
    tiles = partial / "tiles" / recipe.name
    tiles.mkdir(parents=True)
    try:
        for channel, field in channels.items():
            if field.shape != recipe.shape or not np.isfinite(field).all():
                raise ValueError(f"Something is wrong with the {channel}")
            # What is finer means nothing, and takes twice the space in git
            field = (np.round(field * STEPS[channel]) / STEPS[channel]).astype("<f4")
            for r, row in enumerate(range(recipe.rows[0], recipe.rows[1] + 1)):
                for c, col in enumerate(range(recipe.cols[0], recipe.cols[1] + 1)):
                    y, x = r * RESOLUTION, c * RESOLUTION
                    (tiles / f"{PREFIX[channel]}_{row}_{col}.bin").write_bytes(field[y:y + SIDE, x:x + SIDE].tobytes())
        lat, lon = recipe.frame.to_degrees(*recipe.corner)
        manifest = {
            "schemaVersion": 2,
            "name": recipe.name,
            "worldOriginLatLon": [round(lat, 6), round(lon, 6)],
            "tileBoundsUpperLeft": {"row": recipe.rows[0], "col": recipe.cols[0]},
            "tileBoundsLowerRight": {"row": recipe.rows[1], "col": recipe.cols[1]},
            "tileDirectory": f"./tiles/{recipe.name}",
            "channels": list(channels),
            "madeBy": MAKER,
            "credits": [CREDITS[channel] for channel in channels],
        }
        manifest_path(partial, recipe.name).write_text(json.dumps(manifest, indent=4, ensure_ascii=False) + "\n")
    except BaseException:
        shutil.rmtree(partial)
        raise
    if target.exists():
        shutil.rmtree(target)
    partial.rename(target)
    return target


def is_ours(folder):
    try:
        return json.loads(manifest_path(folder).read_text()).get("madeBy") == MAKER
    except (OSError, ValueError):
        return False


def read(manifest_file, channel):
    """A channel as one array again, and the largest difference where two tiles repeat the same texels."""
    manifest_file = Path(manifest_file)
    manifest = json.loads(manifest_file.read_text())
    first, last = manifest["tileBoundsUpperLeft"], manifest["tileBoundsLowerRight"]
    folder = manifest_file.parent / manifest["tileDirectory"]
    rows, cols = (last[k] - first[k] + 1 for k in ("row", "col"))
    field = np.empty((rows * RESOLUTION + APRON, cols * RESOLUTION + APRON), np.float32)
    seam = 0.0
    for r in range(rows):
        for c in range(cols):
            path = folder / f"{PREFIX[channel]}_{first['row'] + r}_{first['col'] + c}.bin"
            tile = np.fromfile(path, "<f4")
            if tile.size != SIDE * SIDE:
                raise ValueError(f"{path} has {tile.size} values instead of {SIDE * SIDE}")
            tile = tile.reshape(SIDE, SIDE)
            y, x = r * RESOLUTION, c * RESOLUTION
            if r:
                seam = max(seam, float(np.abs(field[y, x:x + SIDE] - tile[0])[bool(c):].max()))
            if c:
                seam = max(seam, float(np.abs(field[y:y + SIDE, x] - tile[:, 0])[bool(r):].max()))
            field[y:y + SIDE, x:x + SIDE] = tile
    return field, seam
