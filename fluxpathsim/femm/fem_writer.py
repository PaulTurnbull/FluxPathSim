"""FEMM 4.2 ``.fem`` files (magnetics, format 4.0) written and read without FEMM (WP29).

The layout follows the files FEMM 4.2 saves itself (checked against the Prius model Paul's FEMM saved during the
WP07 runs, ``tests/data/femm/ref_v_prius2004_femm_saved.fem``):

* header lines ``[Key] = value``; properties in ``<BeginBdry>`` / ``<BeginBlock>`` / ``<BeginCircuit>`` blocks;
* ``[NumPoints]``: ``x  y  point-property  group`` (point property 0 = none);
* ``[NumSegments]``: ``n0  n1  max-side-length (-1 = auto)  boundary  hidden  group``;
* ``[NumArcSegments]``: ``n0  n1  arc-angle  max-segment-deg  boundary  hidden  group  meshed-side``
  (counter-clockwise from n0 to n1; FEMM writes the segment it actually used last, we write the maximum);
* ``[NumHoles]``: ``x  y  group`` — FEMM keeps ``<No Mesh>`` block labels here, not with the block labels;
* ``[NumBlockLabels]``: ``x  y  block  mesh-size (-1 = auto)  circuit  magnetization-deg  group  turns  external``.

Block, circuit and boundary numbers count from 1; 0 means none. Node numbers count from 0. Mesh sizes are side
lengths in the file (FEMM converts to areas internally). Numbers are written with 17 significant digits, as FEMM.

The periodic air-gap element (boundary type 6, D81) keeps the rotor angle in the boundary's ``innerangle``
(degrees, counter-clockwise, ``model.femm_rotor_angle``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from .model import NO_MESH, FemmModel, femm_rotor_angle

FORMAT = "4.0"
BDRY_PRESCRIBED_A = 0
BDRY_PERIODIC = 4
BDRY_ANTIPERIODIC = 5
BDRY_PERIODIC_AGE = 6
BDRY_ANTIPERIODIC_AGE = 7
COPPER_SIGMA_MS_PER_M = 58.0


def _g(x) -> str:
    """Number as FEMM writes it (%.17g)."""
    x = float(x)
    if x == 0:
        return "0"
    return f"{x:.17g}"


@dataclass
class Boundary:
    name: str
    kind: int = BDRY_PRESCRIBED_A
    inner_angle: float = 0.0
    outer_angle: float = 0.0


def boundaries(m: FemmModel, theta_r: float) -> list[Boundary]:
    """Boundary properties of a model at MEC rotor angle ``theta_r`` (rad). Names used by the model's arcs and
    segments that are not listed get a plain property (sector models add periodic pairs, see ``export``)."""
    out = [Boundary("A0"), Boundary("AGE", BDRY_PERIODIC_AGE, femm_rotor_angle(theta_r))]
    extra = getattr(m, "boundaries", None) or []
    for b in extra:
        if isinstance(b, Boundary):
            out = [o for o in out if o.name != b.name] + [b]
    return out


def to_fem_text(m: FemmModel, theta_r: float = 0.0, circuit_amps=None, precision: float = 1e-8,
                min_angle: float = 30.0, comment: str = "") -> str:
    """The ``.fem`` text of model ``m`` with the rotor at MEC angle ``theta_r`` (rad) and circuit currents
    ``circuit_amps`` (A, one per circuit, as FEMM circuit currents: phase current / parallel paths)."""
    amps = [0.0] * len(m.circuits) if circuit_amps is None else [float(a) for a in circuit_amps]
    if len(amps) != len(m.circuits):
        raise ValueError(f"Need {len(m.circuits)} circuit currents, got {len(amps)}.")
    bds = boundaries(m, theta_r)
    bidx = {b.name: k + 1 for k, b in enumerate(bds)}
    mats = list(m.materials.values())
    midx = {mt.name: k + 1 for k, mt in enumerate(mats)}
    cidx = {c: k + 1 for k, c in enumerate(m.circuits)}
    L = []
    w = L.append
    smart = 1 if m.smartmesh is None else int(m.smartmesh)
    w(f"[Format]      =  {FORMAT}")
    w("[Frequency]   =  0")
    w(f"[Precision]   =  {_g(precision)}")
    w(f"[MinAngle]    =  {_g(min_angle)}")
    w(f"[DoSmartMesh] =  {smart}")
    w(f"[Depth]       =  {_g(m.depth_mm)}")
    w("[LengthUnits] =  millimeters")
    w("[ProblemType] =  planar")
    w("[Coordinates] =  cartesian")
    w("[ACSolver]    =  0")
    w("[PrevType]    =  0")
    w('[PrevSoln]    =  ""')
    w(f'[Comment]     =  "{comment.replace(chr(34), chr(39))}"')
    w("[PointProps]   = 0")
    w(f"[BdryProps]   = {len(bds)}")
    for b in bds:
        w("  <BeginBdry>")
        w(f'    <BdryName> = "{b.name}"')
        w(f"    <BdryType> = {b.kind}")
        for key in ("A_0", "A_1", "A_2", "Phi", "c0", "c0i", "c1", "c1i", "Mu_ssd", "Sigma_ssd"):
            w(f"    <{key}> = 0")
        w(f"    <innerangle> = {_g(b.inner_angle)}")
        w(f"    <outerangle> = {_g(b.outer_angle)}")
        w("  <EndBdry>")
    w(f"[BlockProps]  = {len(mats)}")
    for mt in mats:
        bh = list(mt.bh)
        if bh and float(bh[0][0]) != 0.0:
            bh = [(0.0, 0.0)] + bh                      # FEMM starts every curve at the origin
        w("  <BeginBlock>")
        w(f'    <BlockName> = "{mt.name}"')
        w(f"    <Mu_x> = {_g(mt.mu_x)}")
        w(f"    <Mu_y> = {_g(mt.mu_y)}")
        w(f"    <H_c> = {_g(mt.Hc)}")
        w("    <H_cAngle> = 0")
        w("    <J_re> = 0")
        w("    <J_im> = 0")
        w(f"    <Sigma> = {_g(COPPER_SIGMA_MS_PER_M if mt.name == 'Copper' else 0.0)}")
        w(f"    <d_lam> = {_g(mt.lam_d)}")
        w("    <Phi_h> = 0")
        w("    <Phi_hx> = 0")
        w("    <Phi_hy> = 0")
        w("    <LamType> = 0")
        w(f"    <LamFill> = {_g(mt.lam_fill)}")
        w("    <NStrands> = 0")
        w("    <WireD> = 0")
        w(f"    <BHPoints> = {len(bh)}")
        for b_, h_ in bh:
            w(f"      {_g(b_)}\t{_g(h_)}")
        w("  <EndBlock>")
    w(f"[CircuitProps]  = {len(m.circuits)}")
    for c, a in zip(m.circuits, amps):
        w("  <BeginCircuit>")
        w(f'    <CircuitName> = "{c}"')
        w(f"    <TotalAmps_re> = {_g(a)}")
        w("    <TotalAmps_im> = 0")
        w("    <CircuitType> = 1")
        w("  <EndCircuit>")
    w(f"[NumPoints] = {len(m.nodes)}")
    for x, y in m.nodes:
        w(f"{_g(x)}\t{_g(y)}\t0\t0")
    seg_bdry = getattr(m, "segment_boundaries", None) or {}
    w(f"[NumSegments] = {len(m.segments)}")
    for k, (a, b, grp) in enumerate(m.segments):
        bd = bidx.get(seg_bdry.get(k, ""), 0)
        w(f"{a}\t{b}\t-1\t{bd}\t0\t{grp}")
    w(f"[NumArcSegments] = {len(m.arcs)}")
    for arc in m.arcs:
        bd = bidx.get(arc.boundary, 0) if arc.boundary else 0
        if arc.boundary and not bd:
            raise ValueError(f"Arc boundary '{arc.boundary}' has no boundary property.")
        w(f"{arc.a}\t{arc.b}\t{_g(arc.angle_deg)}\t{_g(arc.maxseg_deg)}\t{bd}\t0\t{arc.group}\t{_g(arc.maxseg_deg)}")
    holes = [lb for lb in m.labels if lb.material == NO_MESH]
    blocks = [lb for lb in m.labels if lb.material != NO_MESH]
    w(f"[NumHoles] = {len(holes)}")
    for lb in holes:
        w(f"{_g(lb.x)}\t{_g(lb.y)}\t{lb.group}")
    w(f"[NumBlockLabels] = {len(blocks)}")
    for lb in blocks:
        if lb.material not in midx:
            raise ValueError(f"Block label '{lb.region}' uses material '{lb.material}' that the model lacks.")
        mesh = _g(lb.meshsize) if lb.meshsize > 0 else "-1"
        circ = cidx.get(lb.circuit, 0) if lb.circuit else 0
        turns = lb.turns if circ else 1                  # FEMM saves 1 turn on labels outside a circuit
        w(f"{_g(lb.x)}\t{_g(lb.y)}\t{midx[lb.material]}\t{mesh}\t{circ}\t{_g(lb.magdir)}\t{lb.group}\t{turns}\t0")
    return "\n".join(L) + "\n"


def write_fem(m: FemmModel, path, theta_r: float = 0.0, circuit_amps=None, **kw) -> Path:
    path = Path(path)
    # FEMM is a Windows program: CRLF line ends as in the files it saves
    path.write_text(to_fem_text(m, theta_r, circuit_amps, **kw), encoding="ascii", errors="replace", newline="\r\n")
    return path


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------

@dataclass
class FemFile:
    """A ``.fem`` file as data (the subset FluxPathSim writes; other header keys kept as text)."""
    header: dict = field(default_factory=dict)
    boundaries: list = field(default_factory=list)     # dicts: name, type, innerangle, outerangle
    blocks: list = field(default_factory=list)         # dicts: name, mu_x, mu_y, H_c, sigma, d_lam, lam_fill, bh
    circuits: list = field(default_factory=list)       # dicts: name, amps, type
    points: list = field(default_factory=list)         # (x, y)
    segments: list = field(default_factory=list)       # (n0, n1, boundary, group)
    arcs: list = field(default_factory=list)           # (n0, n1, angle, maxseg, boundary, group)
    holes: list = field(default_factory=list)          # (x, y, group)
    labels: list = field(default_factory=list)         # dicts: x, y, block, mesh, circuit, magdir, group, turns

    def block_name(self, k: int) -> str:
        return self.blocks[k - 1]["name"] if k > 0 else ""

    def circuit_name(self, k: int) -> str:
        return self.circuits[k - 1]["name"] if k > 0 else ""

    def boundary_name(self, k: int) -> str:
        return self.boundaries[k - 1]["name"] if k > 0 else ""


def _val(s: str):
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    try:
        return float(s)
    except ValueError:
        return s


def parse_fem(text: str) -> FemFile:
    f = FemFile()
    lines = [ln.rstrip("\r") for ln in text.split("\n")]
    i = 0
    n = len(lines)

    def props(end_tag: str):
        nonlocal i
        d, bh = {}, []
        i += 1
        while i < n and end_tag not in lines[i]:
            ln = lines[i].strip()
            if ln.startswith("<") and "=" in ln:
                k, v = ln.split("=", 1)
                d[k.strip()[1:-1]] = _val(v)
            elif ln:
                parts = ln.split()
                if len(parts) == 2:
                    bh.append((float(parts[0]), float(parts[1])))
            i += 1
        i += 1
        return d, bh

    def count(ln: str) -> int:
        return int(float(ln.split("=", 1)[1]))

    while i < n:
        ln = lines[i].strip()
        if not ln:
            i += 1
            continue
        if ln.startswith("<BeginBdry>"):
            d, _ = props("<EndBdry>")
            f.boundaries.append({"name": d.get("BdryName", ""), "type": int(d.get("BdryType", 0)),
                                 "innerangle": float(d.get("innerangle", 0)),
                                 "outerangle": float(d.get("outerangle", 0))})
            continue
        if ln.startswith("<BeginBlock>"):
            d, bh = props("<EndBlock>")
            f.blocks.append({"name": d.get("BlockName", ""), "mu_x": float(d.get("Mu_x", 1)),
                             "mu_y": float(d.get("Mu_y", 1)), "H_c": float(d.get("H_c", 0)),
                             "sigma": float(d.get("Sigma", 0)), "d_lam": float(d.get("d_lam", 0)),
                             "lam_fill": float(d.get("LamFill", 1)), "bh": bh})
            continue
        if ln.startswith("<BeginCircuit>"):
            d, _ = props("<EndCircuit>")
            f.circuits.append({"name": d.get("CircuitName", ""), "amps": float(d.get("TotalAmps_re", 0)),
                               "type": int(d.get("CircuitType", 0))})
            continue
        key = ln.split("]", 1)[0] + "]" if ln.startswith("[") else ""
        if key == "[NumPoints]":
            k = count(ln)
            f.points = [tuple(map(float, lines[i + 1 + j].split()[:2])) for j in range(k)]
            i += k + 1
        elif key == "[NumSegments]":
            k = count(ln)
            for j in range(k):
                p = lines[i + 1 + j].split()
                f.segments.append((int(p[0]), int(p[1]), int(p[3]), int(p[5])))
            i += k + 1
        elif key == "[NumArcSegments]":
            k = count(ln)
            for j in range(k):
                p = lines[i + 1 + j].split()
                f.arcs.append((int(p[0]), int(p[1]), float(p[2]), float(p[3]), int(p[4]), int(p[6])))
            i += k + 1
        elif key == "[NumHoles]":
            k = count(ln)
            for j in range(k):
                p = lines[i + 1 + j].split()
                f.holes.append((float(p[0]), float(p[1]), int(p[2])))
            i += k + 1
        elif key == "[NumBlockLabels]":
            k = count(ln)
            for j in range(k):
                p = lines[i + 1 + j].split()
                f.labels.append({"x": float(p[0]), "y": float(p[1]), "block": int(p[2]), "mesh": float(p[3]),
                                 "circuit": int(p[4]), "magdir": float(p[5]), "group": int(p[6]),
                                 "turns": int(float(p[7]))})
            i += k + 1
        elif key:
            if "=" in ln:
                f.header[key[1:-1]] = _val(ln.split("=", 1)[1])
            i += 1
        else:
            i += 1
    return f


def read_fem(path) -> FemFile:
    return parse_fem(Path(path).read_text(encoding="latin-1"))


def to_model(f: FemFile, name: str = "") -> FemmModel:
    """A :class:`FemmModel` holding a parsed file's drawing, materials and labels (holes as ``<No Mesh>`` labels):
    the reader half of the writer -> parser -> model round trip, and lets ``model.faces`` / ``check_model`` work on
    files FEMM saved."""
    from .model import Arc, Label, Material
    m = FemmModel(name, float(f.header.get("Depth", 0.0)))
    m.nodes = [tuple(p) for p in f.points]
    m.segments = [(a, b, grp) for a, b, _bd, grp in f.segments]
    m.arcs = [Arc(a, b, ang, ms, f.boundary_name(bd), grp) for a, b, ang, ms, bd, grp in f.arcs]
    for bl in f.blocks:
        bh = tuple(p for p in bl["bh"] if p != (0.0, 0.0))
        m.materials[bl["name"]] = Material(bl["name"], bl["mu_x"], bl["mu_y"], bl["H_c"], bl["lam_fill"], bl["d_lam"],
                                           bh)
    m.circuits = tuple(c["name"] for c in f.circuits)
    m.labels = [Label(d["x"], d["y"], f.block_name(d["block"]), f"label[{k}]",
                      meshsize=d["mesh"] if d["mesh"] > 0 else 0.0, circuit=f.circuit_name(d["circuit"]),
                      turns=d["turns"] if d["circuit"] else 0, magdir=d["magdir"], group=d["group"])
                for k, d in enumerate(f.labels)]
    m.labels += [Label(x, y, NO_MESH, f"hole[{k}]", group=g) for k, (x, y, g) in enumerate(f.holes)]
    return m


def label_region_differences(ours: FemFile, theirs: FemFile) -> list[str]:
    """Labels of ``theirs`` placed in the regions of ``ours`` (exact faces): every region must get labels with the
    same properties from both files. Catches a label that lands in a different region, which the property counts of
    :func:`compare_geometry` cannot."""
    from .model import faces, label_regions
    mo = to_model(ours)
    F = faces(mo)
    ro = label_regions(mo, F)
    mt = to_model(theirs)
    mo2 = to_model(ours)
    mo2.labels = mt.labels
    rt = label_regions(mo2, F)

    def props(lb):
        return (lb.material, round(lb.meshsize, 9), lb.circuit, round(lb.magdir, 6), lb.group, lb.turns)
    a = {int(r): props(lb) for r, lb in zip(ro, mo.labels)}
    b = {}
    msgs = []
    for r, lb in zip(rt, mt.labels):
        if int(r) < 0:
            msgs.append(f"their label at ({lb.x:.3f}, {lb.y:.3f}) is in no region of ours")
        elif int(r) in b:
            msgs.append(f"two of their labels in one region near ({lb.x:.3f}, {lb.y:.3f})")
        b[int(r)] = props(lb)
    for r in sorted(set(a) | set(b)):
        if a.get(r) != b.get(r):
            P = F[r][0].mean(axis=0) if r >= 0 else (float("nan"), float("nan"))
            msgs.append(f"region near ({P[0]:.2f}, {P[1]:.2f}): ours {a.get(r)} vs theirs {b.get(r)}")
    return msgs


# ---------------------------------------------------------------------------
# Geometry comparison (our file vs one FEMM saved)
# ---------------------------------------------------------------------------

def _r(p, nd: int = 3) -> tuple:
    return (round(p[0], nd) + 0.0, round(p[1], nd) + 0.0)


MERGE_TOL = 0.01      # mm: nodes this close to a chord are merged when comparing drawings (5 x DP_TOL)


def _merged_segments(f: FemFile, tol: float = MERGE_TOL) -> set:
    """Segments as rounded coordinate pairs after merging chains of nearly straight segments (middle node within
    ``tol`` mm of the chord) through nodes of degree 2. The same drawing made on different machines keeps different
    intermediate points on gently curved edges (D82: the Prius pocket edge bulges 4.9 um over a 1.8 mm chord; Paul's
    FEMM file and ours keep different points on it). 10 um is far below any mesh size used."""
    from collections import defaultdict
    adj = defaultdict(list)
    for k, (a, b, _bd, grp) in enumerate(f.segments):
        adj[a].append(k)
        adj[b].append(k)
    arc_nodes = {a for a, *_ in f.arcs} | {b for _, b, *_ in f.arcs}
    P = f.points

    def collinear(k1, k2, v):
        a1, b1 = f.segments[k1][:2]
        a2, b2 = f.segments[k2][:2]
        u = a1 if b1 == v else b1
        w = a2 if b2 == v else b2
        (ux, uy), (vx, vy), (wx, wy) = P[u], P[v], P[w]
        cross = (wx - ux) * (vy - uy) - (wy - uy) * (vx - ux)
        L = math.hypot(wx - ux, wy - uy)
        dot = (vx - ux) * (wx - ux) + (vy - uy) * (wy - uy)
        return (L > 0 and abs(cross) / L < tol and 0 < dot < L * L
                and f.segments[k1][3] == f.segments[k2][3])

    removable = {v for v, ks in adj.items() if len(ks) == 2 and v not in arc_nodes and collinear(ks[0], ks[1], v)}
    seen, out = set(), set()
    for k in range(len(f.segments)):
        if k in seen:
            continue
        a, b = f.segments[k][:2]
        seen.add(k)
        ends = []
        for start, other in ((a, b), (b, a)):
            v, prev = start, k
            while v in removable:
                nk = [x for x in adj[v] if x != prev][0]
                seen.add(nk)
                na, nb = f.segments[nk][:2]
                v = na if nb == v else nb
                prev = nk
            ends.append(v)
        out.add(tuple(sorted(_r(P[e]) for e in ends)))
    return out


def compare_geometry(ours: FemFile, theirs: FemFile, tol: float = 1e-4) -> list[str]:
    """Differences in materials, circuits, boundaries, segments (after collinear merging), arcs, holes and block
    labels between two files (empty list: the same model). Block labels are compared by their properties (material, mesh,
    circuit, magnetization, group, turns), not their positions, which are placed by search. Points are compared at 1 um."""
    msgs = []
    for what, a, b in (("materials", [x["name"] for x in ours.blocks], [x["name"] for x in theirs.blocks]),
                       ("circuits", [x["name"] for x in ours.circuits], [x["name"] for x in theirs.circuits]),
                       ("boundaries", [(x["name"], x["type"]) for x in ours.boundaries],
                        [(x["name"], x["type"]) for x in theirs.boundaries])):
        if a != b:
            msgs.append(f"{what}: {a} vs {b}")
    for x, y in zip(ours.blocks, theirs.blocks):
        for k in ("mu_x", "mu_y", "H_c", "sigma", "d_lam", "lam_fill"):
            if not math.isclose(x[k], y[k], rel_tol=1e-9, abs_tol=1e-12):
                msgs.append(f"material {x['name']} {k}: {x[k]} vs {y[k]}")
        if len(x["bh"]) != len(y["bh"]) or any(not (math.isclose(p[0], q[0], rel_tol=1e-9, abs_tol=1e-12) and
                                                    math.isclose(p[1], q[1], rel_tol=1e-9, abs_tol=1e-9))
                                               for p, q in zip(x["bh"], y["bh"])):
            msgs.append(f"material {x['name']}: B-H curves differ")
    sa, sb = _merged_segments(ours), _merged_segments(theirs)
    if sa != sb:
        msgs.append(f"segments: {len(sa - sb)} only ours, {len(sb - sa)} only theirs (of {len(sa)} / {len(sb)})")

    def arcset(f):
        return sorted((_r(f.points[a]), _r(f.points[b]), round(ang, 6), round(ms, 6), f.boundary_name(bd), grp)
                      for a, b, ang, ms, bd, grp in f.arcs)
    if arcset(ours) != arcset(theirs):
        msgs.append("arcs differ")
    if sorted((_r((x, y)), g) for x, y, g in ours.holes) != sorted((_r((x, y)), g) for x, y, g in theirs.holes):
        msgs.append(f"holes: {ours.holes} vs {theirs.holes}")

    def lab(f, d):
        return (f.block_name(d["block"]), round(d["mesh"], 9), f.circuit_name(d["circuit"]), round(d["magdir"], 6),
                d["group"], d["turns"])
    from collections import Counter
    ca, cb = Counter(lab(ours, d) for d in ours.labels), Counter(lab(theirs, d) for d in theirs.labels)
    if ca != cb:
        msgs.append(f"block labels: {dict(ca - cb)} only ours, {dict(cb - ca)} only theirs")
    return msgs
