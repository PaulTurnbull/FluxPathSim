"""A stand-in for ``pyfemm`` (WP07 tests and ``--dry-run``). It records the drawing calls and answers each solve
with the MEC's own 2-D flux linkages at the same rotor angle and currents, recovered through exactly the
conventions the driver applies to FEMM (AGE angle sign, parallel paths, series circuits). A FEMM-vs-MEC comparison
of fake results is therefore zero to round-off: that tests the plumbing, not the physics.
"""

from __future__ import annotations

import math

import numpy as np


class FakeFemm:
    def __init__(self, design=None):
        self.design = design
        self.calls: list = []
        self.nodes: list = []
        self.segments: list = []
        self.arcs: list = []
        self.labels: list = []
        self.block_props: list = []
        self.materials: dict = {}
        self.bh: dict = {}
        self.circuits: dict = {}
        self.bounds: dict = {}
        self.saved = None
        self._sel_label = None
        self._parts = None
        self._last = None
        self.analyses = 0

    def __getattr__(self, name):                 # any other pyfemm call is accepted and recorded
        if name.startswith("__"):
            raise AttributeError(name)

        def f(*a, **k):
            self.calls.append((name, a))
        return f

    # ---- drawing ----------------------------------------------------------------------------------------------
    def newdocument(self, *a):
        """A new FEMM document starts empty (the mesh study draws several models in one session)."""
        self.calls.append(("newdocument", a))
        self.nodes, self.segments, self.arcs, self.labels, self.block_props = [], [], [], [], []
        self.materials, self.bh, self.circuits, self.bounds = {}, {}, {}, {}

    def openfemm(self, *a):
        self.calls.append(("openfemm", a))

    def mi_addmaterial(self, name, *a):
        self.materials[name] = a

    def mi_addbhpoint(self, name, b, h):
        self.bh.setdefault(name, []).append((b, h))

    def mi_addcircprop(self, name, i, typ):
        self.circuits[name] = float(i)

    def mi_addboundprop(self, name, *a):
        self.bounds[name] = list(a)

    def mi_addnode(self, x, y):
        self.nodes.append((x, y))

    def _node_at(self, x, y, what):
        """FEMM joins segments and arcs to the existing nodes nearest their end points (it does not create
        nodes), so drawing an edge before its end nodes exist silently connects the wrong corners. Refuse it."""
        if not any(abs(x - nx) < 1e-9 and abs(y - ny) < 1e-9 for nx, ny in self.nodes):
            raise ValueError(f"{what} end ({x:g}, {y:g}) is not an existing node: FEMM would snap it to the "
                             "nearest node")

    def mi_addsegment(self, *a):
        self._node_at(a[0], a[1], "mi_addsegment")
        self._node_at(a[2], a[3], "mi_addsegment")
        self.segments.append(a)

    def mi_addarc(self, *a):
        self._node_at(a[0], a[1], "mi_addarc")
        self._node_at(a[2], a[3], "mi_addarc")
        self.arcs.append(a)

    def mi_addblocklabel(self, x, y):
        self.labels.append((x, y))

    def mi_selectlabel(self, x, y):
        self._sel_label = (x, y)

    def mi_setblockprop(self, *a):
        self.block_props.append((self._sel_label, a))

    def mi_saveas(self, path):
        self.saved = path

    def opendocument(self, path):
        """Open a .fem file (WP29 export check): read it back with the package's reader, so circuits, the AGE angle
        and the drawing are what the file says."""
        from fluxpathsim.femm.fem_writer import read_fem
        self.calls.append(("opendocument", (path,)))
        f = read_fem(path)
        self.nodes = list(f.points)
        self.segments = [(f.points[a], f.points[b]) for a, b, *_ in f.segments]
        self.arcs = [(f.points[a], f.points[b]) for a, b, *_ in f.arcs]
        self.labels = [(d["x"], d["y"]) for d in f.labels]
        self.circuits = {c["name"]: c["amps"] for c in f.circuits}
        self.bounds = {b["name"]: [0] * 9 + [b["innerangle"], b["outerangle"]] for b in f.boundaries}
        self.opened = path

    # ---- solving ----------------------------------------------------------------------------------------------
    def mi_modifycircprop(self, name, prop, value):
        if prop == 1:
            self.circuits[name] = float(value)

    def mi_modifyboundprop(self, name, prop, value):
        b = self.bounds.setdefault(name, [0] * 11)
        while len(b) <= prop - 1:
            b.append(0)
        b[prop - 1] = value                       # pyfemm's argument list omits the name (prop 0)

    def mi_analyze(self, *a):
        from fluxpathsim.mec import builder, machine
        self.analyses += 1
        if self.design is None:                                   # the set-up check: a fixed answer
            self._last = (np.array([2.0e-3]), np.array([1.0]), 0.0)
            return
        if self._parts is None:
            self._parts = machine.machine_parts(self.design, saturable=True)
        sp, rp = self._parts
        a = self.design.winding.a
        theta_r = -math.radians(self.bounds["AGE"][9])            # AGE inner angle (prop 10) is -theta_r
        i_abc = np.array([self.circuits[c] for c in "ABC"]) * a
        te = sp.p * (theta_r - sp.phi_A)
        # currents -> dq (inverse of builder.park_currents, amplitude invariant)
        i_d, i_q = builder.park(i_abc, te)
        fl = builder.flux_linkage(sp, rp, theta_r, i_d, i_q)
        lam2d = fl.lambda_abc - sp.L_end_H * fl.i_abc               # FEMM is 2-D: no end-winding term
        T = 1.5 * sp.p * (fl.lambda_d * i_q - fl.lambda_q * i_d)
        self._last = (lam2d * a, i_abc / a, T)

    def mi_loadsolution(self):
        pass

    def mo_getcircuitproperties(self, name):
        lam, cur, _ = self._last
        k = "ABC".index(name) if name in "ABC" else 0
        return (cur[k], 0.0, lam[k])

    def mo_gapintegral(self, name, kind):
        return -self._last[2]           # FEMM: counter-clockwise positive; the MEC's rotor turns clockwise

    def mo_numnodes(self):
        """A made-up node count that grows as the mesh sizes shrink (mesh-study plumbing only)."""
        fine = sum(1.0 / a[2] for _, a in self.block_props if len(a) > 2 and a[2] and a[2] > 0)
        return int(20 * len(self.nodes) + 200 * fine)

    def mo_close(self):
        pass

    def closefemm(self):
        pass
