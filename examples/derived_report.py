"""WP16 / CP6 review artifact: derived parameters and refinement study (D56, D57).

Writes docs/derived_report.md, docs/derived_ref_v.png, docs/derived_ref_i.png, docs/refinement.png.
Run from the code folder:  python examples/derived_report.py   (about 5 minutes)
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import fluxmap as fmap                     # noqa: E402
from fluxpathsim.fluxmap import FluxMapSettings as S         # noqa: E402
from fluxpathsim.mec import builder, machine                 # noqa: E402
from fluxpathsim.model import MotorDesign                    # noqa: E402

DOCS = ROOT / "docs"
DESIGNS = [("ref_v", "ref_v_prius2004.ipm.json"), ("ref_i", "ref_i_oilpump.ipm.json")]
REC = dict(n_id=21, n_iq=21, n_theta=5)           # default since D58
SPEC = dict(n_id=15, n_iq=15, n_theta=3)          # spec Rev 1 defaults
SEQ = ["#86b6ef", "#3987e5", "#256abf", "#104281"]
CAT = ["#2a78d6", "#eb6834"]
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"


def mtpa(fm, I, n=1441):
    """Largest torque on the current circle |i| = I (angle scan; a preview of WP18)."""
    g = np.linspace(math.pi / 2, math.pi, n)
    i_d, i_q = I * np.cos(g), I * np.sin(g)
    T = fm.torque(i_d, i_q)
    k = int(np.argmax(T))
    return float(i_d[k]), float(i_q[k]), float(T[k])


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


def plot_design(tag, d, fm):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    I = d.operating.Imax_A
    fig, axs = plt.subplots(2, 2, figsize=(11, 8.2), facecolor=SURF)
    fig.suptitle(f"{d.name} - derived parameters (21 x 21 x 5, ripple-period averaging)", color=INK, fontsize=11,
                 x=0.01, ha="left")
    idf = np.linspace(-1.2 * I, -0.02 * I, 120)
    iqf = np.linspace(0.0, 1.2 * I, 120)

    ax = axs[0, 0]
    style(ax, "Apparent Ld vs id at fixed iq")
    for c, f in zip(SEQ, (0.0, 0.4, 0.8, 1.2)):
        ax.plot(idf, 1e3 * fm.apparent_inductances(idf, f * I)[0], color=c, lw=2, label=f"iq = {f:.1f} Imax")
    ax.set_xlabel("id (A)")
    ax.set_ylabel("Ld apparent (mH)")
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)

    ax = axs[0, 1]
    style(ax, "Apparent Lq vs iq at fixed id")
    for c, f in zip(SEQ, (0.0, -0.4, -0.8, -1.2)):
        ax.plot(iqf, 1e3 * fm.apparent_inductances(f * I, iqf)[1], color=c, lw=2, label=f"id = {f:.1f} Imax")
    ax.set_xlabel("iq (A)")
    ax.set_ylabel("Lq apparent (mH)")
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)

    ax = axs[1, 0]
    style(ax, "Magnet flux linkage under q load, psi_d0(iq) = lambda_d(0, iq)")
    ax.plot(iqf, 1e3 * fm.psi_d0(iqf), color=SEQ[2], lw=2)
    ax.axhline(1e3 * fm.psi_m, color=INK2, lw=1, ls="--")
    ax.text(iqf[-1], 1e3 * fm.psi_m, "psi_m ", color=INK2, fontsize=8, ha="right", va="bottom")
    ax.set_xlabel("iq (A)")
    ax.set_ylabel("psi_d0 (mWb)")
    ax.set_ylim(bottom=0)

    ax = axs[1, 1]
    style(ax, "Torque (N m), max torque per amp path, Imax circle")
    Id, Iq = np.meshgrid(np.linspace(-1.2 * I, 0, 121), np.linspace(0, 1.2 * I, 121), indexing="ij")
    cs = ax.contour(Id, Iq, fm.torque(Id, Iq), levels=8,
                    cmap=matplotlib.colors.LinearSegmentedColormap.from_list("b", SEQ), linewidths=1.3)
    ax.clabel(cs, fontsize=7, fmt="%.3g", colors=INK2)
    path = np.array([mtpa(fm, r * I)[:2] for r in np.linspace(0.02, 1.2, 40)])
    ax.plot(path[:, 0], path[:, 1], color=CAT[1], lw=2)
    ax.text(path[-1, 0], path[-1, 1], " MTPA", color=INK2, fontsize=8, va="bottom")
    th = np.linspace(math.pi / 2, math.pi, 60)
    ax.plot(I * np.cos(th), I * np.sin(th), color=INK2, lw=1, ls="--")
    ax.set_xlabel("id (A)")
    ax.set_ylabel("iq (A)")
    ax.set_aspect("equal")
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out = DOCS / f"derived_{tag}.png"
    fig.savefig(out, dpi=130, facecolor=SURF)
    plt.close(fig)
    return out


def plot_refinement(nt, ntheta_err, ng, grid_err):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axs = plt.subplots(1, 2, figsize=(11, 4.0), facecolor=SURF)
    ax = axs[0]
    style(ax, "Torque change vs N_theta (against N_theta = 24)")
    for c, (tag, e) in zip(CAT, ntheta_err.items()):
        ax.semilogy(nt, 100 * np.maximum(e, 1e-5), "-o", color=c, lw=2, ms=6, label=tag)
    ax.axhline(1.0, color=INK2, lw=1, ls="--")
    ax.set_xticks(nt)
    ax.set_xlabel("N_theta (odd counts converge; even counts alias)")
    ax.set_ylabel("max torque change (% of max)")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)
    ax = axs[1]
    style(ax, "Torque change vs grid points per axis (against 57)")
    for c, (tag, e) in zip(CAT, grid_err.items()):
        ax.semilogy(ng, 100 * np.maximum(e, 1e-5), "-o", color=c, lw=2, ms=6, label=tag)
    ax.axhline(1.0, color=INK2, lw=1, ls="--")
    ax.text(ng[-1], 1.0, "1 % gate", color=INK2, fontsize=8, ha="right", va="bottom")
    ax.set_xticks(ng)
    ax.set_xlabel("points per axis (n_id = n_iq)")
    ax.set_ylabel("max torque change (% of max)")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)
    fig.tight_layout()
    out = DOCS / "refinement.png"
    fig.savefig(out, dpi=130, facecolor=SURF)
    plt.close(fig)
    return out


def main():
    nt = [3, 4, 5, 6, 7, 8, 9, 12]
    ng = [11, 15, 21, 29]
    L = ["# WP16 derived parameters and refinement study — CP6 review report", "",
         "Generated by `examples/derived_report.py`. Saturable MEC (CP5 defaults), ripple-period averaging (D55). "
         "Definitions (D56): psi_m = lambda_d(0, 0); psi_d0(iq) = lambda_d(0, iq); apparent Ld = (lambda_d - "
         "psi_d0(iq)) / id, Lq = lambda_q / iq; incremental Ldd, Lqq, Ldq, Lqd = spline derivatives. MTPA here is "
         "an angle scan on the current circle (a preview; WP18 builds the operating-point solver).", ""]
    nterr, griderr, tables = {}, {}, []
    for tag, f in DESIGNS:
        d = MotorDesign.load(ROOT / "benchmarks" / f)
        I = d.operating.Imax_A
        spec = fmap.flux_map(d, S(**SPEC), cache=False)                 # 15 x 15 x 3 (spec Rev 1)
        rec = fmap.flux_map(d, S(**REC), cache=False)                   # 21 x 21 x 5
        # parameter table at MTPA points
        rows = []
        for fr in (0.25, 0.5, 1.0):
            x, y, T = mtpa(rec, fr * I)
            Ld, Lq = rec.apparent_inductances(x, y)
            inc = rec.incremental_inductances(x, y)
            xs, ys, Ts = mtpa(spec, fr * I)
            rows.append(f"| {fr:.2f} | {x:.4g} | {y:.4g} | {math.degrees(math.atan2(-x, y)):.1f} | {T:.4g} "
                        f"({100 * (Ts / T - 1):+.1f} %) | {1e3 * rec.psi_d0(y):.1f} | {1e3 * Ld:.3f} | {1e3 * Lq:.3f} | "
                        f"{Lq / Ld:.2f} | {1e3 * inc['Ldd']:.3f} | {1e3 * inc['Lqq']:.3f} | {1e3 * inc['Ldq']:.4f} / "
                        f"{1e3 * inc['Lqd']:.4f} |")
        Ld0 = rec.apparent_inductances(-0.05 * I, 0.0)[0]
        Lq0 = rec.apparent_inductances(-0.05 * I, 0.02 * I)[1]
        # reciprocity on direct solves
        sp, rp = machine.machine_parts(d)
        rec_err = []
        for th_frac, (a, b) in [(0.0, (-0.4 * I, 0.6 * I)), (0.23, (-0.8 * I, 0.3 * I)), (0.61, (-0.1 * I, 1.1 * I))]:
            th = sp.phi_A + th_frac * sp.tau
            h = 1e-3 * I
            fl = lambda u, v: builder.flux_linkage(sp, rp, th, u, v, tol=1e-12)
            ldq = (fl(a, b + h).lambda_d - fl(a, b - h).lambda_d) / (2 * h)
            lqd = (fl(a + h, b).lambda_q - fl(a - h, b).lambda_q) / (2 * h)
            rec_err.append(abs(ldq - lqd) / abs(ldq))
        i_d, i_q = fmap.sample_points(I, 200)
        sp_rec = {}
        for nm, m in (("15 x 15", spec), ("21 x 21", rec)):
            inc = m.incremental_inductances(i_d, i_q)
            sp_rec[nm] = float(np.max(np.abs(inc["Ldq"] - inc["Lqd"])) / np.max(np.abs(inc["Ldq"])))
        # refinement
        ref_t = fmap.flux_map(d, S(n_id=15, n_iq=15, n_theta=24), cache=False)
        tbl_t = []
        e_t = []
        for n in nt:
            c = fmap.compare_maps(fmap.flux_map(d, S(n_id=15, n_iq=15, n_theta=n), cache=False), ref_t, I)
            e_t.append(c["torque"])
            tbl_t.append(f"| {n} | {100 * c['lambda']:.2f} | {100 * c['torque']:.2f} | {100 * c['Ld_app']:.2f} | "
                         f"{100 * c['Lq_app']:.2f} |")
        nterr[tag] = np.array(e_t)
        ref_g = fmap.flux_map(d, S(n_id=57, n_iq=57, n_theta=3), cache=False)
        tbl_g = []
        e_g = []
        for n in ng:
            c = fmap.compare_maps(fmap.flux_map(d, S(n_id=n, n_iq=n, n_theta=3), cache=False), ref_g, I)
            e_g.append(c["torque"])
            tbl_g.append(f"| {n} | {100 * c['lambda']:.2f} | {100 * c['torque']:.2f} | {100 * c['Ld_app']:.2f} | "
                         f"{100 * c['Lq_app']:.2f} | {100 * c['Ldd']:.1f} | {100 * c['Lqq']:.1f} |")
        griderr[tag] = np.array(e_g)
        # doubling checks at the recommended settings
        dbl_g = fmap.compare_maps(rec, fmap.flux_map(d, S(n_id=41, n_iq=41, n_theta=5), cache=False), I)
        dbl_t = fmap.compare_maps(rec, fmap.flux_map(d, S(n_id=21, n_iq=21, n_theta=15), cache=False), I)
        spec_vs = fmap.compare_maps(spec, fmap.flux_map(d, S(n_id=41, n_iq=41, n_theta=15), cache=False), I)
        rec_vs = fmap.compare_maps(rec, fmap.flux_map(d, S(n_id=41, n_iq=41, n_theta=15), cache=False), I)
        png = plot_design(tag, d, rec)
        fmt = lambda c: " | ".join(f"{100 * c[k]:.2f}" for k in ("lambda", "torque", "Ld_app", "Lq_app"))
        L += [f"## {d.name}", "", f"![derived parameters]({png.name})", "",
              f"psi_m = **{1e3 * rec.psi_m:.1f} mWb** (spec settings {1e3 * spec.psi_m:.1f}); small-current Ld = "
              f"{1e3 * Ld0:.3f} mH, Lq = {1e3 * Lq0:.3f} mH (CP4 linear: see `docs/v_rotor_report.md` / "
              f"`bar_rotor_report.md`); characteristic current psi_m / Ld = {rec.psi_m / Ld0:.0f} A vs Imax {I:.0f} A. "
              f"Maps: {spec.info['total_s']:.1f} s at 15 x 15 x 3, {rec.info['total_s']:.1f} s at 21 x 21 x 5.", "",
              "On the MTPA scan (21 x 21 x 5; torque in brackets: 15 x 15 x 3 relative to it):", "",
              "| I / Imax | id (A) | iq (A) | gamma (deg from q) | T (N m) | psi_d0 (mWb) | Ld app (mH) | Lq app (mH) | "
              "Lq/Ld | Ldd (mH) | Lqq (mH) | Ldq / Lqd (mH) |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|", *rows, "",
              f"Reciprocity d lambda_d / d iq = d lambda_q / d id on direct solves (3 points): worst relative difference "
              f"{max(rec_err):.1e} — the MEC is energy-consistent. On the spline maps (second derivatives of the "
              f"co-energy, 200 points): {100 * sp_rec['15 x 15']:.1f} % at 15 x 15, {100 * sp_rec['21 x 21']:.1f} % at 21 x 21.", "",
              "Position refinement (15 x 15 grid; max change vs N_theta = 24, % — lambda and torque of max over all "
              "points inside Imax, Ld / Lq relative where |id|, |iq| > 0.2 Imax):", "",
              "| N_theta | lambda | torque | Ld app | Lq app |", "|---|---|---|---|---|", *tbl_t, "",
              "Grid refinement (N_theta = 3; vs 57 x 57; incremental Ldd, Lqq included):", "",
              "| points per axis | lambda | torque | Ld app | Lq app | Ldd | Lqq |", "|---|---|---|---|---|---|---|",
              *tbl_g, "",
              "Doubling checks (% change: lambda | torque | Ld app | Lq app):", "",
              f"- 21 x 21 x 5 -> 41 x 41 x 5 (grid spacing halved): {fmt(dbl_g)}",
              f"- 21 x 21 x 5 -> 21 x 21 x 15 (positions x 3, nested): {fmt(dbl_t)}",
              f"- 15 x 15 x 3 (spec) vs 41 x 41 x 15: {fmt(spec_vs)}",
              f"- 21 x 21 x 5 (recommended) vs 41 x 41 x 15: {fmt(rec_vs)}", ""]
    png = plot_refinement(nt, nterr, ng, griderr)
    L += ["## Refinement summary", "", f"![refinement]({png.name})", "",
          "- Odd position counts converge; even counts alias the MEC's slot-harmonic ripple (piecewise-linear "
          "air-gap permeances) and can be worse than the next smaller odd count.",
          "- The 15 x 15 grid misses the sharp lambda_q knee of the Prius at low iq (bridge / rib saturation): torque "
          "changes by about 2 % of its maximum against a fine grid (apparent Ld, Lq at |id|, |iq| > 0.2 Imax stay within 0.3 %). 21 x 21 is inside 1 % on both designs.",
          "- Incremental inductances (second-order quantities) converge more slowly with the grid (several % at 21 x 21 on "
          "the Prius Lqq); they are reported, not used by the performance solver.",
          "- Recommendation (D57, for CP6): default 21 x 21 grid and N_theta = 5 (odd values only in the GUI: 1, 3, 5, 7), "
          "2205 solves, about 6 s per design — inside the 15 s budget.", ""]
    (DOCS / "derived_report.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
