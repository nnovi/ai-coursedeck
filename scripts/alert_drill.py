"""Alert drill: prove that an alert fires on a real failure, reaches the on-call channel
with a usable text, points at the cause, and resolves after the fix.

    docker compose up -d --build                        # the whole stack
    python scripts/alert_drill.py provider              # about 12 minutes, $0
    python scripts/alert_drill.py provider+search

Scenarios (the fault is injected by restarting the api with other settings):
- `provider`: ANTHROPIC_BASE_URL on a closed port, a model-provider outage. The service
  degrades: every answer is search-only (HTTP 200), and CourseDeckModelUnavailable pages.
  Results: results/degradation/drill.{json,md}.
- `provider+search`: the same and a failing search (FAULTS=search_corpus:503): nothing is
  left to degrade to, requests get 503, and CourseDeckHighErrorRate pages. Results:
  results/observability/drill.{json,md}. (Before step 5 of HW4 the provider outage alone
  gave 503; that run is the committed results/observability/drill.md.)

Nothing reaches the provider in either scenario, so a drill costs nothing.

Steps:
1. Fault: the api restarts with the scenario's settings.
2. Traffic: one new question every 10 s (new questions, so the answer cache cannot hide
   the outage).
3. Prometheus: the alert goes pending, then firing; Alertmanager sends it to alert-sink.
4. Diagnosis: the trace of an affected request, as the alert's `action` says to read it.
5. Fix: the api restarts with its normal settings; traffic stops; the alert resolves and
   the `resolved` notification arrives.

API keys come from .env and are never printed.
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
CLOSED_PORT = "http://127.0.0.1:9"  # nothing listens there inside the api container
FAULT_VARS = ("ANTHROPIC_BASE_URL", "FAULTS", "LLM_FAULTS")
SCENARIOS = {
    "provider": {
        "alert": "CourseDeckModelUnavailable", "out": Path("results/degradation"),
        "env": {"ANTHROPIC_BASE_URL": CLOSED_PORT}, "affected": 200,
        "list": ["--recent", "5"],  # degraded answers are not errors
        "metrics": {
            "search_only_ratio_5m": 'sum(rate(coursedeck_degraded_answers_total{mode='
                                    '"search_only"}[5m])) / sum(rate(coursedeck_answers_'
                                    'total{cached="false"}[5m]))',
            "error_ratio_5m": 'sum(rate(coursedeck_http_requests_total{route=~"/v1/.*",'
                              'outcome="error"}[5m])) / sum(rate('
                              'coursedeck_http_requests_total{route=~"/v1/.*"}[5m]))',
            "llm_errors_5m_by_kind": "sum by (kind) (increase(coursedeck_llm_errors_total"
                                     "[5m]))",
            "circuit_open": "max by (model) (coursedeck_llm_circuit_open)"}},
    "provider+search": {
        "alert": "CourseDeckHighErrorRate", "out": Path("results/observability"),
        "env": {"ANTHROPIC_BASE_URL": CLOSED_PORT, "FAULTS": "search_corpus:503"},
        "affected": 503, "list": ["--errors", "5"],
        "metrics": {
            "error_ratio_5m": 'sum(rate(coursedeck_http_requests_total{route=~"/v1/.*",'
                              'outcome="error"}[5m])) / sum(rate('
                              'coursedeck_http_requests_total{route=~"/v1/.*"}[5m]))',
            "llm_errors_5m": "sum(increase(coursedeck_llm_errors_total[5m]))",
            "failed_searches_5m": 'sum(increase(coursedeck_tool_calls_total{tool='
                                  '"search_corpus",outcome="error"}[5m]))',
            "status_500_5m": 'sum(increase(coursedeck_http_requests_total{status="500"}'
                             '[5m]))',
            "redis_up": "min(coursedeck_redis_up)"}},
}
ALERT = ""  # set by main() from the scenario


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"{datetime.now(UTC):%H:%M:%S} {msg}", flush=True)


def restart_api(fault: dict[str, str]) -> None:
    env = {k: v for k, v in os.environ.items() if k not in FAULT_VARS}
    env.update(fault)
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


def prom(query: str) -> str | dict | None:
    """One value, or {label values: value} for a query by labels."""
    r = httpx.get(f"{PROM}/api/v1/query", params={"query": query}, timeout=5).json()
    result = r["data"]["result"]
    if len(result) == 1 and not result[0]["metric"]:
        return result[0]["value"][1]
    return {",".join(x["metric"].values()): x["value"][1] for x in result} or None


def notifications(status: str) -> list[dict]:
    return [n for n in httpx.get(f"{SINK}/alerts", timeout=5).json()
            if n["status"] == status and any(a["labels"]["alertname"] == ALERT
                                             for a in n["alerts"])]


def exec_api(*args: str) -> str:
    return subprocess.run(["docker", "compose", "exec", "-T", "api", "python", "-m",
                           "coursedeck.api.trace", *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def main() -> None:
    global ALERT
    sys.stdout.reconfigure(encoding="utf-8")
    name = sys.argv[1] if len(sys.argv) > 1 else "provider"
    if name not in SCENARIOS:
        raise SystemExit(f"scenario: one of {', '.join(SCENARIOS)}")
    sc = SCENARIOS[name]
    ALERT, OUT = sc["alert"], sc["out"]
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

    log(f"1. fault ({name}): api restarted with {sc['env']}")
    restart_api(sc["env"])
    timeline["fault_injected"] = now()

    log("2. traffic: a new question every 10 s until the alert fires")
    firing, pending_seen, i, first_answer = None, None, 0, None
    deadline = time.monotonic() + 8 * 60
    while time.monotonic() < deadline:
        i += 1
        q = f"Drill {run_id}-{i}: how is course 12.010 graded?"
        t0 = time.perf_counter()
        r = httpx.post(f"{API}/v1/ask", headers=headers, json={"question": q}, timeout=120)
        body = r.json()
        requests.append({"at": now(), "status": r.status_code,
                         "seconds": round(time.perf_counter() - t0, 2),
                         "trace_id": r.headers.get("X-Trace-Id"),
                         "stop_reason": body.get("stop_reason"),
                         "degraded": body.get("degraded"),
                         "body": body if r.status_code != 200 else None})
        if i == 1:
            timeline["first_affected_request"] = requests[0]["at"]
            if name == "provider" and r.status_code == 200:
                first_answer = body  # what a user sees during the outage
        state = alert_state()
        if state and state["state"] == "pending" and not pending_seen:
            pending_seen = timeline["alert_pending"] = now()
            log(f"   alert pending (value {float(state['value']):.0%})")
        if state and state["state"] == "firing":
            firing = state
            timeline["alert_firing"] = now()
            log(f"   alert firing after {i} requests")
            break
        log(f"   request {i}: {r.status_code} {requests[-1]['stop_reason']} in "
            f"{requests[-1]['seconds']} s")
        time.sleep(10)
    if firing is None:
        raise SystemExit("the alert did not fire in 8 minutes")
    metrics_at_firing = {k: prom(v) for k, v in sc["metrics"].items()}

    log("3. waiting for the notification in alert-sink")
    for _ in range(60):
        if sent := notifications("firing"):
            timeline["notification_firing"] = now()
            break
        time.sleep(2)
    else:
        raise SystemExit("no notification in 2 minutes")

    log("4. diagnosis, as the alert's action says")
    trace_list = exec_api(*sc["list"])
    failed = next(x["trace_id"] for x in reversed(requests) if x["status"] == sc["affected"])
    trace_text = exec_api(failed)
    trace_api = httpx.get(f"{API}/v1/traces/{failed}", headers=headers, timeout=10)

    log("5. fix: api restarted with its normal settings; traffic stopped; waiting")
    restart_api({})
    timeline["fixed"] = now()
    for _ in range(15 * 6):
        if resolved := notifications("resolved"):
            timeline["notification_resolved"] = now()
            break
        time.sleep(10)
    else:
        raise SystemExit("no resolved notification in 15 minutes")

    OUT.mkdir(parents=True, exist_ok=True)
    record = {"scenario": name, "fault": sc["env"], "alert": ALERT, "timeline": timeline,
              "requests": requests, "first_answer": first_answer,
              "alert_at_firing": firing, "metrics_at_firing": metrics_at_firing,
              "notification_firing": sent[0], "notification_resolved": resolved[0],
              "trace_list": trace_list, "trace": trace_text,
              "trace_via_api_status": trace_api.status_code}
    (OUT / "drill.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n",
                                    encoding="utf-8", newline="\n")
    alert = sent[0]["alerts"][0]
    seen = [f"| {x['at'][11:19]} | {x['status']} | {x['stop_reason']} | {x['seconds']} |"
            for x in requests]
    lines = [f"# Alert drill: {ALERT}", "",
             f"Generated by `python scripts/alert_drill.py {name}`; raw data in drill.json.",
             f"Fault: the api restarted with `{sc['env']}`.", "",
             "## Timeline (UTC)", "", "| step | time |", "|---|---|",
             *[f"| {k.replace('_', ' ')} | {v} |" for k, v in timeline.items()], "",
             "## What the requests got", "", "| time | status | stop reason | seconds |",
             "|---|---|---|---|", *seen, ""]
    if record.get("first_answer"):
        lines += ["## What a user saw during the outage (the first answer)", "", "```",
                  record["first_answer"]["answer"], "```", "",
                  (f"`degraded`: `{json.dumps(record['first_answer']['degraded'])}`, "
                   f"citations: {record['first_answer']['citations']}"), ""]
    lines += ["## Metrics when it fired", "", "```json",
              json.dumps(metrics_at_firing, indent=1), "```", "",
              "## The notification (alert-sink)", "", "```",
              f"[FIRING] {ALERT} ({alert['labels']['severity']})",
              *[f"{k}: {alert['annotations'][k]}" for k in
                ("summary", "description", "action", "runbook_url")], "```", "",
              "## Following the action: the affected requests", "", "```",
              trace_list.rstrip(), "```", "", "## One affected request", "", "```",
              trace_text.rstrip(), "```", ""]
    (OUT / "drill.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    log(f"done: {OUT / 'drill.md'}")


if __name__ == "__main__":
    main()
