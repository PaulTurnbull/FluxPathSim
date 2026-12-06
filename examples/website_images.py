"""Pictures for the website (D139): the Prius cross-section, envelope and efficiency/loss maps from the current code.

    python examples/website_images.py      # writes website/docs/img/prius-*.png (about 15 s)
"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import os; os.chdir(ROOT)
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fluxpathsim import api
from fluxpathsim.geometry import draw
from fluxpathsim_gui import result_plots as rp
d = api.load("benchmarks/ref_v_prius2004.ipm.json")
fig, ax = plt.subplots(figsize=(6,6), dpi=150)
draw.draw_cross_section(d, view="full", ax=ax, color_by="material")
ax.set_title("2004 Prius reference motor (Ref-V)")
fig.savefig("website/docs/img/prius-cross-section.png", bbox_inches="tight"); plt.close(fig)
t=time.time(); res = api.run(d, api.RunOptions(efficiency_map=True)); print("run", time.time()-t)
fig = plt.figure(figsize=(11,7), dpi=130); rp.plot_torque_speed(fig, res)
fig.savefig("website/docs/img/prius-torque-speed.png", bbox_inches="tight"); plt.close(fig)
fig = plt.figure(figsize=(11,6), dpi=130); rp.plot_losses(fig, res)
fig.savefig("website/docs/img/prius-efficiency-map.png", bbox_inches="tight"); plt.close(fig)

# --- Home page versions in everyday words (D139, Paul: the Home page is for a general audience) ----------------------
import numpy as np
env, em = res.envelope, res.efficiency_map
BLUE, ORANGE, GREY = "#2a6fdb", "#e8692e", "#5c6370"

fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
draw.draw_cross_section(d, view="full", ax=ax, color_by="material")
ax.set_title("The 2004 Toyota Prius motor, drawn by FluxPathSim")
ax.set_xlabel("millimetres"); ax.set_ylabel("millimetres")
leg = ax.get_legend()
if leg is not None:
    names = {"stator steel": "steel (outer, fixed)", "rotor steel": "steel (inner, turning)", "winding": "copper wire",
             "air": "air", "magnet (N)": "magnet, north", "magnet (S)": "magnet, south"}
    for txt in leg.get_texts():
        txt.set_text(names.get(txt.get_text(), txt.get_text()))
fig.savefig("website/docs/img/home-prius-motor.png", bbox_inches="tight"); plt.close(fig)

fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 6.5), dpi=130, sharex=True)
n = env.rpm; nb = env.base_speed_rpm
a1.plot(n, env.T_shaft, color=BLUE, lw=2.5)
a1.set_ylabel("Torque (N m)\nhow hard it turns"); a1.set_ylim(0, None)
a2.plot(n, env.P_shaft / 1e3, color=ORANGE, lw=2.5)
a2.set_ylabel("Power (kW)"); a2.set_ylim(0, None); a2.set_xlabel("Speed (revolutions per minute)")
for a in (a1, a2):
    a.axvline(nb, color=GREY, ls=":", lw=1)
    a.grid(alpha=0.3); a.spines[["top", "right"]].set_visible(False)
a1.annotate("full torque up to here", (nb, env.T_shaft[np.argmin(abs(n - nb))]), xytext=(nb + 900, 340),
            arrowprops=dict(arrowstyle="->", color=GREY), color=GREY)
a1.text(3500, 200, "above this speed, the supply voltage\nlimits how hard it can turn", color=GREY)
k = int(np.nanargmax(env.P_shaft))
a2.annotate(f"most power: {env.P_shaft[k] / 1e3:.1f} kW", (n[k], env.P_shaft[k] / 1e3), xytext=(n[k] + 600, 20),
            arrowprops=dict(arrowstyle="->", color=GREY), color=GREY)
a1.set_title("The most the Prius motor can give at each speed", loc="left")
fig.savefig("website/docs/img/home-prius-torque-power.png", bbox_inches="tight"); plt.close(fig)

fig, ax = plt.subplots(figsize=(9, 5.5), dpi=130)
X = np.broadcast_to(np.asarray(em.rpm, float)[None, :], em.efficiency.shape)
eff = np.where(np.isfinite(em.efficiency), 100 * em.efficiency, np.nan)
levels = [50, 80, 85, 88, 90, 92, 94, 95, 96, 97]
cs = ax.contourf(X, em.T_grid, eff, levels=levels, cmap="Greens", extend="max")
ax.plot(em.rpm, em.T_max, color="#222", lw=1.5)
pe, pn, pt = em.peak()
ax.plot([pn], [pt], "o", color="white", mec="#222")
ax.annotate(f"best: {100 * pe:.1f} %", (pn, pt), xytext=(pn + 500, pt + 60), color="#222",
            arrowprops=dict(arrowstyle="->", color="#222"))
cb = fig.colorbar(cs, ax=ax); cb.set_label("Efficiency (%): share of the electricity\nthat becomes motion")
ax.set_xlabel("Speed (revolutions per minute)"); ax.set_ylabel("Torque (N m)")
ax.set_title("How efficient the Prius motor is at every speed and torque it can reach", loc="left")
ax.spines[["top", "right"]].set_visible(False)
fig.savefig("website/docs/img/home-prius-efficiency.png", bbox_inches="tight"); plt.close(fig)
print("home pictures written")
