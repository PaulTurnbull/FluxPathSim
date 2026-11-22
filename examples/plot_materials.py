"""Review plots for the materials library (WP03 / CP1).

Run from the repository root:  python examples/plot_materials.py [output_dir]
Writes materials_bh.png, materials_mu.png, materials_loss.png, materials_magnets.png.
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from fluxpathsim import materials as mat
from fluxpathsim.materials import MU0, loss_points

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out"
OUT.mkdir(parents=True, exist_ok=True)

STEELS = ["M19-29G", "NO27-1450H", "NO20-1200H"]
MAGNETS = ["N42SH", "N38UH", "Y30BH"]
CAT = ["#2a78d6", "#eb6834", "#1baf7a"]                      # categorical slots 1-3
SEQ = ["#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#104281", "#0d366b"]  # light -> dark
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3de"

plt.rcParams.update({"font.size": 9, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True,
                     "grid.color": GRID, "grid.linewidth": 0.6, "axes.spines.top": False,
                     "axes.spines.right": False, "legend.frameon": False})


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=150)
    plt.close(fig)
    print("wrote", OUT / name)


# 1. B-H curves --------------------------------------------------------------
fig, ax = plt.subplots(figsize=(7, 4.2))
for name, c in zip(STEELS, CAT):
    bh = mat.steel(name).bh
    B = np.linspace(0.005, 2.8, 800)
    ax.plot(bh.H(B), B, color=c, lw=2, label=f"{name} (fit + extension)")
    ax.plot(bh.H_data, bh.B_data, "o", ms=4.5, mfc="white", mec=c, mew=1.5)
    ax.axhline(bh.B_last, color=c, lw=0.6, ls=":")
ax.set_xscale("log")
ax.set_xlim(10, 1e6)
ax.set_xlabel("H (A/m)")
ax.set_ylabel("B (T)")
ax.set_title("B-H curves: datasheet points (circles), PCHIP fit and saturation extension",
             loc="left", color=INK)
ax.legend(loc="upper left")
ax.text(1.2e5, 2.92, "dotted: start of the mu0-slope region", color=MUTED, fontsize=8)
save(fig, "materials_bh.png")

# 2. Relative permeability ----------------------------------------------------
fig, axs = plt.subplots(1, 2, figsize=(9, 3.6))
for name, c in zip(STEELS, CAT):
    bh = mat.steel(name).bh
    B = np.linspace(0.0, 2.6, 1000)
    axs[0].plot(B, bh.mu_r(B), color=c, lw=2, label=name)
    axs[1].plot(B, bh.dmu_dB(B) / MU0, color=c, lw=2, label=name)
axs[0].set_yscale("log")
axs[0].set_xlabel("B (T)")
axs[0].set_ylabel("mu_r = B / (mu0 H)")
axs[0].set_title("Relative permeability", loc="left", color=INK)
axs[0].legend()
axs[1].set_xlabel("B (T)")
axs[1].set_ylabel("d mu_r / dB (1/T)")
axs[1].set_title("Derivative used in the Newton Jacobian", loc="left", color=INK)
axs[1].set_yscale("symlog", linthresh=10)
save(fig, "materials_mu.png")

# 3. Loss fits ------------------------------------------------------------------
fig, axs = plt.subplots(1, 3, figsize=(12, 4), sharey=True)
for ax, name in zip(axs, STEELS):
    st = mat.steel(name)
    f, B, p = loss_points(st.loss_table)
    freqs = sorted(set(f))
    cols = SEQ[-len(freqs):]
    Bm = np.linspace(0.05, max(B) + 0.05, 300)
    for fj, c in zip(freqs, cols):
        i = f == fj
        ax.plot(B[i], p[i], "o", ms=4, mfc="white", mec=c, mew=1.3)
        ax.plot(Bm, st.loss_density(fj, Bm), color=c, lw=1.6, label=f"{fj:g} Hz")
    L = st.loss
    ax.set_yscale("log")
    ax.set_xlabel("B peak (T)")
    ax.set_title(f"{name}  (fit max err {100 * L.max_rel_error:.1f} %, {L.n_points} pts)",
                 loc="left", color=INK, fontsize=9)
    ax.legend(fontsize=7, loc="lower right")
axs[0].set_ylabel("Specific loss (W/kg)")
fig.suptitle("Iron loss: datasheet (circles) vs variable-coefficient Bertotti model (lines)",
             x=0.01, ha="left", color=INK)
save(fig, "materials_loss.png")

# 4. Magnets vs temperature ---------------------------------------------------------
fig, axs = plt.subplots(1, 2, figsize=(9, 3.6))
T = np.linspace(-40, 200, 241)
for name, c in zip(MAGNETS, CAT):
    m = mat.magnet(name)
    ok = T <= m.Tmax_C
    Br = np.array([m.Br(t) for t in T])
    Hcj = np.array([m.Hcj(t) for t in T]) / 1e3
    for ax, y in ((axs[0], Br), (axs[1], Hcj)):
        ax.plot(T[ok], y[ok], color=c, lw=2, label=name)
        ax.plot(T[~ok], y[~ok], color=c, lw=1, ls="--")
axs[0].set_ylabel("Br (T)")
axs[0].set_title("Remanence", loc="left", color=INK)
axs[1].set_ylabel("HcJ (kA/m)")
axs[1].set_title("Intrinsic coercivity (dashed: above Tmax)", loc="left", color=INK)
for ax in axs:
    ax.set_xlabel("Magnet temperature (degC)")
axs[0].legend()
save(fig, "materials_magnets.png")
