"""WP32 T3 check (Paul, about 20 min): FEMM time-harmonic single-slot model of a bar winding vs the Dowell AC factor.

Run from the ``code`` folder with the project's Python:

    .venv\\Scripts\\python -m benchmarks.femm.slot_ac <design.ipm.json> --freqs 1 250 500 1000 2000
    .venv\\Scripts\\python -m benchmarks.femm.slot_ac <round-wire design> --hairpin-layers 2   (as a bar winding)

The design must be a bar (hairpin) design, or a round-wire design checked as one with ``--hairpin-layers``. Steps: (1) :func:`fluxpathsim.femm.slot_ac.slot_ac_model` builds one slot
with its bars, iron around it, the air gap and a rotor plate; (2) pyfemm draws it as a time-harmonic problem, each
bar its own circuit at 1 A peak with its phase; (3) for each frequency FEMM solves and the resistive loss of each bar
is read (block integral 4); (4) the per-bar factor P(f) / P(1 Hz) is compared with WP32's Dowell value, and the
mean over the bars (the factor the loss model uses). Output: ``femm_runs/slot_ac/<name>_slot_ac.csv`` and
``..._slot_ac.md``. Acceptance (plan v1.1 WP32): mean factor within 10 % of the analytic value up to the frequency at
the design's maximum speed. ``--dry-run`` uses a stand-in that answers with the analytic values (plumbing check).
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOLERANCE = 0.10


def _re(x):
    return x.real if isinstance(x, complex) else x


def _cnum(z: complex):
    """A current for pyfemm: real when it has no imaginary part (pyfemm formats complex as a + I*b)."""
    z = complex(z)
    return z.real if abs(z.imag) < 1e-12 else z


def draw(femm, m, path) -> Path:
    """New time-harmonic FEMM document with the slot model; saved to ``path``."""
    femm.newdocument(0)
    femm.mi_probdef(0, "millimeters", "planar", 1e-8, m.depth_mm, 30)
    femm.mi_addmaterial("Air", 1, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0)
    femm.mi_addmaterial("Iron", m.materials["Iron"], m.materials["Iron"], 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0)
    femm.mi_addmaterial("Copper", 1, 1, 0, 0, m.conductivity_MS_m, 0, 0, 1, 0, 0, 0, 0, 0)
    for i, c in enumerate(m.currents):
        femm.mi_addcircprop(m.circuit(i), _cnum(c), 1)
    femm.mi_addboundprop("A0", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    x0, x1, y0, y1 = m.box

    drawn = set()

    def node(p):
        key = (round(p[0], 9), round(p[1], 9))
        if key not in drawn:
            drawn.add(key)
            femm.mi_addnode(*p)

    def seg(a, b, bound=""):
        node(a)
        node(b)
        femm.mi_addsegment(a[0], a[1], b[0], b[1])
        if bound:
            femm.mi_selectsegment(0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))
            femm.mi_setsegmentprop(bound, 0, 1, 0, 0)
            femm.mi_clearselected()

    h = m.slot_outline[0][0]
    # outer box (A = 0), split at the bore and rotor lines
    for (a, b) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, m.rotor_y)), ((x1, m.rotor_y), (x1, 0.0)),
                   ((x1, 0.0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, 0.0)), ((x0, 0.0), (x0, m.rotor_y)),
                   ((x0, m.rotor_y), (x0, y0))):
        seg(a, b, "A0")
    seg((x0, m.rotor_y), (x1, m.rotor_y))                               # rotor surface
    seg((x0, 0.0), (-h, 0.0))                                           # bore beside the opening
    seg((h, 0.0), (x1, 0.0))
    pts = list(m.slot_outline)
    for a, b in zip(pts, pts[1:] + pts[:1]):                            # slot outline (incl. the opening line)
        seg(a, b)
    for (bx0, by0, bx1, by1) in m.bars:
        c = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
        for a, b in zip(c, c[1:] + c[:1]):
            seg(a, b)
    for lb in m.labels:
        femm.mi_addblocklabel(lb.x, lb.y)
        femm.mi_selectlabel(lb.x, lb.y)
        femm.mi_setblockprop(lb.material, 0 if lb.meshsize > 0 else 1, lb.meshsize, lb.circuit, 0, 0, 1)
        femm.mi_clearselected()
    femm.mi_zoomnatural()
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    femm.mi_saveas(str(path))
    return path


def solve(femm, m, freqs, log=print) -> list[dict]:
    """Per frequency: each bar's resistive loss (W, time average). The document must be open."""
    rows = []
    for f in freqs:
        femm.mi_probdef(float(f), "millimeters", "planar", 1e-8, m.depth_mm, 30)
        t0 = time.perf_counter()
        femm.mi_analyze(1)
        femm.mi_loadsolution()
        P = []
        for (bx0, by0, bx1, by1) in m.bars:
            femm.mo_selectblock(0.5 * (bx0 + bx1), 0.5 * (by0 + by1))
            P.append(float(_re(femm.mo_blockintegral(4))))
            femm.mo_clearblock()
        femm.mo_close()
        rows.append({"f_Hz": float(f), "P_W": P, "solve_s": time.perf_counter() - t0})
        log(f"  {f:8.1f} Hz: {time.perf_counter() - t0:5.1f} s")
    return rows


def compare(m, rows) -> dict:
    """FEMM factors (P(f) / P(f_ref) per bar), analytic factors and the mean factor at each frequency."""
    ref = np.array(rows[0]["P_W"])
    ka_ref = m.analytic(rows[0]["f_Hz"])           # the reference is DC to about 1e-5 at 1 Hz; divide it out alike
    out = []
    for r in rows[1:]:
        kf = np.array(r["P_W"]) / ref
        ka = m.analytic(r["f_Hz"]) / ka_ref
        out.append({"f_Hz": r["f_Hz"], "femm": kf, "analytic": ka, "femm_mean": float(kf.mean()),
                    "analytic_mean": float(ka.mean()), "error": float(kf.mean() / ka.mean() - 1)})
    within = [o for o in out if o["f_Hz"] <= m.f_max_Hz * (1 + 1e-9)] or out[:1]
    worst = max(abs(o["error"]) for o in within)
    return {"rows": out, "worst_error": worst, "passed": worst <= TOLERANCE, "f_ref_Hz": rows[0]["f_Hz"]}


def write_reports(m, res, out_dir) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in m.name)[:60] + "_slot_ac"
    csv_path, md_path = out_dir / f"{stem}.csv", out_dir / f"{stem}.md"
    n = m.n_bars
    with open(csv_path, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["f_Hz"] + [f"femm_bar{i + 1}" for i in range(n)] + [f"dowell_bar{i + 1}" for i in range(n)]
                    + ["femm_mean", "dowell_mean", "error"])
        for o in res["rows"]:
            wr.writerow([o["f_Hz"]] + [f"{x:.6g}" for x in o["femm"]] + [f"{x:.6g}" for x in o["analytic"]]
                        + [f"{o['femm_mean']:.6g}", f"{o['analytic_mean']:.6g}", f"{o['error']:.5f}"])
    L = [f"# Single-slot AC factor: {m.name}", "",
         f"FEMM time-harmonic, one slot, {n} bars of {m.bar_width_mm:.2f} x {m.bar_height_mm:.2f} mm in a "
         f"{m.slot_width_mm:.2f} mm slot; copper {m.conductivity_MS_m:.1f} MS/m (winding temperature); iron linear "
         f"mu_r {m.materials['Iron']:g}, non-conducting. Bar currents 1 A peak with the phases of the slot pattern "
         f"held by {100 * m.pattern_share:.0f} % of the slots. Factor = loss(f) / loss({res['f_ref_Hz']:g} Hz). "
         f"Bar 1 is nearest the slot opening.", "",
         f"Maximum-speed frequency {m.f_max_Hz:.0f} Hz. Acceptance: mean factor within {100 * TOLERANCE:.0f} % "
         f"up to it. **{'PASSED' if res['passed'] else 'NOT PASSED'}** (worst {100 * res['worst_error']:+.1f} %).",
         "", "| f (Hz) | FEMM mean | Dowell mean | error | " + " | ".join(f"bar {i + 1} FEMM / Dowell" for i in range(n))
         + " |", "|" + "---|" * (4 + n)]
    for o in res["rows"]:
        L.append(f"| {o['f_Hz']:.0f} | {o['femm_mean']:.3f} | {o['analytic_mean']:.3f} | {100 * o['error']:+.1f} % | "
                 + " | ".join(f"{a:.2f} / {b:.2f}" for a, b in zip(o["femm"], o["analytic"])) + " |")
    md_path.write_text("\n".join(L) + "\n")
    return csv_path, md_path


def run(design, freqs=None, femm=None, out=None, log=print) -> dict:
    from fluxpathsim.femm.slot_ac import slot_ac_model

    m = slot_ac_model(design)
    freqs = list(freqs) if freqs else m.frequencies()
    if femm is None:
        import femm as _femm                                            # pyfemm on Paul's machine
        femm = _femm
        femm.openfemm(1)
    out = Path(out) if out else ROOT / "femm_runs" / "slot_ac"
    stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in m.name)[:60]
    log(f"{m.name}: {m.n_bars} bars, f_max {m.f_max_Hz:.0f} Hz, {len(freqs)} frequencies")
    draw(femm, m, out / f"{stem}_slot_ac.fem")
    rows = solve(femm, m, freqs, log)
    res = compare(m, rows)
    csv_path, md_path = write_reports(m, res, out)
    log(f"worst error up to f_max: {100 * res['worst_error']:+.1f} % -> {'PASSED' if res['passed'] else 'NOT PASSED'}")
    log(f"wrote {md_path}")
    return {"model": m, **res, "csv": csv_path, "md": md_path}


class FakeSlotFemm:
    """Stand-in for pyfemm (tests, ``--dry-run``): records the drawing and answers each bar's loss with the analytic
    Dowell value at the frequency set by the last ``mi_probdef``, times the DC loss of 1 A peak."""

    def __init__(self, model):
        self.m = model
        self.calls, self.labels, self.circuits = [], [], {}
        self.f = 0.0
        self._sel = None
        self.saved = None
        self.analyses = 0

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def f(*a, **k):
            self.calls.append((name, a))
        return f

    def mi_probdef(self, f, *a):
        self.f = float(f)

    def mi_addcircprop(self, name, i, typ):
        self.circuits[name] = i

    def mi_addblocklabel(self, x, y):
        self.labels.append((x, y))

    def mi_saveas(self, path):
        self.saved = path

    def mi_analyze(self, *a):
        self.analyses += 1

    def mo_selectblock(self, x, y):
        for i, (x0, y0, x1, y1) in enumerate(self.m.bars):
            if x0 < x < x1 and y0 < y < y1:
                self._sel = i
                return
        raise ValueError("no bar there")

    def mo_blockintegral(self, kind):
        m, i = self.m, self._sel
        R_dc = m.depth_mm * 1e-3 / (m.conductivity_MS_m * 1e6 * m.bar_width_mm * m.bar_height_mm * 1e-6)
        return 0.5 * abs(m.currents[i]) ** 2 * R_dc * float(m.analytic(self.f)[i])


def as_bar_design(design, layers: int, a: int | None = None):
    """A bar (hairpin) version of a design: parallel slot (default width), bars filling it, full pitch, Nph from the
    hairpin rule Q x 2 L / (6 a)."""
    e = design.model_copy(deep=True)
    e.stator.slot_type, e.stator.wt_mm = "bar", None
    e.winding.hairpin_layers = layers
    e.winding.coil_pitch_slots = e.stator.Q // e.winding.poles
    if a:
        e.winding.a = a
    e.winding.Nph = 2 * e.stator.Q * layers // (6 * e.winding.a)
    e.name = f"{design.name} (as {layers} hairpin layers)"
    return e


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("design", help="bar (hairpin) design file (.ipm.json)")
    ap.add_argument("--freqs", type=float, nargs="*", help="frequencies in Hz; the first is the DC reference "
                                                           "(default 1 Hz, then 9 points up to max(2 kHz, 1.2 f_max))")
    ap.add_argument("--out", help="output folder (default femm_runs/slot_ac)")
    ap.add_argument("--hairpin-layers", type=int, choices=(1, 2, 3, 4, 5, 6),
                    help="check a round-wire design as a bar winding with this many hairpin layers (full pitch, "
                         "bars filling the slot, Nph from the hairpin rule)")
    ap.add_argument("--parallel-paths", type=int, help="parallel paths a for --hairpin-layers (default: the design's)")
    ap.add_argument("--dry-run", action="store_true", help="use the stand-in instead of FEMM")
    a = ap.parse_args(argv)
    from fluxpathsim import api
    from fluxpathsim.femm.slot_ac import slot_ac_model

    d = api.load(a.design)
    if a.hairpin_layers:
        d = as_bar_design(d, a.hairpin_layers, a.parallel_paths)
    femm = FakeSlotFemm(slot_ac_model(d)) if a.dry_run else None
    res = run(d, a.freqs, femm=femm, out=a.out)
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
