"""WP14 / CP5 evidence: the nonlinear (saturable) motor network at no load.

Writes docs/noload_report.md and the B-coloured cross-sections
docs/noload_B_ref_v.png and docs/noload_B_ref_i.png:

  1. Prius no-load flux linkage and back-EMF vs the ORNL measurement,
  2. bridge-model comparison (D41) against the full nonlinear model,
  3. magnet flux split (S3 leakage-factor revisit),
  4. peak B per region, bridge B, magnet operating point,
  5. torque cross-check (flux linkage vs virtual work),
  6. solve statistics vs the 20 ms target.

    python examples/noload_report.py
"""

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim.model import MotorDesign  # noqa: E402
from fluxpathsim.mec import builder, machine  # noqa: E402
from fluxpathsim.mec.plot import default_draw_angle  # noqa: E402

DESIGNS = {"Ref-V Prius": "ref_v_prius2004.ipm.json", "Ref-I": "ref_i_oilpump.ipm.json"}
PSI1_MEASURED = 49.5 * math.sqrt(2) / (2 * math.pi * 1000 / 60 * 4)         # ORNL 85.7 V LL rms at 1000 rpm
E_LL_MEASURED = {1000: 85.7, 5998: 539.8}


def flux_split(sol, k: int = 0) -> dict:
    """Magnet flux of pole k and where it goes (KCL at the pole cap): bridges, barriers, post, gap."""
    f = lambda pre: sum(abs(sol.flux(b.name)) for b in sol.network.branches
                        if b.name.startswith(f"r.{pre}{k}") and (b.name[len(f"r.{pre}{k}"):][:1] in ("", "_")))
    mag = f("magnet") + f("slotair")
    out = {"magnet": mag, "bridges": f("bridge"), "barriers": f("barrier"), "post": f("post")}
    out["gap"] = mag - out["bridges"] - out["barriers"] - out["post"]
    return out


def main():
    L = ["# WP14 / CP5: nonlinear motor network at no load", "",
         "CP5 closed Nov 14, 2026 (D51): saturable bridges are the default bridge model; magnet-reduction "
         "default ratio 2:1; S3 leakage rule replaced; Ref-V magnet changed to an N28EH-class grade.", "",
         "Saturable network (D50): stator tooth tips, bodies and yoke; rotor pole cap (radial and tangential "
         "branches), q-axis rib (two halves), rotor yoke, **bridges and center post** all on the steel's B-H "
         "curve (M19-29G, stacking factor applied). Magnets linear at Tm. Solved with the WP13 mesh Newton "
         "solver. No-load quantities are taken over one electrical period (48 rotor positions).", ""]

    nl_all, sp_all = {}, {}
    for name, f in DESIGNS.items():
        d = MotorDesign.load(ROOT / "benchmarks" / f)
        sp, rp = machine.machine_parts(d)
        nl_all[name], sp_all[name] = machine.no_load(sp, rp, n=48), (d, sp, rp)

    # 1. Prius back-EMF
    nl = nl_all["Ref-V Prius"]
    d, sp, rp = sp_all["Ref-V Prius"]
    _, lin_rp = None, machine.machine_parts(d, saturable=False)
    nl_lin = machine.no_load(*lin_rp, n=48)
    # magnet-grade comparison: the same network with the CP5-review grade N38UH (magnet MMF scaled by Br)
    def psi_with_Br(Br):
        sp2, rp2 = machine.machine_parts(d)
        k = Br / rp2.info["Br_T"]
        for br in rp2.net.branches:
            if br.name.startswith("magnet"):
                br.Fs *= k
        return machine.no_load(sp2, rp2, n=48).psi_1

    from fluxpathsim.model import _magnet_state
    n38 = _magnet_state(d.model_copy(update={"materials": d.materials.model_copy(update={"magnet": "N38UH"})}))
    psi_n38 = psi_with_Br(n38.Br_T)
    L += ["## 1. Prius no-load flux linkage and back-EMF vs ORNL", "",
          f"Measured (ORNL/TM-2006/423 Table 3.4, magnets at about 25 degC): 85.7 V line-line rms at 1000 rpm "
          f"-> fundamental phase flux linkage psi_1 = {PSI1_MEASURED * 1e3:.1f} mWb (assuming a sinusoidal "
          f"waveform). Model magnets: **N28EH** at 25 degC, Br {rp.info['Br_T']:.3f} T (estimated grade, D51).", "",
          "| Model | psi_1 (mWb) | vs measured | E LL rms at 1000 rpm (V) | E LL rms at 5998 rpm (V) |",
          "|---|---|---|---|---|"]
    for label, x in (("Linear (bridges as 2.0 T flux sources)", nl_lin), ("**Nonlinear (WP14)**", nl)):
        e1, e6 = x.back_emf(1000), x.back_emf(5998)
        L.append(f"| {label} | {x.psi_1 * 1e3:.1f} | {x.psi_1 / PSI1_MEASURED - 1:+.1%} | {e1['E_LL_rms_V']:.1f} | "
                 f"{e6['E_LL_rms_V']:.1f} |")
    L.append(f"| Measured | {PSI1_MEASURED * 1e3:.1f} | | {E_LL_MEASURED[1000]} | {E_LL_MEASURED[5998]} |")
    thd = math.sqrt(sum(v * v for v in nl.harmonics.values()))
    L += ["", f"Nonlinear phase flux-linkage harmonics (relative to the fundamental): "
          + ", ".join(f"{h}{'rd' if h == 3 else 'th'} {v:.1%}" for h, v in list(nl.harmonics.items())[:6])
          + f"; total {thd:.1%}.", "",
          "### Magnet grade (CP5 decision, D51)", "",
          f"With the grade first estimated, N38UH (Br {n38.Br_T:.3f} T at 25 degC), the nonlinear model gave "
          f"psi_1 = {psi_n38 * 1e3:.1f} mWb ({psi_n38 / PSI1_MEASURED - 1:+.0%}); saturation removed only 6.5 % of "
          "the linear excess. The MEC matches the measurement with Br of about 1.01 T. Paul's review: early-2000s "
          "traction designs, worried about demagnetization, used high heavy-rare-earth grades with low Br, some "
          "below 1.0 T. Ref-V now uses an N28EH-class grade (IEC 60404-8-1 REFeB 210/240, Br 1.06 T at 20 degC), "
          "marked estimated. The remaining "
          f"{nl.psi_1 / PSI1_MEASURED - 1:+.1%} is within the +-10 % target and is left for the CP8 torque "
          "comparison and the P5 FEMM study (other candidates: vertex leakage, 3D end effects, estimated inputs).",
          "", "| Br at 25 degC (T) | psi_1 (mWb) | vs measured |", "|---|---|---|"]
    for Br in (n38.Br_T, 1.15, rp.info["Br_T"], 1.01):
        v = psi_with_Br(Br)
        L.append(f"| {Br:.3f}{' (N38UH)' if Br == n38.Br_T else ' (N28EH)' if Br == rp.info['Br_T'] else ''} | "
                 f"{v * 1e3:.1f} | {v / PSI1_MEASURED - 1:+.1%} |")
    L += [""]

    # 2. bridge-model comparison (D41)
    L += ["## 2. Bridge-model comparison (D41)", "",
          "No-load psi_1 with each bridge treatment, relative to the full nonlinear model (saturable iron and "
          "saturable bridges). 'Magnet reduction' removes the bridges and narrows each magnet by the strip that "
          "saturates them (Paul's rule): fixed 2:1 (default since CP5, D51) or B_sat / Br. **CP5 decision (D51):** "
          "saturable bridges are the default; the other treatments remain as options.", "",
          "| Design | Iron | Bridges | psi_1 (mWb) | vs full nonlinear |", "|---|---|---|---|---|"]
    for name, f in DESIGNS.items():
        d = sp_all[name][0]
        ref = nl_all[name].psi_1
        cases = [(True, "saturable", {}, "saturable (reference)"),
                 (True, "flux_source", {}, "flux source, 2.0 T"),
                 (True, "magnet_reduction", {"bridge_ratio": None}, "magnet reduction, B_sat/Br"),
                 (True, "magnet_reduction", {}, "magnet reduction, 2:1 (default)"),
                 (False, "flux_source", {}, "flux source, 2.0 T"),
                 (False, "magnet_reduction", {"bridge_ratio": None}, "magnet reduction, B_sat/Br"),
                 (False, "magnet_reduction", {}, "magnet reduction, 2:1 (default)")]
        for sat, bm, kw, label in cases:
            x = nl_all[name] if (sat and bm == "saturable") else machine.no_load(
                *machine.machine_parts(d, saturable=sat, bridge_model=bm, **kw), n=48)
            L.append(f"| {name} | {'saturable' if sat else 'linear mu_r(1 T)'} | {label} | {x.psi_1 * 1e3:.2f} | "
                     f"{x.psi_1 / ref - 1:+.1%} |")
    L += [""]

    # 3-4. flux split, peak B, bridges, magnets
    L += ["## 3. Magnet flux split at the d-axis position (S3 revisit)", "",
          "Per pole, from KCL at the pole cap (nonlinear model).", "",
          "| Design | Magnet flux (mWb) | Bridges | Barriers | Center post | Gap |", "|---|---|---|---|---|---|"]
    from fluxpathsim.model import derived
    rule_rows = []
    for name in DESIGNS:
        d, sp, rp = sp_all[name]
        sol = builder.flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0).solution
        s = flux_split(sol)
        m = s["magnet"]
        L.append(f"| {name} | {m * 1e3:.3f} | {s['bridges'] / m:.1%} | {s['barriers'] / m:.1%} | {s['post'] / m:.1%} "
                 f"| **{s['gap'] / m:.1%}** |")
        est = derived(d).noload
        phi_m = est.phi_pole_Wb                                      # new rule (D51)
        rule_rows.append((name, s["gap"], phi_m))
    L += ["", "**CP5 decision (D51):** the S3 default rule (wt, hy proposals) replaces the fixed leakage factor 0.85 "
          "by the saturated bridge / post flux (2.0 T) plus a 5 % end-barrier allowance:", "",
          "| Design | Network gap flux (mWb) | New S3 estimate (mWb) | Ratio |", "|---|---|---|---|"]
    for name, g, e in rule_rows:
        L.append(f"| {name} | {g * 1e3:.3f} | {e * 1e3:.3f} | {e / g:.3f} |")
    L += ["", "The fixed 0.85 overestimated the gap flux by about 10 % (Ref-V) and 20 % (Ref-I). The estimate only "
          "proposes default tooth and yoke widths; both reference designs enter them explicitly.", ""]
    L += ["", "## 4. Peak flux density at no load", "",
          "Maximum |B| over the branches of each region and over the electrical period.", "",
          "| Region | " + " | ".join(DESIGNS) + " |", "|---|" + "---|" * len(DESIGNS)]
    groups = [g for g in machine.REGION_GROUPS.values()]
    for g in groups:
        vals = [nl_all[n].peak_B.get(g) for n in DESIGNS]
        if all(v is None for v in vals):
            continue
        L.append(f"| {g} | " + " | ".join("—" if v is None else f"{v:.2f} T" for v in vals) + " |")
    for name in DESIGNS:
        x = nl_all[name]
        br = sorted(set(round(v, 3) for v in x.bridge_B.values()))
        mg = sorted(set(round(v, 3) for v in x.magnet_B.values()))
        L.append("")
        L.append(f"{name}: bridge B at the d-axis position {', '.join(f'{v:.2f}' for v in br)} T; magnet "
                 f"B {', '.join(f'{v:.2f}' for v in mg)} T (Br {sp_all[name][2].info['Br_T']:.2f} T). The q-axis "
                 "rib carries no flux at no load: the bridge flux of adjacent poles passes from one bridge to the "
                 "next across the rib top.")
    L += ["", "Rotor yoke (Prius 1.85 T): the WP11 lumped branch carries a whole magnet's bottom-face flux "
          "through the region's mean width. Physically that flux builds up along the magnet towards the q-axis, "
          "where the section is widest, so the lumped branch likely overstates the yoke's B and MMF drop. A "
          "candidate refinement (split the yoke along the magnet), noted for CP5; it would raise psi_1, not "
          "lower it.", ""]

    # 5. torque cross-check
    L += ["## 5. Torque cross-check", "",
          "Average over one electrical period (61 positions) of T = 3/2 p (lambda_d i_q - lambda_q i_d) and of "
          "the virtual-work torque dW'/dtheta at constant phase currents (central difference). The two must "
          "agree on average (energy balance); the virtual-work torque also contains the ripple. Nonlinear "
          "model.", "",
          "| Design | id (A) | iq (A) | T flux linkage (N m) | T virtual work (N m) | difference | ripple p-p (N m) |",
          "|---|---|---|---|---|---|---|"]
    for name, pts in (("Ref-V Prius", [(0, 150), (-150, 200), (-230, 230)]), ("Ref-I", [(0, 20), (-20, 30), (-32, 32)])):
        _, sp, rp = sp_all[name]
        for i_d, i_q in pts:
            tc = machine.torque_check(sp, rp, i_d, i_q)
            L.append(f"| {name} | {i_d} | {i_q} | {tc.T_dq_avg:.2f} | {tc.T_coenergy_avg:.2f} | {tc.rel_diff:.2%} | "
                     f"{tc.cogging_pk_pk:.1f} |")
    L += ["", "The MEC's air-gap permeances are piecewise linear in rotor angle, so its virtual-work torque has "
          "corners at slot-harmonic positions and overstates the ripple; the average is what v1 uses. Sample "
          "counts that are multiples of the slot-harmonic order alias the ripple into the average (24 positions "
          "gave a 36 % error on the Prius), hence the prime count.", ""]

    # 6. timing
    L += ["## 6. Solve statistics (no load, per rotor position)", "",
          "| Design | nodes | branches | saturable | Newton iterations (mean / max) | time per solve, mean (ms) |",
          "|---|---|---|---|---|---|"]
    for name in DESIGNS:
        d, sp, rp = sp_all[name]
        x = nl_all[name]
        sol = builder.flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0).solution
        net = sol.network
        L.append(f"| {name} | {len(net.topology().nodes)} | {len(net.branches)} | "
                 f"{sol.info['saturable_branches']} | {np.mean(x.iterations):.1f} / {max(x.iterations)} | "
                 f"{np.mean(x.solve_ms):.1f} |")
    L += ["", "Time includes assembling the network for the rotor position. Target: 20 ms.", ""]

    # figures
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from fluxpathsim.geometry.draw import draw_cross_section

    for name, fn in (("Ref-V Prius", "noload_B_ref_v.png"), ("Ref-I", "noload_B_ref_i.png")):
        d, sp, rp = sp_all[name]
        th = default_draw_angle(sp)
        sol = builder.flux_linkage(sp, rp, th, 0.0, 0.0).solution
        fig, ax = plt.subplots(figsize=(8.5, 6.5))
        draw_cross_section(d, view="sector", ax=ax, B=machine.full_machine_keys(sol.by_key(), sp, rp),
                           rotor_angle_deg=math.degrees(th),
                           window=(-sp.tau / 2, sp.sector_angle - sp.tau / 2),
                           title=f"{name}: flux density at no load (nonlinear MEC, branch values)")
        fig.savefig(ROOT / "docs" / fn, dpi=130, bbox_inches="tight")
        plt.close(fig)
    L += ["## Figures", "", "`docs/noload_B_ref_v.png`, `docs/noload_B_ref_i.png`: modelled sector coloured by "
          "each MEC branch's |B| at no load (one rotor position).", ""]

    text = "\n".join(L)
    (ROOT / "docs" / "noload_report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
