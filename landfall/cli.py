"""The command line."""

import argparse
from pathlib import Path

import numpy as np

from . import pipeline, preview as pictures, recipe as recipes, server, tileset


class Shown:
    """Progress on one line of the terminal."""

    def __init__(self):
        self.last = None

    def __call__(self, what, done, total):
        now = done * 10 // total if total else done // 5_000_000
        if now != self.last:
            self.last = now
            print(f"  {done / 1e6:.0f} MB" + (f" of {total / 1e6:.0f}" if total else ""), flush=True)


def build(args):
    pipeline.build(recipes.load(args.recipe), Path(args.cache), Path(args.out), progress=Shown())


def fetch(args):
    pipeline.fetch(recipes.load(args.recipe), Path(args.cache), progress=Shown())


def show_map(args):
    server.serve(args.regions, args.cache, args.out, args.port, not args.no_browser)


def compare(args):
    """How two regions differ, and whether the tiles of each fit together."""
    a, b = tileset.Tileset(args.first), tileset.Tileset(args.second)
    for channel in sorted({*a.channels} & {*b.channels}):
        (one, seam_one), (two, seam_two) = tileset.read(a, channel), tileset.read(b, channel)
        print(f"{channel}: tiles differ at their edges by up to {seam_one:g} in the first and {seam_two:g} in the second")
        if one.shape != two.shape:
            print("  they cover different areas")
            continue
        difference = np.abs(one.astype(float) - two)
        print(f"  largest difference {difference.max():g}, average {difference.mean():g}")


def preview(args):
    pictures.of_tileset(args.region, args.sea).save(args.picture)


def convert(args):
    recipe = recipes.load(args.recipe)
    print(f"Written to {pipeline.convert(recipe, Path(args.tiles), Path(args.out))}")


def main():
    parser = argparse.ArgumentParser(prog="landfall", description=__doc__)
    commands = parser.add_subparsers(required=True)

    folders = argparse.ArgumentParser(add_help=False)
    folders.add_argument("--cache", default="cache", help="folder with the downloaded data")
    folders.add_argument("--out", default="out", help="folder for the regions")

    command = commands.add_parser("map", parents=[folders], help="pick a region on a map, in the browser")
    command.add_argument("--regions", default="regions", help="folder with the recipes")
    command.add_argument("--port", type=int, default=8712)
    command.add_argument("--no-browser", action="store_true", help="only print the address")
    command.set_defaults(run=show_map)

    command = commands.add_parser("build", parents=[folders], help="make a region, downloading what it needs")
    command.add_argument("recipe", help="such as regions/stjohns.toml")
    command.set_defaults(run=build)

    command = commands.add_parser("fetch", parents=[folders], help="only download what a region needs")
    command.add_argument("recipe")
    command.set_defaults(run=fetch)

    command = commands.add_parser("compare", help="see how two regions differ")
    command.add_argument("first", help="region, or a folder of older tiles")
    command.add_argument("second")
    command.set_defaults(run=compare)

    command = commands.add_parser("preview", help="draw a region from above")
    command.add_argument("region", help="region, or a folder of older tiles")
    command.add_argument("picture", help="such as out/stjohns.png")
    command.add_argument("--sea", type=float, default=0.0, help="its height in metres")
    command.set_defaults(run=preview)

    command = commands.add_parser("convert", help="pack tiles from before there were region files")
    command.add_argument("recipe", help="what they were made from")
    command.add_argument("tiles", help="the folder with their manifest")
    command.add_argument("--out", default="out", help="folder for the region")
    command.set_defaults(run=convert)

    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, NotImplementedError) as problem:
        parser.exit(1, f"{problem}\n")
