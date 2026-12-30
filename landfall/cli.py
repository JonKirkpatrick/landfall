"""The command line."""

import argparse
import json
import time
from pathlib import Path

import numpy as np

from . import heights, recipe as recipes, roads, tileset


def build(args):
    start = time.time()
    recipe = recipes.load(args.recipe)
    cache = Path(args.cache)
    print(f"{recipe.name}: {recipe.shape[0] // recipes.RESOLUTION} by {recipe.shape[1] // recipes.RESOLUTION} tiles")
    channels = {"height": heights.build(recipe, cache / "dem")}
    print(f"  land from 0 to {channels['height'].max():.0f} m")
    if recipe.osm:
        found = roads.read(recipe, cache / "osm" / f"{recipe.osm}.osm.pbf")
        print(f"  {len(found)} roads")
        channels["roads"] = roads.build(recipe.shape, found)
    print(f"  written to {tileset.write(recipe, channels, args.out)} after {time.time() - start:.0f} s")


def compare(args):
    """How two tilesets differ, and whether the tiles of each fit together."""
    a, b = (Path(p) if Path(p).is_file() else tileset.manifest_path(Path(p)) for p in (args.first, args.second))
    has = [set(json.loads(p.read_text())["channels"]) for p in (a, b)]
    for channel in sorted(has[0] & has[1]):
        (one, seam_one), (two, seam_two) = tileset.read(a, channel), tileset.read(b, channel)
        print(f"{channel}: tiles differ at their edges by up to {seam_one:g} in the first and {seam_two:g} in the second")
        if one.shape != two.shape:
            print("  they cover different areas")
            continue
        difference = np.abs(one - two)
        print(f"  largest difference {difference.max():g}, average {difference.mean():g}")


def preview(args):
    from PIL import Image

    manifest = Path(args.tiles) if Path(args.tiles).is_file() else tileset.manifest_path(Path(args.tiles))
    land, _ = tileset.read(manifest, "height")
    south, east = np.gradient(land, recipes.TEXEL)
    picture = np.clip(150 - 220 * (south + east), 20, 245)[..., None].repeat(3, 2)
    picture[land < args.sea] = (45, 85, 140)
    if "roads" in json.loads(manifest.read_text())["channels"]:
        road, _ = tileset.read(manifest, "roads")
        picture[road * roads.RANGE < roads.EDGE] = (215, 70, 35)
    Image.fromarray(picture.astype(np.uint8)).save(args.picture)


def main():
    parser = argparse.ArgumentParser(prog="landfall", description=__doc__)
    commands = parser.add_subparsers(required=True)

    command = commands.add_parser("build", help="make the tiles of a region")
    command.add_argument("recipe", help="such as regions/stjohns.toml")
    command.add_argument("--cache", default="cache", help="folder with the downloaded data")
    command.add_argument("--out", default="out", help="folder for the tilesets")
    command.set_defaults(run=build)

    command = commands.add_parser("compare", help="see how two tilesets differ")
    command.add_argument("first", help="manifest, or a folder with one")
    command.add_argument("second")
    command.set_defaults(run=compare)

    command = commands.add_parser("preview", help="draw a tileset from above")
    command.add_argument("tiles", help="manifest, or a folder with one")
    command.add_argument("picture", help="such as out/stjohns.png")
    command.add_argument("--sea", type=float, default=4.5, help="metres; 4.5 in the game")
    command.set_defaults(run=preview)

    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, NotImplementedError) as problem:
        parser.exit(1, f"{problem}\n")
