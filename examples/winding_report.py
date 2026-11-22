"""WP08 review artifact: winding-factor table, layout diagrams and wire selection.

    python examples/winding_report.py  [output folder]

Writes ``winding_report.md`` (tables) and ``winding_layout.png`` (slot layout and
tooth turns of both reference motors).
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

from fluxpathsim.model import MotorDesign, derived, machine_sector
from fluxpathsim.winding import PHASES, build_layout

ROOT = Path(__file__).resolve().parents[1]
PHASE_COLORS = ("#2a78d6", "#eb6834", "#1baf7a")     # dataviz categorical slots 1-3 (valid all-pairs)
COMBOS = [(9, 6, 2, 1), (12, 8, 2, 1), (12, 10, 2, 1), (12, 14, 2, 1), (9, 8, 2, 1), (9, 10, 2, 1),
          (18, 16, 2, 1), (12, 10, 1, 1), (24, 4, 2, 5), (48, 8, 2, 5), (36, 4, 2, 7), (48, 8, 1, 6),
          (36, 6, 1, 6), (12, 4, 2, 3)]


def table_md() -> str:
    rows = ["| Q | 2p | q | layers | pitch | kw1 | kp1 | kd1 | repeats every | boundary |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for Q, P, L, y in COMBOS:
        lay = build_layout(Q, P, L, y)
        s, anti = lay.period()
        rows.append(f"| {Q} | {P} | {lay.q} | {L} | {y} | {lay.winding_factor():.4f} | {lay.pitch_factor():.4f} | "
                    f"{lay.distribution_factor():.4f} | {s} slots | {'anti-periodic' if anti else 'periodic'} |")
    return "\n".join(rows)


def ref_md(d: MotorDesign) -> str:
    der = derived(d)
    r = der.winding
    w = r.wire
    lines = [f"### {d.name}", "",
             "| Item | Value |", "|---|---|",
             f"| Layout | {r.layout.layers} layer(s), {r.layout.arrangement}, pitch {r.layout.pitch}, "
             f"{r.layout.coils_per_phase} coils/phase x {r.turns_per_coil} turns |",
             f"| kw1 (kp x kd) | {r.kw1:.4f} ({r.kp1:.4f} x {r.kd1:.4f}) |",
             f"| Conductors per slot | {r.conductors_per_slot} |",
             f"| Target Cu area per conductor (kfill {d.winding.kfill:.2f}) | {r.target_area_mm2:.3f} mm2 |",
             f"| Wire | {w.label} heavy build: bare {w.d_bare_mm:.3f} mm, insulated {w.d_insulated_mm:.3f} mm |",
             f"| Cu area per conductor | {w.area_cu_mm2:.3f} mm2 |",
             f"| Achieved fill (Cu / winding area) | {r.fill_achieved:.3f} (insulated {r.fill_gross:.3f}) |",
             f"| Current density at Imax {d.operating.Imax_A:g} A pk | {r.J_rms_A_mm2:.1f} A/mm2 rms |",
             f"| End turn per end / mean turn | {r.l_end_mm:.1f} / {r.mlt_mm:.1f} mm |",
             f"| Rs at {d.materials.Tw_C:g} degC | {r.Rs_ohm * 1e3:.2f} mOhm |",
             f"| End-winding leakage | {r.L_end_H * 1e6:.1f} uH |", ""]
    return "\n".join(lines)


def draw_layout(ax_slots, ax_teeth, d: MotorDesign):
    der = derived(d)
    r, lay = der.winding, der.winding.layout
    sec = machine_sector(lay.Q, lay.poles)
    n = min(lay.Q, max(sec.slots * (2 if sec.antiperiodic else 1), 12))
    P = lay.positions
    for k in range(n):
        for pos in range(P):
            m = [i for i in range(3) if lay.C[i, k, pos]]
            if not m:
                continue
            m = m[0]
            s = lay.C[m, k, pos]
            x, y, w, h = (k + pos / P, 0, 1 / P, 1) if lay.arrangement == "side" else (k, (P - 1 - pos) / P, 1, 1 / P)
            ax_slots.add_patch(Rectangle((x + 0.04, y + 0.04), w - 0.08, h - 0.08, fc=PHASE_COLORS[m],
                                         ec="#52514e", lw=0.6, hatch=None if s > 0 else "////"))
            ax_slots.text(x + w / 2, y + h / 2, f"{'+' if s > 0 else '-'}{PHASES[m]}", ha="center", va="center",
                          fontsize=8, color="white", weight="bold")
    for k in range(1, n):
        ax_slots.axvline(k, color="#52514e", lw=1.2)                      # slot boundaries
    ax_slots.set_xlim(0, n)
    ax_slots.set_ylim(0, 1)
    ax_slots.set_xticks(np.arange(n) + 0.5, [str(k) for k in range(n)], fontsize=7)
    ax_slots.set_yticks([])
    ax_slots.set_xlabel("slot")
    ax_slots.set_title(f"{d.name}: slot layout ({lay.layers} layer, {lay.arrangement}; hatched = return side; "
                       f"first {n} of {lay.Q} slots)", fontsize=9)
    N = r.tooth_turns
    x = np.arange(n)
    for m in range(3):
        ax_teeth.bar(x + (m - 1) * 0.27, N[m, :n], 0.25, color=PHASE_COLORS[m], label=f"phase {PHASES[m]}")
    ax_teeth.axhline(0, color="#52514e", lw=0.6)
    ax_teeth.set_xticks(x, [str(k) for k in x], fontsize=7)
    ax_teeth.set_xlabel("tooth (between slots k-1 and k)")
    ax_teeth.set_ylabel("turns linking tooth")
    ax_teeth.grid(axis="y", color="#e6e4df", lw=0.6)
    ax_teeth.set_axisbelow(True)
    ax_teeth.legend(fontsize=8, frameon=False, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    ax_teeth.set_title("Effective series turns of each phase linking each tooth (MEC drive / flux linkage)",
                       fontsize=9)


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    designs = [MotorDesign.load(ROOT / "benchmarks" / f) for f in ("ref_i_oilpump.ipm.json", "ref_v_prius2004.ipm.json")]
    md = ["# WP08 winding report", "", "## Winding factors (star of slots)", "", table_md(), "",
          "## Reference motors", ""] + [ref_md(d) for d in designs]
    (out / "winding_report.md").write_text("\n".join(md), encoding="utf-8")
    fig, axs = plt.subplots(4, 1, figsize=(12, 11), gridspec_kw=dict(height_ratios=[1, 2, 1, 2]))
    for i, d in enumerate(designs):
        draw_layout(axs[2 * i], axs[2 * i + 1], d)
    fig.tight_layout()
    fig.savefig(out / "winding_layout.png", dpi=130)
    print("wrote", out / "winding_report.md", "and", out / "winding_layout.png")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs")
