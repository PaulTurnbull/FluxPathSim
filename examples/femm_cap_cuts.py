"""P5: FEMM sideways flux through the Prius pole cap at each MEC cap-cell boundary (radial cut from the rotor
surface to the magnet top), mean of 8 poles, 5 q_1 positions, vs the MEC cap_t branches. Needs the q_1 --keep-ans
solutions staged at U."""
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
m = build_model(d); steel = d.materials.steel
pos = averaging_positions(sp, 5); n_cap = rp.info["n_cap"]
edges = np.linspace(-g.phi_OT, g.phi_OT, n_cap + 1)
Rr = g.inputs.Rr
tot = {}
for k in range(5):
    th = float(pos[k])
    sol = FF.read_ans(U + f"mtpa_q_1_pos{k}.ans")
    F = FF.Field(sol, th, 0.5 * (m.r_age_in + m.r_age_out)); tf = F.T.get_trifinder()
    mats = np.array([sol.label_material[i] if 0 <= i < len(sol.label_material) else "" for i in sol.label])
    iron = np.char.startswith(mats.astype(str), steel[:3])
    mags = [p for p in motor_patches(der.stator, der.rotor, math.degrees(th)) if p.kind == "magnet"]
    poles = sorted({p.index[0] for p in mags})
    snap = mec_snapshot(d, sp, rp, th, 0.0, 198.930198, k, 5)
    mec = {b.name: abs(b.flux_Wb) * 1e3 for b in snap.branches}
    for i in range(n_cap - 1):
        ph = edges[i + 1]
        vals = []
        for pole in poles:
            c = np.mean([np.mean(q.polygon, axis=0) for q in mags if q.index[0] == pole], axis=0)
            a = math.atan2(*c) + ph
            rr = np.linspace(Rr - 0.05, 60.0, 3000)
            e = tf(rr * np.sin(a), rr * np.cos(a))
            isfe = np.where(e >= 0, iron[np.maximum(e, 0)], False)
            j = 0
            while j < len(rr) - 1 and isfe[j + 1]: j += 1
            p1 = (rr[0] * math.sin(a), rr[0] * math.cos(a)); p2 = (rr[j] * math.sin(a), rr[j] * math.cos(a))
            vals.append((abs(F.flux_through(p1, p2, sol.depth_mm)) * 1e3, Rr - rr[j]))
        v = np.array(vals)
        tot.setdefault(i, []).append((v[:, 0].mean(), v[:, 1].mean(), mec.get(f"r.cap_t0_{i}", np.nan)))
print(f"cap_t branch (pole-frame angle deg; 0 = d-axis): FEMM |flux| / MEC |flux| mWb averaged over 5 positions, FEMM cap depth")
for i, v in tot.items():
    v = np.array(v)
    print(f"  cap_t0_{i:<2d} at {np.degrees(edges[i+1]):+6.2f} deg: FEMM {v[:,0].mean():.3f}  MEC {v[:,2].mean():.3f}  ratio {v[:,2].mean()/v[:,0].mean():.2f}   FEMM iron depth {v[:,1].mean():.2f} mm")
