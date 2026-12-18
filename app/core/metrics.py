"""Prometheus metrics, exposed at /metrics."""

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter("safha_http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "safha_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
DRAFT_SAVES = Counter("safha_draft_saves_total", "Draft autosaves by outcome", ["result"])
PUBLISHES = Counter("safha_publishes_total", "Publish attempts by outcome", ["result"])
ROLLBACKS = Counter("safha_rollbacks_total", "Rollbacks to an older version")
AI_CALLS = Counter(
    "safha_ai_calls_total", "AI feature calls by feature and source", ["feature", "source"]
)
LEADS = Counter("safha_leads_total", "Contact form submissions", ["result"])
WS_CONNECTIONS = Gauge("safha_ws_connections", "Open WebSocket connections on this instance")
WS_EVENTS = Counter("safha_ws_events_total", "Realtime events fanned out", ["kind"])
JOBS = Counter("safha_jobs_total", "Background jobs processed", ["kind", "status"])
