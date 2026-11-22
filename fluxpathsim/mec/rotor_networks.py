"""Rotor networks (WP11 bar, WP12 V) for the rotor-part interface of :mod:`fluxpathsim.mec.builder` (D31).

One builder serves both v1 topologies (a bar is a V with zero tilt and one piece,
as in the WP05 geometry). Per pole (pole k centred at c_k = 2 psi k in the rotor
frame, psi = pi / poles, polarity (-1)^k), built from the WP05 regions:

Nodes
  ``A{k}_{i}``  pole-cap surface segments (i = 0 .. n_cap-1, left to right; odd count)
  ``MT{k}``     magnet top face (bar); ``MTL{k}``, ``MTR{k}`` left / right magnet tops (V)
  ``YC{k}``     rotor yoke under the pole centre (= magnet bottom faces)
  ``QT{k}``, ``QM{k}``, ``QB{k}``  q-axis rib on the left of pole k: top (surface), middle,
                bottom (on the yoke). Rib k + 1 is on the right; the sector's last rib is the
                (anti-)periodic image of rib 0.

Branches (flux path, region, iron mu_r)
  cap radial     MT -> A_i     cap thickness along the ray to the magnet-top boundary
                               (flat for a bar, the tilted faces and the post top for a V),
                               segment width; the centre segment of a V feeds both magnets
  cap tangential A_i -> A_i+1  segment arc at mid-cap radius, cap thickness  (q-axis path)
  magnet         YC -> MT      lm, magnet width x L, MMF +-Hc lm (polarity)  (linear, D17)
  slot air       YC -> MT      lm, unfilled slot width (D30)
  bridge         A_edge -> QT  see below
  center post    A_mid -> YC   V with tc > 0; see below
  barrier air    A_edge -> QM  WP05 barrier region (end-pocket leakage)
  rib            QT -> QM -> QB  WP05 q-rib region, two halves                  (q-axis path)
  rotor yoke     YC -> QB (both sides)  half the WP05 rotor-yoke region

The air triangles at the inner ends of V magnets are not modelled (small leakage in
parallel with the post).

Surface tiling (rotor frame, per pole; D89): left rib top [c - psi, c - phi_OB] -> QT_k, cap
segments over [c - phi_OT, c + phi_OT], mirrored on the right. The **bridge spans** [phi_OT, phi_OB]
(the rotor surface over the end barriers) get **no air-gap window**: the iron there is the bridge,
saturated by magnet leakage, over the barrier air, so flux entering it meets an effective gap of
g + tb + barrier rather than g (P5 study, D89; tables in ``docs/ld_sensitivity_groups.md``). With
``bridge_span_gap=True`` the v1 tiling is kept for comparison: each bridge span joined half to the cap
edge and half to the rib top (``BRIDGE_SPAN_TO_CAP``); that overstated Ld and Lq by about 10-20 %.

Iron: linear (mu_r of the steel at 1.0 T, D40) or, with ``saturable=True`` (WP14, D50), every
cap, rib and rotor-yoke branch follows the steel's B-H curve. Bridges and center post:

* ``bridge_model="saturable"`` (default when ``saturable``): reluctance branches on the
  steel's B-H curve (length and section from WP05), so the solver finds their flux.
* ``bridge_model="flux_source"`` (default for the linear model): fixed flux sources B_sat t L kst (B_sat = 2.0 T),
  cap -> rib (bridges) and cap -> yoke (post) for a north pole, scaled with the magnet
  fill fraction; no incremental permeance.
* ``bridge_model="magnet_reduction"`` (Paul Turnbull's rule, D41): bridges and post removed,
  each magnet narrowed by the strip that saturates them,
  dw = ratio (tb + tc / 2) kst per magnet (bar: 2 ratio tb kst). Default ratio 2.0 (2 mm of magnet
  per 1 mm of bridge, Paul's rule; CP5, D51: closer to the nonlinear model than B_sat / Br because
  real bridges run above 2.0 T); ``bridge_ratio=None`` gives B_sat / Br at Tm. The strip becomes slot air.
* ``bridge_model="linear"``: plain reluctances at mu_r(B_sat) (for comparison only: no flux
  limit, so they short the magnet).

Magnets are linear (Br, mu_r at Tm; Hc = Br / (mu0 mu_r)).
"""

from __future__ import annotations

import math

import numpy as np

from fluxpathsim.mec.segments import DEFAULT_SEGMENTS, add_depth_chain, face_nodes, nodes_under_ray

from fluxpathsim.geometry.rotor import _ray_hit
from fluxpathsim.mec.builder import RotorPart, StatorPart
from fluxpathsim.mec.network import MU0, Network

BRIDGE_SPAN_TO_CAP = 0.5   # v1 tiling only (bridge_span_gap=True): share of each bridge span tied to the cap edge
B_BRIDGE_LINEAR_T = 2.0      # bridges / post taken as saturated at this flux density in the linear model
B_IRON_LINEAR_T = 1.0
BRIDGE_MODELS = ("flux_source", "linear", "magnet_reduction", "saturable")


def _pt(r: float, phi: float) -> tuple:
    return (r * math.sin(phi), r * math.cos(phi))


def _rot(p, phi: float) -> tuple:
    """Rotate a pole-frame point (x, y) to a pole centred at phi."""
    c, s = math.cos(phi), math.sin(phi)
    return (p[0] * c + p[1] * s, -p[0] * s + p[1] * c)


def single_layer_rotor_part(design, sp: StatorPart, mu_r_iron: float | None = None,
                            mu_r_bridge: float | None = None, n_cap: int | None = None,
                            include_magnets: bool = True, bridge_model: str | None = None,
                            B_bridge_T: float = B_BRIDGE_LINEAR_T, bridge_ratio: float | None = 2.0,
                            saturable: bool = False, bh=None, n_yoke: int | None = DEFAULT_SEGMENTS,
                            n_top: int | None = DEFAULT_SEGMENTS, bridge_span_gap: bool = False) -> RotorPart:
    """Rotor part for a bar or single-V rotor: linear (default) or with saturable iron (``saturable``, WP14).
    ``bh`` overrides the steel's B-H curve for the saturable branches. Default bridge model: "saturable"
    for a saturable rotor, "flux_source" for a linear one.

    Magnet-face segmentation (D83, :mod:`fluxpathsim.mec.segments`; default 3 per face; 0 or None for the v1 network):

    ``n_yoke``: None / 0 keeps the v1 rotor yoke (both magnet bottoms on one node YC, two
    yoke branches YC -> rib bottoms, each half the WP05 rotor-yoke region). An integer n splits each magnet's bottom
    face into n segments, each with its own node ``Y{k}{L|R}{j}`` (j = 0 at the V tip) carrying 1/n of the magnet
    and slot air; the yoke becomes a chain rib bottom QB - Y..(n-1) - .. - Y..0 - YT{k} (V tip) - .. - QB, so the
    magnet flux joins the yoke progressively along the face, as in FEA. Each chain branch runs between consecutive
    nodes; its section is the radial iron depth to the shaft at its midpoint (|P| - Rsh) x L x kst. The center post
    lands on YT. A bar rotor gets 2n segments across its one face (YT in the middle).

    ``n_top``: None / 0 keeps one magnet-top node per magnet (every cap radial branch on it, so the node
    joins the whole magnet top like an ideal conductor). An integer n splits each magnet top face into n nodes
    ``T{k}{L|R}{j}`` (j = 0 at the V tip), each magnet segment j joining bottom j (or YC) to top j; each cap radial
    branch lands on the top node under the point where its ray meets the magnet top. With both options set they must
    be equal.

    ``bridge_span_gap``: False (default, D89) gives the rotor surface over the end barriers no air-gap window;
    True restores the v1 tiling (bridge spans joined half to the cap edge, half to the rib top) for comparison."""
    from fluxpathsim import materials
    from fluxpathsim.model import _magnet_state, derived

    der = derived(design)
    g = der.rotor
    if g is None:
        raise ValueError("Rotor geometry is invalid; see check().")
    if bridge_model is None:
        bridge_model = "saturable" if saturable else "flux_source"
    if bridge_model not in BRIDGE_MODELS:
        raise ValueError(f"bridge_model must be one of {', '.join(BRIDGE_MODELS)}.")
    steel = materials.library().steel(design.materials.steel).bh
    curve = bh if bh is not None else steel
    iron_bh = curve if saturable else None
    mu_i = float(steel.mu_r(B_IRON_LINEAR_T)) if mu_r_iron is None else mu_r_iron
    mu_b = float(steel.mu_r(B_bridge_T)) if mu_r_bridge is None else mu_r_bridge
    mag = _magnet_state(design)
    if mag is None:
        raise ValueError("Unknown magnet grade.")
    L = design.stator.L_mm * 1e-3
    kst = design.materials.kst
    r = g.inputs
    is_v = r.topology == "V"
    Rr, psi = r.Rr * 1e-3, r.psi
    p_ot, p_ob = g.phi_OT, g.phi_OB
    c = g.corners
    fill = r.fill if include_magnets else 0.0
    poles_sec = int(round(sp.sector_angle / (2 * psi)))
    if abs(poles_sec * 2 * psi - sp.sector_angle) > 1e-9:
        raise ValueError("The modelled sector is not a whole number of poles.")
    if n_cap is None:
        n_cap = max(3, int(round(2 * p_ot / (sp.tau / 2))))
    if n_top:
        n_cap = max(n_cap, 4 * n_top + 1)                        # at least two cap cells per magnet-top node
    n_cap += 1 - n_cap % 2                                       # odd: one segment on the d-axis
    R = g.regions
    tb = R["bridge"].width_mm * 1e-3
    tc = (R["center_post"].width_mm * 1e-3) if "center_post" in R else 0.0

    # magnet-top boundary (pole frame, mm): OT_L - IT_L - IT_R - OT_R
    mir = lambda q: (-q[0], q[1])
    top = [mir(c.OT), mir(c.IT), c.IT, c.OT]

    def t_cap(ph):
        """Cap thickness (m) along the ray at angle ph: rotor surface minus the magnet-top boundary."""
        for a, b in zip(top[:-1], top[1:]):
            hit = _ray_hit(ph, a, b)
            if hit is not None:
                return Rr - hit * 1e-3
        return Rr - math.hypot(*c.OT) * 1e-3

    edges = np.linspace(-p_ot, p_ot, n_cap + 1)
    mids = 0.5 * (edges[1:] + edges[:-1])
    dphi = edges[1] - edges[0]

    # magnet pieces: (suffix, top-node name template, width of the slot, magnet width, xy of the top-face centre)
    w_slot = r.wm * 1e-3 * (1.0 if is_v else 1.0)                 # per piece (V) / whole (bar)
    ratio = (B_bridge_T / mag.Br_T) if bridge_ratio is None else bridge_ratio
    if is_v:
        strip = ratio * (tb + tc / 2) * kst                         # per magnet
        pieces = [("L", -1), ("R", +1)]
    else:
        strip = 2 * ratio * tb * kst
        pieces = [("", 0)]
    w_mag = fill * w_slot
    if bridge_model == "magnet_reduction" and w_mag > 0:
        w_mag = max(0.0, w_mag - strip)
    lm = r.lm * 1e-3
    n_yoke, n_top = (n_yoke or None), (n_top or None)
    if n_yoke and n_top and n_yoke != n_top:
        raise ValueError("n_yoke and n_top must be equal when both are set.")
    n_seg = n_top or n_yoke or 1

    net = Network("V rotor" if is_v else "bar rotor")
    xy: dict = {}
    surface = []
    rel = lambda length, area, mu: length / (MU0 * mu * area)
    sat_scale = r.fill if include_magnets else 0.0               # saturating flux scales with the magnet

    for k in range(poles_sec):
        ck = 2 * psi * k
        sgn = 1.0 if k % 2 == 0 else -1.0
        A = [f"A{k}_{i}" for i in range(n_cap)]
        YC = f"YC{k}"
        QTl, QMl = f"QT{k}", f"QM{k}"
        QTr, QMr = f"QT{k + 1}", f"QM{k + 1}"
        tops = {s: (f"MT{s}{k}" if is_v else f"MT{k}") for s, _ in pieces}

        # magnets and slot air (YC -> MT is outward for a north pole)
        bottoms = {}                                               # piece -> [(node, xy pole-frame mm)]
        top_nodes = {}                                             # piece -> [node] (j = 0 at the V tip / bar left)
        top_faces = {}                                             # piece -> (a, b) pole-frame mm, a at the V tip
        if n_top:
            if is_v:
                for s_, side in pieces:
                    top_faces[s_] = ((-c.IT[0], c.IT[1]), (-c.OT[0], c.OT[1])) if side < 0 else (c.IT, c.OT)
                    fn = face_nodes(f"T{k}{s_}", *top_faces[s_], n_top)
                    top_nodes[s_] = [nm_ for nm_, _ in fn]
                    xy.update({nm_: _rot((q[0] * 1e-3, q[1] * 1e-3), ck) for nm_, q in fn})
            else:
                top_faces[""] = ((-c.OT[0], c.OT[1]), c.OT)
                fn = face_nodes(f"T{k}_", *top_faces[""], 2 * n_top)
                top_nodes[""] = [nm_ for nm_, _ in fn]
                xy.update({nm_: _rot((q[0] * 1e-3, q[1] * 1e-3), ck) for nm_, q in fn})
        if n_yoke:
            if is_v:
                for s_, side in pieces:
                    face = ((-c.IB[0], c.IB[1]), (-c.OB[0], c.OB[1])) if side < 0 else (c.IB, c.OB)
                    bottoms[s_] = face_nodes(f"Y{k}{s_}", *face, n_yoke)
            else:
                bottoms[""] = face_nodes(f"Y{k}_", (-c.OB[0], c.OB[1]), c.OB, 2 * n_yoke)
        for s, side in pieces:
            MT = tops[s]
            suffix = f"{k}_{s}" if is_v else f"{k}"
            ns = n_seg if is_v else (2 * n_seg if n_seg > 1 else 1)
            segs = bottoms.get(s) or [(YC, None)] * ns
            tnodes = top_nodes.get(s) or [MT] * ns
            for j, ((Yb, pxy), Tn) in enumerate(zip(segs, tnodes)):
                sj = "" if ns == 1 else f"_{j}"
                if pxy is not None:
                    xy[Yb] = _rot((pxy[0] * 1e-3, pxy[1] * 1e-3), ck)
                if w_mag > 0:
                    Am = w_mag * L / ns
                    net.reluctance(Yb, Tn, rel(lm, Am, mag.mu_r), Fs=sgn * mag.Hc_A_per_m * lm,
                                   name=f"magnet{suffix}{sj}", length_m=lm, area_m2=Am, key=f"rotor.magnet[{k}]")
                if w_mag < w_slot:
                    Aa = (w_slot - w_mag) * L / ns
                    net.reluctance(Yb, Tn, rel(lm, Aa, 1.0), name=f"slotair{suffix}{sj}", length_m=lm, area_m2=Aa,
                                   key=f"rotor.slot_air[{k}]")
            if is_v:
                mid = ((c.IT[0] + c.OT[0]) / 2 * side, (c.IT[1] + c.OT[1]) / 2)
                xy[MT] = _rot((mid[0] * 1e-3, mid[1] * 1e-3), ck)
            else:
                xy[MT] = _pt(c.OT[1] * 1e-3, ck)
        xy[YC] = _pt((r.Rsh + c.IB[1]) / 2 * 1e-3, ck)

        # pole cap grid
        for i, ph in enumerate(mids):
            t = t_cap(ph)
            r_mid = Rr - t / 2
            area = dphi * r_mid * L * kst
            if is_v and abs(ph) < 1e-12:                              # centre segment feeds both magnets
                feeds = [(tops["L"], area / 2), (tops["R"], area / 2)]
            elif is_v:
                feeds = [(tops["R" if ph > 0 else "L"], area)]
            else:
                feeds = [(tops[""], area)]
            if n_top:
                def _piece(mt_name):
                    return ("L" if mt_name.startswith("MTL") else "R") if is_v else ""
                feeds = [(tn, a_ * w) for MTn, a_ in feeds
                         for tn, w in nodes_under_ray(ph, *top_faces[_piece(MTn)], top_nodes[_piece(MTn)])]
            for j, (MT, a_) in enumerate(feeds):
                net.reluctance(MT, A[i], rel(t, a_, mu_i), name=f"cap_r{k}_{i}{'' if len(feeds) == 1 else ('LR'[j] if len(feeds) == 2 else str(j))}",
                               length_m=t, area_m2=a_, key=f"rotor.pole_cap[{k}]", bh=iron_bh)
            xy[A[i]] = _pt(Rr - t / 4, ck + ph)
        for i in range(n_cap - 1):
            ph = edges[i + 1]
            t = t_cap(ph)
            length = dphi * (Rr - t / 2)
            net.reluctance(A[i], A[i + 1], rel(length, t * L * kst, mu_i), name=f"cap_t{k}_{i}",
                           length_m=length, area_m2=t * L * kst, key=f"rotor.pole_cap[{k}]", bh=iron_bh)

        # bridges and barriers
        lb, Ab = R["bridge"].length_mm * 1e-3, tb * L * kst
        for side, Aedge, QT, QM in ((-1, A[0], QTl, QMl), (1, A[-1], QTr, QMr)):
            bname, bkey = f"bridge{k}_{'LR'[side > 0]}", f"rotor.bridge[{k}][{int(side > 0)}]"
            if bridge_model == "flux_source":
                net.flux_source(Aedge, QT, sgn * sat_scale * B_bridge_T * Ab, name=bname, key=bkey)
            elif bridge_model == "linear":
                net.reluctance(Aedge, QT, rel(lb, Ab, mu_b), name=bname, length_m=lb, area_m2=Ab, key=bkey)
            elif bridge_model == "saturable":
                net.reluctance(Aedge, QT, rel(lb, Ab, mu_i), name=bname, length_m=lb, area_m2=Ab, key=bkey,
                               bh=curve)
            ba = R["barrier"]
            net.reluctance(Aedge, QM, rel(ba.length_mm * 1e-3, ba.width_mm * 1e-3 * L, 1.0),
                           name=f"barrier{k}_{'LR'[side > 0]}", key=f"rotor.barrier[{k}]")

        # center post (V with tc > 0): cap centre -> yoke for a north pole
        if tc > 0:
            post = R["center_post"]
            lp, Ap = post.length_mm * 1e-3, tc * L * kst
            Amid = A[n_cap // 2]
            if bridge_model == "flux_source":
                net.flux_source(Amid, YC, sgn * sat_scale * B_bridge_T * Ap, name=f"post{k}",
                                key=f"rotor.center_post[{k}]")
            elif bridge_model == "linear":
                net.reluctance(Amid, YC, rel(lp, Ap, mu_b), name=f"post{k}", length_m=lp, area_m2=Ap,
                               key=f"rotor.center_post[{k}]")
            elif bridge_model == "saturable":
                net.reluctance(Amid, YC, rel(lp, Ap, mu_i), name=f"post{k}", length_m=lp, area_m2=Ap,
                               key=f"rotor.center_post[{k}]", bh=curve)

        # rotor yoke
        if not n_yoke:
            yk = R["rotor_yoke"]
            ly, Ay = yk.length_mm * 1e-3 / 2, yk.width_mm * 1e-3 * L * kst
            net.reluctance(YC, f"QB{k}", rel(ly, Ay, mu_i), name=f"ryoke{k}_L", length_m=ly, area_m2=Ay,
                           key=f"rotor.rotor_yoke[{k}]", bh=iron_bh)
            net.reluctance(YC, f"QB{k + 1}", rel(ly, Ay, mu_i), name=f"ryoke{k}_R", length_m=ly, area_m2=Ay,
                           key=f"rotor.rotor_yoke[{k}]", bh=iron_bh)
        else:
            # chain of nodes along the magnet bottoms; YC is the V tip (or the bar's middle)
            r_qb = math.hypot(*c.OB)
            qb_l = (-r_qb * math.sin(psi), r_qb * math.cos(psi))
            qb_r = (r_qb * math.sin(psi), r_qb * math.cos(psi))
            if is_v:
                tip = (0.0, c.IB[1])
                xy[YC] = _rot((0.0, c.IB[1] * 1e-3), ck)
                left = [(f"QB{k}", qb_l)] + list(reversed(bottoms["L"])) + [(YC, tip)]
                right = [(YC, tip)] + bottoms["R"] + [(f"QB{k + 1}", qb_r)]
                chains = [("L", left), ("R", right)]
            else:
                chains = [("", [(f"QB{k}", qb_l)] + bottoms[""] + [(f"QB{k + 1}", qb_r)])]
                # YC unused for a bar with n_yoke (no post on a bar)
            for tag, chain in chains:
                add_depth_chain(net, chain, r.Rsh, L, kst, mu_i, bh=iron_bh, name=f"ryoke{k}_{tag}",
                                key=f"rotor.rotor_yoke[{k}]")

        if bridge_span_gap:                                          # v1 tiling (comparison only)
            pm = p_ot + BRIDGE_SPAN_TO_CAP * (p_ob - p_ot)           # bridge span: this share to the cap edge
            surface += [(QTl, ck - psi, ck - pm), (A[0], ck - pm, ck - p_ot)]
            surface += [(A[i], ck + edges[i], ck + edges[i + 1]) for i in range(n_cap)]
            surface += [(A[-1], ck + p_ot, ck + pm), (QTr, ck + pm, ck + psi)]
        else:                                                        # D89: no gap window over the bridge spans
            surface += [(QTl, ck - psi, ck - p_ob)]
            surface += [(A[i], ck + edges[i], ck + edges[i + 1]) for i in range(n_cap)]
            surface += [(QTr, ck + p_ob, ck + psi)]

    rib = R["q_rib"]
    lr, Ar = rib.length_mm * 1e-3 / 2, rib.width_mm * 1e-3 * L * kst
    r_ob = math.hypot(*c.OB) * 1e-3
    for q in range(poles_sec + 1):
        phq = -psi + 2 * psi * q
        if q < poles_sec:
            net.reluctance(f"QT{q}", f"QM{q}", rel(lr, Ar, mu_i), name=f"rib{q}_t", length_m=lr, area_m2=Ar,
                           key=f"rotor.q_rib[{q}]", bh=iron_bh)
            net.reluctance(f"QM{q}", f"QB{q}", rel(lr, Ar, mu_i), name=f"rib{q}_b", length_m=lr, area_m2=Ar,
                           key=f"rotor.q_rib[{q}]", bh=iron_bh)
        xy[f"QT{q}"] = _pt(Rr - lr / 2, phq)
        xy[f"QM{q}"] = _pt(Rr - lr, phq)
        xy[f"QB{q}"] = _pt(r_ob, phq)
    for ring in ("QT", "QM", "QB"):
        net.periodic(f"{ring}{poles_sec}", f"{ring}0", anti=sp.antiperiodic)

    return RotorPart(net, surface, sp.sector_angle, sp.antiperiodic, "V" if is_v else "bar",
                     info={"xy": xy, "n_cap": n_cap, "n_yoke": n_yoke, "n_top": n_top, "bridge_span_gap": bridge_span_gap, "mu_r_iron": mu_i, "mu_r_bridge": mu_b, "bridge_model": bridge_model,
                           "B_bridge_T": B_bridge_T, "bridge_ratio": ratio, "Br_T": mag.Br_T,
                           "mu_r_magnet": mag.mu_r, "poles": poles_sec, "magnet_width_m": w_mag,
                           "saturable": saturable})


def _seg_dist(p, poly) -> float:
    """Distance (mm) from point p to the closed polygon outline ``poly`` (mm)."""
    P = np.asarray(poly, float)
    A, B = P, np.roll(P, -1, axis=0)
    d = B - A
    L2 = np.maximum((d * d).sum(1), 1e-30)
    t = np.clip(((np.asarray(p, float) - A) * d).sum(1) / L2, 0.0, 1.0)
    Q = A + t[:, None] * d
    return float(np.sqrt(((np.asarray(p, float) - Q) ** 2).sum(1)).min())


def double_v_rotor_part(design, sp: StatorPart, mu_r_iron: float | None = None, mu_r_bridge: float | None = None,
                        n_cap: int | None = None, include_magnets: bool = True, bridge_model: str | None = None,
                        B_bridge_T: float = B_BRIDGE_LINEAR_T, saturable: bool = False, bh=None,
                        n_yoke: int | None = DEFAULT_SEGMENTS, n_top: int | None = DEFAULT_SEGMENTS,
                        bridge_span_gap: bool = False, bridge_ratio: float | None = 2.0) -> RotorPart:
    """Rotor part for a double-V rotor (WP35, D122), built on the D83 segments and the D89 tiling from the start.

    Per pole k (pole frame as the geometry; right half shown, the left mirrored), n = segments per magnet face:

    * **Outer cap** as the single V: cell grid ``A{k}_i`` over +-phi_OT1, radial branches to the outer magnet top
      nodes ``U{k}{L|R}{j}`` under each ray, tangential branches between cells.
    * **Outer magnets** (and slot air) from the outer bottom nodes ``B{k}{L|R}{j}`` to the top nodes, n per face.
    * **Channel** between the layers, a saturable chain along its middle: ``CD{k}`` on the d-axis - ``C{k}{s}{j}``
      (j = 0 .. n-1, midway between outer bottom node j and the inner pocket) - elbow ``CE{k}{s}`` (beyond the outer
      layer's end) - surface node ``CS{k}{s}`` (the channel's mouth between the two bridge spans). Each chain
      branch's section is the local channel width (distance to the outer + to the inner pocket at its midpoint).
      Radial channel branches: outer bottom node j -> C_j (half the local width, the outer face segment's section)
      and each inner top node -> the nearest chain node (the inner face segment's section).
    * **Inner magnets** (and slot air) from the rotor-yoke chain nodes ``Y{k}{L|R}{j}`` to the inner top nodes
      ``T{k}{L|R}{j}``; rotor yoke chain QB - Y.. - YC (inner V tip) - Y.. - QB as the single V.
    * **Bridges**: outer, cap edge -> channel mouth CS; inner, CS -> rib top QT. **Barriers**: outer, cap edge ->
      elbow CE; inner, CE -> rib middle QM. **Posts**: outer, cap centre -> CD; inner, CD -> YC. q-axis rib as the
      single V (inner layer).
    * **Surface (D89)**: rib top over [psi, phi_OB2]; no window over the inner bridge span; the channel mouth
      [phi_OB1, phi_OT2] -> CS; no window over the outer bridge span; the cap cells over +-phi_OT1.

    Bridge models "saturable" (default when ``saturable``), "flux_source" (default otherwise) and "linear" as the
    single V; "magnet_reduction" and the v1 options (n = 0 / None, ``bridge_span_gap``) are not offered."""
    from fluxpathsim import materials
    from fluxpathsim.model import _magnet_state, derived

    der = derived(design)
    g = der.rotor
    if g is None:
        raise ValueError("Rotor geometry is invalid; see check().")
    if bridge_model is None:
        bridge_model = "saturable" if saturable else "flux_source"
    if bridge_model not in ("flux_source", "linear", "saturable"):
        raise ValueError("A double-V rotor supports bridge models flux_source, linear and saturable.")
    if bridge_span_gap:
        raise ValueError("The v1 bridge-span tiling (bridge_span_gap) is not offered for the double V (D89).")
    n = n_top or n_yoke
    if not n or (n_top and n_yoke and n_top != n_yoke):
        raise ValueError("A double-V rotor needs magnet-face segments (n_top = n_yoke >= 1, D83).")
    steel = materials.library().steel(design.materials.steel).bh
    curve = bh if bh is not None else steel
    iron_bh = curve if saturable else None
    mu_i = float(steel.mu_r(B_IRON_LINEAR_T)) if mu_r_iron is None else mu_r_iron
    mu_b = float(steel.mu_r(B_bridge_T)) if mu_r_bridge is None else mu_r_bridge
    mag = _magnet_state(design)
    if mag is None:
        raise ValueError("Unknown magnet grade.")
    L = design.stator.L_mm * 1e-3
    kst = design.materials.kst
    ri = g.inputs
    o, iv = ri.outer(), ri.inner
    Rr_mm = ri.Rr
    Rr, psi = Rr_mm * 1e-3, ri.psi
    c1, c2 = g.corners, g.inner_corners
    p_ot1, p_ob1, p_ot2, p_ob2 = g.phi_OT, g.phi_OB, g.phi_OT2, g.phi_OB2
    poles_sec = int(round(sp.sector_angle / (2 * psi)))
    if abs(poles_sec * 2 * psi - sp.sector_angle) > 1e-9:
        raise ValueError("The modelled sector is not a whole number of poles.")
    if n_cap is None:
        n_cap = max(3, int(round(2 * p_ot1 / (sp.tau / 2))))
    n_cap = max(n_cap, 4 * n + 1)
    n_cap += 1 - n_cap % 2
    R = g.regions
    rel = lambda length, area, mu: length / (MU0 * mu * area)
    mir = lambda q: (-q[0], q[1])
    m_ = lambda q: (q[0] * 1e-3, q[1] * 1e-3)

    # pocket outlines (right half, mm) for the channel's local width
    from fluxpathsim.geometry.rotor import TOPOLOGIES
    vt = TOPOLOGIES["V"]
    pk_out = vt.pocket_outlines(o, c1)[-1 if o.tc == 0 else 0]
    pk_in = vt.pocket_outlines(iv, c2)[-1 if iv.tc == 0 else 0]
    width = lambda q: _seg_dist(q, pk_out) + _seg_dist(q, pk_in)

    top1 = [mir(c1.OT), mir(c1.IT), c1.IT, c1.OT]

    def t_cap(ph):
        for a, b in zip(top1[:-1], top1[1:]):
            hit = _ray_hit(ph, a, b)
            if hit is not None:
                return Rr - hit * 1e-3
        return Rr - math.hypot(*c1.OT) * 1e-3

    edges = np.linspace(-p_ot1, p_ot1, n_cap + 1)
    mids = 0.5 * (edges[1:] + edges[:-1])
    dphi = edges[1] - edges[0]
    fill1 = o.fill if include_magnets else 0.0
    fill2 = iv.fill if include_magnets else 0.0
    layers = {1: (o, c1, fill1), 2: (iv, c2, fill2)}

    # right-half channel geometry (mm), mirrored for the left
    f1b = (c1.IB, c1.OB)                                  # outer bottom face
    f2t = (c2.IT, c2.OT)                                  # inner top face
    n1 = np.array([-math.sin(o.theta), math.cos(o.theta)])  # outer magnet normal (towards the gap)
    B_nodes = face_nodes("", *f1b, n)
    C_pts = []
    for _, q in B_nodes:
        d = _seg_dist(q, pk_in)
        C_pts.append((q[0] - n1[0] * d / 2, q[1] - n1[1] * d / 2))
    CE_pt = (0.5 * (c1.OB[0] + c2.OT[0]), 0.5 * (c1.OB[1] + c2.OT[1]))
    pm = 0.5 * (p_ob1 + p_ot2)
    CS_pt = _pt(Rr_mm - 0.5 * max(o.tb, iv.tb), pm)
    CD_pt = (0.0, 0.5 * (c1.IB[1] + c2.IT[1]))
    chain_pts = [CD_pt] + C_pts + [CE_pt, CS_pt]
    T2_nodes = face_nodes("", *f2t, n)
    len1 = math.hypot(c1.OB[0] - c1.IB[0], c1.OB[1] - c1.IB[1]) / n
    len2 = math.hypot(c2.OT[0] - c2.IT[0], c2.OT[1] - c2.IT[1]) / n

    net = Network("double-V rotor")
    xy: dict = {}
    surface = []

    for k in range(poles_sec):
        ck = 2 * psi * k
        sgn = 1.0 if k % 2 == 0 else -1.0
        A = [f"A{k}_{i}" for i in range(n_cap)]
        CD, YC = f"CD{k}", f"YC{k}"
        xy[CD] = _rot(m_(CD_pt), ck)
        xy[YC] = _rot((0.0, c2.IB[1] * 1e-3), ck)
        tops1, tfaces1 = {}, {}
        for s_, side in (("L", -1), ("R", 1)):
            S = (lambda q: mir(q)) if side < 0 else (lambda q: q)
            # ---- outer layer: magnets between B (bottom) and U (top) nodes
            tf = (S(c1.IT), S(c1.OT))
            tfaces1[s_] = tf
            U = face_nodes(f"U{k}{s_}", *tf, n)
            tops1[s_] = [nm for nm, _ in U]
            Bn = [(f"B{k}{s_}{j}", S(q)) for j, (_, q) in enumerate(B_nodes)]
            # ---- inner layer: magnets between the yoke-chain nodes Y and the T nodes
            T2 = [(f"T{k}{s_}{j}", S(q)) for j, (_, q) in enumerate(T2_nodes)]
            ybf = (S(c2.IB), S(c2.OB))
            Yn = face_nodes(f"Y{k}{s_}", *ybf, n)
            for nm, q in U + Bn + T2 + Yn:
                xy[nm] = _rot(m_(q), ck)
            for lay, bots, tps in ((1, Bn, U), (2, Yn, T2)):
                rr, cc, fl = layers[lay]
                lm, w_slot = rr.lm * 1e-3, rr.wm * 1e-3
                w_mag = fl * w_slot
                tag = "" if lay == 1 else "_in"
                for j, ((Yb, _), (Tn, _)) in enumerate(zip(bots, tps)):
                    if w_mag > 0:
                        Am = w_mag * L / n
                        net.reluctance(Yb, Tn, rel(lm, Am, mag.mu_r), Fs=sgn * mag.Hc_A_per_m * lm,
                                       name=f"magnet{tag}{k}_{s_}_{j}", length_m=lm, area_m2=Am,
                                       key=f"rotor.magnet{'' if lay == 1 else '_inner'}[{k}]")
                    if w_mag < w_slot:
                        Aa = (w_slot - w_mag) * L / n
                        net.reluctance(Yb, Tn, rel(lm, Aa, 1.0), name=f"slotair{tag}{k}_{s_}_{j}", length_m=lm,
                                       area_m2=Aa, key=f"rotor.slot_air{'' if lay == 1 else '_inner'}[{k}]")
            # ---- channel chain CD - C_j - CE - CS
            Cn = [f"C{k}{s_}{j}" for j in range(n)]
            CE, CS = f"CE{k}{s_}", f"CS{k}{s_}"
            names = [CD] + Cn + [CE, CS]
            pts = [S(q) for q in chain_pts]
            for nm, q in zip(names[1:], pts[1:]):
                xy[nm] = _rot(m_(q), ck)
            add_depth_chain(net, list(zip(names, pts)), 0.0, L, kst, mu_i, bh=iron_bh, name=f"chan{k}_{s_}",
                            key=f"rotor.channel[{k}]", depth=lambda q, S=S: width(S(q)))
            # radial: outer bottom node j -> C_j ; inner top node -> nearest chain node
            for j, ((Bnm, qb), Cnm) in enumerate(zip(Bn, Cn)):
                qc = S(C_pts[j])
                ln = math.hypot(qb[0] - qc[0], qb[1] - qc[1]) * 1e-3
                Ar = len1 * 1e-3 * L * kst
                net.reluctance(Bnm, Cnm, rel(max(ln, 1e-5), Ar, mu_i), name=f"chan_o{k}_{s_}_{j}", length_m=ln,
                               area_m2=Ar, key=f"rotor.channel[{k}]", bh=iron_bh)
            for j, (Tnm, qt) in enumerate(T2):
                dists = [math.hypot(qt[0] - q[0], qt[1] - q[1]) for q in pts[:-1]]   # CD, C_j, CE (not CS)
                ix = int(np.argmin(dists))
                ln = dists[ix] * 1e-3
                Ar = len2 * 1e-3 * L * kst
                net.reluctance(Tnm, names[ix], rel(max(ln, 1e-5), Ar, mu_i), name=f"chan_i{k}_{s_}_{j}",
                               length_m=ln, area_m2=Ar, key=f"rotor.channel[{k}]", bh=iron_bh)
            # ---- rotor yoke chain on the inner layer's bottoms
            r_qb = math.hypot(*c2.OB)
            qb = (side * r_qb * math.sin(psi), r_qb * math.cos(psi))
            QB = f"QB{k}" if side < 0 else f"QB{k + 1}"
            ychain = [(YC, (0.0, c2.IB[1]))] + Yn + [(QB, qb)]
            if side < 0:
                ychain = ychain[::-1]
            add_depth_chain(net, ychain, ri.Rsh, L, kst, mu_i, bh=iron_bh, name=f"ryoke{k}_{s_}",
                            key=f"rotor.rotor_yoke[{k}]")

        # ---- outer cap grid
        for i, ph in enumerate(mids):
            t = t_cap(ph)
            area = dphi * (Rr - t / 2) * L * kst
            if abs(ph) < 1e-12:
                feeds = [("L", area / 2), ("R", area / 2)]
            else:
                feeds = [("R" if ph > 0 else "L", area)]
            feeds = [(tn, a_ * w) for s_, a_ in feeds
                     for tn, w in nodes_under_ray(ph, *tfaces1[s_], tops1[s_])]
            for j, (tn, a_) in enumerate(feeds):
                net.reluctance(tn, A[i], rel(t, a_, mu_i), name=f"cap_r{k}_{i}{'' if len(feeds) == 1 else str(j)}",
                               length_m=t, area_m2=a_, key=f"rotor.pole_cap[{k}]", bh=iron_bh)
            xy[A[i]] = _pt(Rr - t / 4, ck + ph)
        for i in range(n_cap - 1):
            t = t_cap(edges[i + 1])
            length = dphi * (Rr - t / 2)
            net.reluctance(A[i], A[i + 1], rel(length, t * L * kst, mu_i), name=f"cap_t{k}_{i}",
                           length_m=length, area_m2=t * L * kst, key=f"rotor.pole_cap[{k}]", bh=iron_bh)

        # ---- bridges, barriers, posts
        def web(a, b, region, name, key, flux_dir_sign):
            reg = R[region]
            lw, Aw = reg.length_mm * 1e-3, reg.width_mm * 1e-3 * L * kst
            fl = fill1 if region in ("bridge", "center_post") else fill2
            if bridge_model == "flux_source":
                net.flux_source(a, b, flux_dir_sign * sgn * fl * B_bridge_T * Aw, name=name, key=key)
            elif bridge_model == "linear":
                net.reluctance(a, b, rel(lw, Aw, mu_b), name=name, length_m=lw, area_m2=Aw, key=key)
            else:
                net.reluctance(a, b, rel(lw, Aw, mu_i), name=name, length_m=lw, area_m2=Aw, key=key, bh=curve)

        for side, Aedge, s_, QT, QM in ((-1, A[0], "L", f"QT{k}", f"QM{k}"), (1, A[-1], "R", f"QT{k + 1}",
                                                                               f"QM{k + 1}")):
            ix = int(side > 0)
            CE, CS = f"CE{k}{s_}", f"CS{k}{s_}"
            web(Aedge, CS, "bridge", f"bridge{k}_{s_}", f"rotor.bridge[{k}][{ix}]", 1.0)
            web(CS, QT, "bridge_inner", f"bridge_in{k}_{s_}", f"rotor.bridge_inner[{k}][{ix}]", 1.0)
            for reg_name, a, b, nm in (("barrier", Aedge, CE, f"barrier{k}_{s_}"),
                                       ("barrier_inner", CE, QM, f"barrier_in{k}_{s_}")):
                ba = R[reg_name]
                net.reluctance(a, b, rel(ba.length_mm * 1e-3, ba.width_mm * 1e-3 * L, 1.0), name=nm,
                               key=f"rotor.{reg_name}[{k}]")
        if "center_post" in R:
            web(A[n_cap // 2], CD, "center_post", f"post{k}", f"rotor.center_post[{k}]", 1.0)
        if "center_post_inner" in R:
            web(CD, YC, "center_post_inner", f"post_in{k}", f"rotor.center_post_inner[{k}]", 1.0)

        # ---- surface tiling (D89: no windows over either bridge span)
        surface += [(f"QT{k}", ck - psi, ck - p_ob2), (f"CS{k}L", ck - p_ot2, ck - p_ob1)]
        surface += [(A[i], ck + edges[i], ck + edges[i + 1]) for i in range(n_cap)]
        surface += [(f"CS{k}R", ck + p_ob1, ck + p_ot2), (f"QT{k + 1}", ck + p_ob2, ck + psi)]

    rib = R["q_rib"]
    lr, Ar = rib.length_mm * 1e-3 / 2, rib.width_mm * 1e-3 * L * kst
    r_ob = math.hypot(*c2.OB) * 1e-3
    for q in range(poles_sec + 1):
        phq = -psi + 2 * psi * q
        if q < poles_sec:
            net.reluctance(f"QT{q}", f"QM{q}", rel(lr, Ar, mu_i), name=f"rib{q}_t", length_m=lr, area_m2=Ar,
                           key=f"rotor.q_rib[{q}]", bh=iron_bh)
            net.reluctance(f"QM{q}", f"QB{q}", rel(lr, Ar, mu_i), name=f"rib{q}_b", length_m=lr, area_m2=Ar,
                           key=f"rotor.q_rib[{q}]", bh=iron_bh)
        xy[f"QT{q}"] = _pt(Rr - lr / 2, phq)
        xy[f"QM{q}"] = _pt(Rr - lr, phq)
        xy[f"QB{q}"] = _pt(r_ob, phq)
    for ring in ("QT", "QM", "QB"):
        net.periodic(f"{ring}{poles_sec}", f"{ring}0", anti=sp.antiperiodic)

    w_mag = (fill1 * o.wm + fill2 * iv.wm) * 1e-3
    return RotorPart(net, surface, sp.sector_angle, sp.antiperiodic, "double V",
                     info={"xy": xy, "n_cap": n_cap, "n_yoke": n, "n_top": n, "bridge_span_gap": False,
                           "mu_r_iron": mu_i, "mu_r_bridge": mu_b, "bridge_model": bridge_model,
                           "B_bridge_T": B_bridge_T, "bridge_ratio": None, "Br_T": mag.Br_T, "mu_r_magnet": mag.mu_r,
                           "poles": poles_sec, "magnet_width_m": w_mag, "saturable": saturable})


SPM_MIN_CELLS = 5      # D127 (was 9, D125): at CP-F 5 cells matched FEMM best (Lq +0.2..+5.2 %, Ld -5.9..-4.1 %)


def spm_cells(theta_m: float, tau: float) -> int:
    """Magnet cells per pole of a surface-magnet rotor: about a quarter slot pitch each, at least
    ``SPM_MIN_CELLS`` (5), odd (one cell on the d-axis)."""
    n = max(SPM_MIN_CELLS, int(round(2 * theta_m / (tau / 4))))
    return n + 1 - n % 2


def surface_rotor_part(design, sp: StatorPart, mu_r_iron: float | None = None, n_cap: int | None = None,
                       include_magnets: bool = True, saturable: bool = False, bh=None,
                       bridge_model: str | None = None, **ignored) -> RotorPart:
    """Rotor part for surface-mounted magnets (topology "SPM", WP36).

    Per pole k (centre c_k = 2 psi k, polarity (-1)^k) the pole pitch is cut into cells: the magnet arc
    +-theta_m into n equal cells (``n_cap``; default :func:`spm_cells`) and the air between the magnets
    (theta_m .. psi on each side) into cells of about the same width. Cell i, centred at phi_i, has nodes ``S{k}_{i}``
    on the magnet surface (the rotor surface the air gap sees; a sleeve is part of the gap), ``M{k}_{i}`` at
    mid-thickness and ``Y{k}_{i}`` on the back iron under it:

    * **radial** Y -> M -> S, two halves (annular sector, ln(r2 / r1) / (mu0 mu dphi L)): magnet cells with mu_r
      and MMF Hc x (radial length) x m_r (m_r = 1 radial, cos phi_i parallel magnetization); air cells with mu0;
    * **tangential** M_i -> M_i+1 (arc at mid-thickness, section hm L): half of each cell in series (magnet mu_r,
      air mu0); for parallel magnetization the magnet halves carry the tangential MMF -Hc sin(phi) x length. These
      are the leakage paths between neighbouring cells and across the gap between the magnets. Across the q-axis
      the outer cells meet at ``QM{q}`` (a closed ring of magnets: the edge magnet cells meet there);
    * **back iron**: a saturable chain QB_k - Y_0 .. Y_last - QB_k+1 along its mid radius, section (Rbi - Rsh) L
      kst (key ``rotor.rotor_yoke``).

    The surface is tiled by the cells (no bridges: the whole surface sees the gap). Every surface node is a narrow
    cell, so no node spans a wide arc (a single node over the gap between magnets would join neighbouring teeth
    like an ideal conductor and raise Ld; D83). Keys: ``rotor.magnet`` (radial magnet halves: the
    demagnetization check), ``rotor.tangential_in_magnet``, ``rotor.interpole`` (air), ``rotor.rotor_yoke``.
    ``bridge_model`` and the IPM options are accepted and ignored (no bridges)."""
    from fluxpathsim import materials
    from fluxpathsim.model import _magnet_state, derived

    der = derived(design)
    g = der.rotor
    if g is None or g.spm is None:
        raise ValueError("Rotor geometry is invalid; see check().")
    steel = materials.library().steel(design.materials.steel).bh
    curve = bh if bh is not None else steel
    iron_bh = curve if saturable else None
    mu_i = float(steel.mu_r(B_IRON_LINEAR_T)) if mu_r_iron is None else mu_r_iron
    mag = _magnet_state(design)
    if mag is None:
        raise ValueError("Unknown magnet grade.")
    L = design.stator.L_mm * 1e-3
    kst = design.materials.kst
    r, sm = g.inputs, g.spm
    psi, th = r.psi, sm.theta_m
    Rbi, Rm, Rsh = sm.Rbi * 1e-3, sm.Rm * 1e-3, r.Rsh * 1e-3
    hm = Rm - Rbi
    r_mid = 0.5 * (Rbi + Rm)
    r_b = 0.5 * (Rsh + Rbi)
    poles_sec = int(round(sp.sector_angle / (2 * psi)))
    if abs(poles_sec * 2 * psi - sp.sector_angle) > 1e-9:
        raise ValueError("The modelled sector is not a whole number of poles.")
    n = n_cap or spm_cells(th, sp.tau)
    m_edges = np.linspace(-th, th, n + 1)
    dphi = m_edges[1] - m_edges[0]
    n_a = int(round((psi - th) / dphi)) if psi - th > 1e-12 else 0
    if psi - th > 1e-12:
        n_a = max(1, n_a)
        a_edges = np.linspace(th, psi, n_a + 1)
        edges = np.concatenate([-a_edges[::-1], m_edges[1:-1], a_edges])
    else:
        edges = m_edges
    is_mag = [abs(0.5 * (a + b)) < th for a, b in zip(edges[:-1], edges[1:])]
    mids = 0.5 * (edges[1:] + edges[:-1])
    widths = np.diff(edges)
    parallel = sm.magnetization == "parallel"
    Hc = mag.Hc_A_per_m if include_magnets else 0.0
    mu_m = mag.mu_r
    A_y = (sm.back_iron_mm * 1e-3) * L * kst
    rad = lambda r1, r2, ang, mu: math.log(r2 / r1) / (MU0 * mu * ang * L)     # annular sector, radial flux

    net = Network("surface-magnet rotor")
    xy: dict = {}
    surface = []
    nc = len(mids)
    for k in range(poles_sec):
        ck = 2 * psi * k
        sgn = 1.0 if k % 2 == 0 else -1.0
        S = [f"S{k}_{i}" for i in range(nc)]
        M = [f"M{k}_{i}" for i in range(nc)]
        Y = [f"Y{k}_{i}" for i in range(nc)]
        for i, ph in enumerate(mids):
            w = widths[i]
            for a, b, r1, r2, half in ((Y[i], M[i], Rbi, r_mid, "b"), (M[i], S[i], r_mid, Rm, "t")):
                if is_mag[i]:
                    m_r = math.cos(ph) if parallel else 1.0
                    net.reluctance(a, b, rad(r1, r2, w, mu_m), Fs=sgn * Hc * (r2 - r1) * m_r,
                                   name=f"magnet{k}_{i}{half}", length_m=r2 - r1, area_m2=w * 0.5 * (r1 + r2) * L,
                                   key=f"rotor.magnet[{k}]")
                else:
                    net.reluctance(a, b, rad(r1, r2, w, 1.0), name=f"air{k}_{i}{half}", length_m=r2 - r1,
                                   area_m2=w * 0.5 * (r1 + r2) * L, key=f"rotor.interpole[{k}]")
            xy[S[i]] = _pt(Rm, ck + ph)
            xy[M[i]] = _pt(r_mid, ck + ph)
            xy[Y[i]] = _pt(Rbi, ck + ph)
            surface.append((S[i], ck + edges[i], ck + edges[i + 1]))

        def half_cell(i, toward_right: bool):
            """(reluctance, MMF in the direction of increasing angle) of half of cell i, tangentially."""
            l_ = r_mid * widths[i] / 2
            if is_mag[i]:
                ph = mids[i] + (widths[i] / 4 if toward_right else -widths[i] / 4)
                Fs = -sgn * Hc * math.sin(ph) * l_ if parallel else 0.0
                return l_ / (MU0 * mu_m * hm * L), Fs, l_
            return l_ / (MU0 * hm * L), 0.0, l_

        def tangential(a, b, cells, tag):
            """Branch a -> b (increasing angle) through the halves ``cells`` = [(cell, toward_right), ...]."""
            parts = [half_cell(i, right) for i, right in cells]
            in_mag = all(is_mag[i] for i, _ in cells)
            key = f"rotor.tangential_in_magnet[{k}]" if in_mag else f"rotor.interpole[{k}]"
            net.reluctance(a, b, sum(p[0] for p in parts), Fs=sum(p[1] for p in parts),
                           name=f"{'magnet' if in_mag else 'air'}_t{k}_{tag}", length_m=sum(p[2] for p in parts),
                           area_m2=hm * L, key=key)

        for i in range(nc - 1):
            tangential(M[i], M[i + 1], [(i, True), (i + 1, False)], str(i))
        tangential(f"QM{k}", M[0], [(0, False)], "L")
        tangential(M[-1], f"QM{k + 1}", [(nc - 1, True)], "R")
        # back-iron chain QB_k - Y_0 .. Y_last - QB_k+1 (mid radius)
        chain = [(f"QB{k}", -psi)] + list(zip(Y, mids)) + [(f"QB{k + 1}", psi)]
        for j, ((na, pa), (nb, pb)) in enumerate(zip(chain[:-1], chain[1:])):
            ly = r_b * (pb - pa)
            net.reluctance(na, nb, ly / (MU0 * mu_i * A_y), name=f"ryoke{k}_{j}", length_m=ly, area_m2=A_y,
                           key=f"rotor.rotor_yoke[{k}]", bh=iron_bh)

    for q in range(poles_sec + 1):
        phq = -psi + 2 * psi * q
        xy[f"QM{q}"] = _pt(r_mid, phq)
        xy[f"QB{q}"] = _pt(Rbi, phq)
    for ring in ("QM", "QB"):
        net.periodic(f"{ring}{poles_sec}", f"{ring}0", anti=sp.antiperiodic)

    return RotorPart(net, surface, sp.sector_angle, sp.antiperiodic, "SPM",
                     info={"xy": xy, "n_cap": n, "n_air": n_a, "n_yoke": None, "n_top": None,
                           "bridge_span_gap": False, "mu_r_iron": mu_i, "mu_r_bridge": None, "bridge_model": None,
                           "B_bridge_T": None, "bridge_ratio": None, "Br_T": mag.Br_T, "mu_r_magnet": mu_m,
                           "poles": poles_sec, "magnet_width_m": 2 * th * r_mid, "saturable": saturable,
                           "magnetization": sm.magnetization})


def rotor_part(design, sp: StatorPart, **kw) -> RotorPart:
    """Rotor part for the design's topology (bar: WP11; V: WP12; double V: WP35; surface magnets: WP36)."""
    if design.rotor.topology == "SPM":
        return surface_rotor_part(design, sp, **kw)
    if design.rotor.topology == "VV":
        return double_v_rotor_part(design, sp, **kw)
    return single_layer_rotor_part(design, sp, **kw)
