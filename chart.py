"""Day 16. Charts for the IFRS 16 lease calculator.

Four PNGs per run:
  1. balances.png    Lease liability + ROU asset over time (two-line)
  2. impact.png      Interest vs depreciation per year (paired bars)
                      with the old-IAS-17 straight-line equivalent as a
                      reference line, to show the front-loading effect.
  3. cumulative.png  Cumulative IFRS 16 P&L vs straight-line equivalent
                      over the term.
  4. maturity.png    Undiscounted lease payments by IFRS 16 maturity band.

Dark cocoa library palette: deep cocoa ground, warm cream text, dusty
teal + brass + terracotta + olive data series. Matches the CSS theme.
"""
from __future__ import annotations

import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

log = logging.getLogger(__name__)

# Dark cocoa library palette -- muted, tightly-banded browns (matches CSS)
PAPER  = "#221912"     # deep muted cocoa page
INK    = "#F0E4D0"     # warm cream text
GREY   = "#A89175"     # muted khaki
NAVY   = "#6B95A4"     # dusty teal -- liability (cool complement to brown)
CRIMSON = "#B5573C"    # terracotta -- interest
SAGE   = "#9DAA72"     # dusty olive -- depreciation
RULE_RED = "#C76A45"   # bright terracotta -- accounting stamps
GOLD   = "#C2962A"     # muted brass -- emphasis / IFRS refs

plt.rcParams.update({
    "font.family": "DejaVu Serif",
    "font.size": 11,
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.labelsize": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": INK,
    "axes.linewidth": 1.0,
    "axes.facecolor": PAPER,
    "figure.facecolor": PAPER,
    "savefig.facecolor": PAPER,
    "xtick.color": INK,
    "ytick.color": INK,
    "axes.labelcolor": INK,
    "axes.titlecolor": INK,
    "grid.color": "#3A2A1E",
    "grid.linewidth": 0.6,
    "text.color": INK,
})


def render_balances(*, years: list[dict], out_path: Path, currency: str = "GBP") -> None:
    """Lease liability + ROU asset over time as two lines, year by year."""
    if not years:
        _empty(out_path, "no data")
        return

    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=140)
    xs = [y["fiscal_year"] for y in years]
    liab = [y["closing_liability"] for y in years]
    rou = [y["rou_net_year_end"] for y in years]

    ax.plot(xs, liab, color=NAVY, linewidth=2.4, marker="o",
            markersize=5, label="Lease liability (closing)")
    ax.plot(xs, rou, color=SAGE, linewidth=2.4, marker="s",
            markersize=5, label="Right-of-use asset (net)")

    ax.set_xlabel("Fiscal year")
    ax.set_ylabel(f"Amount ({currency})")
    ax.set_title("Schedule I: balance-sheet items over the lease term")
    ax.grid(axis="y", linestyle="--", linewidth=0.6)
    ax.legend(loc="upper right", frameon=False)
    ax.set_xticks(xs)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def render_impact(*, years: list[dict], total_payments: float, term_years: float,
                  out_path: Path, currency: str = "GBP") -> None:
    """Interest vs depreciation per year with the IAS 17 straight-line
    equivalent as a reference line."""
    if not years:
        _empty(out_path, "no data")
        return

    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=140)
    xs = np.arange(len(years))
    interest = [y["interest"] for y in years]
    depreciation = [y["depreciation"] for y in years]
    pl = [y["pl_impact"] for y in years]

    width = 0.4
    ax.bar(xs - width / 2, interest, width, color=CRIMSON,
           edgecolor=INK, linewidth=0.8, label="Interest expense")
    ax.bar(xs + width / 2, depreciation, width, color=SAGE,
           edgecolor=INK, linewidth=0.8, label="Depreciation")

    # IAS 17 straight-line equivalent (flat rental expense)
    straight_line = (total_payments / term_years) if term_years > 0 else 0.0
    ax.axhline(straight_line, color=NAVY, linestyle="--", linewidth=1.2,
               label=f"IAS 17 straight-line ({currency} {straight_line:,.0f}/y)")

    # Annotate total P&L on top
    for x, t in zip(xs, pl):
        ax.text(x, t + max(pl) * 0.02, f"{t:,.0f}",
                ha="center", va="bottom", fontsize=8, color=INK)

    ax.set_xticks(xs)
    ax.set_xticklabels([str(y["fiscal_year"]) for y in years])
    ax.set_xlabel("Fiscal year")
    ax.set_ylabel(f"Amount ({currency})")
    ax.set_title("Schedule II: interest + depreciation per year (front-loaded)")
    ax.grid(axis="y", linestyle="--", linewidth=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def render_cumulative(*, years: list[dict], total_payments: float, term_years: float,
                      out_path: Path, currency: str = "GBP") -> None:
    """Cumulative IFRS 16 P&L vs cumulative straight-line equivalent."""
    if not years:
        _empty(out_path, "no data")
        return

    fig, ax = plt.subplots(figsize=(9, 4.0), dpi=140)
    xs = [y["fiscal_year"] for y in years]
    cum_ifrs = []
    running = 0.0
    for y in years:
        running += y["pl_impact"]
        cum_ifrs.append(running)

    straight_line = (total_payments / term_years) if term_years > 0 else 0.0
    cum_sl = [(i + 1) * straight_line for i in range(len(years))]

    ax.plot(xs, cum_ifrs, color=NAVY, linewidth=2.6, marker="o",
            markersize=5, label="Cumulative IFRS 16 P&L")
    ax.plot(xs, cum_sl, color=GREY, linewidth=1.6, linestyle="--",
            marker="s", markersize=4, label="Cumulative IAS 17 (straight-line)")

    ax.set_xlabel("Fiscal year")
    ax.set_ylabel(f"Cumulative cost ({currency})")
    ax.set_title("Schedule III: cumulative cost (IFRS 16 vs IAS 17)")
    ax.grid(linestyle="--", linewidth=0.6)
    ax.legend(loc="lower right", frameon=False)
    ax.set_xticks(xs)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def render_maturity(*, bands: list[dict], out_path: Path, currency: str = "GBP") -> None:
    """Undiscounted maturity analysis by year band (IFRS 16 para 58)."""
    if not bands:
        _empty(out_path, "no data")
        return

    fig, ax = plt.subplots(figsize=(9, 3.8), dpi=140)
    labels = [b["label"].replace("_", " ") for b in bands]
    amounts = [b["amount"] for b in bands]

    ys = np.arange(len(labels))
    ax.barh(ys, amounts, color=NAVY, edgecolor=INK, linewidth=0.9)
    ax.set_yticks(ys)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel(f"Undiscounted payments ({currency})")
    ax.set_title("Schedule IV: maturity analysis of lease payments (IFRS 16.58)")
    ax.grid(axis="x", linestyle="--", linewidth=0.6)

    for y, v in zip(ys, amounts):
        if v > 0:
            ax.text(v + max(amounts) * 0.01, y, f"{v:,.0f}",
                    va="center", fontsize=10, color=INK)

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def _empty(out_path: Path, msg: str) -> None:
    fig, ax = plt.subplots(figsize=(9, 3), dpi=140)
    ax.text(0.5, 0.5, msg, ha="center", va="center", color=GREY, fontsize=14)
    ax.set_axis_off()
    fig.savefig(out_path)
    plt.close(fig)
