"""Generic magnetic equivalent-circuit network (WP09).

A network is a set of named **nodes** (magnetic scalar potential psi) and
**branches**. Branch kinds:

* reluctance branch from node a to node b with reluctance R and an optional
  series MMF source Fs driving flux from a to b:   R phi = (psi_a - psi_b) + Fs
  (a magnet is R = lm / (mu0 mu_r A), Fs = Hc lm);
* flux-source branch carrying a fixed flux Phi from a to b.

A reluctance branch becomes **saturable** (WP13) when it is given a B-H curve
``bh`` (any object with vectorised ``H(B)``, ``dH_dB(B)`` and, for the energy line
search, ``w(B)`` = integral of H dB, such as ``materials.Steel.bh``): its MMF drop
is then l H(phi / A) instead of R phi. Its stored R (default: l / (mu A) at
1.0 T) is used only for the spanning-tree order, the linear solvers and the
starting point of the nonlinear solve.

Branches optionally carry a cross-section area and a path length (for flux
density) and a region key (e.g. ``"stator.tooth_body[3]"``)
shared with the drawing module (D32).

**Boundaries** (D4): ``periodic(image, target, anti)`` identifies an image node
with a target node, psi_image = s psi_target with s = -1 for anti-periodic
boundaries. Branches touching the image are re-attached to the target with that
sign, so the system matrices stay symmetric and a sector carries the flux that
leaves one side into the other.

**Sub-networks** (D31): ``include(other, prefix, join)`` copies another network
in, renaming its nodes with a prefix except the interface nodes listed in
``join``, which are merged with nodes of this network. The stator and rotor
parts of the machine network are joined at the air-gap nodes this way.

Topology analysis (:meth:`Network.topology`) builds the signed incidence
matrix and a spanning tree with a union-find that tracks potential signs. A
connected part containing an anti-periodic loop needs no reference node (its
potentials are fixed); every other part gets one reference node at psi = 0.
The tree / co-tree split gives the loop (mesh) basis used by the mesh solver;
flux-source branches are always co-tree links (their loop flux is known).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

MU0 = 4e-7 * math.pi


@dataclass
class Branch:
    name: str
    a: str
    b: str
    kind: str                       # "reluctance" | "flux_source"
    R: float = 0.0                  # reluctance (1/H); reluctance branches only
    Fs: float = 0.0                 # series MMF (A) driving flux a -> b
    Phi: float = 0.0                # fixed flux (Wb), flux-source branches only
    area_m2: float | None = None
    length_m: float | None = None
    key: str = ""
    bh: object = None               # B-H curve: saturable branch (length_m and area_m2 required)


@dataclass(frozen=True)
class Topology:
    nodes: tuple                    # canonical node names (after boundary identification)
    index: dict                     # canonical name -> row
    A: sp.csr_matrix                # signed incidence, nodes x branches: drop = A.T psi, KCL: A phi = 0
    reference: tuple                # rows held at psi = 0 (one per balanced connected part)
    tree: np.ndarray                # branch indices in the spanning tree
    cotree: np.ndarray              # branch indices not in the tree (one loop each)
    loops: np.ndarray               # (len(cotree), branches) loop matrix B, A B.T = 0
    alias: dict                     # any node name -> (canonical name, sign)


class Network:
    def __init__(self, name: str = ""):
        self.name = name
        self.nodes: list[str] = []
        self._node_set: set[str] = set()
        self.branches: list[Branch] = []
        self._branch_names: set[str] = set()
        self.boundaries: dict[str, tuple[str, int]] = {}      # image -> (target, sign)
        self._topo: Topology | None = None

    # -- construction ------------------------------------------------------------------
    def node(self, name: str) -> str:
        if name not in self._node_set:
            self.nodes.append(name)
            self._node_set.add(name)
            self._topo = None
        return name

    def _add(self, br: Branch) -> Branch:
        if br.name in self._branch_names:
            raise ValueError(f"Duplicate branch name '{br.name}'.")
        if br.a == br.b and br.a not in self.boundaries:
            raise ValueError(f"Branch '{br.name}' connects node '{br.a}' to itself.")
        self.node(br.a)
        self.node(br.b)
        self.branches.append(br)
        self._branch_names.add(br.name)
        self._topo = None
        return br

    def _auto(self, prefix: str) -> str:
        return f"{prefix}{len(self.branches)}"

    def reluctance(self, a: str, b: str, R: float | None = None, *, length_m: float | None = None,
                   area_m2: float | None = None, mu_r: float | None = None, Fs: float = 0.0,
                   name: str | None = None, key: str = "", bh=None) -> Branch:
        """Reluctance branch a -> b, given directly (R) or as length / (mu0 mu_r area). Optional series MMF Fs.

        With a B-H curve ``bh`` the branch is saturable (length_m and area_m2 required); R or mu_r then only
        set the starting point of the nonlinear solve (default mu_r = the curve's value at 1.0 T)."""
        if bh is not None:
            if not (length_m and area_m2 and length_m > 0 and area_m2 > 0):
                raise ValueError("A saturable branch (bh given) needs positive length_m and area_m2.")
            for f in ("H", "dH_dB"):
                if not callable(getattr(bh, f, None)):
                    raise ValueError(f"The B-H curve must provide {f}(B).")
            if R is None and mu_r is None:
                mu_r = 1.0 / (MU0 * float(bh.H(1.0)))                 # secant mu_r at 1.0 T
        if mu_r is None:
            mu_r = 1.0
        if R is None:
            if not (length_m and area_m2 and length_m > 0 and area_m2 > 0 and mu_r > 0):
                raise ValueError("Give R, or positive length_m, area_m2 and mu_r.")
            R = length_m / (MU0 * mu_r * area_m2)
        if not (R > 0 and math.isfinite(R)):
            raise ValueError(f"Reluctance must be positive and finite (got {R}).")
        return self._add(Branch(name or self._auto("R"), a, b, "reluctance", R=float(R), Fs=float(Fs),
                                area_m2=area_m2, length_m=length_m, key=key, bh=bh))

    def mmf_source(self, a: str, b: str, F: float, R: float, *, name: str | None = None, **kw) -> Branch:
        """MMF source F (driving flux a -> b) in series with reluctance R (> 0)."""
        return self.reluctance(a, b, R, Fs=F, name=name or self._auto("F"), **kw)

    def magnet(self, a: str, b: str, *, lm_m: float, area_m2: float, Hc_A_m: float, mu_r: float,
               name: str | None = None, key: str = "") -> Branch:
        """Linear magnet magnetized from a towards b: R = lm / (mu0 mu_r A), Fs = Hc lm."""
        return self.reluctance(a, b, length_m=lm_m, area_m2=area_m2, mu_r=mu_r, Fs=Hc_A_m * lm_m,
                               name=name or self._auto("M"), key=key)

    def flux_source(self, a: str, b: str, Phi: float, *, name: str | None = None, key: str = "") -> Branch:
        return self._add(Branch(name or self._auto("S"), a, b, "flux_source", Phi=float(Phi), key=key))

    def periodic(self, image: str, target: str, anti: bool = False) -> None:
        """Identify node ``image`` with ``target``: psi_image = psi_target (periodic) or -psi_target (anti)."""
        if image == target:
            raise ValueError("A boundary must link two different nodes.")
        if image in self.boundaries:
            raise ValueError(f"Node '{image}' already has a boundary link.")
        self.node(image)
        self.node(target)
        self.boundaries[image] = (target, -1 if anti else 1)
        self._resolve(image)                                      # rejects cycles of links
        self._topo = None

    def include(self, other: "Network", prefix: str = "", join: dict | None = None) -> dict:
        """Copy ``other`` into this network. Its nodes are renamed ``prefix + name`` except those in
        ``join`` ({other node: node of this network}), which are merged. Returns the name map."""
        join = join or {}
        for k in join:
            if k not in other._node_set:
                raise ValueError(f"Interface node '{k}' is not in network '{other.name}'.")
        m = {n: join.get(n, prefix + n) for n in other.nodes}
        for n in m.values():
            self.node(n)
        for br in other.branches:
            self._add(Branch(prefix + br.name, m[br.a], m[br.b], br.kind, br.R, br.Fs, br.Phi, br.area_m2,
                             br.length_m, br.key, br.bh))
        for img, (tgt, s) in other.boundaries.items():
            self.periodic(m[img], m[tgt], anti=s < 0)
        return m

    # -- topology ----------------------------------------------------------------------
    def _resolve(self, name: str) -> tuple[str, int]:
        sign, seen = 1, set()
        while name in self.boundaries:
            if name in seen:
                raise ValueError(f"Boundary links form a cycle at node '{name}'.")
            seen.add(name)
            name, s = self.boundaries[name]
            sign *= s
        return name, sign

    def topology(self) -> Topology:
        if self._topo is not None:
            return self._topo
        if not self.branches:
            raise ValueError("The network has no branches.")
        alias = {n: self._resolve(n) for n in self.nodes}
        canon = [n for n in self.nodes if n not in self.boundaries]
        index = {n: i for i, n in enumerate(canon)}
        nN, nB = len(canon), len(self.branches)
        rows, cols, vals = [], [], []
        ends = []
        for k, br in enumerate(self.branches):
            (na, sa), (nb, sb) = alias[br.a], alias[br.b]
            i, j = index[na], index[nb]
            ends.append((i, sa, j, sb))
            rows += [i, j]
            cols += [k, k]
            vals += [sa, -sb]
        A = sp.csr_matrix((vals, (rows, cols)), shape=(nN, nB))
        A.sum_duplicates()

        # Spanning tree with signed union-find. Low-reluctance branches first; flux sources never.
        parent, sigma, unbalanced = list(range(nN)), [1] * nN, [False] * nN

        def find(x):
            """Root of x and the sign of psi_x relative to psi_root in a balanced labelling."""
            if parent[x] == x:
                return x, 1
            r, s = find(parent[x])
            parent[x] = r
            sigma[x] *= s
            return r, sigma[x]

        order = sorted((k for k, br in enumerate(self.branches) if br.kind == "reluctance"),
                       key=lambda k: self.branches[k].R)
        tree = []
        for k in order:
            i, sa, j, sb = ends[k]
            ri, si = find(i)
            rj, sj = find(j)
            if ri != rj:
                both = unbalanced[ri] and unbalanced[rj]     # each part already has full rank
                parent[rj] = ri
                sigma[rj] = sa * si * sb * sj
                unbalanced[ri] = unbalanced[ri] or unbalanced[rj]
                if not both:
                    tree.append(k)
            elif sa * si != sb * sj and not unbalanced[ri]:       # first anti-periodic loop: fixes potentials
                unbalanced[ri] = True
                tree.append(k)
        roots = {find(x)[0] for x in range(nN)}
        if any(self.branches[k].kind == "flux_source" for k in range(nB)):
            for k, br in enumerate(self.branches):
                if br.kind == "flux_source":
                    i, _, j, _ = ends[k]
                    if find(i)[0] != find(j)[0]:
                        raise ValueError(f"Flux source '{br.name}' is the only path between parts of the network "
                                         f"(flux sources form a cut set); add a reluctance path.")
        reference = tuple(sorted(r for r in roots if not unbalanced[r]))
        tree = np.array(sorted(tree), dtype=int)
        cot = np.array(sorted(set(range(nB)) - set(tree.tolist())), dtype=int)

        keep = np.array([r for r in range(nN) if r not in set(reference)], dtype=int)
        Ar = A[keep]
        if len(tree) != len(keep):
            raise ValueError("Internal error: spanning tree does not match the reduced node count.")
        B = np.zeros((len(cot), nB))
        if len(cot):
            AT = Ar[:, tree].tocsc()
            X = spla.splu(AT).solve(Ar[:, cot].toarray()) if len(tree) else np.zeros((0, len(cot)))
            B[:, tree] = -X.T
            B[np.arange(len(cot)), cot] = 1.0
        self._topo = Topology(tuple(canon), index, A, reference, tree, cot, B, alias)
        return self._topo

    # -- convenience --------------------------------------------------------------------
    def branch(self, name: str) -> Branch:
        for br in self.branches:
            if br.name == name:
                return br
        raise KeyError(name)

    @property
    def is_nonlinear(self) -> bool:
        return any(br.bh is not None for br in self.branches)

    def solve(self, method: str = "mesh", **kw) -> "Solution":
        """Linear solve (WP09), or the nonlinear mesh Newton solve (WP13, D38) when any branch is saturable.
        Keyword arguments go to :func:`fluxpathsim.mec.solver.solve_nonlinear`."""
        from fluxpathsim.mec.solver import solve_linear, solve_nonlinear
        if self.is_nonlinear:
            if method != "mesh":
                raise ValueError("Saturable networks are solved with the mesh (loop-flux) formulation only (D38); "
                                 "use solve_linear() for a linearised nodal cross-check.")
            return solve_nonlinear(self, **kw)
        if kw:
            raise TypeError(f"Unexpected arguments for a linear solve: {sorted(kw)}")
        return solve_linear(self, method)


@dataclass(frozen=True)
class Solution:
    network: Network
    method: str
    phi: np.ndarray                 # branch flux a -> b (Wb)
    drop: np.ndarray                # potential drop psi_a - psi_b (A); for a magnet branch R phi - Fs
    psi: dict                       # node name (incl. boundary images) -> potential (A)
    kcl_residual: float             # max |A phi| / max |phi|
    kvl_residual: float             # max |B drop| / max |drop| (loops)
    info: dict = field(default_factory=dict)

    def flux(self, name: str) -> float:
        return float(self.phi[self._idx(name)])

    def mmf_drop(self, name: str) -> float:
        return float(self.drop[self._idx(name)])

    def B(self, name: str) -> float:
        br = self.network.branches[self._idx(name)]
        return float("nan") if not br.area_m2 else float(self.phi[self._idx(name)] / br.area_m2)

    def by_key(self) -> dict:
        """Peak |B| per region key (for the drawing hook, D32)."""
        out: dict = {}
        for k, br in enumerate(self.network.branches):
            if br.key and br.area_m2:
                out[br.key] = max(out.get(br.key, 0.0), abs(self.phi[k] / br.area_m2))
        return out

    def _idx(self, name: str) -> int:
        for k, br in enumerate(self.network.branches):
            if br.name == name:
                return k
        raise KeyError(name)
