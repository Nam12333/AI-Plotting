import sys
import unittest
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from starlette.routing import Mount

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class PublicFilesTest(unittest.TestCase):
    def test_only_public_directories_are_mounted(self):
        mounts = {
            route.path: Path(route.app.directory).resolve()
            for route in server.app.routes
            if isinstance(route, Mount) and isinstance(route.app, StaticFiles)
        }
        expected = {"/" + name: server.APP_DIR / name for name in ("js", "css", "docs")}
        self.assertEqual(mounts, expected)

    def test_entry_pages(self):
        for endpoint, filename in ((server.app_index, "index.html"), (server.beamer, "beamer.html")):
            page = endpoint()
            self.assertEqual(page.path, server.APP_DIR / filename)
            self.assertTrue(page.path.is_file())
