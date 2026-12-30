"""From a region file to tiles."""

import time

import numpy as np

from . import buildings, features, heights, roads, sources, tileset, water
from .recipe import RESOLUTION, SEA


def fetch(recipe, cache, say=print, progress=sources.nothing):
    """Downloads what is not in the cache yet. Returns the degrees that are sea, and the files with the rest."""
    return (sources.fetch_heights(recipe, cache, say, progress), sources.fetch_osm(recipe, cache, say, progress),
            sources.fetch_depths(recipe, cache, say, progress))


def shape_land(recipe, land, ocean, known, found, say=print):
    """Turns what was measured into land for the game. Returns it, and the height of the water on it."""
    wet = ocean
    land = np.where(wet, land, np.maximum(land, SEA + water.DRY))  # The game's sea covers whatever is lower
    if recipe.buildings:
        land = np.where(wet, land, buildings.remove(land, found.buildings))
        landmarks = [b for b in found.buildings if buildings.is_landmark(b, recipe.landmarks)]
        land = buildings.level(land, landmarks, wet)
        say(f"{len(found.buildings)} buildings taken out, and level ground for {len(landmarks)} landmarks")
    land = water.sea_bed(water.beach(land, wet), wet, *known)
    surface = np.full(land.shape, water.NONE, np.float32)
    if recipe.inland:
        land, surface = water.lake_beds(land, features.numbered(found.lakes, land.shape), wet)
        land, surface, leftover = water.river_beds(land, surface, found.flows, found.rivers, wet)
        land, more = water.lake_beds(land, leftover, wet | (surface != water.NONE))
        surface = np.maximum(surface, more)
        say(f"{len(found.lakes)} lakes, {len(found.flows)} pieces of rivers and streams")
    surface[wet] = SEA
    if (surface[wet] <= land[wet]).any():
        raise AssertionError("Some of the sea has no depth")
    return land.astype(np.float32), surface


def build(recipe, cache, out, say=print, progress=sources.nothing):
    start = time.time()
    say(f"{recipe.name}: {recipe.shape[1] // RESOLUTION} by {recipe.shape[0] // RESOLUTION} tiles")
    sea, osm, depths = fetch(recipe, cache, say, progress)
    land = heights.build(recipe, cache / "dem", sea)
    ocean = heights.ocean(recipe, cache / "dem", sea)
    land, surface = shape_land(recipe, land, ocean, water.coarse_depths(recipe, depths), features.read(recipe, osm), say)
    say(f"Land up to {land.max():.0f} m, sea down to {max(SEA - land.min(), 0):.0f} m")
    found = roads.read(recipe, osm)
    say(f"{len(found)} roads")
    folder = tileset.write(recipe, {"height": land, "roads": roads.build(recipe.shape, found), "water": surface}, out)
    say(f"Written to {folder} after {time.time() - start:.0f} s")
    return folder
