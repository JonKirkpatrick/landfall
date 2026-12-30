# Landfall

Turns open map data into terrain tiles for Initial Conditions: real land, with its roads.

A region is one small file in `regions/`. Everything else can be made again from it, so nothing else is kept: downloads go into `cache/` and tilesets into `out/`, and git ignores both.

```sh
uv run landfall build regions/stjohns.toml            # writes out/StJohns
uv run landfall preview out/StJohns out/stjohns.png   # draws it from above
uv run landfall compare out/StJohns another/manifest.json
uv run pytest
```

`out/StJohns` has a manifest and a folder `tiles`, laid out like the game's `bin/`.

## What it needs in `cache/`

Until Landfall downloads these itself, put them there by hand:

- `dem/`: a Copernicus GLO-30 file for each degree, under its own name, such as `Copernicus_DSM_COG_10_N47_00_W053_00_DEM.tif`. They are in the public bucket `copernicus-dem-30m` on AWS.
- `osm/`: an OpenStreetMap extract, such as `avalon.osm.pbf`, named in the region file.

## Tiles

- 256×256 texels of 4 m, plus one row and column repeated from the next tile: 257×257 little-endian 32-bit floats, from north to south and west to east.
- `tile_<row>_<col>.bin` is the height in metres. `road_<row>_<col>.bin` is the distance to the nearest road.
- Both are measured at the middle of a texel.
- A road's value is (metres to the edge of the road + 12) / 50, kept between 0 and 1. The game's paper shader multiplies by 50 and paints whatever is below 12, so every road comes out at its own width. The land shader the game uses now, `terrain.frag`, does not draw roads yet. Those two numbers are in `landfall/roads.py` and in the game's `bin/shaders/paperTerrain.frag`, and must agree.
- The width comes from OpenStreetMap: its `width`, or else its number of lanes, or else what is usual for that kind of road. Tunnels are left out.

The whole region is worked out as one piece and cut up at the end, so tiles always fit together.

## Plan

1. St. John's from a region file, with the heights the game has today and better roads. **Done.**
2. A map of the world to pick a region on, and downloads.
3. Sea, lakes and rivers with a bed, and level ground under landmarks.
4. Roads as lines with width, surface and bridges, and ground that is graded for them.

## Credits

Anything made with these data must carry their notices. They are in each manifest.

- Height: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.
- Roads: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, under the Open Database License.
