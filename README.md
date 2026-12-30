# Landfall

Turns open map data into terrain tiles for Initial Conditions: real land, with its roads.

```sh
uv run landfall map
```

opens a map of the world in the browser. Go to a town, press **Draw a region**, drag, give it a name and build it. Whatever it needs is downloaded. Regions that are built appear on the map with their relief and roads.

The squares of the grid are degrees: each is one Copernicus file. A region can have up to 60 tiles of 1024 m along a side, and reach over the edges of degrees.

A region is one small file in `regions/`. Everything else can be made again from it, so nothing else is kept in git: downloads go into `cache/` and tilesets into `out/`. Both can be deleted at any time. To get newer roads, delete the region's file in `cache/osm/`.

## Without the map

```sh
uv run landfall build regions/stjohns.toml            # downloads what is missing, and writes out/StJohns
uv run landfall fetch regions/stjohns.toml            # only downloads
uv run landfall preview out/StJohns out/stjohns.png   # draws it from above
uv run landfall compare out/StJohns another/manifest.json
uv run pytest
```

`out/StJohns` has a manifest and a folder `tiles`, laid out like the game's `bin/`.

## Where the data come from

- **Height:** Copernicus GLO-30, from its public bucket on AWS. It has no files for degrees with only sea, and none for Armenia, Azerbaijan and some land around them, which cannot be built.
- **Roads:** OpenStreetMap, through the Overpass API. Water, buildings, bridges and piers are fetched along with them, for the steps to come. Overpass is a shared service for small areas, so each region is only asked for once.
- **A bigger extract** can be used instead: put it in `cache/osm/` as `<name>.osm.pbf`, and add `osm = "<name>"` under `[roads]` in the region file.
- **The map of the world:** Natural Earth, made into `landfall/web/world.json` by `tools/make_world.py`.

The page is served only to this computer, and other sites open in the same browser cannot use it.

## Tiles

- 256×256 texels of 4 m, plus one row and column repeated from the next tile: 257×257 little-endian 32-bit floats, from north to south and west to east.
- `tile_<row>_<col>.bin` is the height in metres. `road_<row>_<col>.bin` is the distance to the nearest road.
- Both are measured at the middle of a texel.
- A road's value is (metres to the edge of the road + 12) / 50, kept between 0 and 1. The game's paper shader multiplies by 50 and paints whatever is below 12, so every road comes out at its own width. The land shader the game uses now, `terrain.frag`, does not draw roads yet. Those two numbers are in `landfall/roads.py` and in the game's `bin/shaders/paperTerrain.frag`, and must agree.
- The width comes from OpenStreetMap: its `width`, or else its number of lanes, or else what is usual for that kind of road. Tunnels are left out.

The whole region is worked out as one piece and cut up at the end, so tiles always fit together.

## Plan

1. St. John's from a region file, with the heights the game has today and better roads. **Done.**
2. A map of the world to pick a region on, and downloads. **Done.**
3. Sea, lakes and rivers with a bed, and level ground under landmarks.
4. Roads as lines with width, surface and bridges, and ground that is graded for them.

## Credits

Anything made with these data must carry their notices. They are in each manifest.

- Map of the world: [Natural Earth](https://www.naturalearthdata.com), public domain.
- Height: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.
- Roads: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, under the Open Database License.
