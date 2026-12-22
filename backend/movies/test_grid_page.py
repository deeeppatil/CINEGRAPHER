from unittest.mock import patch

from django.test import SimpleTestCase

from .providers.tmdb import TMDBProvider
from .providers.tmdb_client import Client


def tmdb_page(page, total_pages=10):
    start = (page - 1) * 20
    return {"results": [{"id": i} for i in range(start, start + 20)],
            "total_pages": total_pages, "total_results": total_pages * 20}


class GridPageTests(SimpleTestCase):
    def setUp(self):
        self.provider = TMDBProvider("token")

    @patch.object(Client, "get", side_effect=lambda path, page, **_: tmdb_page(page))
    def test_pages_hold_24_items_without_gaps_or_repeats(self, get):
        seen = []
        for page in range(1, 6):
            rows = self.provider._grid_page("trending/movie/week", page)["results"]
            self.assertEqual(len(rows), 24)
            seen += [r["id"] for r in rows]
        self.assertEqual(seen, list(range(120)))

    @patch.object(Client, "get", side_effect=lambda path, page, **_: tmdb_page(page))
    def test_total_pages_in_grid_units(self, get):
        self.assertEqual(self.provider._grid_page("x", 1)["total_pages"], 9)  # 200 items / 24

    @patch.object(Client, "get")
    def test_duplicates_and_videos_are_replaced(self, get):
        def fake(path, page, **_):
            data = tmdb_page(page)
            if page == 1:
                data["results"][3] = {"id": 999, "video": True}
            if page == 2:
                data["results"][0] = {"id": 5}  # shifted list repeats a page-1 item
            return data
        get.side_effect = fake
        ids = [r["id"] for r in self.provider._grid_page("x", 1)["results"]]
        self.assertEqual(len(ids), 24)
        self.assertEqual(len(set(ids)), 24)
        self.assertNotIn(999, ids)

    @patch.object(Client, "get")
    def test_short_tmdb_page_is_last(self, get):
        get.return_value = {"results": [{"id": 1}, {"id": 2}], "total_pages": 1, "total_results": 2}
        result = self.provider._grid_page("x", 1)
        self.assertEqual(len(result["results"]), 2)
        get.assert_called_once()
