"""P5: FEMM flux across the Prius q-axis rib at several radii (exact iron interval between the end barriers), all
8 ribs, 5 q_1 positions, vs the MEC rib branches. Needs the q_1 --keep-ans solutions staged at U."""
import math, sys, numpy as np
sys.path.insert(0, "examples")
from femm_field_compare import mec_snapshot
from benchmarks.femm import fields as FF
from benchmarks.femm.model import build_model
from fluxpathsim import api
from fluxpathsim.fluxmap import averaging_positions
from fluxpathsim.geometry.draw import motor_patches
from fluxpathsim.mec import machine
from fluxpathsim.model import derived
U = "/mnt/user-data/uploads/IPMSM-MEC/code/femm_runs/ref_v_prius2004/ans/"
d = api.load("benchmarks/ref_v_prius2004.ipm.json"); der = derived(d); g = der.rotor
sp, rp = machine.machine_parts(d, saturable=True)
m = build_model(d); L = d.stator.L_mm; kst = d.materials.kst
pos = averaging_positions(sp, 5); psi = g.inputs.psi
steel = d.materials.steel
radii = [72.0, 73.5, 75.0, 76.5, 78.0]
print("rib geometry:", {k: round(getattr(g.regions["q_rib"], k), 2) for k in ("width_mm", "length_mm")}, "OB r", round(math.hypot(*g.corners.OB), 2), "Rr", g.inputs.Rr)
rows = []
for k in range(5):
    th = float(pos[k])
    sol = FF.read_ans(U + f"mtpa_q_1_pos{k}.ans")
    F = FF.Field(sol, th, 0.5 * (m.r_age_in + m.r_age_out))
    tf = F.T.get_trifinder()
    mats = np.array([sol.label_material[i] if 0 <= i < len(sol.label_material) else "" for i in sol.label])
    iron = np.char.startswith(mats.astype(str), steel[:3])
    mags = [p for p in motor_patches(der.stator, der.rotor, math.degrees(th)) if p.kind == "magnet"]
    centres = sorted({p.index[0]: math.atan2(*np.mean([np.mean(q.polygon, axis=0) for q in mags if q.index[0] == p.index[0]], axis=0)) for p in mags}.items())
    snap = mec_snapshot(d, sp, rp, th, 0.0, 198.930198, k, 5)
    mec = {b.name: b.flux_Wb * 1e3 for b in snap.branches if b.name.startswith("r.rib")}
    for pole, a in centres:
        aq = a + psi                                      # q-axis on the right of this pole (drawing angle)
        for r in radii:
            # walk the arc at radius r across the q-axis; find the iron interval containing the q-axis
            angs = aq + np.linspace(-psi * 0.9, psi * 0.9, 4001)
            x, y = r * np.sin(angs), r * np.cos(angs)
            e = tf(x, y)
            isfe = np.where(e >= 0, iron[np.maximum(e, 0)], False)
            mid = len(angs) // 2
            if not isfe[mid]:
                continue
            lo = mid
            while lo > 0 and isfe[lo - 1]: lo -= 1
            hi = mid
            while hi < len(angs) - 1 and isfe[hi + 1]: hi += 1
            p1, p2 = (x[lo], y[lo]), (x[hi], y[hi])
            phi = F.flux_through(p1, p2, sol.depth_mm) * 1e3
            width = r * (angs[hi] - angs[lo])
            Bmean = abs(phi) * 1e-3 / (width * 1e-3 * L * 1e-3 * kst)
            rows.append((k, pole, r, width, abs(phi), Bmean, abs(mec.get("r.rib0_t", np.nan)), abs(mec.get("r.rib0_b", np.nan))))
import collections
print(f"{'pos':>3} {'r mm':>5} {'FEMM width':>10} {'FEMM |flux| mWb (8 ribs: mean, min, max)':>40} {'B iron':>6}   MEC rib_t / rib_b (mWb)")
by = collections.defaultdict(list)
for row in rows: by[(row[0], row[2])].append(row)
for (k, r), v in sorted(by.items()):
    f = np.array([x[4] for x in v]); w = np.mean([x[3] for x in v]); B = np.mean([x[5] for x in v])
    print(f"{k+1:3d} {r:5.1f} {w:10.2f} {f.mean():20.3f} {f.min():8.3f} {f.max():8.3f} {B:6.2f}   {v[0][6]:.3f} / {v[0][7]:.3f}")
