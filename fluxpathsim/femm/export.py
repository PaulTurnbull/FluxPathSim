"""Export a design as a FEMM 4.2 model ready to mesh and solve (WP29).

:func:`export_femm` writes ``<name>.fem`` (no FEMM needed) with the rotor at a chosen angle and the phase currents of
a chosen operating point in the circuits, and a side note ``<name>.export.txt`` recording the point, currents,
angle, mesh and model version, how to solve it and how to read flux linkage and torque, with the MEC's own values
at the same angle and currents for comparison.

Operating points (``point``):

* ``"noload"`` — id = iq = 0;
* ``"rated"`` — the corner point: MTPA at Imax (from ``results`` if given, else from the design's flux map);
* ``"typical"`` — the typical traction point (D78; from ``results`` if given, else computed);
* ``"current"`` — given currents in A rms: ``id_A_rms`` and ``iq_A_rms``, or ``I_A_rms`` and ``gamma_deg`` (angle
  from the q-axis, id = -I sin gamma, iq = I cos gamma);
* ``"demag"`` — the demagnetization check: id = -Imax, iq = 0.

Rotor angle: the MEC's mechanical angle in degrees (clockwise, D81). Default: the d-axis of pole 0 on the phase-A
axis (theta_e = 0, the middle of the flux-map averaging positions).
"""

from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from . import mesh as _mesh
from .fem_writer import write_fem
from .model import build_model, check_model, femm_rotor_angle

SQRT2 = math.sqrt(2.0)
POINTS = ("noload", "rated", "typical", "current", "demag")
POINT_LABELS = {"noload": "No load", "rated": "Rated point (MTPA at Imax)", "typical": "Typical traction point",
                "current": "Given currents", "demag": "Demagnetization check (id = -Imax)"}


class ExportError(ValueError):
    """The design or the request cannot be exported (message for the user)."""


@dataclass
class ExportPoint:
    kind: str
    id_A: float          # peak (amplitude-invariant Park, as the engine)
    iq_A: float
    rpm: float = float("nan")
    T_Nm: float = float("nan")

    @property
    def I_A(self) -> float:
        return math.hypot(self.id_A, self.iq_A)

    @property
    def gamma_deg(self) -> float:
        """Current angle from the q-axis (deg); 0 at zero current."""
        return math.degrees(math.atan2(-self.id_A, self.iq_A)) if self.I_A > 0 else 0.0


@dataclass
class ExportResult:
    fem_path: Path
    note_path: Optional[Path]
    point: ExportPoint
    theta_r_deg: float           # MEC mechanical rotor angle (clockwise)
    theta_e_deg: float           # electrical angle from the phase-A axis
    age_inner_angle_deg: float   # FEMM's AGE inner angle (counter-clockwise)
    i_abc_A: tuple               # phase currents (peak, instantaneous at this angle)
    circuit_A: tuple             # FEMM circuit currents = phase current / parallel paths
    mesh: str
    counts: dict
    mec: dict = field(default_factory=dict)   # MEC flux linkages and torque at the same angle and currents


def operating_point(design, point: str = "noload", *, id_A_rms=None, iq_A_rms=None, I_A_rms=None, gamma_deg=None,
                    results=None, machine=None, map_settings=None) -> ExportPoint:
    """The dq currents (A peak) of an export point; see the module docstring."""
    if point not in POINTS:
        raise ExportError(f"Unknown operating point '{point}'. Choose one of: {', '.join(POINTS)}.")
    Imax = float(design.operating.Imax_A)
    if point == "noload":
        return ExportPoint("noload", 0.0, 0.0)
    if point == "demag":
        return ExportPoint("demag", -Imax, 0.0)
    if point == "current":
        if id_A_rms is not None or iq_A_rms is not None:
            if I_A_rms is not None or gamma_deg is not None:
                raise ExportError("Give either id and iq, or I and gamma, not both.")
            i_d, i_q = SQRT2 * float(id_A_rms or 0.0), SQRT2 * float(iq_A_rms or 0.0)
        elif I_A_rms is not None:
            g = math.radians(float(gamma_deg or 0.0))
            I = SQRT2 * float(I_A_rms)
            i_d, i_q = -I * math.sin(g), I * math.cos(g)
        else:
            raise ExportError("Give the currents: id and iq, or I and gamma (A rms).")
        if math.hypot(i_d, i_q) > 1.2 * Imax * (1 + 1e-9):
            raise ExportError(f"The current ({math.hypot(i_d, i_q) / SQRT2:.4g} A rms) is more than 1.2 x Imax "
                              f"({1.2 * Imax / SQRT2:.4g} A rms), beyond the flux maps.")
        return ExportPoint("current", i_d, i_q)
    # rated / typical: from results when given (and up to date: the caller's responsibility), else computed
    if results is not None:
        op = results.rated if point == "rated" else results.typical
        if op is None:
            raise ExportError("The typical point is not reachable for this design (or the run was in fixed mode).")
        return ExportPoint(point, float(op.i_d), float(op.i_q), float(op.rpm), float(op.T_em))
    from fluxpathsim.performance import machine_model
    m = machine if machine is not None else machine_model(design, map_settings=map_settings)
    if point == "rated":
        _, i_d, i_q, T = m.law(m.Imax)                  # MTPA, or id = 0 (control "id0", D127)
        return ExportPoint("rated", float(i_d), float(i_q), float(m.base_speed()), float(T))
    from fluxpathsim.results import typical_point
    op = typical_point(m, float(design.operating.speed_max_rpm))
    if op is None:
        raise ExportError("The typical point is not reachable for this design.")
    return ExportPoint("typical", float(op.i_d), float(op.i_q), float(op.rpm), float(op.T_em))


def default_rotor_angle_deg(design, sp=None) -> float:
    """MEC rotor angle (mechanical deg) with pole 0's d-axis on the phase-A axis (theta_e = 0)."""
    if sp is None:
        from fluxpathsim.mec.builder import build_stator_part
        sp = build_stator_part(design)
    return math.degrees(sp.phi_A)


def export_femm(design, path, point: str = "noload", rotor_angle_deg: Optional[float] = None,
                mesh: str = _mesh.DEFAULT_PRESET, sector: bool = False, *, results=None, machine=None,
                map_settings=None, note: bool = True, mec_check: bool = True, **point_kw) -> ExportResult:
    """Write ``path`` (``.fem`` added if missing) and its side note. ``mesh``: a preset (coarse / normal / fine) or
    a WP25 study setting name. ``point_kw``: ``id_A_rms``, ``iq_A_rms``, ``I_A_rms``, ``gamma_deg`` for
    ``point="current"``. ``results`` (up to date) or ``machine`` supply the rated / typical point; otherwise it is
    computed from the flux map at ``map_settings`` (cached maps are reused). ``mec_check``: solve the MEC at the same angle and currents for the side note.
    Raises :class:`ExportError` with a message for the user."""
    from fluxpathsim.mec.builder import park_currents
    from fluxpathsim.model import check

    if sector:
        raise ExportError("Sector export (periodic boundaries) is not available yet; export the full machine.")
    errors = [i for i in check(design) if getattr(i, "level", "") == "error"]
    if errors:
        raise ExportError("The design has input errors: " + "; ".join(getattr(e, "message", str(e)) for e in errors))
    path = Path(path)
    if path.suffix.lower() != ".fem":
        path = path.with_name(path.name + ".fem")
    try:
        setting = _mesh.get(mesh)
    except KeyError as e:
        raise ExportError(str(e)) from None
    op = operating_point(design, point, results=results, machine=machine, map_settings=map_settings, **point_kw)
    try:
        m = build_model(design, **setting.build_kwargs(design))
    except ValueError as e:
        raise ExportError(f"Cannot build the FEMM model: {e}") from None
    problems = check_model(m)
    if problems:
        raise ExportError("The FEMM model is not sound: " + "; ".join(problems[:3]))
    from fluxpathsim.mec.machine import machine_parts
    sp, rp = machine_parts(design)                      # saturable, exactly as a run
    th_deg = default_rotor_angle_deg(design, sp) if rotor_angle_deg is None else float(rotor_angle_deg)
    th = math.radians(th_deg)
    te = sp.p * (th - sp.phi_A)
    i_abc = park_currents(op.id_A, op.iq_A, te)
    amps = tuple(float(i) / m.parallel_paths for i in i_abc)
    from fluxpathsim import __version__
    comment = (f"FluxPathSim {__version__} export: {design.name}; {POINT_LABELS[op.kind]}; rotor {th_deg:.6g} deg (MEC); "
               f"mesh {mesh}")
    write_fem(m, path, th, amps, comment=comment)
    counts = {"nodes": len(m.nodes), "segments": len(m.segments), "arcs": len(m.arcs),
              "block_labels": len(m.labels), "materials": len(m.materials)}
    mec = _mec_values(sp, rp, th, op) if mec_check else {}
    res = ExportResult(path, None, op, th_deg, math.degrees(te), femm_rotor_angle(th), tuple(map(float, i_abc)),
                       amps, mesh, counts, mec)
    if note:
        res.note_path = path.with_name(path.stem + ".export.txt")
        res.note_path.write_text(side_note(design, m, res, setting), encoding="utf-8")
    return res


def _mec_values(sp, rp, theta_r: float, op: ExportPoint) -> dict:
    """MEC phase / dq flux linkages (2-D part only, as FEMM: the end-winding term removed) and torque, from the
    saturable parts of a run (``machine_parts``)."""
    from fluxpathsim.mec.builder import flux_linkage, park
    try:
        fl = flux_linkage(sp, rp, theta_r, op.id_A, op.iq_A)
    except Exception as e:                                   # pragma: no cover - reported, not fatal
        return {"error": str(e)}
    lam2d = np.asarray(fl.lambda_abc) - sp.L_end_H * np.asarray(fl.i_abc)
    ld, lq = park(lam2d, fl.theta_e)
    return {"lambda_abc_Wb": tuple(map(float, lam2d)), "lambda_d_Wb": float(ld), "lambda_q_Wb": float(lq),
            "torque_Nm": 1.5 * sp.p * (fl.lambda_d * op.iq_A - fl.lambda_q * op.id_A), "L_end_H": float(sp.L_end_H),
            "lambda_d_with_end_Wb": float(fl.lambda_d), "lambda_q_with_end_Wb": float(fl.lambda_q)}


def side_note(design, m, r: ExportResult, setting) -> str:
    from fluxpathsim import __version__
    from fluxpathsim.fluxmap import FLUXMAP_VERSION
    op = r.point
    a = m.parallel_paths
    L = []
    w = L.append
    w(f"FEMM model exported by FluxPathSim {__version__} on {_dt.datetime.now():%Y-%m-%d %H:%M}")
    w("")
    w(f"Design         {design.name}")
    w(f"FEMM file      {r.fem_path.name}  (FEMM 4.2, magnetics, planar, mm, depth {m.depth_mm:g} mm)")
    w(f"Model          full machine, {m.info.get('Q')} slots, {m.poles} poles; rotor drawn at angle 0, turned by the "
      f"air-gap element 'AGE'")
    w(f"               {r.counts['nodes']} nodes, {r.counts['segments']} segments, {r.counts['arcs']} arcs, "
      f"{r.counts['block_labels']} block labels; model generator WP07/WP29, flux-map version {FLUXMAP_VERSION}")
    w(f"Materials      {m.info.get('steel')} (B-H curve, lamination fill {design.materials.kst:g}); "
      f"{m.info.get('magnet')} (linear, at the magnet temperature); copper; air")
    w(f"Mesh           {r.mesh}: {setting.describe()}")
    w("")
    w("Operating point")
    w(f"  {POINT_LABELS[op.kind]}")
    w(f"  id = {op.id_A:.6g} A peak ({op.id_A / SQRT2:.6g} A rms), iq = {op.iq_A:.6g} A peak "
      f"({op.iq_A / SQRT2:.6g} A rms)")
    w(f"  I = {op.I_A / SQRT2:.6g} A rms, gamma = {op.gamma_deg:.4f} deg from the q-axis")
    if not math.isnan(op.rpm):
        w(f"  at {op.rpm:.6g} rpm, MEC EM torque {op.T_Nm:.6g} N m (flux-map value)")
    w(f"  Rotor angle: {r.theta_r_deg:.6g} deg mechanical (MEC, clockwise) = AGE inner angle {r.age_inner_angle_deg:.6g}"
      f" deg in FEMM (counter-clockwise); electrical angle {r.theta_e_deg:.6g} deg from the phase-A axis")
    w("  Phase currents (instantaneous, A):  " + "  ".join(f"{c} {i:.6g}" for c, i in zip(m.circuits, r.i_abc_A)))
    w(f"  FEMM series circuits carry phase current / {a} parallel path(s):  " +
      "  ".join(f"{c} {i:.6g}" for c, i in zip(m.circuits, r.circuit_A)))
    w("")
    w("How to solve")
    w("  1. Open the .fem file in FEMM 4.2.")
    w("  2. Analysis > Analyze (FEMM builds the mesh itself; Mesh > Create Mesh only to look at it first).")
    w("  3. Analysis > View Results opens the post-processor.")
    w("  To turn the rotor: Properties > Boundary > AGE > Inner angle (deg, counter-clockwise) = minus the MEC rotor")
    w("  angle in degrees. Phase currents for another angle follow from the dq currents: ia = id cos(te) - iq sin(te),")
    w("  ib and ic with te - 120 and te - 240 deg, te = p (theta_r - phi_A); set Properties > Circuits > A, B, C.")
    w("")
    w("How to read the results")
    w(f"  Flux linkage: View > Circuit Props, per circuit; divide by {a} (parallel paths) for the phase flux linkage.")
    w("  These are 2-D values: the MEC adds the end-winding leakage L_end x i (below).")
    w("  Torque: the air-gap element gives it directly. In the Lua console (View > Lua console):")
    w('      print(mo_gapintegral("AGE", 0))')
    w("  FEMM counts counter-clockwise torque positive; the MEC's motoring torque turns the rotor clockwise, so")
    w("  compare the MEC torque with minus FEMM's value (D81).")
    w(f"  dq flux linkages: lambda_d = 2/3 [la cos(te) + lb cos(te - 120) + lc cos(te - 240)],")
    w("                    lambda_q = -2/3 [la sin(te) + lb sin(te - 120) + lc sin(te - 240)],")
    w(f"  with te = {r.theta_e_deg:.6g} deg here; torque check 3/2 p (lambda_d iq - lambda_q id), p = {m.poles // 2}.")
    if r.mec and "error" not in r.mec:
        mc = r.mec
        w("")
        w("MEC values at the same angle and currents (direct nonlinear solve, 2-D part as FEMM, per phase)")
        w("  lambda_a, lambda_b, lambda_c = " + ", ".join(f"{x * 1e3:.4f}" for x in mc["lambda_abc_Wb"]) + " mWb")
        w(f"  lambda_d = {mc['lambda_d_Wb'] * 1e3:.4f} mWb, lambda_q = {mc['lambda_q_Wb'] * 1e3:.4f} mWb")
        w(f"  torque = {mc['torque_Nm']:.5g} N m (with end windings; they add no torque)")
        w(f"  end-winding leakage L_end = {mc['L_end_H'] * 1e6:.4g} uH per phase (not in the 2-D FEMM model)")
        w("  The CP11 accuracy statement (psi_m within 5 %, Ld / Lq on MTPA within 16 % / 13 %, MTPA torque within")
        w("  8 %) is for averages over rotor positions; single-position values differ by the slot ripple as well.")
    w("")
    w("Units: the design file and the engine store peak currents; the window shows rms. Lengths in mm.")
    return "\n".join(L) + "\n"
