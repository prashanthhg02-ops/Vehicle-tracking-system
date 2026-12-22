import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


class VehicleApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.database_path = Path(cls.temp_directory.name) / "test-fleet.db"
        server.initialize_database(cls.database_path)
        server.FleetHandler.db_path = cls.database_path
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FleetHandler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:%s" % cls.httpd.server_port

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()
        cls.temp_directory.cleanup()
        server.FleetHandler.db_path = server.DATABASE_PATH

    def request(self, method, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode()
        request = Request(
            self.base_url + path,
            data=body,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            response = urlopen(request)
        except HTTPError as error:
            with error:
                return error.code, json.loads(error.read())
        with response:
            content = response.read()
            return response.status, json.loads(content) if content else None

    def test_dashboard_and_assets_are_served(self):
        for path, marker in (
            ("/", "Fleetline — Vehicle tracking"),
            ("/app.css", ".app-shell"),
            ("/app.js", "async function loadVehicles"),
        ):
            with urlopen(self.base_url + path) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(marker, response.read().decode("utf-8"))

    def test_vehicle_creation_and_duplicate_registration(self):
        status, vehicle = self.request("POST", "/api/vehicles", {
            "registration": "fl-2048",
            "make": "Toyota",
            "model": "Hilux",
            "year": "2024",
        })
        self.assertEqual(status, 201)
        self.assertEqual(vehicle["registration"], "FL-2048")
        self.assertIsNone(vehicle["latitude"])

        status, error = self.request("POST", "/api/vehicles", {
            "registration": "FL-2048",
            "make": "Other",
            "model": "Van",
            "year": "2023",
        })
        self.assertEqual(status, 400)
        self.assertIn("already exists", error["error"])

    def test_location_updates_appear_in_fleet_and_history(self):
        _, vehicle = self.request("POST", "/api/vehicles", {
            "registration": "TEST-LOC",
            "make": "Ford",
            "model": "Transit",
            "year": 2022,
        })
        status, location = self.request(
            "POST",
            "/api/vehicles/%s/locations" % vehicle["id"],
            {"latitude": "37.7749", "longitude": "-122.4194", "speed": "42.5"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(location["speed"], 42.5)

        status, updated_vehicle = self.request("GET", "/api/vehicles/%s" % vehicle["id"])
        self.assertEqual(status, 200)
        self.assertEqual(updated_vehicle["latitude"], 37.7749)

        status, history = self.request("GET", "/api/vehicles/%s/locations" % vehicle["id"])
        self.assertEqual(status, 200)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["id"], location["id"])

    def test_invalid_coordinates_and_missing_vehicles_are_rejected(self):
        _, vehicle = self.request("POST", "/api/vehicles", {
            "registration": "TEST-VALIDATE",
            "make": "Volvo",
            "model": "FH",
            "year": 2021,
        })
        status, error = self.request(
            "POST",
            "/api/vehicles/%s/locations" % vehicle["id"],
            {"latitude": 91, "longitude": 0, "speed": 0},
        )
        self.assertEqual(status, 400)
        self.assertIn("Latitude", error["error"])

        status, error = self.request(
            "POST",
            "/api/vehicles/999999/locations",
            {"latitude": 0, "longitude": 0, "speed": 0},
        )
        self.assertEqual(status, 404)
        self.assertEqual(error["error"], "Vehicle not found.")

    def test_deleting_vehicle_cascades_location_history(self):
        _, vehicle = self.request("POST", "/api/vehicles", {
            "registration": "TEST-DELETE",
            "make": "Honda",
            "model": "Civic",
            "year": 2020,
        })
        self.request(
            "POST",
            "/api/vehicles/%s/locations" % vehicle["id"],
            {"latitude": 0, "longitude": 0, "speed": 0},
        )
        status, _ = self.request("DELETE", "/api/vehicles/%s" % vehicle["id"])
        self.assertEqual(status, 204)
        status, error = self.request("GET", "/api/vehicles/%s/locations" % vehicle["id"])
        self.assertEqual(status, 404)
        self.assertEqual(error["error"], "Vehicle not found.")


if __name__ == "__main__":
    unittest.main()
