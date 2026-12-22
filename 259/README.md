# Fleetline Vehicle Tracking

A lightweight vehicle-tracking dashboard with a Python standard-library server and a local SQLite database. Register vehicles, record GPS coordinates and speed, review recent activity, and browse each vehicle's location history.

## Requirements

- Python 3.10 or newer
- No third-party Python packages

## Run

Open a terminal in this folder and start the application:

```powershell
python server.py
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser. The SQLite database (`fleet.db`) is created in this folder the first time the server starts.

Optional arguments:

```powershell
python server.py --host 127.0.0.1 --port 8000 --database .\fleet.db
```

By default, the server listens only on `127.0.0.1`, so it is available on this computer and is not exposed to your network. Location updates are entered manually in the dashboard or sent to the API; automatic GPS-device integrations are not included.

## API

- `GET /api/vehicles` — list vehicles with their latest location
- `POST /api/vehicles` — register a vehicle (`registration`, `make`, `model`, `year`)
- `GET /api/vehicles/{id}` — retrieve one vehicle
- `DELETE /api/vehicles/{id}` — remove a vehicle and its location history
- `GET /api/vehicles/{id}/locations` — list up to 30 recent GPS updates
- `POST /api/vehicles/{id}/locations` — record a location (`latitude`, `longitude`, optional `speed` in km/h)

Location timestamps are assigned by the server in UTC. Vehicle registrations are unique (case-insensitive).

## Tests

```powershell
python -m unittest discover -s tests -v
```
