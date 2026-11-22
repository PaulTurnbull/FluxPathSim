"""P5: flux across the rotor surface per MEC surface node (pole-cap cells, cap edges, rib tops), FEMM vs MEC, Prius q_1
(id 0, iq Imax), 5 positions, FEMM mean of 8 poles (polarity-corrected). FEMM: L (A(phi1) - A(phi2)) just inside the
rotor surface; MEC: sum of the air-gap branches on the node. Needs the q_1 --keep-ans solutions staged at U."""
import collections, math, sys
import numpy as np
from benchmarks.femm import fields as FF
from benchmarks.femm.model import build_model
from fluxpathsim import api
from fluxpathsim.fluxmap import averaging_positions
from fluxpathsim.geometry.draw import motor_patches
from fluxpathsim.mec import builder, machine
from fluxpathsim.model import derived

U = sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/IPMSM-MEC/code/femm_runs/ref_v_prius2004/ans/"
d = api.load("benchmarks/ref_v_prius2004.ipm.json"); der = derived(d); g = der.rotor
sp, rp = machine.machine_parts(d, saturable=True)
assert sp.antiperiodic, "image folding below assumes an anti-periodic sector"
m = build_model(d); L = d.stator.L_mm; Rr = g.inputs.Rr
pos = averaging_positions(sp, 5)
# surface spans per node (rotor frame, pole 0 centred at 0), merged
spans = collections.OrderedDict()
for node, a, b in rp.surface:
    lo, hi = spans.get(node, (a, b))
    spans[node] = (min(lo, a, b), max(hi, a, b))
res = collections.defaultdict(list)
for k in range(5):
    th = float(pos[k])
    sol = FF.read_ans(U + f"mtpa_q_1_pos{k}.ans")
    F = FF.Field(sol, th, 0.5 * (m.r_age_in + m.r_age_out))
    mags = [p for p in motor_patches(der.stator, der.rotor, math.degrees(th)) if p.kind == "magnet"]
    poles = sorted({p.index[0] for p in mags})
    pol = {p.index[0]: p.polarity for p in mags}
    cen = {q: math.atan2(*np.mean([np.mean(p.polygon, axis=0) for p in mags if p.index[0] == q], axis=0)) for q in poles}
    s = builder.flux_linkage(sp, rp, th, 0.0, 198.930198).solution
    mec = collections.defaultdict(float)
    for j, b in enumerate(s.network.branches):
        if b.name.startswith("gap"):
            node = b.b.split(".", 1)[1]
            if node.endswith("~"):                                   # image one pole on: by anti-periodicity the
                mec[node[:-1]] -= s.phi[j] * 1e3                     # matching outside tooth sends minus this into node
            else:
                mec[node] += s.phi[j] * 1e3                          # stator -> rotor node
    r = Rr - 0.02
    for node, (a1, a2) in spans.items():
        vals = []
        for q in poles:
            p1 = (r * math.sin(cen[q] + a1), r * math.cos(cen[q] + a1))
            p2 = (r * math.sin(cen[q] + a2), r * math.cos(cen[q] + a2))
            vals.append(F.flux_through(p1, p2, sol.depth_mm) * 1e3 * pol[q] * pol[poles[0]])
        res[node].append((np.mean(vals), mec.get(node, 0.0), a1, a2))
# global sign so that FEMM and MEC agree in sign on the largest cell
names = list(spans)
fm = np.array([np.mean([v[0] for v in res[n]]) for n in names]); mm = np.array([np.mean([v[1] for v in res[n]]) for n in names])
sgn = 1.0 if np.dot(fm, mm) >= 0 else -1.0
print(f"{'node':7s} {'span (pole-frame deg)':>22s} {'FEMM mWb':>9s} {'MEC mWb':>9s} {'MEC-FEMM':>9s}")
for n, f, mv in zip(names, fm * sgn, mm):
    a1, a2 = res[n][0][2], res[n][0][3]
    print(f"{n:7s} {math.degrees(a1):+9.2f} .. {math.degrees(a2):+7.2f}  {f:9.3f} {mv:9.3f} {mv - f:+9.3f}")
print(f"sums: FEMM {np.sum(fm * sgn):.3f}  MEC {np.sum(mm):.3f}")
