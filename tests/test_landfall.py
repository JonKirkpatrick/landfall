import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from landfall import heights, roads, tileset
from landfall.recipe import RESOLUTION, TEXEL, Frame, Recipe, load


def region(rows=(0, 1), cols=(0, 1), north=46.5, west=10.5):
    return Recipe("Test", Frame(north, west, north), rows, cols)


def make_cell(folder, lat, lon, size=360):
    """A degree of land that rises evenly to the east and to the north."""
    pixel = 1 / size
    transform = from_origin(lon - 0.5 / 3600, lat + 1 + 0.5 / 3600, pixel, pixel)
    x = lon + (np.arange(size) + 0.5) * pixel
    y = lat + 1 - (np.arange(size) + 0.5) * pixel
    land = (1000 * (x - 10) + 500 * (y[:, None] - 45)).astype(np.float32)
    with rasterio.open(folder / heights.cell_name(lat, lon), "w", driver="GTiff", width=size, height=size, count=1,
                       dtype="float32", crs="EPSG:4326", transform=transform) as dst:
        dst.write(land, 1)


def test_recipe_of_st_johns():
    recipe = load("regions/stjohns.toml")
    assert recipe.shape == (21 * 256 + 1, 21 * 256 + 1)
    assert heights.cells(recipe) == [(47, -53)]
    lat, lon = recipe.frame.to_degrees(*recipe.corner)
    assert recipe.frame.to_metres(lat, lon) == pytest.approx(recipe.corner)


def test_names_of_cells():
    assert heights.cell_name(47, -53) == "Copernicus_DSM_COG_10_N47_00_W053_00_DEM.tif"
    assert heights.cell_name(-1, 7) == "Copernicus_DSM_COG_10_S01_00_E007_00_DEM.tif"


def test_land_is_smooth_where_four_degrees_meet(tmp_path):
    for lat in 45, 46:
        for lon in 10, 11:
            make_cell(tmp_path, lat, lon)
    recipe = region(north=46.01, west=10.99)
    assert len(heights.cells(recipe)) == 4
    land = heights.build(recipe, tmp_path)
    lat, lon = recipe.frame.to_degrees(*np.meshgrid((np.arange(land.shape[1]) + 0.5) * TEXEL,
                                                   (np.arange(land.shape[0]) + 0.5) * TEXEL))
    assert np.abs(land - (1000 * (lon - 10) + 500 * (lat - 45))).max() < 0.5


def test_missing_data_is_named(tmp_path):
    with pytest.raises(FileNotFoundError, match="N46_00_E010"):
        heights.build(region(), tmp_path)


def straight(points, width, **more):
    points = np.array(points, float)
    return roads.Course(roads.Road(list(range(len(points))), points, width, **more), points, np.zeros(len(points)))


def metres(value):
    return value[..., 0] / 255 * 2 * roads.RANGE - roads.RANGE


def test_road_is_as_wide_as_it_is():
    value = roads.build((257, 257), [straight([[102.0, 0.0], [102.0, 1024.0]], 8.0)])
    x = np.arange(513) * TEXEL / roads.FINENESS  # In the tile, whose corner is the middle of the first texel
    assert np.allclose(metres(value)[128], np.clip(np.abs(x - 100) - 4.0, -8, 8), atol=0.04)
    assert (value[128, 46:54, 1] == 255).all()


def test_narrow_path_has_no_gaps():
    value = roads.build((257, 257), [straight([[10.0, 13.0], [900.0, 431.0]], roads.NARROWEST, paved=False)])
    on = metres(value) < 0.05
    assert all(on[:, i].any() for i in range(10, 440)) and not value[..., 1].any()


def test_road_reaches_over_the_edge_of_a_tile(tmp_path):
    recipe = region()
    edge = RESOLUTION * TEXEL
    field = roads.build(recipe.shape, [straight([[edge - 6.0, 0.0], [edge - 6.0, 2048.0]], 7.0)])
    folder = tileset.write(recipe, {"height": np.zeros(recipe.shape, np.float32), "roads": field}, tmp_path)
    back, seam = tileset.read(tileset.manifest_path(folder), "roads")
    assert seam == 0 and np.array_equal(back, field)
    assert back[100, RESOLUTION * roads.FINENESS + 1, 0] < 255  # The tile to the east knows of a road that never enters it


@pytest.mark.parametrize("tags, width", [
    ({"highway": "residential"}, 7.0),
    ({"highway": "primary", "lanes": "4"}, 15.0),
    ({"highway": "primary", "lanes": "2;3"}, 8.5),
    ({"highway": "tertiary", "width": "9.5 m", "lanes": "2"}, 9.5),
    ({"highway": "motorway", "tunnel": "yes"}, None),
    ({"highway": "residential", "tunnel": "no"}, 7.0),
    ({"highway": "corridor"}, None),
])
def test_width_of_roads(tags, width):
    assert roads.width_of(tags) == width


def test_writing_leaves_no_mess(tmp_path):
    recipe = region(rows=(3, 3), cols=(5, 6))
    land = np.zeros(recipe.shape, np.float32)
    tileset.write(recipe, {"height": land, "roads": roads.build(recipe.shape, [])}, tmp_path)
    tileset.write(recipe, {"height": land}, tmp_path)  # The roads of before must not stay
    names = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file())
    assert names == ["Test/test_manifest.json", "Test/tiles/Test/tile_3_5.bin", "Test/tiles/Test/tile_3_6.bin"]
    land[0, 0] = np.nan
    with pytest.raises(ValueError):
        tileset.write(recipe, {"height": land}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["Test"]


def test_writing_spares_what_it_did_not_make(tmp_path):
    (tmp_path / "Test").mkdir()
    (tmp_path / "Test" / "test_manifest.json").write_text(json.dumps({"name": "Test"}))
    recipe = region()
    with pytest.raises(FileExistsError):
        tileset.write(recipe, {"height": np.zeros(recipe.shape, np.float32)}, tmp_path)
    assert (tmp_path / "Test" / "test_manifest.json").exists()
