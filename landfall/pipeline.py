"""From a region file to tiles."""

import time

from . import heights, roads, sources, tileset
from .recipe import RESOLUTION


def fetch(recipe, cache, say=print, progress=sources.nothing):
    """Downloads what is not in the cache yet. Returns the degrees that are sea, and the roads' file."""
    return sources.fetch_heights(recipe, cache, say, progress), sources.fetch_osm(recipe, cache, say, progress)


def build(recipe, cache, out, say=print, progress=sources.nothing):
    start = time.time()
    say(f"{recipe.name}: {recipe.shape[1] // RESOLUTION} by {recipe.shape[0] // RESOLUTION} tiles")
    sea, osm = fetch(recipe, cache, say, progress)
    land = heights.build(recipe, cache / "dem", sea)
    say(f"Land up to {land.max():.0f} m")
    found = roads.read(recipe, osm)
    say(f"{len(found)} roads")
    folder = tileset.write(recipe, {"height": land, "roads": roads.build(recipe.shape, found)}, out)
    say(f"Written to {folder} after {time.time() - start:.0f} s")
    return folder
