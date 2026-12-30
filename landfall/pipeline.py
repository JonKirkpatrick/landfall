"""From a region file to tiles."""

import time

import numpy as np

from . import buildings, cover, features, heights, roads, sources, tileset, water
from .recipe import RESOLUTION, SEA


def fetch(recipe, cache, say=print, progress=sources.nothing):
    """Downloads what is not in the cache yet. Returns the degrees that are sea, and the files with the rest."""
    return (sources.fetch_heights(recipe, cache, say, progress), sources.fetch_osm(recipe, cache, say, progress),
            sources.fetch_depths(recipe, cache, say, progress), sources.fetch_cover(recipe, cache, say, progress))


def shape_land(recipe, land, ocean, known, found, ways=(), say=print):
    """Turns what was measured into land for the game.

    Returns it, the height of the water on it, the roads that lie on the ground, and the bridges."""
    wet = ocean
    land = np.where(wet, land, np.maximum(land, SEA + water.DRY))  # The game's sea covers whatever is lower
    if recipe.buildings:
        land = np.where(wet, land, buildings.remove(land, found.buildings))
        landmarks = [b for b in found.buildings if buildings.is_landmark(b, recipe.landmarks)]
        land = buildings.level(land, landmarks, wet)
        say(f"{len(found.buildings)} buildings taken out, and level ground for {len(landmarks)} landmarks")
    on_ground, bridges = roads.split(roads.courses(ways, water.at(land)), land.shape)
    land = water.sea_bed(water.beach(land, wet), wet, *known)
    surface = np.full(land.shape, water.NONE, np.float32)
    lakes = np.zeros(land.shape, bool)
    if recipe.inland:
        land, surface = water.lake_beds(land, features.numbered(found.lakes, land.shape), wet)
        lakes = surface != water.NONE
        land, surface, leftover = water.river_beds(land, surface, found.flows, found.rivers, wet)
        land, more = water.lake_beds(land, leftover, wet | (surface != water.NONE))
        surface = np.maximum(surface, more)
        lakes |= more != water.NONE
        say(f"{len(found.lakes)} lakes, {len(found.flows)} pieces of rivers and streams")
    land, surface = roads.grade(land, surface, wet, lakes, on_ground, bridges)
    surface[wet] = SEA
    if (surface[wet] <= land[wet]).any():
        raise AssertionError("Some of the sea has no depth")
    return land.astype(np.float32), surface, on_ground, bridges


def described(recipe, course):
    """A bridge for the manifest, in the game's metres."""
    points = course.points - (np.array(recipe.corner) - recipe.grid)
    return {"name": course.road.name, "width": round(course.road.width, 1), "paved": course.road.paved,
            "points": [[round(float(v), 2) for v in (x, height, z)]
                       for (x, z), height in zip(points, course.heights)]}


def build(recipe, cache, out, say=print, progress=sources.nothing):
    start = time.time()
    say(f"{recipe.name}: {recipe.shape[1] // RESOLUTION} by {recipe.shape[0] // RESOLUTION} tiles")
    sea, osm, depths, covers = fetch(recipe, cache, say, progress)
    land = heights.build(recipe, cache / "dem", sea)
    ocean = heights.ocean(recipe, cache / "dem", land, sea)
    ways = roads.read(recipe, osm)
    land, surface, on_ground, bridges = shape_land(recipe, land, ocean, water.coarse_depths(recipe, depths),
                                                   features.read(recipe, osm), ways, say)
    say(f"Land up to {land.max():.0f} m, sea down to {max(SEA - land.min(), 0):.0f} m")
    say(f"{len(on_ground)} roads on the ground, and {len(bridges)} bridges for the game to build")
    covered = cover.build(recipe.shape, cover.read(recipe, covers))
    dry = land > surface
    say(f"What covers the land is known for {100 * np.count_nonzero(covered[dry]) / max(np.count_nonzero(dry), 1):.0f} % of it")
    channels = {"height": land, "roads": roads.build(recipe.shape, on_ground), "water": water.under_banks(surface, land),
                "cover": np.where(ocean, 0, covered)}
    folder = tileset.write(recipe, channels, out,
                           bridges=[described(recipe, b) for b in bridges])
    say(f"Written to {folder} after {time.time() - start:.0f} s")
    return folder
