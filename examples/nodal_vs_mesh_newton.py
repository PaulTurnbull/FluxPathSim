"""CP3 evidence: undamped Newton-Raphson on a saturating circuit, nodal vs mesh form.

Circuit: coil MMF F -> iron core (M19, 200 mm x 4 cm2) -> node X; from X back to the
coil two parallel paths: a 0.5 mm air gap (4 cm2) and a thin saturable bridge
(2 mm x 0.1 cm2, like a rotor bridge). Plain Newton from a zero start, no damping,
tolerance 1e-9 on the relative residual, at most 60 iterations. This only
illustrates the finding; the WP13 solver will add damping and fallbacks.

Credit: Roy Schultz (Ford, GE) identified this behaviour in the mid-1990s, before
the published comparisons (Derbas et al. 2009, Bash et al. 2010). Decision D38.

    python examples/nodal_vs_mesh_newton.py   [output.md]
"""

import math
import sys
from pathlib import Path

import numpy as np

from fluxpathsim import materials

MU0 = 4e-7 * math.pi
BH = materials.library().steel("M19-29G").bh
CORE = (0.200, 4e-4)
BRIDGE = (0.002, 1e-5)
RG = 0.5e-3 / (MU0 * 4e-4)


def phi_of_F(F, l, A):            # nodal branch law: flux from MMF drop
    H = F / l
    B = float(np.sign(H) * BH.B(abs(H)))
    dB = A / l * float(MU0 if abs(B) > 2.5 else 1 / BH.dH_dB(abs(B)))
    return A * B, dB


def F_of_phi(phi, l, A):          # mesh branch law: MMF drop from flux
    B = phi / A
    return l * float(np.sign(B) * BH.H(abs(B))), l / A * float(BH.dH_dB(abs(B)))


def nodal(F, it_max=60):
    """Unknowns: psi_1 (core inlet; coil from ground with negligible reluctance -> psi_1 = F) and psi_X."""
    x = 0.0                                       # psi_X
    for it in range(1, it_max + 1):
        pc, dpc = phi_of_F(F - x, *CORE)          # core flux 1 -> X
        pb, dpb = phi_of_F(x, *BRIDGE)            # bridge X -> 0
        r = pc - x / RG - pb                      # KCL at X
        if abs(r) <= 1e-9 * max(abs(pc), 1e-12) and it > 1:
            return it, x
        J = -dpc - 1 / RG - dpb
        x -= r / J
        if not math.isfinite(x):
            return None, x
    return None, x


def mesh(F, it_max=60):
    """Unknowns: loop 1 (coil-core-gap) flux a, loop 2 (gap-bridge) flux b; gap flux a - b, bridge b."""
    a = b = 0.0
    for it in range(1, it_max + 1):
        Fc, dFc = F_of_phi(a, *CORE)
        Fb, dFb = F_of_phi(b, *BRIDGE)
        r1 = Fc + RG * (a - b) - F
        r2 = -RG * (a - b) + Fb
        if max(abs(r1), abs(r2)) <= 1e-9 * F and it > 1:
            return it, a
        J = np.array([[dFc + RG, -RG], [-RG, RG + dFb]])
        d = np.linalg.solve(J, [r1, r2])
        a, b = a - d[0], b - d[1]
        if not (math.isfinite(a) and math.isfinite(b)):
            return None, a
    return None, a


def main(out: Path | None):
    rows = ["| Coil MMF (A) | Core B (T) | Bridge B (T) | Nodal Newton iterations | Mesh Newton iterations |",
            "|---|---|---|---|---|"]
    for F in (50, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000):
        itn, _ = nodal(F)
        itm, a = mesh(F)
        Bc = a / CORE[1] if itm else float("nan")
        # bridge flux from the converged mesh solution
        Fb = F - F_of_phi(a, *CORE)[0] if itm else float("nan")
        Bb = float(np.sign(Fb) * BH.B(abs(Fb) / BRIDGE[0])) if itm else float("nan")
        rows.append(f"| {F} | {Bc:.2f} | {Bb:.2f} | {itn if itn else 'no convergence (60)'} | "
                    f"{itm if itm else 'no convergence (60)'} |")
    text = "\n".join(["# Undamped Newton: nodal vs mesh (CP3 evidence)", "", __doc__.strip().split("\n\n")[1], "",
                      *rows, "", __doc__.strip().split("\n\n")[2], ""])
    print(text)
    if out:
        out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "docs" /
         "nodal_vs_mesh_newton.md")
