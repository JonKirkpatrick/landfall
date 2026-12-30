"""The map to pick a region on: a page in the browser, served only to this computer."""

import functools
import io
import json
import re
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path

from . import heights, pipeline, preview, recipe as recipes, sources, tileset

LARGEST = 60  # Tiles along a side


class Problem(Exception):
    """Something to tell whoever is at the page."""


class Work:
    """Builds one region at a time, and says how far it is."""

    def __init__(self, regions, cache, out):
        self.regions, self.cache, self.out = Path(regions), Path(cache), Path(out)
        self.lock = threading.Lock()
        self.job = {"busy": False, "region": None, "lines": [], "progress": None, "error": None}

    def recipes(self):
        found = {}
        for path in sorted(self.regions.glob("*.toml")):
            try:
                found[path.stem] = recipes.load(path)
            except (ValueError, KeyError, TypeError) as problem:
                print(f"{path}: {problem}")
        return found

    def state(self):
        regions = []
        for file, recipe in self.recipes().items():
            manifest = self.out / recipe.name / f"{recipe.name.lower()}_manifest.json"
            regions.append({
                "file": file, "name": recipe.name, "outline": recipe.outline,
                "cols": recipe.shape[1] // recipes.RESOLUTION, "rows": recipe.shape[0] // recipes.RESOLUTION,
                "cells": heights.cells(recipe), "built": manifest.stat().st_mtime_ns if manifest.exists() else None,
            })
        cells = []
        for path in (self.cache / "dem").glob("Copernicus_DSM_COG_10_*_DEM.tif"):
            if match := re.search(r"_([NS])(\d\d)_00_([EW])(\d{3})_00_", path.name):
                cells.append((int(match[2]) * (1 if match[1] == "N" else -1), int(match[4]) * (1 if match[3] == "E" else -1)))
        with self.lock:
            return {"regions": regions, "cells": cells, "largest": LARGEST, "job": {**self.job, "lines": self.job["lines"][:]}}

    def start(self, wish):
        if "region" in wish:
            recipe = self.recipes().get(wish["region"])
            if not recipe:
                raise Problem("There is no such region")
        else:
            try:
                rows, cols = int(wish["rows"]), int(wish["cols"])
                north, west = round(float(wish["north"]), 6), round(float(wish["west"]), 6)
                if not (1 <= rows <= LARGEST and 1 <= cols <= LARGEST):
                    raise Problem(f"A region can have 1 to {LARGEST} tiles along a side")
                if not (-85 < north < 84 and -180 <= west < 180):
                    raise Problem("That is too close to a pole, or beyond the edge of the map")
                middle = round(north - rows * recipes.TILE / 2 / recipes.METRES_PER_DEGREE, 6)
                recipe = recipes.Recipe(str(wish["name"]), recipes.Frame(north, west, middle), (0, rows - 1), (0, cols - 1))
            except (KeyError, TypeError, ValueError) as problem:
                raise Problem(str(problem)) from None
            if recipe.outline[3] > 180:
                raise Problem("A region cannot cross the edge of the map yet")
        with self.lock:
            if self.job["busy"]:
                raise Problem(f"Still busy with {self.job['region']}")
            if "region" not in wish:
                try:
                    recipes.save_new(recipe, self.regions)
                except FileExistsError as problem:
                    raise Problem(str(problem)) from None
            self.job = {"busy": True, "region": recipe.name, "lines": [], "progress": None, "error": None}
        threading.Thread(target=self.run, args=(recipe,), daemon=True).start()

    def run(self, recipe):
        def say(line):
            with self.lock:
                self.job["lines"].append(line)
                self.job["progress"] = None

        def progress(what, done, total):
            with self.lock:
                self.job["progress"] = [what, done, total]

        error = None
        try:
            pipeline.build(recipe, self.cache, self.out, say, progress)
        except Exception as problem:  # Whatever it is, the page should show it
            error = str(problem) or type(problem).__name__
            print(f"{recipe.name}: {type(problem).__name__}: {error}")
        with self.lock:
            self.job.update(busy=False, progress=None, error=error)


@functools.lru_cache(maxsize=64)
def cell_picture(path, _changed):
    return encoded(preview.of_cell(path))


@functools.lru_cache(maxsize=8)
def region_picture(path, _changed):
    picture = preview.of_tileset(path)
    return encoded(picture.reduce(max(1, max(picture.size) // 1800)))


def encoded(picture):
    file = io.BytesIO()
    picture.save(file, "PNG", compress_level=3)
    return file.getvalue()


def handler(work, port):
    page = {"/": ("index.html", "text/html; charset=utf-8"), "/world.json": ("world.json", "application/json")}
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def answer(self, body, kind="application/json", code=200, keep=False):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if keep else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            """Other sites open in the same browser must not get in, even under another name for this computer."""
            if self.headers.get("Host") in hosts:
                return True
            self.answer({"error": "Not from here"}, code=403)
            return False

        def do_GET(self):
            if not self.allowed():
                return
            path = self.path.split("?")[0]
            try:
                if path in page:
                    name, kind = page[path]
                    self.answer((resources.files("landfall") / "web" / name).read_bytes(), kind)
                elif path == "/api/state":
                    self.answer(work.state())
                elif match := re.fullmatch(r"/relief/(-?\d{1,2})_(-?\d{1,3})\.png", path):
                    file = work.cache / "dem" / heights.cell_name(int(match[1]), int(match[2]))
                    self.answer(cell_picture(file, file.stat().st_mtime_ns), "image/png", keep=True)
                elif match := re.fullmatch(r"/preview/([A-Za-z0-9]+)\.png", path):
                    file = tileset.manifest_path(work.out / match[1])
                    self.answer(region_picture(file, file.stat().st_mtime_ns), "image/png", keep=True)
                else:
                    self.answer({"error": "Not found"}, code=404)
            except FileNotFoundError:
                self.answer({"error": "Not found"}, code=404)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            if not self.allowed():
                return
            # A form on another site cannot send this kind without asking first
            if self.path != "/api/build" or self.headers.get("Content-Type") != "application/json":
                return self.answer({"error": "Not found"}, code=404)
            try:
                wish = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000)))
                if not isinstance(wish, dict):
                    raise Problem("Not a region")
                work.start(wish)
                self.answer({"ok": True})
            except (Problem, ValueError) as problem:
                self.answer({"error": str(problem)}, code=400)

        def log_message(self, *_):
            pass

    return Handler


def make(regions, cache, out, port):
    """The server, not running yet. Port 0 takes any that is free."""
    server = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)
    server.daemon_threads = True
    server.RequestHandlerClass = handler(Work(regions, cache, out), server.server_port)
    return server


def serve(regions, cache, out, port, open_browser=True):
    server = make(regions, cache, out, port)
    address = f"http://localhost:{server.server_port}/"
    print(f"The map is at {address}. Stop it with Ctrl+C.")
    if open_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
