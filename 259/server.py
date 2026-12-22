import argparse
import json
import math
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.environ.get("VEHICLE_DB_PATH", ROOT / "fleet.db"))
REGISTRATION_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9 -]{0,15}$")


def connect_database(path=DATABASE_PATH):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def database(path=DATABASE_PATH):
    connection = connect_database(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(path=DATABASE_PATH):
    with database(path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS vehicles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                registration TEXT NOT NULL COLLATE NOCASE UNIQUE,
                make TEXT NOT NULL,
                model TEXT NOT NULL,
                year INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS locations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                speed REAL NOT NULL DEFAULT 0,
                recorded_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS locations_vehicle_time
                ON locations(vehicle_id, id DESC);
            """
        )


def vehicle_rows(path=DATABASE_PATH):
    with database(path) as connection:
        rows = connection.execute(
            """
            SELECT v.id, v.registration, v.make, v.model, v.year, v.created_at,
                   l.latitude, l.longitude, l.speed, l.recorded_at
            FROM vehicles AS v
            LEFT JOIN locations AS l
                ON l.id = (
                    SELECT id FROM locations
                    WHERE vehicle_id = v.id
                    ORDER BY id DESC LIMIT 1
                )
            ORDER BY v.created_at DESC, v.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def create_vehicle(data, path=DATABASE_PATH):
    registration = str(data.get("registration", "")).strip().upper()
    make = str(data.get("make", "")).strip()
    model = str(data.get("model", "")).strip()
    try:
        year = int(data.get("year", ""))
    except (TypeError, ValueError):
        raise ValueError("Enter a valid model year.")

    if not REGISTRATION_PATTERN.fullmatch(registration):
        raise ValueError("Registration must be 1–16 letters, numbers, spaces, or hyphens.")
    if not make or len(make) > 60 or not model or len(model) > 60:
        raise ValueError("Make and model are required and must be 60 characters or fewer.")
    if year < 1900 or year > datetime.now().year + 1:
        raise ValueError("Enter a valid model year.")

    try:
        with database(path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO vehicles (registration, make, model, year, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (registration, make, model, year, utc_now()),
            )
            vehicle_id = cursor.lastrowid
    except sqlite3.IntegrityError as error:
        if "vehicles.registration" in str(error):
            raise ValueError("A vehicle with that registration already exists.") from error
        raise

    return next(vehicle for vehicle in vehicle_rows(path) if vehicle["id"] == vehicle_id)


def add_location(vehicle_id, data, path=DATABASE_PATH):
    try:
        latitude = float(data.get("latitude"))
        longitude = float(data.get("longitude"))
        speed = float(data.get("speed", 0))
    except (TypeError, ValueError):
        raise ValueError("Latitude, longitude, and speed must be valid numbers.")

    if not all(math.isfinite(value) for value in (latitude, longitude, speed)):
        raise ValueError("Location values must be finite numbers.")
    if not -90 <= latitude <= 90:
        raise ValueError("Latitude must be between -90 and 90.")
    if not -180 <= longitude <= 180:
        raise ValueError("Longitude must be between -180 and 180.")
    if not 0 <= speed <= 400:
        raise ValueError("Speed must be between 0 and 400 km/h.")

    with database(path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM vehicles WHERE id = ?", (vehicle_id,)
        ).fetchone()
        if not exists:
            return None
        cursor = connection.execute(
            """
            INSERT INTO locations (vehicle_id, latitude, longitude, speed, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (vehicle_id, latitude, longitude, speed, utc_now()),
        )
        row = connection.execute(
            "SELECT * FROM locations WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return dict(row)


def location_rows(vehicle_id, limit=30, path=DATABASE_PATH):
    with database(path) as connection:
        rows = connection.execute(
            """
            SELECT id, vehicle_id, latitude, longitude, speed, recorded_at
            FROM locations WHERE vehicle_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (vehicle_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class FleetHandler(BaseHTTPRequestHandler):
    db_path = DATABASE_PATH

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self.send_static("index.html")
        if path == "/app.css":
            return self.send_static("app.css")
        if path == "/app.js":
            return self.send_static("app.js")
        if path == "/api/vehicles":
            return self.send_json(200, vehicle_rows(self.db_path))

        match = re.fullmatch(r"/api/vehicles/(\d+)(?:/locations)?", path)
        if match:
            vehicle_id = int(match.group(1))
            if path.endswith("/locations"):
                return self.get_locations(vehicle_id)
            vehicle = next(
                (item for item in vehicle_rows(self.db_path) if item["id"] == vehicle_id),
                None,
            )
            if vehicle is None:
                return self.send_json(404, {"error": "Vehicle not found."})
            return self.send_json(200, vehicle)
        return self.send_json(404, {"error": "Not found."})

    def do_POST(self):
        path = urlparse(self.path).path
        data = self.read_json()
        if data is None:
            return
        if path == "/api/vehicles":
            try:
                vehicle = create_vehicle(data, self.db_path)
            except ValueError as error:
                return self.send_json(400, {"error": str(error)})
            return self.send_json(201, vehicle)

        match = re.fullmatch(r"/api/vehicles/(\d+)/locations", path)
        if match:
            try:
                location = add_location(int(match.group(1)), data, self.db_path)
            except ValueError as error:
                return self.send_json(400, {"error": str(error)})
            if location is None:
                return self.send_json(404, {"error": "Vehicle not found."})
            return self.send_json(201, location)
        return self.send_json(404, {"error": "Not found."})

    def do_DELETE(self):
        match = re.fullmatch(r"/api/vehicles/(\d+)", urlparse(self.path).path)
        if not match:
            return self.send_json(404, {"error": "Not found."})
        with database(self.db_path) as connection:
            cursor = connection.execute(
                "DELETE FROM vehicles WHERE id = ?", (int(match.group(1)),)
            )
        if cursor.rowcount == 0:
            return self.send_json(404, {"error": "Vehicle not found."})
        self.send_response(204)
        self.end_headers()

    def get_locations(self, vehicle_id):
        with database(self.db_path) as connection:
            exists = connection.execute(
                "SELECT 1 FROM vehicles WHERE id = ?", (vehicle_id,)
            ).fetchone()
        if not exists:
            return self.send_json(404, {"error": "Vehicle not found."})
        return self.send_json(200, location_rows(vehicle_id, path=self.db_path))

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 65536:
                raise ValueError
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError
            return data
        except (ValueError, json.JSONDecodeError):
            self.send_json(400, {"error": "Request body must be a JSON object."})
            return None

    def send_static(self, filename):
        content_type = "text/html; charset=utf-8" if filename.endswith(".html") else (
            "text/css; charset=utf-8" if filename.endswith(".css") else
            "text/javascript; charset=utf-8"
        )
        content = (ROOT / filename).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, payload):
        content = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if status != 204:
            self.wfile.write(content)

    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))


def main():
    parser = argparse.ArgumentParser(description="Run the local vehicle tracking system.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    arguments = parser.parse_args()

    initialize_database(arguments.database)
    FleetHandler.db_path = arguments.database
    server = ThreadingHTTPServer((arguments.host, arguments.port), FleetHandler)
    print("Vehicle tracking system running at http://%s:%s" % (arguments.host, arguments.port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping vehicle tracking system.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
