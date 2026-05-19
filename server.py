"""Day 16. Flask server for the IFRS 16 lease calculator.

Bound to 127.0.0.1:1016 by default.

Routes:
  GET  /                               renders index.html, sets CSRF cookie
  GET  /api/status                     env + samples + cost log
  GET  /api/samples                    list bundled samples
  GET  /api/samples/<sid>              fetch a sample's JSON
  POST /api/analyse                    {lease: {...}, skip_ai?} -> result
  POST /api/export                     write XLSX + 3 CSVs for a cached run
  GET  /api/runs                       cost-log entries
  GET  /api/runs/<id>                  re-open cached run
  GET  /api/charts/<run_id>/<name>     chart PNG
  GET  /api/download/<filename>        download from outputs/
  POST /api/shutdown                   debug only
  GET  /favicon.ico
"""
from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import re
import secrets
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cost_log import CostLog
from csv_writer import (
    write_maturity_csv,
    write_schedule_csv,
    write_year_impact_csv,
)
from excel_writer import write_workbook
from flask import Flask, abort, jsonify, make_response, render_template, request, send_file
from lease_schema import LeaseInputError
from pipeline import analyse
from run_cache import RunCache
from werkzeug.utils import safe_join, secure_filename

from shared.config import DEEPSEEK_API_KEY

HERE = Path(__file__).resolve().parent
SAMPLE_DIR = HERE / "sample_data"
OUTPUTS = HERE / "outputs"
CHART_OUTPUTS = OUTPUTS / "charts"
LOGS = HERE / "logs"

SAMPLES: dict[str, dict] = {
    "office": {
        "label": "London office lease, 10y, GBP 25k/quarter, 5% IBR. IDCs + incentives.",
    },
    "warehouse": {
        "label": "Industrial warehouse, 15y FRI, GBP 80k/quarter, 6% IBR.",
    },
    "van": {
        "label": "Commercial vehicle, 4y, GBP 450/month, 7% IBR. Asset useful life > term.",
    },
    "retail": {
        "label": "High street retail unit, 7y, GBP 18k/month paid IN ADVANCE (annuity due), 5.5% IBR.",
    },
}

CSRF_COOKIE_NAME = "csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"
MAX_REQUEST_BYTES = 256 * 1024

app = Flask(
    __name__,
    template_folder=str(HERE / "templates"),
    static_folder=str(HERE / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES

_analyse_lock = threading.Lock()
_cost_log = CostLog(OUTPUTS / "runs.jsonl")
_run_cache = RunCache(OUTPUTS / "runs")

LOGS.mkdir(parents=True, exist_ok=True)
_handler = logging.handlers.RotatingFileHandler(
    LOGS / "server.log", maxBytes=512_000, backupCount=3, encoding="utf-8",
)
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[_handler, logging.StreamHandler()])
log = logging.getLogger("day16.server")


def _env_key_ok() -> bool:
    return bool(DEEPSEEK_API_KEY) and not DEEPSEEK_API_KEY.startswith("sk-placeholder")


def _ensure_csrf_cookie(resp):
    if not request.cookies.get(CSRF_COOKIE_NAME):
        resp.set_cookie(
            CSRF_COOKIE_NAME, secrets.token_urlsafe(24),
            samesite="Strict", httponly=False, secure=False, max_age=24 * 3600,
        )
    return resp


def _csrf_check() -> bool:
    cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
    header = request.headers.get(CSRF_HEADER_NAME, "")
    return bool(cookie) and secrets.compare_digest(cookie, header)


def _samples_for_template():
    out = []
    for sid, meta in SAMPLES.items():
        if (SAMPLE_DIR / f"sample_{sid}.json").exists():
            out.append({"id": sid, "label": meta["label"]})
    return out


def _scrub_error(exc: Exception) -> str:
    raw = f"{type(exc).__name__}: {exc}".replace("\\", "/")
    raw = re.sub(r"sk-[a-zA-Z0-9_\-]{8,}", "sk-[redacted]", raw)
    raw = re.sub(r"[A-Za-z]:/[^\s]+", "[path]", raw)
    return raw[:300]


def _safe_run_id(rid: str) -> bool:
    return bool(rid) and len(rid) <= 64 and rid.replace("-", "").replace("_", "").isalnum()


@app.route("/")
def index():
    resp = make_response(render_template(
        "index.html",
        env_key_ok=_env_key_ok(),
        samples=_samples_for_template(),
    ))
    return _ensure_csrf_cookie(resp)


@app.route("/api/status")
def api_status():
    s = _cost_log.summary()
    return jsonify(
        env_key_ok=_env_key_ok(),
        samples=_samples_for_template(),
        cost_log={
            "runs": s.runs, "cost_usd_total": s.cost_usd_total,
            "last_run_at": s.last_run_at,
            "cost_usd_30d": s.cost_usd_30d, "runs_30d": s.runs_30d,
        },
    )


@app.route("/api/samples")
def api_samples_list():
    return jsonify(samples=_samples_for_template())


@app.route("/api/samples/<sid>")
def api_sample(sid: str):
    sid = (sid or "").strip().lower()
    if sid not in SAMPLES:
        return jsonify(error=f"Unknown sample: {sid}"), 404
    p = SAMPLE_DIR / f"sample_{sid}.json"
    if not p.is_file():
        return jsonify(error=f"Sample missing: {p.name}"), 404
    try:
        body = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return jsonify(error=f"Sample invalid: {e}"), 500
    return jsonify(body)


@app.route("/api/analyse", methods=["POST"])
def api_analyse():
    if not _csrf_check():
        return jsonify(error="CSRF token missing or invalid."), 403
    if not _analyse_lock.acquire(blocking=False):
        return jsonify(error="Another analysis is already running."), 429
    try:
        if not request.is_json:
            return jsonify(error="Send JSON: {lease: {...}, skip_ai?}."), 400
        body = request.get_json(silent=True) or {}
        skip_ai = bool(body.get("skip_ai") or False)
        lease_payload = body.get("lease") or body
        if not isinstance(lease_payload, dict) or not lease_payload:
            return jsonify(error="lease payload missing or not a dict"), 400

        try:
            result = analyse(lease_payload, skip_ai=skip_ai)
        except LeaseInputError as e:
            return jsonify(error=str(e)), 422
        except Exception as e:
            log.exception("analyse failed")
            return jsonify(error=f"Internal error: {_scrub_error(e)}"), 500

        payload = result.to_dict()
        try:
            _run_cache.save(result.run_id, payload)
        except Exception:
            log.exception("run cache save failed")

        try:
            h = payload.get("headline", {})
            _cost_log.append(
                lease_id=h.get("lease_id"),
                name=h.get("name"),
                currency=h.get("currency"),
                term_months=h.get("term_months"),
                liability=h.get("liability_at_commencement"),
                rou=h.get("rou_asset_at_commencement"),
                cost_usd=float(payload.get("explainer", {}).get("cost_usd", 0) or 0),
                model=payload.get("explainer", {}).get("model", ""),
                elapsed_ms=result.elapsed_ms,
                skipped_ai=skip_ai,
            )
        except Exception:
            log.exception("cost log append failed")

        return jsonify(payload)
    finally:
        try:
            _analyse_lock.release()
        except RuntimeError:
            pass


@app.route("/api/export", methods=["POST"])
def api_export():
    if not _csrf_check():
        return jsonify(error="CSRF token missing or invalid."), 403
    rid = (request.form.get("run_id") or "").strip()
    if not _safe_run_id(rid):
        return jsonify(error="Invalid run id."), 400
    payload = _run_cache.get(rid)
    if payload is None:
        return jsonify(error="Run not cached."), 404
    chart_paths = {}
    for name in ("balances", "impact", "cumulative", "maturity"):
        p = CHART_OUTPUTS / rid / f"{name}.png"
        if p.is_file():
            chart_paths[name] = p
    try:
        xlsx = write_workbook(payload, OUTPUTS, chart_paths=chart_paths)
        sched_csv = write_schedule_csv(payload, OUTPUTS)
        year_csv = write_year_impact_csv(payload, OUTPUTS)
        maturity_csv = write_maturity_csv(payload, OUTPUTS)
    except Exception as e:
        log.exception("export failed")
        return jsonify(error=f"Export failed: {_scrub_error(e)}"), 500
    return jsonify(
        xlsx=xlsx.name,
        schedule_csv=sched_csv.name,
        year_csv=year_csv.name,
        maturity_csv=maturity_csv.name,
    )


@app.route("/api/runs")
def api_runs_list():
    entries = _cost_log.entries(limit=200)
    out = []
    for e in entries:
        eid = e.get("id")
        cached = bool(eid) and (_run_cache.root / f"{eid}.json").is_file()
        out.append({**e, "cached": cached})
    return jsonify(entries=out)


@app.route("/api/runs/<run_id>")
def api_run_get(run_id: str):
    if not _safe_run_id(run_id):
        return jsonify(error="Invalid run id."), 400
    payload = _run_cache.get(run_id)
    if payload is None:
        return jsonify(error="Run not cached."), 404
    return jsonify(payload)


@app.route("/api/charts/<run_id>/<name>")
def api_chart(run_id: str, name: str):
    if not _safe_run_id(run_id):
        abort(400)
    if name not in {"balances.png", "impact.png", "cumulative.png", "maturity.png"}:
        abort(400)
    safe = safe_join(str(CHART_OUTPUTS), run_id, name)
    if not safe or not Path(safe).is_file():
        abort(404)
    return send_file(safe, mimetype="image/png")


@app.route("/api/download/<filename>")
def api_download(filename: str):
    safe = safe_join(str(OUTPUTS), secure_filename(filename))
    if not safe or not Path(safe).is_file():
        abort(404)
    return send_file(safe, as_attachment=True)


@app.errorhandler(413)
def too_large(_e):
    return jsonify(error=f"Request exceeds {MAX_REQUEST_BYTES // 1024} KB cap."), 413


@app.route("/api/shutdown", methods=["POST"])
def api_shutdown():
    if not (app.debug or os.getenv("DAY16_ALLOW_SHUTDOWN") == "1"):
        return jsonify(error="Shutdown is disabled."), 403
    func = request.environ.get("werkzeug.server.shutdown")
    if func is None:
        os._exit(0)
    func()
    return jsonify(stopped=True)


@app.route("/favicon.ico")
def favicon():
    p = HERE / "static" / "favicon.svg"
    if p.is_file():
        return send_file(p)
    return ("", 204)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.getenv("DAY16_PORT", "1016")))
    p.add_argument("--debug", action="store_true")
    args = p.parse_args(argv)
    log.info("Day 16 IFRS 16 calculator starting on http://%s:%s", args.host, args.port)
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
