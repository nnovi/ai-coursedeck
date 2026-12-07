"""Stand-in for the on-call channel: Alertmanager posts its notifications here.

    uvicorn coursedeck.api.alert_sink:app --port 8080    # the `alert-sink` service

Each notification is logged as the human would read it (what fires, how bad, what to do,
the runbook) and kept in memory for `GET /alerts`, which the alert drill reads as proof of
delivery. In a real deployment Alertmanager's receiver points at Slack, Telegram or a pager
instead (observability/alertmanager.yml); the rules and their texts stay the same.
"""

import logging
from collections import deque

from fastapi import FastAPI, Request

log = logging.getLogger("coursedeck.alerts")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
app = FastAPI(title="CourseDeck alert sink")
received: deque[dict] = deque(maxlen=200)


def lines(n: dict) -> list[str]:
    out = []
    for a in n.get("alerts", []):
        labels, notes = a.get("labels", {}), a.get("annotations", {})
        out.append(f"[{a.get('status', '?').upper()}] {labels.get('alertname')} "
                   f"({labels.get('severity', '-')}): {notes.get('summary', '')}")
        for k in ("description", "action", "runbook_url"):
            if notes.get(k):
                out.append(f"    {k}: {notes[k]}")
    return out


@app.post("/alertmanager")
async def alertmanager(request: Request):
    n = await request.json()
    received.append(n)
    for line in lines(n):
        log.warning(line)
    return {"ok": True}


@app.get("/alerts")
async def alerts():
    return list(received)
