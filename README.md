# Landfall

Turns open map data into regions for [Initial Conditions](https://github.com/JonKirkpatrick/initial-conditions): real land, with its sea, lakes, rivers and roads.

```sh
uv run landfall map
```

opens a map of the world in the browser. Go to a town, press **Draw a region**, drag, give it a name and build it. Whatever it needs is downloaded. Regions that are built appear on the map with their relief and roads.

The squares of the grid are degrees: each is one Copernicus file. A region can have up to 60 tiles of 1024 m along a side, and reach over the edges of degrees.

What to build is in a recipe, a small file in `regions/`. Everything else can be made again from it, so nothing else is kept in git: downloads go into `cache/` and regions into `out/`. Both can be deleted at any time. To get newer roads, delete the region's file in `cache/osm/`.

What comes out is one file, such as `out/StJohns.region`, with the land, the roads, a picture and the credits. Put it into the game's `bin/locations`, and New Game lists it. **Add a Location** in the game does all of this by itself.

## Without the map

```sh
uv run landfall build regions/stjohns.toml            # downloads what is missing, and writes out/StJohns.region
uv run landfall fetch regions/stjohns.toml            # only downloads
uv run landfall preview out/StJohns.region out/stjohns.png   # draws it from above
uv run landfall compare out/StJohns.region another.region
uv run landfall convert regions/stjohns.toml out/StJohns     # packs tiles from before there were region files
uv run pytest
```

`preview` and `compare` also take a folder with such older tiles, or their manifest.

In a recipe, `title` is what the player reads, and `author` is there for those who want to say who made it. Both can be left out, and go above `[frame]`.

## Where the data come from

- **Height:** Copernicus GLO-30, from its public bucket on AWS. It has no files for degrees with only sea, and none for Armenia, Azerbaijan and some land around them, which cannot be built.
- **Roads:** OpenStreetMap, through the Overpass API. Lakes, rivers and buildings come along with them. Overpass is a shared service for small areas, so each region is only asked for once.
- **What covers the land:** OpenStreetMap too, asked for on its own. Some regions are mapped thoroughly and others hardly at all.
- **Where the sea is:** the water mask that belongs to Copernicus GLO-30. Some harbours and inlets are rivers there, so any water that lies at 0 m and joins the sea counts as sea.
- **Depth of the sea:** the global mosaic of NOAA. It is coarse, and near St. John's it knows nothing of the harbour.
- **A bigger extract** can be used instead: put it in `cache/osm/` as `<name>.osm.pbf`, and add `osm = "<name>"` under `[roads]` in the recipe.
- **The map of the world:** Natural Earth, made into `landfall/web/world.json` by `tools/make_world.py`.

The page is served only to this computer, and other sites open in the same browser cannot use it.

## How the land is made

1. **Buildings** are taken out. Copernicus measured the tops of things, so they show up as wide bumps. Ground is only lowered where it stands out, and never by more than the building there explains.
2. **Landmarks** get level ground: buildings that OpenStreetMap links to Wikipedia or Wikidata, historic ones, museums, cathedrals and the like. Name others under `landmarks` in the recipe.
3. **The sea** gets a bed. Low land runs out into it, and cliffs stay. Near the shore it falls as gently as the game's waves expect, and further out it follows the known depths. Where nothing is known, as in harbours, it goes down to 16 m.
4. **Lakes** get a bed that is deepest far from the shore, and more so in large lakes. Their real depth is not known.
5. **Rivers and streams** are cut into the land. Their water only ever runs down, except into a lake that is known to be higher. Where the land is more than 8 m above it, it runs underground.
6. **Roads** become thick, smooth ribbons, like those of a toy, rather than exact copies. What is minor or very short is left out. The two halves of a divided road become one, every kind of road has one width, and tangles of islands and short links become plain junctions. A slip road leaves the main road at one place and stays level with it until the two are clear of each other. Where one road crosses another, both give way until there is 5.5 m between them. The land is then cut or raised to meet them. Short bridges over a stream become a bank, and short tunnels become open road, with a bridge for whatever crosses it.
7. **What covers the land** is drawn from the woods, marshes, fields, towns and so on in OpenStreetMap, small ones on top of large ones. Where nobody has mapped any, the tiles say so, and the game decides by itself what grows there.

Heights are metres above the sea, in the tiles as in the game: the coast lies where it really is. The game's sea covers everything below 0, so land that is lower than the sea, as behind dikes, is raised to just above it.

`lakes_and_rivers = false` leaves lakes and rivers out.

## What is in a region

The game's [docs/region-format.md](https://github.com/JonKirkpatrick/initial-conditions/blob/main/docs/region-format.md) describes the file itself. `landfall/regionfile.py` and the game must agree on it. The land in it is cut into tiles:

- 256×256 texels of 4 m, plus one row and column repeated from the next tile: 257×257 little-endian 32-bit floats, from north to south and west to east.
- `HGHT` is the height in metres, and `ROAD` holds the roads.
- `WATR` is the height of the surface of lakes and rivers, or -1000 where there is none. It goes on for two texels under the banks, always below the ground, so that the shore is where the two meet. The sea is 0 there. Tiles without lakes or rivers have no such part.
- `COVR` is what covers the land, one byte for each texel: 0 unknown, 1 woods, 2 scrub, 3 heath, 4 marsh, 5 grass, 6 field, 7 rock, 8 sand, 9 town, 10 works (industry, shops, quarries), 11 park, 12 ice. Tiles where all is unknown have no such part. `landfall/cover.py` and the game's `src/environment/Cover.h` must agree.
- The first value of a tile is measured exactly at its north-west corner, and the others every 4 m from there.
- Heights are rounded to 4 mm. What is finer means nothing, and takes more space.
- Roads are finer: 513×513 texels of 2 m, of which the last row and column are the first of the next tile. Each has two bytes. The first is the distance to the edge of the nearest road, from 0 for 8 m inside it to 255 for 8 m or more outside. The second is 255 if that road is paved, and 0 if not. The game's `src/environment/Roads.h` and `bin/shaders/common/roads.glsl` read them, and must agree with `landfall/roads.py`.
- The width of a road for cars depends on its kind, and on whether it has four lanes or more. Long tunnels, driveways, aisles of car parks and pavements are left out.
- `RIBN` lists the roads and their bridges: whether each is paved, and points as x, height, z, half the width, and how much it rises per metre to its right, all in metres from the first tile. Those that end in the same place meet there. The `ROAD` tiles hold only those on the ground, a metre narrower at each edge, so that the ribbons hide them.

The whole region is worked out as one piece and cut up at the end, so tiles always fit together.

## Plan

1. St. John's from a recipe, with the heights the game has today and better roads. **Done.**
2. A map of the world to pick a region on, and downloads. **Done.**
3. Sea, lakes and rivers with a bed, and level ground under landmarks. **Done.**
4. Roads as lines with width, surface and bridges, and ground that is graded for them. **Done**. The game builds them from the list in the region.
5. Everything in one file that can be passed on. **Done.**

The rules for roads are the same everywhere. If a place comes out badly, a rule changes, never that place by hand, and the next build is better everywhere.

## Credits

Landfall is not connected with or endorsed by any of these. Anything made with their data must carry their notices, which are in each region under `credits`. Leave them there if you publish one.

- Map of the world: [Natural Earth](https://www.naturalearthdata.com), public domain.
- Height: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30.
- Depth of the sea: NOAA National Centers for Environmental Information, whose mosaic includes the [GEBCO](https://www.gebco.net) grid.
- Roads, water and buildings: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). What regions hold from it stays under that licence when they are published.

## License

The code is under the [MIT License](LICENSE). The data it downloads, and the regions made from them, stay under the terms of their sources, named above.
