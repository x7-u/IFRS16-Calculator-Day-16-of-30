"""Day 16. CLI for the IFRS 16 lease calculator."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from csv_writer import (
    write_maturity_csv,
    write_schedule_csv,
    write_year_impact_csv,
)
from excel_writer import write_workbook
from pipeline import analyse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("day16.main")

HERE = Path(__file__).resolve().parent
SAMPLE_DIR = HERE / "sample_data"
OUTPUTS = HERE / "outputs"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Day 16 IFRS 16 lease calculator CLI.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--sample", help="bundled sample id (office / warehouse / van / retail)")
    src.add_argument("--file", help="path to a lease JSON file")
    p.add_argument("--skip-ai", action="store_true",
                   help="deterministic fallback only (no DeepSeek call)")
    p.add_argument("--no-charts", action="store_true",
                   help="skip chart rendering")
    p.add_argument("--export", action="store_true",
                   help="write workbook + 3 CSVs to outputs/")
    p.add_argument("--json-out", help="dump to_dict() to this path")
    args = p.parse_args(argv)

    if args.sample:
        sf = SAMPLE_DIR / f"sample_{args.sample}.json"
        if not sf.is_file():
            p.error(f"sample not found: {sf.name}")
        payload = json.loads(sf.read_text(encoding="utf-8"))
    else:
        f = Path(args.file)
        if not f.is_file():
            p.error(f"file not found: {f}")
        payload = json.loads(f.read_text(encoding="utf-8"))

    res = analyse(payload, skip_ai=args.skip_ai,
                  render_charts=not args.no_charts)
    d = res.to_dict()
    h = d["headline"]
    ccy = h["currency"]

    print()
    print(f"  Run id:          {d['run_id']}")
    print(f"  Lease:           {h['name']}")
    print(f"  Term:            {h['term_months']} months, "
          f"{h['payment']:,.2f} {ccy} {h['payment_frequency']}")
    print(f"  IBR:             {h['incremental_borrowing_rate'] * 100:.3f}%")
    print(f"  Liability @ t0:  {ccy} {h['liability_at_commencement']:>14,.2f}")
    print(f"  ROU asset @ t0:  {ccy} {h['rou_asset_at_commencement']:>14,.2f}")
    print(f"  Total payments:  {ccy} {h['total_payments']:>14,.2f}")
    print(f"  Total interest:  {ccy} {h['total_interest']:>14,.2f}")
    print(f"  Total deprec.:   {ccy} {h['total_depreciation']:>14,.2f}")
    print(f"  Total P&L:       {ccy} {h['total_pl_impact']:>14,.2f}")
    print(f"  Year-1 P&L:      {ccy} {h['year_1_pl_impact']:>14,.2f}")
    print(f"  Years computed:  {len(d['years'])}")
    print(f"  AI source:       {d['explainer'].get('source')}")
    if d.get("charts"):
        print(f"  Charts:          {list(d['charts'].keys())}")

    if args.export:
        xlsx = write_workbook(d, OUTPUTS, chart_paths=res.chart_paths)
        s_csv = write_schedule_csv(d, OUTPUTS)
        y_csv = write_year_impact_csv(d, OUTPUTS)
        m_csv = write_maturity_csv(d, OUTPUTS)
        print()
        print(f"  Wrote: {xlsx.name}")
        print(f"         {s_csv.name}")
        print(f"         {y_csv.name}")
        print(f"         {m_csv.name}")

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(d, indent=2, default=str), encoding="utf-8",
        )
        print(f"  Wrote: {args.json_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
