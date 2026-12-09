"""API route tests (FastAPI TestClient). Database-backed tests skip when no database is reachable."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

SERVER_ROOT = Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def _db_ok() -> bool:
    try:
        from app.database import test_database_connection
        test_database_connection()
        return True
    except Exception:
        return False


DB = _db_ok()
needs_db = unittest.skipUnless(DB, "no database reachable")


class ApiEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_reports_database_state(self):
        data = self.client.get("/api/health").json()
        self.assertEqual(data["status"], "healthy")
        self.assertIn(data["database"], ("ok", "unreachable"))

    def test_readiness_fails_on_database_outage(self):
        from unittest.mock import patch

        with patch("app.database.test_database_connection", side_effect=RuntimeError("private detail")):
            response = self.client.get("/api/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unready", "database": "unreachable", "rag": "unchecked"})

    def test_expected_checksum_distinguishes_current_and_lagging_replica(self):
        from unittest.mock import Mock, patch

        expected = "a" * 64
        for loaded, status in (("b" * 64, 503), (expected, 200)):
            marker = Mock()
            marker.read_text.return_value = '{"sha256":"' + loaded + '"}'
            with patch("scripts.data_bundle.MARKER", marker), \
                 patch("app.database.test_database_connection"), \
                 patch("app.core.config.get_settings", return_value=Mock(rag_required_passages=0)):
                response = self.client.get("/api/ready", params={"expected_sha256": expected})
            self.assertEqual(response.status_code, status)

    def test_hotspots_distinguish_missing_snapshot_from_no_anomaly(self):
        engine = MagicMock()
        connection = engine.connect.return_value.__enter__.return_value
        result = connection.execute.return_value.mappings.return_value
        with patch("app.api.intelligence.engine", engine):
            result.all.return_value = []
            self.assertEqual(self.client.get("/api/ml/hotspots?city=bengaluru").json()["status"], "DATA_UNAVAILABLE")
            result.all.return_value = [{"is_anomaly": False, "observed_at": datetime.now(timezone.utc)}]
            body = self.client.get("/api/ml/hotspots?city=bengaluru").json()
            self.assertEqual(body["status"], "NO_ANOMALY")
            self.assertEqual(body["features"], [])

    def test_cities_lists_all_three(self):
        data = self.client.get("/api/cities").json()
        ids = [c["id"] for c in data["cities"]]
        self.assertEqual(ids, ["mumbai", "delhi", "bengaluru"])
        for c in data["cities"]:
            self.assertTrue(c["boundaries"], c["id"])
            self.assertEqual(len(c["center"]), 2)

    def test_unknown_city_is_404(self):
        res = self.client.get("/api/zones/boundary?city=atlantis")
        self.assertEqual(res.status_code, 404)

    def test_boundary_per_city(self):
        for cid, (lon, lat) in {"mumbai": (72.88, 19.08), "delhi": (77.21, 28.61), "bengaluru": (77.59, 12.97)}.items():
            data = self.client.get(f"/api/zones/boundary?city={cid}").json()
            self.assertEqual(data["properties"]["city"], cid)
            self.assertIn(data["geometry"]["type"], ("Polygon", "MultiPolygon"))
            from shapely.geometry import Point, shape
            self.assertTrue(shape(data["geometry"]).contains(Point(lon, lat)), cid)

    def test_point_decides_the_city(self):
        """?lon=&lat= inside Delhi is answered for Delhi even when ?city= says Mumbai."""
        from app.core.cities import city_for_point
        self.assertEqual(city_for_point(77.21, 28.61), "delhi")
        self.assertEqual(city_for_point(77.59, 12.97), "bengaluru")
        self.assertEqual(city_for_point(72.88, 19.08), "mumbai")
        self.assertIsNone(city_for_point(80.27, 13.08))   # Chennai: not a GeoSense city

    def test_surface_urls_are_per_city(self):
        res = self.client.get("/api/surfaces/lst/latest?city=mumbai")
        if res.status_code == 404:
            self.skipTest("no Mumbai LST surface in this checkout")
        self.assertTrue(res.json()["sharp_url"].startswith("/surface-assets/mumbai/"))

    def test_supporting_index_routes_are_registered(self):
        paths = {route.path for route in app.routes}
        self.assertIn("/api/surfaces/ndmi/latest", paths)
        self.assertIn("/api/surfaces/ndmi/value", paths)
        self.assertIn("/api/surfaces/ndwi/latest", paths)
        self.assertIn("/api/surfaces/ndwi/value", paths)

    def test_city_without_layers_says_so(self):
        """A city whose layers are not generated yet answers 404 with a reason, never another city's data."""
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from app.services.surfaces.ndvi_surface import load_latest_ndvi_surface

        with TemporaryDirectory() as tmp:
            missing = Path(tmp) / "manifest.json"
            with patch("app.api.routes.load_latest_ndvi_surface", lambda: load_latest_ndvi_surface(missing)), \
                 patch("app.api.routes.MANIFEST", missing):
                res = self.client.get("/api/surfaces/ndvi/latest?city=bengaluru")
                aqi = self.client.get("/api/surfaces/aqi/latest?city=bengaluru").json()
        self.assertEqual(res.status_code, 404)
        self.assertIn("Bengaluru", res.json()["detail"])
        self.assertFalse(aqi["available"])
        self.assertEqual(aqi["city"], "bengaluru")

    @needs_db
    def test_system_status(self):
        data = self.client.get("/api/system/status?city=mumbai").json()
        self.assertEqual(data["city"], "mumbai")
        self.assertIn("layers", data)

    @needs_db
    def test_municipalities_latest_uses_the_city_boundaries(self):
        res = self.client.get("/api/municipalities/latest?city=mumbai")
        self.assertEqual(res.status_code, 200)
        self.assertEqual([m["id"] for m in res.json()], ["mumbai", "thane", "mira_bhayandar"])
        res = self.client.get("/api/municipalities/latest?city=delhi")
        self.assertEqual([m["id"] for m in res.json()], ["delhi"])
