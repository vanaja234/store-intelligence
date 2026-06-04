from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import ValidationError

from .analytics import compute_funnel, compute_heatmap, compute_metrics, detect_anomalies
from .models import Event, HealthResponse, IngestResponse
from .normalization import normalize_external_event
from .pos import load_pos_transactions, parse_ts
from .storage import EventStore


DB_PATH = os.getenv("STORE_INTEL_DB", "data/events.db")
POS_PATH = os.getenv("STORE_INTEL_POS", "data/pos_transactions.csv")
DEFAULT_STORE_ID = os.getenv("STORE_INTEL_DEFAULT_STORE", "ST1008")

logger = logging.getLogger("store_intelligence")
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)

app = FastAPI(title="Store Intelligence API", version="1.0.0")
store = EventStore(DB_PATH)


DASHBOARD_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Store Intelligence Dashboard</title>
  <style>
    :root {
      color-scheme: light;
      --ink: #182026;
      --muted: #63707a;
      --line: #d9e0e5;
      --panel: #ffffff;
      --page: #f4f7f8;
      --brand: #7b1f5a;
      --accent: #109978;
      --warn: #c75f00;
      --danger: #b3261e;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--page);
      color: var(--ink);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    header {
      background: #ffffff;
      border-bottom: 1px solid var(--line);
      padding: 18px clamp(16px, 4vw, 40px);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }
    h1 {
      margin: 0;
      font-size: clamp(22px, 3vw, 34px);
      font-weight: 750;
      letter-spacing: 0;
    }
    .toolbar {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    select, button {
      height: 38px;
      border: 1px solid var(--line);
      background: #ffffff;
      color: var(--ink);
      border-radius: 6px;
      padding: 0 12px;
      font: inherit;
    }
    button {
      background: var(--brand);
      border-color: var(--brand);
      color: #ffffff;
      cursor: pointer;
      font-weight: 650;
    }
    main {
      padding: 22px clamp(16px, 4vw, 40px) 40px;
      display: grid;
      gap: 18px;
    }
    .summary {
      display: grid;
      grid-template-columns: repeat(5, minmax(140px, 1fr));
      gap: 12px;
    }
    .metric, .panel {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
    }
    .metric {
      padding: 14px;
      min-height: 92px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .label {
      color: var(--muted);
      font-size: 13px;
      font-weight: 650;
      text-transform: uppercase;
    }
    .value {
      font-size: 28px;
      font-weight: 800;
      line-height: 1.1;
    }
    .grid {
      display: grid;
      grid-template-columns: minmax(0, 1.15fr) minmax(320px, 0.85fr);
      gap: 18px;
    }
    .panel {
      padding: 16px;
      min-width: 0;
    }
    .panel h2 {
      margin: 0 0 14px;
      font-size: 18px;
      letter-spacing: 0;
    }
    .bars {
      display: grid;
      gap: 12px;
    }
    .bar-row {
      display: grid;
      grid-template-columns: 120px minmax(120px, 1fr) 64px;
      gap: 10px;
      align-items: center;
      font-size: 14px;
    }
    .track {
      height: 10px;
      background: #edf1f3;
      border-radius: 999px;
      overflow: hidden;
    }
    .fill {
      height: 100%;
      background: var(--accent);
      border-radius: inherit;
      width: 0;
    }
    .layout {
      width: 100%;
      aspect-ratio: 16 / 9;
      object-fit: contain;
      background: #f7f9fa;
      border: 1px solid var(--line);
      border-radius: 6px;
    }
    .list {
      display: grid;
      gap: 10px;
    }
    .item {
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 10px;
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 10px;
    }
    .tag {
      border-radius: 999px;
      padding: 4px 8px;
      font-size: 12px;
      font-weight: 750;
      background: #edf1f3;
      color: var(--muted);
      white-space: nowrap;
    }
    .tag.CRITICAL { background: #fdecea; color: var(--danger); }
    .tag.WARN { background: #fff3df; color: var(--warn); }
    .tag.INFO { background: #e8f5f1; color: var(--accent); }
    pre {
      margin: 0;
      overflow: auto;
      white-space: pre-wrap;
      word-break: break-word;
      color: var(--muted);
      font-size: 12px;
    }
    .status {
      color: var(--muted);
      font-size: 13px;
    }
    @media (max-width: 920px) {
      .summary { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .grid { grid-template-columns: 1fr; }
      .bar-row { grid-template-columns: 92px minmax(80px, 1fr) 52px; }
    }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Store Intelligence Dashboard</h1>
      <div class="status" id="status">Loading live store signals</div>
    </div>
    <div class="toolbar">
      <select id="store">
        <option value="ST1008">ST1008</option>
        <option value="ST1076">ST1076</option>
      </select>
      <button id="refresh">Refresh</button>
    </div>
  </header>
  <main>
    <section class="summary">
      <div class="metric"><div class="label">Visitors</div><div class="value" id="visitors">0</div></div>
      <div class="metric"><div class="label">Conversion</div><div class="value" id="conversion">0%</div></div>
      <div class="metric"><div class="label">Queue Depth</div><div class="value" id="queue">0</div></div>
      <div class="metric"><div class="label">Abandonment</div><div class="value" id="abandonment">0%</div></div>
      <div class="metric"><div class="label">Health</div><div class="value" id="health">OK</div></div>
    </section>
    <section class="grid">
      <div class="panel">
        <h2>Funnel</h2>
        <div class="bars" id="funnel"></div>
      </div>
      <div class="panel">
        <h2>Store Layout</h2>
        <img class="layout" src="/assets/store-layout.png" alt="Store layout">
      </div>
    </section>
    <section class="grid">
      <div class="panel">
        <h2>Heatmap</h2>
        <div class="bars" id="heatmap"></div>
      </div>
      <div class="panel">
        <h2>Anomalies</h2>
        <div class="list" id="anomalies"></div>
      </div>
    </section>
    <section class="panel">
      <h2>API Snapshot</h2>
      <pre id="snapshot">{}</pre>
    </section>
  </main>
  <script>
    const storeSelect = document.getElementById("store");
    const statusEl = document.getElementById("status");
    const pct = value => `${Math.round((Number(value) || 0) * 100)}%`;

    function setMetric(id, value) {
      document.getElementById(id).textContent = value;
    }

    function renderBars(target, rows, labelKey, valueKey) {
      const maxValue = Math.max(...rows.map(row => Number(row[valueKey]) || 0), 1);
      target.innerHTML = rows.map(row => {
        const value = Number(row[valueKey]) || 0;
        const width = Math.max(3, (value / maxValue) * 100);
        return `<div class="bar-row">
          <strong>${row[labelKey]}</strong>
          <div class="track"><div class="fill" style="width:${width}%"></div></div>
          <span>${value}</span>
        </div>`;
      }).join("") || "<div class='status'>No data</div>";
    }

    function renderAnomalies(items) {
      const node = document.getElementById("anomalies");
      node.innerHTML = items.map(item => `<div class="item">
        <div><strong>${item.type}</strong><div class="status">${item.suggested_action || item.zone_id || ""}</div></div>
        <span class="tag ${item.severity || "INFO"}">${item.severity || "INFO"}</span>
      </div>`).join("") || "<div class='status'>No active anomalies</div>";
    }

    async function loadDashboard() {
      const storeId = storeSelect.value;
      statusEl.textContent = `Refreshing ${storeId}`;
      const [metrics, funnel, heatmap, anomalies, health] = await Promise.all([
        fetch(`/stores/${storeId}/metrics`).then(res => res.json()),
        fetch(`/stores/${storeId}/funnel`).then(res => res.json()),
        fetch(`/stores/${storeId}/heatmap`).then(res => res.json()),
        fetch(`/stores/${storeId}/anomalies`).then(res => res.json()),
        fetch("/health").then(res => res.json()),
      ]);

      setMetric("visitors", metrics.unique_visitors ?? 0);
      setMetric("conversion", pct(metrics.conversion_rate));
      setMetric("queue", metrics.queue_depth ?? 0);
      setMetric("abandonment", pct(metrics.abandonment_rate));
      setMetric("health", health.status?.toUpperCase() || "OK");

      renderBars(document.getElementById("funnel"), funnel.stages || [], "stage", "count");
      renderBars(document.getElementById("heatmap"), heatmap.zones || [], "zone_id", "heat_score");
      renderAnomalies(anomalies || []);
      document.getElementById("snapshot").textContent = JSON.stringify({metrics, funnel, heatmap, anomalies, health}, null, 2);
      statusEl.textContent = `${storeId} refreshed at ${new Date().toLocaleTimeString()}`;
    }

    document.getElementById("refresh").addEventListener("click", loadDashboard);
    storeSelect.addEventListener("change", loadDashboard);
    loadDashboard().catch(error => {
      statusEl.textContent = `Dashboard error: ${error.message}`;
    });
  </script>
</body>
</html>
"""


@app.middleware("http")
async def structured_logging(request: Request, call_next):  # type: ignore[no-untyped-def]
    trace_id = request.headers.get("X-Trace-Id", str(uuid.uuid4()))
    start = time.perf_counter()
    response = None
    try:
        response = await call_next(request)
        return response
    finally:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        status_code = getattr(response, "status_code", 500)
        event_count = getattr(request.state, "event_count", None)
        logger.info(
            "request trace_id=%s endpoint=%s store_id=%s latency_ms=%s event_count=%s status_code=%s",
            trace_id,
            request.url.path,
            request.path_params.get("id") or request.query_params.get("store_id"),
            latency_ms,
            event_count,
            status_code,
        )


@app.exception_handler(Exception)
async def service_exception_handler(_: Request, exc: Exception):  # type: ignore[no-untyped-def]
    logger.exception("unhandled service error")
    return JSONResponse(
        status_code=503,
        content={"error": "SERVICE_UNAVAILABLE", "detail": str(exc.__class__.__name__)},
    )


@app.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(DASHBOARD_HTML)


@app.get("/assets/store-layout.png")
def store_layout_image() -> FileResponse:
    return FileResponse(Path("data/store_layout.png"))


@app.post("/events/ingest", response_model=IngestResponse)
def ingest_events(payload: list[dict[str, Any]], request: Request) -> IngestResponse:
    request_event_count = len(payload)
    request.state.event_count = request_event_count
    if len(payload) > 500:
        logger.info("ingest event_count=%s rejected_reason=batch_limit", request_event_count)
        return IngestResponse(
            accepted=0,
            duplicate=0,
            rejected=len(payload),
            errors=[{"index": None, "error": "batch limit is 500 events"}],
        )

    valid_events: list[Event] = []
    errors: list[dict[str, Any]] = []
    for index, item in enumerate(payload):
        try:
            valid_events.append(Event.model_validate(item))
        except ValidationError as exc:
            try:
                normalized = normalize_external_event(item)
            except (TypeError, ValueError) as normalize_exc:
                errors.append({"index": index, "error": str(normalize_exc)})
                continue
            if normalized is None:
                errors.append({"index": index, "error": exc.errors()})
                continue
            try:
                valid_events.append(Event.model_validate(normalized))
            except ValidationError as normalized_exc:
                errors.append({"index": index, "error": normalized_exc.errors()})

    accepted, duplicate = store.insert_events(valid_events)
    logger.info(
        "ingest event_count=%s accepted=%s duplicate=%s rejected=%s",
        request_event_count,
        accepted,
        duplicate,
        len(errors),
    )
    return IngestResponse(
        accepted=accepted,
        duplicate=duplicate,
        rejected=len(errors),
        errors=errors,
    )


@app.get("/stores/{id}/metrics")
def metrics(id: str) -> dict[str, Any]:
    return compute_metrics(store.list_events(id), load_pos_transactions(POS_PATH))


@app.get("/metrics")
@app.get("/Metrics")
def default_metrics() -> dict[str, Any]:
    return compute_metrics(store.list_events(DEFAULT_STORE_ID), load_pos_transactions(POS_PATH))


@app.get("/stores/{id}/funnel")
def funnel(id: str) -> dict[str, Any]:
    return compute_funnel(store.list_events(id), load_pos_transactions(POS_PATH))


@app.get("/stores/{id}/heatmap")
def heatmap(id: str) -> dict[str, Any]:
    return compute_heatmap(store.list_events(id))


@app.get("/stores/{id}/anomalies")
def anomalies(id: str) -> list[dict[str, Any]]:
    return detect_anomalies(store.list_events(id), load_pos_transactions(POS_PATH))


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    now = datetime.now(timezone.utc)
    stores: dict[str, dict[str, Any]] = {}
    for store_id, timestamp in store.last_event_by_store().items():
        lag_seconds = (now - parse_ts(timestamp)).total_seconds()
        stores[store_id] = {
            "last_event_timestamp": timestamp,
            "lag_seconds": round(lag_seconds, 2),
            "warning": "STALE_FEED" if lag_seconds > 600 else None,
        }
    return HealthResponse(status="ok", stores=stores)
