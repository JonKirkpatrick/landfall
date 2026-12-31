"""Tiles on disk, laid out as the game reads them."""

import json
import shutil
from pathlib import Path

import numpy as np

from . import roads
from .recipe import APRON, RESOLUTION, SEA
from .water import NONE

MAKER = "landfall"

CREDITS = {
    "height": "Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
              "2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The "
              "organisations in charge of the Copernicus programme by law or by delegation do not incur any "
              "liability for any use of the Copernicus WorldDEM-30",
    "roads": "© OpenStreetMap contributors. What these tiles hold from OpenStreetMap is available under the Open "
              "Database License: https://opendatacommons.org/licenses/odbl/1-0/",
    "water": "Depth of the sea from NOAA National Centers for Environmental Information, whose mosaic includes "
              "the GEBCO grid",
}
STEPS = 256       # In a metre of height. What is finer means nothing, and takes twice the space in git
PREFIX = {"height": "tile", "roads": "road", "water": "water", "cover": "cover"}
NOTHING = {"water": NONE, "cover": 0}  # What a tile holds everywhere if it is left out


def manifest_path(folder, name=None):
    if name:
        return folder / f"{name.lower()}_manifest.json"
    found = sorted(Path(folder).glob("*_manifest.json"))
    if len(found) != 1:
        raise FileNotFoundError(f"There should be one *_manifest.json in {folder}, not {len(found)}")
    return found[0]


def as_text(manifest):
    """One line for each ribbon, or there would be one for every number."""
    listed = manifest.get("ribbons")
    text = json.dumps({**manifest, "ribbons": []} if listed else manifest, indent=4, ensure_ascii=False) + "\n"
    if not listed:
        return text
    lines = ",\n".join("        " + json.dumps(r, separators=(",", ":")) for r in listed)
    return text.replace('"ribbons": []', f'"ribbons": [\n{lines}\n    ]', 1)


def write(recipe, channels, out, **more):
    """Writes the whole set or nothing, and leaves nothing else behind. `more` goes into the manifest."""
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
            fine, kind, values = layout(channel)
            expected = tuple((n - APRON) * fine + APRON for n in recipe.shape) + values
            if field.shape != expected or not np.isfinite(field).all():
                raise ValueError(f"Something is wrong with the {channel}")
            if kind == "<f4":
                field = np.round(field * STEPS) / STEPS
            field = field.astype(kind)
            step, side = RESOLUTION * fine, RESOLUTION * fine + APRON
            for r, row in enumerate(range(recipe.rows[0], recipe.rows[1] + 1)):
                for c, col in enumerate(range(recipe.cols[0], recipe.cols[1] + 1)):
                    y, x = r * step, c * step
                    if channel in NOTHING and field[y:y + side, x:x + side].max() <= max(NOTHING[channel], SEA):
                        continue  # The game knows of the sea
                    (tiles / f"{PREFIX[channel]}_{row}_{col}.bin").write_bytes(field[y:y + side, x:x + side].tobytes())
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
            **more,
            "credits": [CREDITS[channel] for channel in channels if channel in CREDITS],
        }
        manifest_path(partial, recipe.name).write_text(as_text(manifest))
    except BaseException:
        shutil.rmtree(partial)
        raise
    if target.exists():
        shutil.rmtree(target)
    partial.rename(target)
    return target


def layout(channel):
    """Texels along each side of a texel of height, what a value is, and how many there are for a texel."""
    return {"roads": (roads.FINENESS, "u1", (2,)), "cover": (1, "u1", ())}.get(channel, (1, "<f4", ()))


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
    fine, kind, values = layout(channel)
    step, side = RESOLUTION * fine, RESOLUTION * fine + APRON
    field = np.empty((rows * step + APRON, cols * step + APRON, *values), kind)
    seam = 0.0
    for r in range(rows):
        for c in range(cols):
            path = folder / f"{PREFIX[channel]}_{first['row'] + r}_{first['col'] + c}.bin"
            tile = np.fromfile(path, kind) if channel not in NOTHING or path.exists() else np.full(side * side, NOTHING[channel], kind)
            if tile.size != field[:side, :side].size:
                raise ValueError(f"{path} has {tile.size} values instead of {field[:side, :side].size}")
            tile = tile.reshape(side, side, *values)
            y, x = r * step, c * step
            if r and channel not in NOTHING:  # Tiles without any are left out
                seam = max(seam, float(np.abs(field[y, x:x + side].astype(float) - tile[0])[bool(c):].max()))
            if c and channel not in NOTHING:
                seam = max(seam, float(np.abs(field[y:y + side, x].astype(float) - tile[:, 0])[bool(r):].max()))
            field[y:y + side, x:x + side] = tile
    return field, seam
