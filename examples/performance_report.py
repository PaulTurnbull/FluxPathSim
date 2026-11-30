"""CP7 review artifact: torque-speed envelopes, efficiency maps and losses for both reference motors, plus the
analytic verification (WP17-WP19, D60-D62).

Writes docs/performance_report.md, docs/performance_ref_v.png, docs/performance_ref_i.png,
docs/performance_analytic.png.  Run from the code folder:  python examples/performance_report.py  (about 2 min)
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import performance as perf                  # noqa: E402
from fluxpathsim.fluxmap import analytic_flux_map            # noqa: E402
from fluxpathsim.model import MotorDesign                    # noqa: E402

DOCS = ROOT / "docs"
DESIGNS = [("ref_v", "ref_v_prius2004.ipm.json"), ("ref_i", "ref_i_oilpump.ipm.json")]
CAT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
SEQ = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
REGION_FILL = {"MTPA": "#f0efec", "FW": "#e4e3df", "MTPV": "#d6d5d0"}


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


def shade_regions(ax, env, top):
    rpm, reg = env.rpm, env.region
    edges = [0.0]
    labels = [reg[0]]
    for k in range(1, len(reg)):
        if reg[k] != labels[-1]:
            b = env.boundaries.get(reg[k], 0.5 * (rpm[k - 1] + rpm[k]))
            edges.append(b)
            labels.append(reg[k])
    edges.append(rpm[-1])
    for (a, b), lab in zip(zip(edges[:-1], edges[1:]), labels):
        ax.axvspan(a, b, color=REGION_FILL.get(lab, SURF), zorder=0, lw=0)
        if b - a > 0.06 * rpm[-1]:
            ax.text(0.5 * (a + b), top, lab, ha="center", va="top", fontsize=8, color=INK2)


def plot_design(tag, d, env, em):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axs = plt.subplots(2, 2, figsize=(11, 8.2), facecolor=SURF)
    fig.suptitle(f"{d.name} - performance (Vdc {d.operating.Vdc_V:g} V, mmax {d.operating.mmax:g}, "
                 f"Imax {d.operating.Imax_A:g} A peak)", color=INK, fontsize=11, x=0.01, ha="left")
    rpm = env.rpm
    ax = axs[0, 0]
    style(ax, "Maximum torque (N m)")
    top = 1.1 * np.nanmax(env.T_em)
    shade_regions(ax, env, top)
    ax.plot(rpm, env.T_em, color=CAT[0], lw=2, label="electromagnetic")
    ax.plot(rpm, env.T_shaft, color=CAT[1], lw=2, label="shaft")
    ax.set_ylim(0, top)
    ax.set_xlim(0, rpm[-1])
    ax.set_xlabel("speed (rpm)")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="lower left")

    ax = axs[0, 1]
    style(ax, "Maximum shaft power (kW)")
    topP = 1.15 * np.nanmax(env.P_shaft) / 1e3
    shade_regions(ax, env, topP)
    ax.plot(rpm, env.P_shaft / 1e3, color=CAT[0], lw=2)
    ax.plot([env.max_power_rpm], [env.max_power_W / 1e3], "o", color=CAT[0], ms=6)
    ax.annotate(f" max {env.max_power_W / 1e3:.3g} kW at {env.max_power_rpm:.0f} rpm",
                (env.max_power_rpm, env.max_power_W / 1e3), fontsize=8, color=INK2, va="bottom")
    ax.axvline(env.base_speed_rpm, color=INK2, lw=1, ls="--")
    ax.text(env.base_speed_rpm, 0.04 * topP, f" base {env.base_speed_rpm:.0f} rpm", fontsize=8, color=INK2)
    ax.set_ylim(0, topP)
    ax.set_xlim(0, rpm[-1])
    ax.set_xlabel("speed (rpm)")

    ax = axs[1, 0]
    style(ax, "Efficiency (%) at minimum current, shaft torque")
    E = 100 * em.efficiency
    lv = [50, 60, 70, 80, 85, 88, 90, 91, 92, 93, 94, 95, 96]
    lv = [x for x in lv if np.nanmin(E) < x < np.nanmax(E)]
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("b", SEQ[:5])          # light steps: labels stay legible
    X = np.broadcast_to(em.rpm[None, :], E.shape)
    cf = ax.contourf(X, em.T_grid, E, levels=[np.nanmin(E)] + lv + [np.nanmax(E) + 1e-9], cmap=cmap)
    cs = ax.contour(X, em.T_grid, E, levels=lv, colors=INK2, linewidths=0.6)
    ax.grid(False)
    ax.clabel(cs, fontsize=7, fmt="%g", colors=INK)
    ax.plot(rpm, env.T_shaft, color=INK, lw=1.5)
    e, r, T = em.peak()
    ax.plot([r], [T], "o", color=CAT[1], ms=6)
    ax.annotate(f" peak {100 * e:.1f} %", (r, T), fontsize=8, color=INK)
    ax.set_xlabel("speed (rpm)")
    ax.set_ylabel("shaft torque (N m)")
    ax.set_xlim(0, rpm[-1])

    ax = axs[1, 1]
    style(ax, "Losses along the envelope (W)")
    names = [("copper", "copper"), ("stator_teeth", "stator teeth"), ("stator_yoke", "stator yoke"),
             ("rotor_iron", "rotor iron"), ("mechanical", "mechanical")]
    for c, (k, lab) in zip(CAT, names):
        ax.semilogy(rpm[1:], [max(p.losses[k], 1e-3) for p in env.points[1:]], color=c, lw=2, label=lab)
    ax.set_xlabel("speed (rpm)")
    ax.set_xlim(0, rpm[-1])
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out = DOCS / f"performance_{tag}.png"
    fig.savefig(out, dpi=130, facecolor=SURF)
    plt.close(fig)
    return out


def analytic_section():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.optimize import brentq

    psi, Ld, Lq, p, Im, Vm = 0.1, 1e-3, 3e-3, 4, 200.0, 150.0
    m = perf.PMMachine(analytic_flux_map(psi, Ld, Lq, p, 1.2 * Im), 0.0, Vm, Im)
    dL = Lq - Ld
    i_d = (psi - math.sqrt(psi ** 2 + 8 * dL ** 2 * Im ** 2)) / (4 * dL)
    i_q = math.sqrt(Im ** 2 - i_d ** 2)
    T_c = 1.5 * p * (psi * i_q + (Ld - Lq) * i_d * i_q)
    nb = Vm / math.hypot(psi + Ld * i_d, Lq * i_q) / p * 60 / (2 * math.pi)

    def exact(n):
        w = p * n * 2 * math.pi / 60
        if n == 0 or w * math.hypot(psi + Ld * i_d, Lq * i_q) <= Vm:
            return T_c
        lam = Vm / w
        a, b = psi / Ld, 1 / Ld - 1 / Lq
        ld = (a - math.sqrt(a * a + 8 * b * b * lam * lam)) / (4 * b)
        lq = math.sqrt(lam * lam - ld * ld)
        x, y = (ld - psi) / Ld, lq / Lq
        if math.hypot(x, y) <= Im:
            return 1.5 * p * (ld * y - lq * x)
        f = lambda z: (psi + Ld * z) ** 2 + (Lq * math.sqrt(Im ** 2 - z ** 2)) ** 2 - lam ** 2
        z = brentq(f, -Im, i_d)
        zq = math.sqrt(Im ** 2 - z ** 2)
        return 1.5 * p * (psi * zq + (Ld - Lq) * z * zq)

    def mtpv_I(n):
        w = p * n * 2 * math.pi / 60
        lam = Vm / w
        a, b = psi / Ld, 1 / Ld - 1 / Lq
        ld = (a - math.sqrt(a * a + 8 * b * b * lam * lam)) / (4 * b)
        return math.hypot((ld - psi) / Ld, math.sqrt(lam * lam - ld * ld) / Lq)

    n_on = brentq(lambda n: mtpv_I(n) - Im, 1000, 50000)
    env = perf.envelope(m, rpm_max=12000, n=61)
    ex = np.array([exact(r) for r in env.rpm])
    err = np.max(np.abs(env.T_em - ex) / ex)
    g = m.mtpa(Im)[0]
    rows = [("MTPA angle at Imax (deg)", math.degrees(math.atan2(-i_d, i_q)), g),
            ("Corner torque (N m)", T_c, env.T_em[0]),
            ("Base speed (rpm)", nb, env.base_speed_rpm),
            ("MTPV onset (rpm)", n_on, env.boundaries["MTPV"]),
            ("Max torque over 61 speeds, worst relative error", 0.0, err)]
    fig, ax = plt.subplots(figsize=(7.5, 3.6), facecolor=SURF)
    style(ax, "Analytic machine: envelope from the solver (dots) vs closed form (line)")
    rr = np.linspace(0, 12000, 600)
    ax.plot(rr, [exact(r) for r in rr], color=CAT[0], lw=2)
    ax.plot(env.rpm, env.T_em, "o", color=CAT[1], ms=4)
    for x, lab in ((nb, "base"), (n_on, "MTPV onset")):
        ax.axvline(x, color=INK2, lw=1, ls="--")
        ax.text(x, ax.get_ylim()[1] * 0.92, f" {lab}", fontsize=8, color=INK2)
    ax.set_xlabel("speed (rpm)")
    ax.set_ylabel("torque (N m)")
    fig.tight_layout()
    out = DOCS / "performance_analytic.png"
    fig.savefig(out, dpi=130, facecolor=SURF)
    plt.close(fig)
    return rows, out


def main():
    L = ["# CP7 performance review — losses, operating points, envelopes, efficiency maps", "",
         "Generated by `examples/performance_report.py`. Saturable MEC flux maps at the CP6 defaults (21 x 21 x 5, "
         "ripple-period averaging); losses per D60; voltage limit Vmax = mmax Vdc / sqrt(3) (peak phase, SVPWM "
         "linear range); current angle gamma from +q towards -d (D61); iron and mechanical losses as a shaft drag "
         "torque (spec §2.5 item 4).", ""]
    rows, png = analytic_section()
    L += ["## Analytic verification (linear machine: psi_m 0.1 Wb, Ld 1 mH, Lq 3 mH, p 4, Imax 200 A, Vmax 150 V, "
          "Rs 0; psi_m / Ld = 100 A < Imax, so all three regions occur)", "", f"![analytic]({png.name})", "",
          "| Quantity | Closed form | Solver | Error |", "|---|---|---|---|"]
    for name, a, b in rows:
        if a:
            L.append(f"| {name} | {a:.6g} | {b:.6g} | {100 * (b / a - 1):+.4f} % |")
        else:
            L.append(f"| {name} | — | {100 * b:.2e} % | |")
    L += ["", "Plan tolerance 0.5 %. Torque requests are checked against brute-force minimum-current searches in "
          "`tests/test_wp18_operating.py`.", ""]
    for tag, f in DESIGNS:
        d = MotorDesign.load(ROOT / "benchmarks" / f)
        m = perf.machine_model(d)
        nmax = d.operating.speed_max_rpm
        env = perf.envelope(m, rpm_max=nmax, n=61)
        env50 = perf.envelope(m, rpm_max=nmax, n=50, refine=False)
        em = perf.efficiency_map(m, rpm_max=nmax, n_speed=30, n_torque=30)
        png = plot_design(tag, d, env, em)
        e, r, T = em.peak()
        lm = m.loss_model
        L += [f"## {d.name}", "", f"![performance]({png.name})", "",
              f"- Vmax {m.Vmax:.1f} V peak phase ({m.Vmax * math.sqrt(1.5):.1f} V LL rms); Rs {1e3 * m.Rs:.2f} mOhm; "
              f"mechanical-loss coefficient {lm.k_mech:.3g} W / krpm^2.",
              f"- Corner (MTPA at Imax): {env.points[0].T_em:.4g} N m, gamma {env.points[0].gamma_deg:.1f} deg; base "
              f"speed **{env.base_speed_rpm:.0f} rpm**; regions begin: "
              + ", ".join(f"{k} {v:.0f} rpm" for k, v in env.boundaries.items()) + ".",
              f"- Maximum shaft power **{env.max_power_W / 1e3:.3g} kW** at {env.max_power_rpm:.0f} rpm; at "
              f"{nmax:.0f} rpm {env.points[-1].T_shaft:.3g} N m / {env.points[-1].P_shaft / 1e3:.3g} kW, I "
              f"{env.points[-1].I:.0f} A, pf {env.points[-1].power_factor:.2f}.",
              f"- Peak efficiency **{100 * e:.1f} %** at {r:.0f} rpm, {T:.3g} N m (30 x 30 map in "
              f"{em.info['time_s']:.0f} s, {em.info['unsolved_inside_envelope']} unsolved points inside the envelope).",
              f"- 50-speed envelope {env50.info['time_s']:.2f} s (target 2 s).", "",
              "| rpm | T shaft (N m) | P (kW) | I (A) | gamma (deg) | V LL rms | pf | eff (%) | region | Cu | Fe stator | "
              "Fe rotor | mech (W) |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for k in range(0, len(env.rpm), 6):
            p_ = env.points[k]
            L.append(f"| {p_.rpm:.0f} | {p_.T_shaft:.4g} | {p_.P_shaft / 1e3:.3g} | {p_.I:.0f} | {p_.gamma_deg:.1f} | "
                     f"{p_.V_LL_rms:.0f} | {p_.power_factor:.2f} | "
                     f"{100 * p_.efficiency if np.isfinite(p_.efficiency) else float('nan'):.1f} | {p_.region} | "
                     f"{p_.losses['copper']:.0f} | {p_.losses['stator_teeth'] + p_.losses['stator_yoke']:.0f} | "
                     f"{p_.losses['rotor_iron']:.1f} | {p_.losses['mechanical']:.1f} |")
        L.append("")
        if tag == "ref_v":
            r2 = math.sqrt(2)
            pts = {I: m.mtpa(I * r2)[3] for I in (50.0, 75.0, 150.0, 250.0)}      # map reaches 1.2 Imax
            L += ["Provisional preview against published Prius data (the comparison is CP8). ORNL measured torques are "
                  "lower limits, Toyota's figures the upper reference (D53). **Assumption (D63): ORNL currents are rms**; "
                  "the model is evaluated at sqrt(2) times the stated current (peak); Imax is 250 A rms = 354 A pk since CP8 (D66).", "",
                  "| Quantity | Published | Model |", "|---|---|---|",
                  f"| MTPA torque at 50 A rms (71 A pk) | ORNL 74 N m (Table 3.2) | {pts[50.0]:.0f} N m |",
                  f"| MTPA torque at 75 / 150 / 250 A rms (106 / 212 / 354 A pk) | Toyota 140 / 260 / 400 N m (Table 6.3) | "
                  f"{pts[75.0]:.0f} / {pts[150.0]:.0f} / {pts[250.0]:.0f} N m |",
                  f"| Peak torque at 150 A rms over load angle | ORNL Fig. 11 about 275 N m | {pts[150.0]:.0f} N m |",
                  f"| Locked-rotor torque at 250 A rms | ORNL 339 N m (Table 3.2) | {pts[250.0]:.0f} N m |",
                  f"| Base speed | 1200 rpm (400 N m to 1200-1540 rpm) | {env.base_speed_rpm:.0f} rpm "
                  f"({env.points[0].T_em:.0f} N m at Imax {m.Imax:.0f} A pk) |",
                  f"| Power 1200-5000 rpm | 50 kW (system limit; bus 200-700+ V in the car, D63) | "
                  f"{np.nanmin(env.P_shaft[(env.rpm >= 1300) & (env.rpm <= 5000)]) / 1e3:.0f}"
                  f"-{np.nanmax(env.P_shaft) / 1e3:.0f} kW at 500 V |",
                  f"| Peak motor efficiency | ORNL 93-94 % at 1750-3000 rpm, 50-150 N m (Fig. 3.18; a lower limit, D63) | "
                  f"{100 * e:.1f} % at {r:.0f} rpm, {T:.0f} N m (magnet eddy loss excluded) |", ""]
    (DOCS / "performance_report.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
