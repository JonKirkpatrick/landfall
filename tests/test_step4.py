import numpy as np
import pytest

from landfall import roads, water
from landfall.recipe import TEXEL
from landfall.roads import Road

N = 257
X = (np.arange(N) + 0.5) * TEXEL
EAST, SOUTH = np.meshgrid(X, X)
DRY = np.zeros((N, N), bool)
NO_WATER = np.full((N, N), water.NONE, np.float32)


def road(points, first=1, **more):
    return Road(more.pop("nodes", list(range(first, first + len(points)))), np.array(points, float),
                more.pop("width", 8.0), even=more.pop("even", 15.0), **more)


def graded(land, found, surface=NO_WATER, lakes=DRY):
    ground, bridges = roads.split(roads.courses(found, water.at(land)), land.shape)
    return *roads.grade(land, surface, DRY, lakes, ground), ground, bridges


def test_road_is_level_across_a_slope():
    slope = (20 + SOUTH * 0.2).astype(np.float32)
    land, *_ = graded(slope, [road([[20, 502], [1000, 502]])])
    across = land[:, 128]
    on = np.abs(X - 502) <= 5
    assert on.sum() >= 2 and np.ptp(across[on]) < 0.05
    assert np.array_equal(land[SOUTH < 460], slope[SOUTH < 460])
    assert np.abs(np.diff(across)).max() < 3


def test_road_is_smoother_than_the_ground_and_stays_near_it():
    rough = (30 + 1.5 * np.sin(EAST / 6)).astype(np.float32)
    (course,) = roads.courses([road([[20, 500], [1000, 500]])], water.at(rough))
    assert np.ptp(course.heights[5:-5]) < 0.8 and abs(course.heights.mean() - 30) < 0.2
    hill = (30 + EAST * 0.08).astype(np.float32)
    (course,) = roads.courses([road([[20, 500], [1000, 500]])], water.at(hill))
    assert np.abs(course.heights - (30 + course.points[:, 0] * 0.08)).max() < 0.05


def test_roads_meet_at_the_same_height():
    rough = (30 + 3 * np.sin(EAST / 40) * np.cos(SOUTH / 30)).astype(np.float32)
    a, b = roads.courses([road([[20, 500], [500, 500], [1000, 500]], nodes=[1, 2, 3]),
                          road([[500, 100], [500, 500]], nodes=[4, 2])], water.at(rough))
    where = np.flatnonzero((a.points == [500, 500]).all(1))
    assert a.heights[where] == pytest.approx(b.heights[-1])


def test_bridge_ignores_the_valley_and_the_road_below():
    valley = np.where(np.abs(EAST - 500) < 40, 5, 30).astype(np.float32)
    over = [road([[20, 500], [440, 500]], nodes=[1, 2]), road([[440, 500], [560, 500]], nodes=[2, 3], bridge=True),
            road([[560, 500], [1000, 500]], nodes=[3, 4])]
    land, _, ground, bridges = graded(valley, over + [road([[500, 20], [500, 1000]], first=10)])
    assert len(ground) == 3 and len(bridges) == 1
    assert np.abs(bridges[0].heights - 30).max() < 1.5
    assert land[125, 124] == pytest.approx(5, abs=0.5)


def test_stream_goes_through_below_a_road_but_a_lake_is_not_filled():
    land = np.full((N, N), 20, np.float32)
    stream = np.abs(EAST - 500) < 6
    land[stream] = 18
    surface = np.where(stream, 18.5, water.NONE).astype(np.float32)
    short = [road([[20, 500], [490, 500]], nodes=[1, 2]), road([[490, 500], [510, 500]], nodes=[2, 3], bridge=True),
             road([[510, 500], [1000, 500]], nodes=[3, 4])]
    result, left, ground, bridges = graded(land, short, surface)
    assert not bridges and result[124, 124] == pytest.approx(20, abs=0.3) and left[124, 124] == water.NONE
    assert left[60, 124] == 18.5 and result[60, 124] == 18
    result, left, *_ = graded(land, short, surface, stream)
    assert result[124, 124] == 18 and left[124, 124] == 18.5


@pytest.mark.parametrize("tags, paved", [({"highway": "residential"}, True), ({"highway": "track"}, False),
                                         ({"highway": "path", "surface": "asphalt"}, True),
                                         ({"highway": "service", "surface": "gravel"}, False)])
def test_surface(tags, paved):
    assert roads.is_paved(tags) == paved


def test_driveways_and_sidewalks_are_left_out():
    assert roads.width_of({"highway": "service", "service": "driveway"}) is None
    assert roads.width_of({"highway": "footway", "footway": "sidewalk"}) is None
    assert roads.width_of({"highway": "path"}) == roads.NARROWEST
