"""Day 12. Persistent cost log (JSONL append store)."""
from __future__ import annotations

import datetime as dt
import json
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

DEFAULT_LOG_PATH = Path(__file__).resolve().parent / "outputs" / "runs.jsonl"


@dataclass
class CostSummary:
    runs: int
    cost_usd_total: float
    last_run_at: str | None
    cost_usd_30d: float
    runs_30d: int


class CostLog:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_LOG_PATH
        self._lock = threading.Lock()

    def append(
        self, *,
        portfolio_name: str, currency: str,
        n_paths: int, horizon_years: float,
        crisis_mode: bool,
        expected_return: float, var_95: float,
        cost_usd: float, model: str, elapsed_ms: int, skipped_ai: bool,
    ) -> dict:
        entry = {
            "id": uuid.uuid4().hex[:12],
            "ts": dt.datetime.now(dt.UTC).replace(microsecond=0, tzinfo=None).isoformat() + "Z",
            "portfolio_name": portfolio_name,
            "currency": currency,
            "n_paths": int(n_paths),
            "horizon_years": float(horizon_years),
            "crisis_mode": bool(crisis_mode),
            "expected_return": round(float(expected_return), 6),
            "var_95": round(float(var_95), 2),
            "cost_usd": round(float(cost_usd or 0), 6),
            "model": model or "",
            "elapsed_ms": int(elapsed_ms or 0),
            "skipped_ai": bool(skipped_ai),
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def entries(self, limit: int = 500) -> list[dict]:
        if not self.path.exists():
            return []
        out: list[dict] = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except OSError:
            return []
        return list(reversed(out[-limit:]))

    def summary(self) -> CostSummary:
        items = self.entries(limit=10000)
        if not items:
            return CostSummary(runs=0, cost_usd_total=0.0, last_run_at=None,
                               cost_usd_30d=0.0, runs_30d=0)
        cost_total = sum(i.get("cost_usd", 0) or 0 for i in items)
        last_at = items[0].get("ts")
        cutoff = (
            dt.datetime.now(dt.UTC).replace(microsecond=0, tzinfo=None)
            - dt.timedelta(days=30)
        ).isoformat() + "Z"
        recent = [i for i in items if (i.get("ts") or "") >= cutoff]
        cost_30d = sum(i.get("cost_usd", 0) or 0 for i in recent)
        return CostSummary(
            runs=len(items),
            cost_usd_total=round(cost_total, 6),
            last_run_at=last_at,
            cost_usd_30d=round(cost_30d, 6),
            runs_30d=len(recent),
        )
