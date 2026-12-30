"""The command line."""

import argparse
import json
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
    """How two tilesets differ, and whether the tiles of each fit together."""
    a, b = (Path(p) if Path(p).is_file() else tileset.manifest_path(Path(p)) for p in (args.first, args.second))
    has = [set(json.loads(p.read_text())["channels"]) for p in (a, b)]
    for channel in sorted(has[0] & has[1]):
        (one, seam_one), (two, seam_two) = tileset.read(a, channel), tileset.read(b, channel)
        print(f"{channel}: tiles differ at their edges by up to {seam_one:g} in the first and {seam_two:g} in the second")
        if one.shape != two.shape:
            print("  they cover different areas")
            continue
        difference = np.abs(one.astype(float) - two)
        print(f"  largest difference {difference.max():g}, average {difference.mean():g}")


def preview(args):
    manifest = Path(args.tiles) if Path(args.tiles).is_file() else tileset.manifest_path(Path(args.tiles))
    pictures.of_tileset(manifest, args.sea).save(args.picture)


def main():
    parser = argparse.ArgumentParser(prog="landfall", description=__doc__)
    commands = parser.add_subparsers(required=True)

    folders = argparse.ArgumentParser(add_help=False)
    folders.add_argument("--cache", default="cache", help="folder with the downloaded data")
    folders.add_argument("--out", default="out", help="folder for the tilesets")

    command = commands.add_parser("map", parents=[folders], help="pick a region on a map, in the browser")
    command.add_argument("--regions", default="regions", help="folder with the region files")
    command.add_argument("--port", type=int, default=8712)
    command.add_argument("--no-browser", action="store_true", help="only print the address")
    command.set_defaults(run=show_map)

    command = commands.add_parser("build", parents=[folders], help="make the tiles of a region, downloading what it needs")
    command.add_argument("recipe", help="such as regions/stjohns.toml")
    command.set_defaults(run=build)

    command = commands.add_parser("fetch", parents=[folders], help="only download what a region needs")
    command.add_argument("recipe")
    command.set_defaults(run=fetch)

    command = commands.add_parser("compare", help="see how two tilesets differ")
    command.add_argument("first", help="manifest, or a folder with one")
    command.add_argument("second")
    command.set_defaults(run=compare)

    command = commands.add_parser("preview", help="draw a tileset from above")
    command.add_argument("tiles", help="manifest, or a folder with one")
    command.add_argument("picture", help="such as out/stjohns.png")
    command.add_argument("--sea", type=float, default=0.0, help="its height in metres")
    command.set_defaults(run=preview)

    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, NotImplementedError) as problem:
        parser.exit(1, f"{problem}\n")
