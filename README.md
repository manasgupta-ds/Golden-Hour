# GoldenHour — Emergency Response Coordination Prototype

A local, hackathon-ready demonstration of a coordinated incident workflow:
victim phone → incident verification → dispatcher → ambulance assignment → hospital acknowledgement.

## Important safety boundary

**This is a demonstration prototype, not an emergency service.** It does not contact emergency services,
dispatch real ambulances, provide medical advice, or guarantee crash detection, GPS accuracy, SMS delivery,
or route safety. Do not use it for real emergencies or enter real patient information. For a real emergency
in India, call the appropriate official emergency number (112).

The motion sensor signal is experimental and device/browser dependent. The demo's simulated crash button
is the reliable way to demonstrate the workflow. SMS is deliberately simulated in the backend console.

## Requirements

- Python 3.10+
- Internet connection for Leaflet map tiles and optional OSRM route lookup
- A modern browser

## Run locally

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload
```

Open http://127.0.0.1:8000

## Demo walkthrough

1. Open the app. The Command Deck shows incident and resource status.
2. Select **Victim Phone** and press **Simulate Crash**.
3. Let the 20-second cancellation countdown finish, or press **I'm OK** to cancel.
4. Open **Dispatcher**, select the incident and assign an available ambulance.
5. Open **Ambulance Driver** to view the assignment and route.
6. Open **Hospital ER** and acknowledge the incoming patient.
7. Open **SMS & Impact** to view the event timeline and simulated contact notification.

You can also use **Manual SOS** in the Victim Phone tab. It creates a clearly marked demo incident.

## Architecture

- FastAPI REST API and WebSocket event stream
- SQLite database stored in `goldenhour.db`
- Single-page HTML/CSS/JavaScript frontend
- Leaflet + OpenStreetMap for map display
- OSRM public demo endpoint for illustrative route geometry (best-effort; no live traffic or emergency priority)
- Simulated SMS logging to the server console

## API overview

- `GET /api/state` — current incidents and resources
- `POST /api/incidents` — create a demo incident
- `PATCH /api/incidents/{id}` — update incident status
- `POST /api/incidents/{id}/assign` — assign an available ambulance
- `POST /api/incidents/{id}/hospital-ack` — acknowledge hospital pre-alert
- `GET /api/events` — event history
- `WS /ws` — live state-change notifications

## Before any real-world deployment

A real system would require validated crash-detection research, device compatibility testing, consent and privacy
reviews, secure authentication and role-based authorization, encrypted transport/storage, audited access,
reliable location handling, a contracted SMS provider, authorized ambulance/hospital integrations, operational
staffing, failover procedures, and formal safety/regulatory review. This prototype intentionally does not claim
those capabilities.
