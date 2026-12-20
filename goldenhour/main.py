from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "goldenhour.db"

DEMO_LOCATIONS = {
    "hazratganj": {"lat": 26.8520, "lng": 80.9443, "label": "Hazratganj Crossing"},
    "gomtinagar": {"lat": 26.8403, "lng": 80.9963, "label": "Janeshwar Mishra Park Road"},
    "shaheedpath": {"lat": 26.7785, "lng": 80.9680, "label": "Amar Shaheed Path"},
}
HOSPITALS = [
    {"id": "HOSP-01", "name": "Demo Hospital — Hazratganj", "lat": 26.8602, "lng": 80.9410, "status": "Demo capacity available"},
    {"id": "HOSP-02", "name": "Demo Hospital — Gomti Nagar", "lat": 26.8468, "lng": 80.9981, "status": "Demo capacity available"},
]
AMBULANCES = [
    {"id": "AMB-01", "name": "Demo Ambulance 01", "lat": 26.8580, "lng": 80.9500, "status": "available"},
    {"id": "AMB-02", "name": "Demo Ambulance 02", "lat": 26.8350, "lng": 80.9850, "status": "available"},
    {"id": "AMB-03", "name": "Demo Ambulance 03", "lat": 26.7900, "lng": 80.9750, "status": "available"},
]

class IncidentCreate(BaseModel):
    source: str = Field(default="simulated", max_length=30)
    location_key: str = Field(default="hazratganj", max_length=30)
    lat: float | None = None
    lng: float | None = None
    note: str = Field(default="Demo incident — no real patient", max_length=160)

class StatusUpdate(BaseModel):
    status: str = Field(max_length=30)

class Assignment(BaseModel):
    ambulance_id: str = Field(max_length=30)
    hospital_id: str = Field(max_length=30)

class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.lock = asyncio.Lock()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        async with self.lock:
            self.clients.add(ws)

    async def disconnect(self, ws: WebSocket):
        async with self.lock:
            self.clients.discard(ws)

    async def broadcast(self, payload: dict[str, Any]):
        async with self.lock:
            clients = list(self.clients)
        dead = []
        for ws in clients:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.disconnect(ws)

hub = Hub()

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS incidents (
            id TEXT PRIMARY KEY, created_at REAL NOT NULL, updated_at REAL NOT NULL,
            source TEXT NOT NULL, status TEXT NOT NULL, lat REAL NOT NULL, lng REAL NOT NULL,
            location_label TEXT NOT NULL, note TEXT NOT NULL, ambulance_id TEXT,
            hospital_id TEXT, hospital_ack INTEGER NOT NULL DEFAULT 0
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT, timestamp REAL NOT NULL,
            event_type TEXT NOT NULL, details TEXT NOT NULL
        )""")

def record_event(con, incident_id: str | None, event_type: str, details: str):
    con.execute("INSERT INTO events(incident_id,timestamp,event_type,details) VALUES(?,?,?,?)",
                (incident_id, time.time(), event_type, details))

def row_dict(row):
    if row is None:
        return None
    d = dict(row)
    d["hospital_ack"] = bool(d["hospital_ack"])
    return d

def get_incidents():
    with db() as con:
        rows = con.execute("SELECT * FROM incidents ORDER BY created_at DESC").fetchall()
    return [row_dict(r) for r in rows]

def get_events():
    with db() as con:
        rows = con.execute("SELECT * FROM events ORDER BY timestamp DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]

def state():
    incidents = get_incidents()
    used = {i["ambulance_id"] for i in incidents if i["ambulance_id"] and i["status"] not in ("resolved", "cancelled")}
    ambulances = [{**a, "status": "assigned" if a["id"] in used else "available"} for a in AMBULANCES]
    return {"incidents": incidents, "ambulances": ambulances, "hospitals": HOSPITALS, "events": get_events(),
            "demo_only": True}

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="GoldenHour Demo API", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")

@app.get("/api/state")
def api_state():
    return state()

@app.get("/api/events")
def api_events():
    return {"events": get_events()}

@app.post("/api/incidents")
async def create_incident(payload: IncidentCreate):
    if payload.lat is None or payload.lng is None:
        loc = DEMO_LOCATIONS.get(payload.location_key, DEMO_LOCATIONS["hazratganj"])
        lat, lng, label = loc["lat"], loc["lng"], loc["label"]
    else:
        if not (-90 <= payload.lat <= 90 and -180 <= payload.lng <= 180):
            raise HTTPException(400, "Invalid coordinates")
        lat, lng, label = payload.lat, payload.lng, "Device GPS (demo)"
    incident_id = "GH-" + uuid.uuid4().hex[:6].upper()
    now = time.time()
    with db() as con:
        con.execute("""INSERT INTO incidents(id,created_at,updated_at,source,status,lat,lng,location_label,note)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (incident_id, now, now, payload.source, "pending", lat, lng, label, payload.note))
        record_event(con, incident_id, "incident_created", f"{payload.source} incident created at {label}")
        record_event(con, incident_id, "sms_simulated", "Emergency contact SMS simulated; no message was sent")
    print(f"[SIMULATED SMS] {incident_id}: demo emergency contact notification. No SMS sent.")
    result = next(i for i in get_incidents() if i["id"] == incident_id)
    await hub.broadcast({"type": "state_changed", "incident_id": incident_id})
    return result

@app.patch("/api/incidents/{incident_id}")
async def update_incident(incident_id: str, payload: StatusUpdate):
    allowed = {"pending", "verified", "assigned", "dispatched", "en_route", "arrived", "resolved", "cancelled"}
    if payload.status not in allowed:
        raise HTTPException(400, "Unsupported incident status")
    with db() as con:
        row = con.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Incident not found")
        con.execute("UPDATE incidents SET status=?,updated_at=? WHERE id=?",
                    (payload.status, time.time(), incident_id))
        record_event(con, incident_id, "status_changed", f"Status changed to {payload.status}")
    await hub.broadcast({"type": "state_changed", "incident_id": incident_id})
    return next(i for i in get_incidents() if i["id"] == incident_id)

@app.post("/api/incidents/{incident_id}/assign")
async def assign_incident(incident_id: str, payload: Assignment):
    ambulance = next((a for a in AMBULANCES if a["id"] == payload.ambulance_id), None)
    hospital = next((h for h in HOSPITALS if h["id"] == payload.hospital_id), None)
    if not ambulance or not hospital:
        raise HTTPException(400, "Unknown demo ambulance or hospital")
    with db() as con:
        row = con.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Incident not found")
        busy = con.execute("""SELECT id FROM incidents WHERE ambulance_id=? AND id<>?
                              AND status NOT IN ('resolved','cancelled')""",
                           (payload.ambulance_id, incident_id)).fetchone()
        if busy:
            raise HTTPException(409, "That demo ambulance is already assigned")
        con.execute("""UPDATE incidents SET ambulance_id=?,hospital_id=?,status='assigned',updated_at=?
                       WHERE id=?""", (payload.ambulance_id, payload.hospital_id, time.time(), incident_id))
        record_event(con, incident_id, "ambulance_assigned",
                     f"{payload.ambulance_id} assigned; destination {payload.hospital_id}")
        record_event(con, incident_id, "hospital_pre_alert", "Hospital pre-alert simulated")
    await hub.broadcast({"type": "state_changed", "incident_id": incident_id})
    return next(i for i in get_incidents() if i["id"] == incident_id)

@app.post("/api/incidents/{incident_id}/hospital-ack")
async def hospital_ack(incident_id: str):
    with db() as con:
        row = con.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Incident not found")
        if not row["hospital_id"]:
            raise HTTPException(409, "Assign a hospital before acknowledgement")
        con.execute("UPDATE incidents SET hospital_ack=1,updated_at=? WHERE id=?", (time.time(), incident_id))
        record_event(con, incident_id, "hospital_acknowledged", "Demo hospital acknowledged the pre-alert")
    await hub.broadcast({"type": "state_changed", "incident_id": incident_id})
    return next(i for i in get_incidents() if i["id"] == incident_id)

@app.post("/api/reset")
async def reset_demo():
    with db() as con:
        con.execute("DELETE FROM incidents")
        con.execute("DELETE FROM events")
        record_event(con, None, "demo_reset", "Demo data reset")
    await hub.broadcast({"type": "state_changed"})
    return {"ok": True, "message": "Demo data reset"}

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        await hub.disconnect(ws)
