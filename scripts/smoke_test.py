"""End-to-end check against a running stack: upload, build a dashboard, calculate it, export a report.

    python scripts/smoke_test.py --url http://localhost --password <admin password>

It creates data, so run it against a test installation. Needs httpx.
"""
import argparse
import sys
import time
import uuid

import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    api = httpx.Client(base_url=args.url.rstrip("/") + "/api/v1", timeout=120)

    def call(method: str, path: str, **kwargs):
        response = api.request(method, path, **kwargs)
        if response.status_code >= 400:
            sys.exit(f"FAIL {method} {path}: {response.status_code} {response.text[:300]}")
        return response

    token = call("POST", "/auth/login", json={"username": args.username, "password": args.password}).json()["access_token"]
    api.headers["Authorization"] = f"Bearer {token}"

    tag = uuid.uuid4().hex[:6]
    rows = "".join(f"A{i},{'North' if i % 2 else 'South'},{i * 100}\n" for i in range(1, 61))
    uploaded = call(
        "POST", "/datasets/upload", data={"dataset_name": f"smoke {tag}"},
        files={"file": ("smoke.csv", ("account_no,zone,closing_balance\n" + rows).encode(), "text/csv")},
    ).json()
    report_id = uploaded[0]["report_id"]

    dashboard = call("POST", "/dashboards/auto", json={"report_id": report_id, "name": f"smoke {tag}"}).json()["id"]
    data = call("POST", f"/dashboards/{dashboard}/execute", json={}).json()["widget_data"]
    errors = [w["error"] for w in data.values() if w["error"]]
    totals = [w["kpi_value"] for w in data.values() if w["kpi_value"] is not None]
    if errors or 183000 not in totals:
        sys.exit(f"FAIL dashboard: errors={errors[:3]} totals={totals}")

    execution = call("POST", "/executions", json={"report_id": report_id, "output_format": "EXCEL"}).json()["id"]
    for _ in range(60):  # exercises the queue and the worker
        state = next(e for e in call("GET", "/executions").json() if e["id"] == execution)
        if state["status"] in ("COMPLETED", "FAILED"):
            break
        time.sleep(2)
    if state["status"] != "COMPLETED":
        sys.exit(f"FAIL export: {state['status']} {state.get('error_message')}")
    size = len(call("GET", f"/executions/{execution}/download").content)
    print(f"PASS login, upload, dashboard ({len(data)} visuals), export ({size} bytes)")


if __name__ == "__main__":
    main()
