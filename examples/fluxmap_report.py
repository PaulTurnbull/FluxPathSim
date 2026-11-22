"""WP15 review artifact: flux maps of both reference designs (D54).

Writes docs/fluxmap_report.md, docs/fluxmap_ref_v.png, docs/fluxmap_ref_i.png.
Run from the code folder:  python examples/fluxmap_report.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import fluxmap as fmap                     # noqa: E402
from fluxpathsim.fluxmap import FluxMapSettings              # noqa: E402
from fluxpathsim.mec import builder, machine                 # noqa: E402
from fluxpathsim.model import MotorDesign                    # noqa: E402

DOCS = ROOT / "docs"
S15 = FluxMapSettings(n_id=15, n_iq=15, n_theta=3)   # WP15 report at the spec Rev 1 size (default now 21 x 21 x 5, D58)
DESIGNS = [("ref_v", "ref_v_prius2004.ipm.json"), ("ref_i", "ref_i_oilpump.ipm.json")]

# reference palette (dataviz skill): blue sequential ramp for an ordered parameter, categorical blue / orange
SEQ = ["#86b6ef", "#3987e5", "#256abf", "#104281"]
CAT = {"slot_pitch": "#2a78d6", "ripple_period": "#eb6834"}
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"


def avg(sp, rp, positions, pts, tol=1e-11):
    out = []
    for i_d, i_q in pts:
        ld = lq = 0.0
        for th in positions:
            fl = builder.flux_linkage(sp, rp, float(th), i_d, i_q, tol=tol)
            ld += fl.lambda_d
            lq += fl.lambda_q
        out.append((ld / len(positions), lq / len(positions)))
    return np.array(out)


def study(d):
    sp, rp = machine.machine_parts(d)
    I = d.operating.Imax_A
    pts = [(-0.3 * I, 0.6 * I), (-0.7 * I, 0.7 * I), (0.0, I)]
    period = 2 * math.pi / sp.p
    full = avg(sp, rp, sp.phi_A + (np.arange(192) + 0.5 - 96) * period / 192, pts)
    Ns = [1, 2, 3, 4, 5, 6, 8, 12, 24]
    conv = {}
    for span in ("slot_pitch", "ripple_period"):
        ref = avg(sp, rp, fmap.averaging_positions(sp, 96, span), pts)
        errs = []
        for n in Ns:
            a = avg(sp, rp, fmap.averaging_positions(sp, n, span), pts)
            errs.append(float(np.max(np.abs(a - ref) / np.abs(ref).max(axis=1, keepdims=True))))
        n3 = avg(sp, rp, fmap.averaging_positions(sp, 3, span), pts)
        conv[span] = {"err": errs, "ref": ref, "n3": n3}
    torque = lambda arr: [1.5 * sp.p * (arr[k, 0] * b - arr[k, 1] * a) for k, (a, b) in enumerate(pts)]
    return sp, rp, pts, Ns, full, conv, torque


def mtpa(fm, I):
    g = np.linspace(math.pi / 2, math.pi, 721)
    i_d, i_q = I * np.cos(g), I * np.sin(g)
    ld, lq = fm.lambda_dq(i_d, i_q)
    return float(np.max(1.5 * fm.p * (ld * i_q - lq * i_d)))


def cell_check(fm, sp, rp):
    """Bicubic error at cell centres vs direct solves, relative to max |lambda|."""
    scale = max(np.abs(fm.lambda_d).max(), np.abs(fm.lambda_q).max())
    worst = 0.0
    for a, b in [(1, 16), (3, 20), (6, 24), (9, 18), (11, 26), (12, 15), (13, 21)]:
        i_d = 0.5 * (fm.id_A[a] + fm.id_A[a + 1])
        i_q = 0.5 * (fm.iq_A[b] + fm.iq_A[b + 1])
        ref = avg(sp, rp, fm.positions, [(i_d, i_q)], tol=1e-10)[0]
        got = fm.lambda_dq(i_d, i_q)
        worst = max(worst, abs(got[0] - ref[0]) / scale, abs(got[1] - ref[1]) / scale)
    return worst


def style(ax, title):
    ax.set_facecolor(SURF)
    ax.set_title(title, color=INK, fontsize=10, loc="left")
    ax.grid(True, color=GRID, lw=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=8)
    ax.xaxis.label.set_color(INK2)
    ax.yaxis.label.set_color(INK2)


def plot(tag, d, fm, Ns, conv):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    I = d.operating.Imax_A
    fig, axs = plt.subplots(2, 2, figsize=(11, 8.2), facecolor=SURF)
    fig.suptitle(f"{d.name} - flux maps (15 x 15 x 3, saturable MEC, ripple-period averaging)",
                 color=INK, fontsize=11, x=0.01, ha="left")
    idf = np.linspace(fm.id_A[0], 0, 121)
    iqf = np.linspace(0, fm.iq_A[-1], 121)

    ax = axs[0, 0]
    style(ax, "lambda_d vs id at fixed iq (cross-saturation)")
    for c, f in zip(SEQ, (0.0, 0.4, 0.8, 1.2)):
        ld, _ = fm.lambda_dq(idf, f * I)
        ax.plot(idf, 1e3 * ld, color=c, lw=2)
        ax.text(idf[0], 1e3 * ld[0], f" iq = {f:.1f} Imax", color=INK2, fontsize=8, va="center", ha="right")
    ax.set_xlabel("id (A)")
    ax.set_ylabel("lambda_d (mWb)")
    ax.set_xlim(idf[0] - 0.25 * (idf[-1] - idf[0]), 0)

    ax = axs[0, 1]
    style(ax, "lambda_q vs iq at fixed id (q-axis saturation)")
    for c, f in zip(SEQ, (0.0, -0.4, -0.8, -1.2)):
        _, lq = fm.lambda_dq(f * I, iqf)
        ax.plot(iqf, 1e3 * lq, color=c, lw=2, label=f"id = {f:.1f} Imax")
    ax.set_xlabel("iq (A)")
    ax.set_ylabel("lambda_q (mWb)")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="lower right")

    ax = axs[1, 0]
    style(ax, "Torque (N m); dots = computed grid nodes")
    Id, Iq = np.meshgrid(idf, iqf, indexing="ij")
    ld, lq = fm.lambda_dq(Id, Iq)
    T = 1.5 * fm.p * (ld * Iq - lq * Id)
    cs = ax.contour(Id, Iq, T, levels=8, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("b", SEQ),
                    linewidths=1.5)
    ax.clabel(cs, fontsize=7, fmt="%.3g", colors=INK2)
    th = np.linspace(math.pi / 2, math.pi, 60)
    ax.plot(I * np.cos(th), I * np.sin(th), color=INK2, lw=1, ls="--")
    ax.text(-0.72 * I, 0.72 * I, " Imax", color=INK2, fontsize=8)
    gi, gq = np.meshgrid(fm.id_A, fm.iq_A[fm.iq_A >= 0], indexing="ij")
    ax.plot(gi, gq, ".", color=INK2, ms=2)
    ax.set_xlabel("id (A)")
    ax.set_ylabel("iq (A)")
    ax.set_aspect("equal")

    ax = axs[1, 1]
    style(ax, "Averaging error vs N_theta (vs 96 positions)")
    for span, lab in (("slot_pitch", "one slot pitch (spec)"), ("ripple_period", "dq ripple period (D54)")):
        e = np.maximum(np.array(conv[span]["err"]) * 100, 1e-4)
        ax.semilogy(Ns, e, "-o", color=CAT[span], lw=2, ms=6, label=lab)
    if np.allclose(conv["slot_pitch"]["err"], conv["ripple_period"]["err"]):
        ax.text(0.98, 0.80, "spans identical here\n(ripple period = one slot pitch)", transform=ax.transAxes,
                ha="right", va="top", fontsize=8, color=INK2)
    ax.set_xlabel("N_theta (rotor positions)")
    ax.set_ylabel("error (% of max |lambda|)")
    ax.set_xticks(Ns)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out = DOCS / f"fluxmap_{tag}.png"
    fig.savefig(out, dpi=130, facecolor=SURF)
    plt.close(fig)
    return out


def main():
    lines = ["# WP15 flux maps — review report", "",
             "Generated by `examples/fluxmap_report.py`. Saturable MEC (CP5 defaults: saturable bridges), "
             "default settings 15 x 15 x 3 (id on [-1.2 Imax, 0], iq on [0, 1.2 Imax], mirrored to iq < 0), "
             "rotor positions symmetric about the d-axis. Default averaging span = dq ripple period (D55, adopted after this report first showed the slot-pitch bias); the slot-pitch figures are kept for the comparison. Plots: default maps.", ""]
    rows_t, rows_c, rows_s = [], [], []
    for tag, f in DESIGNS:
        d = MotorDesign.load(ROOT / "benchmarks" / f)
        fm = fmap.flux_map(d, S15, cache=False)                                      # ripple period (D55), 15 x 15 x 3
        fm_s = fmap.flux_map(d, FluxMapSettings(n_id=15, n_iq=15, n_theta=3, span="slot_pitch"), cache=False)
        sp, rp, pts, Ns, full, conv, torque = study(d)
        ce = cell_check(fm, sp, rp)
        T = fm.torque_grid()
        I = d.operating.Imax_A
        rows_t.append(f"| {tag} | {fm.info['n_solves']} | {fm.info['total_s']:.2f} | "
                      f"{1e3 * fm.info['total_s'] / fm.info['n_solves']:.2f} | {fm.info['mean_iterations']:.1f} / "
                      f"{fm.info['max_iterations']} | {fm.info['fallbacks']} | {100 * ce:.3f} |")
        e = {s: conv[s]["err"] for s in conv}
        rows_c.append(f"| {tag} | {math.degrees(sp.tau * sp.p):.0f} | "
                      f"{math.degrees(fmap.ripple_period(sp) * sp.p):.0f} | "
                      + " | ".join(f"{100 * e['slot_pitch'][k]:.3f}" for k in (0, 1, 2, 3, 7)) + " | "
                      + " | ".join(f"{100 * e['ripple_period'][k]:.3f}" for k in (0, 1, 2, 3, 7)) + " |")
        Tf = torque(full)
        for span in ("slot_pitch", "ripple_period"):
            Ts = torque(conv[span]["n3"])
            lam = conv[span]["n3"]
            dl = np.max(np.abs(lam - full) / np.abs(full).max(axis=1, keepdims=True))
            rows_s.append(f"| {tag} | {span} | {100 * dl:.2f} | "
                          + " | ".join(f"{Ts[k]:.4g} ({100 * (Ts[k] / Tf[k] - 1):+.1f} %)" for k in range(3))
                          + f" | {' / '.join(f'{x:.4g}' for x in Tf)} |")
        png = plot(tag, d, fm, Ns, conv)
        pk = {g: fm.peak_B[g] for g in fm.peak_B}
        c0 = fm.shape[1] // 2
        lines += [f"## {d.name}", "",
                  f"![flux maps]({png.name})", "",
                  f"- psi(0, 0) = lambda_d at id = iq = 0: **{1e3 * fm.lambda_d[-1, c0]:.1f} mWb** "
                  f"(WP14 no-load fundamental psi_1 is the period-averaged reference).",
                  f"- Largest torque on the grid: {T.max():.4g} N m at id = {fm.id_A[np.unravel_index(T.argmax(), T.shape)[0]]:.4g} A, "
                  f"iq = {fm.iq_A[np.unravel_index(T.argmax(), T.shape)[1]]:.4g} A (grid edge 1.2 Imax = {1.2 * I:.4g} A).",
                  f"- lambda_q(id = 0, iq) incremental slope falls from "
                  f"{1e3 * fm.lambda_dq(0.0, 0.0, d_iq=1)[1]:.3g} mH at iq = 0 to "
                  f"{1e3 * fm.lambda_dq(0.0, 1.2 * I, d_iq=1)[1]:.3g} mH at 1.2 Imax (q-axis saturation).",
                  f"- lambda_d(0, iq) falls from {1e3 * fm.lambda_d[-1, c0]:.1f} to {1e3 * fm.lambda_d[-1, -1]:.1f} mWb "
                  f"as iq rises to 1.2 Imax (cross-saturation).",
                  "- Peak |B| over the sector and positions, no load / corner (id = -1.2 Imax, iq = 1.2 Imax): "
                  + "; ".join(f"{g} {pk[g][-1, c0]:.2f} / {pk[g][0, -1]:.2f} T" for g in pk if g != "magnet") + ".",
                  f"- Slot-pitch averaging (spec Rev 1 setting) map for comparison: psi(0,0) {1e3 * fm_s.lambda_d[-1, c0]:.1f} mWb, "
                  f"max |difference| from the default map {1e3 * np.max(np.abs(fm_s.lambda_d - fm.lambda_d)):.2f} mWb in "
                  f"lambda_d, {1e3 * np.max(np.abs(fm_s.lambda_q - fm.lambda_q)):.2f} mWb in lambda_q, "
                  f"{np.max(np.abs(fm_s.torque_grid() - T)):.3g} N m in torque ({fm_s.info['total_s']:.2f} s).",
                  "- Largest torque on a current circle (preliminary MTPA by scanning the angle; WP18 does it properly), "
                  "slot-pitch / ripple-period averaging: "
                  + "; ".join(f"{fr:.2f} Imax {mtpa(fm_s, fr * I):.4g} / {mtpa(fm, fr * I):.4g} N m "
                              f"({100 * (mtpa(fm_s, fr * I) / mtpa(fm, fr * I) - 1):+.1f} %)" for fr in (0.25, 0.5, 1.0))
                  + ".", ""]
    lines += ["## Timing and accuracy (15 x 15 x 3, target 15 s)", "",
              "| Design | Solves | Total (s) | ms / solve | Newton iter. mean / max | Fallbacks | Bicubic error at cell centres (% max abs lambda) |",
              "|---|---|---|---|---|---|---|", *rows_t, "",
              "Continuation: each rotor position's network is assembled once; points follow id = 0 -> -1.2 Imax "
              "down iq = 0, then out along each row, each warm-started from its neighbour (cold solves take 9-14 "
              "iterations). Mirror symmetry: lambda_d even and lambda_q odd in iq hold to round-off on the "
              "symmetric position set (tested against direct solves at iq < 0).", "",
              "## Averaging convergence (error vs a 96-position average over the same span, % of max |lambda|, "
              "worst of 3 currents)", "",
              "| Design | slot pitch (deg el.) | ripple period (deg el.) | slot: N=1 | 2 | 3 | 4 | 12 | ripple: N=1 | 2 | 3 | 4 | 12 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|", *rows_c, "",
              "Ref-I: even N alias the 6th harmonic (period half a slot pitch) and converge non-monotonically; "
              "odd N are better. N = 3 is within 0.7 % on both designs.", "",
              "## Finding (D54, adopted as D55): one slot pitch is not the dq ripple period on the Prius", "",
              "Averages at N = 3 compared with the true average over a full electrical period (192 positions), "
              f"at the currents (id, iq) = (-0.3, 0.6), (-0.7, 0.7), (0, 1.0) x Imax:", "",
              "| Design | Span | max lambda error (%) | T at pt 1 (N m, vs period) | T at pt 2 | T at pt 3 | T over full period |",
              "|---|---|---|---|---|---|---|", *rows_s, "",
              "The Prius (q = 2) has a 6th-harmonic dq ripple (period 60 deg electrical = two slot pitches) from the "
              "winding's 5th/7th MMF harmonics acting on the salient rotor. One slot pitch does not cancel it, so the "
              "slot-pitch average carries a bias of up to about 1 % in lambda and several % in torque at some currents. "
              "Averaging over the dq ripple period tau lcm(6p, Q) / (6p) removes it at the same cost "
              "(same N, same number of solves). On Ref-I (9 slots / 6 poles) the ripple period is one slot pitch and "
              "the two settings are identical.", ""]
    (DOCS / "fluxmap_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
