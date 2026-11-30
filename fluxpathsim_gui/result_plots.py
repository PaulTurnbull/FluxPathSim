"""Results plots for the GUI tabs (WP23, spec §6.1). Qt-free: each function draws on a Matplotlib ``Figure`` from a
:class:`fluxpathsim.results.Results`, so the same plots are tested headless and shown on the Qt canvases.

* :func:`plot_torque_speed` — maximum shaft torque and shaft power against speed in two panels sharing the speed
  axis (never two y-scales), MTPA / FW / MTPV regions as grey bands with text labels, base speed and maximum power
  marked; fixed-mode points instead of the envelope in fixed mode.
* :func:`plot_flux_maps` — lambda_d and lambda_q contour maps over (id, iq) with torque contours, the MTPA trajectory
  and voltage-limit ellipses at chosen speeds; apparent Ld, Lq along the MTPA trajectory.
* :func:`plot_losses` — loss map (lines of constant loss inside the envelope; total, copper, iron or mechanical) beside
  the efficiency map; both need the efficiency-map run setting.

Colours: the categorical order validated for the cross-section drawing (``geometry.draw.REGION_COLORS`` palette),
in fixed order; magnitude maps use one sequential hue. Currents on dq axes are peak values (amplitude-invariant
Park transform); the rated current in titles is given as rms as well (D69).
"""

from __future__ import annotations

import math

import numpy as np

CAT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#6250d6"]     # fixed categorical order
INK, INK2, GRID = "#1f1f1e", "#6b6b6b", "#e6e4df"
#: region bands (colour, alpha): translucent and drawn under the grid, so grid lines stay readable along the
#: roughly constant-power curve in MTPV (Paul, after WP24, D79); the grid is a little darker in this plot
REGION_SHADE = {"MTPA": ("#ffffff", 0.0), "id=0": ("#ffffff", 0.0), "FW": ("#8a8780", 0.08), "MTPV": ("#8a8780", 0.18)}
GRID_ON_BANDS = "#cbc9c2"
BELOW_50 = "#cfcdc6"             # efficiency map: below 50 % (towards zero torque or speed; D135)

def _style(ax, title=None, xlabel=None, ylabel=None):
    ax.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=8)
    if title:
        ax.set_title(title, fontsize=9, color=INK, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=8, color=INK2)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=8, color=INK2)


def _message(fig, text):
    fig.clear()
    ax = fig.add_subplot(1, 1, 1)
    ax.set_axis_off()
    ax.text(0.5, 0.5, text, ha="center", va="center", color=INK2, transform=ax.transAxes, wrap=True)


# ---------------------------------------------------------------------------
# Torque-speed
# ---------------------------------------------------------------------------

def _region_spans(rpm, regions):
    spans, start = [], 0
    for k in range(1, len(rpm) + 1):
        if k == len(rpm) or regions[k] != regions[start]:
            spans.append((regions[start], rpm[start], rpm[min(k, len(rpm) - 1)]))
            start = k
    return spans


def plot_torque_speed(fig, res, stale: bool = False):
    fig.clear()
    if res is None:
        _message(fig, "Press Run to compute the torque-speed envelope.")
        return []
    pts = [p for p in res.points if p is not None]
    if not pts:
        _message(fig, "No operating point is reachable within the current and voltage limits.")
        return []
    rpm = np.array([p.rpm for p in pts])
    T = np.array([p.T_shaft for p in pts])
    Tem = np.array([p.T_em for p in pts])
    P = np.array([p.P_shaft for p in pts]) / 1e3
    regions = [p.region or "" for p in pts]
    ax1, ax2 = fig.subplots(2, 1, sharex=True)
    for ax in (ax1, ax2):
        if res.mode != "fixed":
            for reg, a, b in _region_spans(rpm, regions):
                if reg in REGION_SHADE and REGION_SHADE[reg][1] > 0:
                    col, alpha = REGION_SHADE[reg]
                    ax.axvspan(a, b, color=col, alpha=alpha, lw=0, zorder=0)
    marker = "o" if res.mode == "fixed" else None
    ax1.plot(rpm, T, color=CAT[0], lw=2, marker=marker, ms=4, label="shaft torque")
    ax1.plot(rpm, Tem, color=CAT[0], lw=1, ls="--", label="electromagnetic torque")
    ax2.plot(rpm, P, color=CAT[1], lw=2, marker=marker, ms=4, label="shaft power")
    ymax = max(np.nanmax(Tem), 1e-9) * 1.15
    ax1.set_ylim(0, ymax)
    ax2.set_ylim(0, max(np.nanmax(P), 1e-9) * 1.15)
    if res.mode != "fixed":
        for reg, a, b in _region_spans(rpm, regions):
            if reg in REGION_SHADE and b > a:
                ax1.text((a + b) / 2, ymax * 0.97, reg, ha="center", va="top", fontsize=8, color=INK2)
        nb = res.base_speed_rpm
        if math.isfinite(nb):
            for ax in (ax1, ax2):
                ax.axvline(nb, color=INK2, lw=0.8, ls=":")
            ax1.annotate(f"base speed {nb:.0f} rpm", (nb, res.rated.T_shaft), xytext=(6, -14),
                         textcoords="offset points", fontsize=8, color=INK)
        t = getattr(res, "typical", None)
        if t is not None:                               # typical traction point (D78)
            ax1.plot([t.rpm], [t.T_shaft], "D", color=CAT[2], ms=6, mec="white", mew=1.2)
            ax1.annotate("typical (1/3 I, 1/3 n)", (t.rpm, t.T_shaft), xytext=(6, 4), textcoords="offset points",
                         fontsize=8, color=INK)
            ax2.plot([t.rpm], [t.P_shaft / 1e3], "D", color=CAT[2], ms=6, mec="white", mew=1.2)
        env = res.envelope
        if env is not None and math.isfinite(env.max_power_W):
            ax2.plot([env.max_power_rpm], [env.max_power_W / 1e3], "o", color=CAT[1], ms=7, mec="white", mew=2)
            ax2.annotate(f"max {env.max_power_W / 1e3:.1f} kW at {env.max_power_rpm:.0f} rpm",
                         (env.max_power_rpm, env.max_power_W / 1e3), xytext=(8, -14), textcoords="offset points",
                         fontsize=8, color=INK)
    title = ("Maximum torque and power (envelope)" if res.mode != "fixed" else
             f"Fixed current and angle: {pts[0].I / math.sqrt(2):.4g} A rms at {pts[0].gamma_deg:.4g} deg")
    _style(ax1, title + ("  [out of date: press Run]" if stale else ""), None, "Torque (N m)")
    _style(ax2, None, "Speed (rpm)", "Shaft power (kW)")
    for ax in (ax1, ax2):                               # grid above the bands, below the curves
        ax.set_axisbelow("line")
        ax.grid(True, color=GRID_ON_BANDS, lw=0.6)
    ax1.legend(fontsize=8, frameon=False, loc="lower left")
    ax2.set_xlim(0, rpm.max() * 1.02 if rpm.max() > 0 else 1)
    return [ax1, ax2]


# ---------------------------------------------------------------------------
# Flux maps
# ---------------------------------------------------------------------------

def mtpa_trajectory(fm, n_I: int = 25, n_gamma: int = 361):
    """(I, id, iq, T) of the maximum-torque-per-amp points at currents up to the grid edge, from the interpolated
    flux map (an angle scan; quick and good enough for display)."""
    Imax = fm.i_grid_A * 0.999
    Is = np.linspace(Imax / n_I, Imax, n_I)
    g = np.radians(np.linspace(0.0, 90.0, n_gamma))
    out = []
    for I in Is:
        i_d, i_q = -I * np.sin(g), I * np.cos(g)
        T = np.asarray(fm.torque(i_d, i_q), float)
        k = int(np.nanargmax(T))
        out.append((I, i_d[k], i_q[k], T[k]))
    return np.array(out)


def plot_flux_maps(fig, res, speeds_rpm=None, stale: bool = False):
    fig.clear()
    if res is None or res.flux_map is None:
        _message(fig, "Press Run to compute the flux maps.")
        return []
    fm = res.flux_map
    ID, IQ = np.meshgrid(fm.id_A, fm.iq_A, indexing="ij")
    sel = IQ >= 0                                   # motoring half (the other half is the mirror image)
    iq_pos = fm.iq_A >= 0
    idv, iqv = fm.id_A, fm.iq_A[iq_pos]
    lam_d, lam_q = fm.lambda_d[:, iq_pos] * 1e3, fm.lambda_q[:, iq_pos] * 1e3
    Tg = fm.torque_grid()[:, iq_pos]
    traj = mtpa_trajectory(fm)
    Vmax = res.info.get("Vmax_V", float("nan"))
    if speeds_rpm is None:
        nb = res.base_speed_rpm if math.isfinite(res.base_speed_rpm) else None
        speeds_rpm = [s for s in ((nb, 2 * nb) if nb else ())]
    axs = fig.subplots(2, 2)
    (a, b), (c, d) = axs
    for ax, Z, name in ((a, lam_d, "lambda_d (mWb)"), (b, lam_q, "lambda_q (mWb)")):
        cs = ax.contourf(idv, iqv, Z.T, levels=14, cmap="Blues")
        fig.colorbar(cs, ax=ax, fraction=0.05, pad=0.02).ax.tick_params(labelsize=7)
        ax.plot(traj[:, 1], traj[:, 2], color=CAT[1], lw=2, label="MTPA")
        _style(ax, name, "id (A peak)", "iq (A peak)")
    # torque map with MTPA and voltage ellipses
    cs = c.contour(idv, iqv, Tg.T, levels=10, colors=INK2, linewidths=0.7)
    c.clabel(cs, fontsize=7, fmt="%.0f")
    c.plot(traj[:, 1], traj[:, 2], color=CAT[1], lw=2, label="MTPA")
    p = fm.p
    for k, n in enumerate(speeds_rpm or []):
        if not n or not math.isfinite(Vmax):
            continue
        w = p * n * 2 * math.pi / 60
        psi = np.hypot(lam_d, lam_q) * 1e-3
        cv = c.contour(idv, iqv, (w * psi).T, levels=[Vmax], colors=[CAT[(k + 2) % len(CAT)]], linewidths=1.5)
        c.plot([], [], color=CAT[(k + 2) % len(CAT)], lw=1.5, label=f"voltage limit at {n:.0f} rpm")
        del cv
    c.legend(fontsize=7, frameon=False, loc="upper left")
    _style(c, "Torque (N m), MTPA and voltage limits", "id (A peak)", "iq (A peak)")
    # apparent inductances along MTPA
    Ld, Lq = [], []
    for I, i_d, i_q, _ in traj:
        ld, lq = fm.apparent_inductances(i_d, max(i_q, 1e-6))
        Ld.append(float(ld) * 1e3)
        Lq.append(float(lq) * 1e3)
    Irms = traj[:, 0] / math.sqrt(2)
    d.plot(Irms, Ld, color=CAT[0], lw=2, label="Ld (apparent)")
    d.plot(Irms, Lq, color=CAT[2], lw=2, label="Lq (apparent)")
    d.set_ylim(0, max(max(Lq), max(Ld)) * 1.15)
    d.legend(fontsize=8, frameon=False)
    _style(d, "Inductances along MTPA" + ("  [out of date]" if stale else ""), "Current (A rms)", "mH")
    for ax in (a, b, c):
        ax.set_aspect("auto")
    del sel, ID, IQ
    return list(axs.flat)


# ---------------------------------------------------------------------------
# Losses
# ---------------------------------------------------------------------------

LOSS_COMPONENTS = {   # selector key -> (label, loss keys summed)
    "total": ("Total loss", ("total",)),
    "copper": ("Copper loss", ("copper",)),
    "iron": ("Iron loss (stator + rotor)", ("stator_teeth", "stator_yoke", "rotor_iron")),
    "mechanical": ("Friction and windage", ("mechanical",)),
}


def nice_levels(vmin: float, vmax: float, n_min: int = 6) -> list:
    """Contour levels on a 1-2-5 (or finer 1-1.5-2-3-5-7) sequence between vmin and vmax: readable round numbers
    that resolve both the small losses at light load and the large copper loss at peak torque."""
    if not (math.isfinite(vmin) and math.isfinite(vmax)) or vmax <= 0:
        return []
    lo = max(vmin, vmax * 1e-2)                     # two decades below the largest value
    for mant in ((1, 2, 5), (1, 1.5, 2, 3, 5, 7)):
        lv = [m * 10.0 ** e for e in range(int(math.floor(math.log10(lo))) - 1, int(math.ceil(math.log10(vmax))) + 1)
              for m in mant]
        lv = [x for x in lv if lo <= x < vmax]
        if len(lv) >= n_min:
            break
    return lv


def _loss_grid(em, component: str):
    keys = LOSS_COMPONENTS[component][1]
    Z = sum(np.asarray(em.losses[k], float) for k in keys if k in em.losses)
    return np.where(np.isfinite(em.efficiency), Z, np.nan)


def _envelope_line(ax, em, res):
    ax.plot(em.rpm, em.T_max, color=INK, lw=1.5)
    r = res.rated
    ax.plot([r.rpm], [r.T_shaft], "o", color=INK, ms=6, mec="white", mew=1.5)
    ax.annotate("rated", (r.rpm, r.T_shaft), xytext=(6, 4), textcoords="offset points", fontsize=8, color=INK)
    t = getattr(res, "typical", None)
    if t is not None:                                   # typical traction point (D78)
        ax.plot([t.rpm], [t.T_shaft], "D", color=INK, ms=5, mec="white", mew=1.2)
        ax.annotate("typical", (t.rpm, t.T_shaft), xytext=(6, 4), textcoords="offset points", fontsize=8, color=INK)
    ax.set_xlim(0, em.rpm.max())
    ax.set_ylim(0, np.nanmax(em.T_max) * 1.05)


def plot_losses(fig, res, stale: bool = False, component: str = "total"):
    """Loss map (lines of constant loss inside the torque-speed envelope, Paul at CP9) beside the efficiency map.
    Both come from the efficiency-map run setting (minimum-current operation at each torque and speed)."""
    fig.clear()
    if res is None:
        _message(fig, "Press Run to compute the losses.")
        return []
    em = res.efficiency_map
    if em is None:
        _message(fig, "The loss and efficiency maps need the efficiency-map calculation:\n"
                      "tick 'Compute efficiency map' in the run settings (Operating tab) and press Run.")
        return []
    if component not in LOSS_COMPONENTS:
        raise ValueError(f"component must be one of {', '.join(LOSS_COMPONENTS)}")
    label = LOSS_COMPONENTS[component][0]
    a, b = fig.subplots(1, 2, sharey=True)
    Z = _loss_grid(em, component)
    X, Y = np.broadcast_to(em.rpm[None, :], em.efficiency.shape), em.T_grid     # cells follow the envelope (D135)
    zmax = float(np.nanmax(Z)) if np.isfinite(Z).any() else float("nan")
    zmin = float(np.nanmin(Z)) if np.isfinite(Z).any() else float("nan")
    lv = nice_levels(zmin, zmax)
    if lv:
        a.contourf(X, Y, Z, levels=[0] + lv + [zmax * 1.001], cmap="Oranges", alpha=0.55)
        cs = a.contour(X, Y, Z, levels=lv, colors=INK, linewidths=0.8)
        a.clabel(cs, fontsize=7, fmt=lambda v: f"{v:,.0f} W" if v >= 10 else f"{v:.2g} W", inline_spacing=3)
    _envelope_line(a, em, res)
    r = res.rated
    _style(a, f"{label} (W), lines of constant loss" + ("  [out of date]" if stale else ""), "Speed (rpm)",
           "Shaft torque (N m)")
    a.text(0.99, 0.98, f"at rated point: {sum(r.losses.get(k, 0.0) for k in LOSS_COMPONENTS[component][1]):,.0f} W",
           transform=a.transAxes, ha="right", va="top", fontsize=8, color=INK)
    e = np.ma.masked_invalid(100 * em.efficiency)
    import matplotlib

    greens = matplotlib.colormaps["Greens"].with_extremes(under=BELOW_50)   # below 50 %: towards zero torque
                                                                            # or speed, not a hole (D135)
    cs = b.contourf(X, Y, e, levels=[50, 70, 80, 85, 88, 90, 92, 94, 95, 96, 97, 98, 99],
                    cmap=greens, extend="min")
    fig.colorbar(cs, ax=b, fraction=0.05, pad=0.02, label="efficiency (%)").ax.tick_params(labelsize=7)
    _envelope_line(b, em, res)
    pe, pn, pT = em.peak()
    b.plot([pn], [pT], "o", color=CAT[0], ms=6, mec="white", mew=1.5)
    b.annotate(f"peak {100 * pe:.1f} %", (pn, pT), xytext=(6, 6), textcoords="offset points", fontsize=8)
    _style(b, "Efficiency (%), minimum current", "Speed (rpm)", None)
    return [a, b]
