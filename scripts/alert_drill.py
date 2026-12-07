"""Alert drill: prove that CourseDeckHighErrorRate fires on a real failure, reaches the
on-call channel with a usable text, points at the cause, and resolves after the fix.

    docker compose up -d --build              # the whole stack, observability included
    python scripts/alert_drill.py             # about 12 minutes; no model call is paid

Steps:
1. Fault: the api restarts with ANTHROPIC_BASE_URL on a closed port (a model-provider
   outage). Nothing reaches the provider, so the drill costs nothing.
2. Traffic: one new question every 10 s (new questions, so the answer cache cannot hide
   the outage). Each gets 503 with a trace id.
3. Prometheus: the alert goes pending, then firing; Alertmanager sends it to alert-sink.
4. Diagnosis: the trace of a failed request, as the alert's `action` says to read it.
5. Fix: the api restarts with the real provider URL; traffic stops; the alert resolves and
   the `resolved` notification arrives.

Everything observed goes to results/observability/drill.json and drill.md. API keys come
from .env and are never printed.
"""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv

API, PROM, SINK = "http://localhost:8000", "http://localhost:9090", "http://localhost:8081"
ALERT = "CourseDeckHighErrorRate"
OUT = Path("results/observability")
CLOSED_PORT = "http://127.0.0.1:9"  # nothing listens there inside the api container


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"{datetime.now(UTC):%H:%M:%S} {msg}", flush=True)


def restart_api(base_url: str | None) -> None:
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_BASE_URL"}
    if base_url:
        env["ANTHROPIC_BASE_URL"] = base_url
    subprocess.run(["docker", "compose", "up", "-d", "--no-deps", "api"], env=env, check=True,
                   capture_output=True)
    for _ in range(90):
        try:
            if httpx.get(f"{API}/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise SystemExit("the api did not come back")


def alert_state() -> dict | None:
    alerts = httpx.get(f"{PROM}/api/v1/alerts", timeout=5).json()["data"]["alerts"]
    return next((a for a in alerts if a["labels"]["alertname"] == ALERT), None)


def prom(query: str) -> str | None:
    r = httpx.get(f"{PROM}/api/v1/query", params={"query": query}, timeout=5).json()
    result = r["data"]["result"]
    return result[0]["value"][1] if result else None


def notifications(status: str) -> list[dict]:
    return [n for n in httpx.get(f"{SINK}/alerts", timeout=5).json()
            if n["status"] == status and any(a["labels"]["alertname"] == ALERT
                                             for a in n["alerts"])]


def exec_api(*args: str) -> str:
    return subprocess.run(["docker", "compose", "exec", "-T", "api", "python", "-m",
                           "coursedeck.api.trace", *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(".env")
    key = next(item.split(":", 2)[2] for item in os.environ["COURSEDECK_API_KEYS"].split(",")
               if item.strip())
    headers = {"X-API-Key": key}
    if alert_state() is not None or notifications("firing"):
        raise SystemExit(f"{ALERT} is already active or was notified: restart alert-sink and "
                         "wait for it to clear, so the drill starts clean")
    run_id = datetime.now(UTC).strftime("%H%M%S")
    timeline: dict[str, str] = {}
    requests: list[dict] = []

    log("1. fault: api -> closed provider port")
    restart_api(CLOSED_PORT)
    timeline["fault_injected"] = now()

    log("2. traffic: a new question every 10 s until the alert fires")
    firing, pending_seen, i = None, None, 0
    deadline = time.monotonic() + 8 * 60
    while time.monotonic() < deadline:
        i += 1
        q = f"Drill {run_id}-{i}: how is course 12.010 graded?"
        t0 = time.perf_counter()
        r = httpx.post(f"{API}/v1/ask", headers=headers, json={"question": q}, timeout=120)
        requests.append({"at": now(), "status": r.status_code,
                         "seconds": round(time.perf_counter() - t0, 2),
                         "trace_id": r.headers.get("X-Trace-Id"),
                         "body": r.json() if r.status_code != 200 else "answer"})
        if i == 1:
            timeline["first_failed_request"] = requests[0]["at"]
        state = alert_state()
        if state and state["state"] == "pending" and not pending_seen:
            pending_seen = timeline["alert_pending"] = now()
            log(f"   alert pending (value {float(state['value']):.0%})")
        if state and state["state"] == "firing":
            firing = state
            timeline["alert_firing"] = now()
            log(f"   alert firing after {i} requests")
            break
        log(f"   request {i}: {r.status_code} in {requests[-1]['seconds']} s")
        time.sleep(10)
    if firing is None:
        raise SystemExit("the alert did not fire in 8 minutes")
    metrics_at_firing = {
        "error_ratio_5m": prom('sum(rate(coursedeck_http_requests_total{route=~"/v1/.*",'
                               'outcome="error"}[5m])) / sum(rate('
                               'coursedeck_http_requests_total{route=~"/v1/.*"}[5m]))'),
        "llm_errors_5m": prom("sum(increase(coursedeck_llm_errors_total[5m]))"),
        "status_500_5m": prom('sum(increase(coursedeck_http_requests_total{status="500"}[5m]))'),
        "redis_up": prom("min(coursedeck_redis_up)")}

    log("3. waiting for the notification in alert-sink")
    for _ in range(60):
        if sent := notifications("firing"):
            timeline["notification_firing"] = now()
            break
        time.sleep(2)
    else:
        raise SystemExit("no notification in 2 minutes")

    log("4. diagnosis, as the alert's action says")
    trace_list = exec_api("--errors", "5")
    failed = next(x["trace_id"] for x in reversed(requests) if x["status"] == 503)
    trace_text = exec_api(failed)
    trace_api = httpx.get(f"{API}/v1/traces/{failed}", headers=headers, timeout=10)

    log("5. fix: api -> real provider; traffic stopped; waiting for resolved")
    restart_api(None)
    timeline["fixed"] = now()
    for _ in range(15 * 6):
        if resolved := notifications("resolved"):
            timeline["notification_resolved"] = now()
            break
        time.sleep(10)
    else:
        raise SystemExit("no resolved notification in 15 minutes")

    OUT.mkdir(parents=True, exist_ok=True)
    record = {"alert": ALERT, "timeline": timeline, "requests": requests,
              "alert_at_firing": firing, "metrics_at_firing": metrics_at_firing,
              "notification_firing": sent[0], "notification_resolved": resolved[0],
              "trace_list": trace_list, "trace": trace_text,
              "trace_via_api_status": trace_api.status_code}
    (OUT / "drill.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n",
                                    encoding="utf-8", newline="\n")
    alert = sent[0]["alerts"][0]
    lines = [f"# Alert drill: {ALERT}", "",
             "Generated by `python scripts/alert_drill.py`; raw data in drill.json.", "",
             "## Timeline (UTC)", "", "| step | time |", "|---|---|",
             *[f"| {k.replace('_', ' ')} | {v} |" for k, v in timeline.items()], "",
             (f"Requests during the outage: {len(requests)}, statuses "
              f"{sorted({x['status'] for x in requests})}."), "",
             "## Metrics when it fired", "", "```json",
             json.dumps(metrics_at_firing, indent=1), "```", "",
             "## The notification (alert-sink)", "", "```",
             f"[FIRING] {ALERT} ({alert['labels']['severity']})",
             *[f"{k}: {alert['annotations'][k]}" for k in
               ("summary", "description", "action", "runbook_url")], "```", "",
             "## Following the action: the failed requests", "", "```", trace_list.rstrip(),
             "```", "", "## One failed request", "", "```", trace_text.rstrip(), "```", ""]
    (OUT / "drill.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    log(f"done: {OUT / 'drill.md'}")


if __name__ == "__main__":
    main()
