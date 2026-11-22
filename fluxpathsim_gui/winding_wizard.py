"""Winding wizard (WP30): series turns per phase from classical winding data, without Qt.

The user picks layers, coil pitch, turns per coil Nc and parallel paths a; the wizard shows coils per phase,
conductors per slot z, **Nph = coils per phase x Nc / a**, the divisibility checks (the same rules as ``check()``),
winding factors (1st, 5th, 7th), the wire the program would choose, fill, current density at Imax and Rs, and a
table of nearby valid (Nc, a) choices. Every derived number comes from the engine's own winding analysis
(``model.derived``) on a copy of the design with the wizard's values, so it matches a run exactly.
"Apply" writes Nph, layers, coil pitch and a to the design (through the view-model, so the window updates).

Reverse engineering (D103, Paul at CP-C): someone measuring an unknown motor may know only the conductors per slot z,
and perhaps only roughly. ``same_z_options()`` lists every valid parallel-path count a for z and z +- one step; these
have very different Nph (Nph = Q z / (2 m a)) and so very different torque-speed curves. A current density above
``J_SHORT_TIME_A_MM2`` (rms) at Imax gives a warning: Imax can then be held for only a few seconds.

Part 2 (D104): the wire as wound (``wire_awg`` and / or ``wire_strands``; written to the design's wire overrides, so
kfill becomes a check), the back-EMF constant of each choice from one MEC no-load solve per layout (``psi_per_turn``:
at no load the flux linkage is exactly proportional to Nc / a for a given layout, since no current flows), a back-EMF
target that re-centres the same-Nph table on the Nph that meets it, and the winding drawing (``winding_plots``).

Bar (hairpin) windings (WP33): one turn per hairpin, so the choices are the hairpin layers L (2L bars per slot), the
pitch and the parallel paths a: z = 2 L, Nph = Q L / (3 a) (:func:`evaluate_bar`). The wizard shows the bar size
(entered or filling the slot), copper fill, current density, Rs (DC, winding temperature), the AC factor R_ac / R_dc
of the in-slot length (WP32) at base speed and at maximum speed, the back-EMF constant, and whether the generated
connection scheme gives equal parallel paths and how many special pins it needs (``winding.hairpin_scheme``, D117). Base speed: from the last run (if up to
date) scaled by Nph_run / Nph (base speed goes roughly as 1 / Nph at the same current), else the no-load
voltage-limit speed n0 = Vmax / (p omega-per-rpm psi_1), an upper bound on the base speed. :func:`bar_options`
lists every (L, a) with its Nph for the choices table.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from fluxpathsim.winding import build_layout, winding_issues

SQRT2 = math.sqrt(2.0)
SQRT3 = math.sqrt(3.0)
NOLOAD_POSITIONS = 24           # rotor positions for psi_per_turn (0.2 % from the run's 48-position back-EMF, Prius)
J_SHORT_TIME_A_MM2 = 45.0       # A/mm2 rms at Imax above which Imax is a few-seconds rating (Paul, D103)


@dataclass
class WizardResult:
    layers: int
    pitch: int
    pitch_auto: bool
    Nc: int
    a: int
    wire_awg: Optional[float] = None                # as entered (None = auto from kfill)
    wire_strands: Optional[int] = None
    coils_per_phase: int = 0
    conductors_per_slot: int = 0
    Nph: int = 0
    kw: dict = field(default_factory=dict)          # harmonic order -> winding factor
    q: str = ""                                     # slots per pole per phase (fraction)
    winding_type: str = ""                          # "distributed" | "tooth coil"
    wire: str = ""
    fill: float = float("nan")                      # copper / winding area
    fill_gross: float = float("nan")                # insulated wire / winding area
    J_rms: float = float("nan")                     # A/mm2 rms at Imax
    Rs_ohm: float = float("nan")
    wire_gauge: Optional[float] = None              # the wire used (auto or entered)
    wire_n: Optional[int] = None
    psi_1_Wb: float = float("nan")                  # no-load fundamental flux linkage (MEC), when psi_unit is given
    # bar (hairpin) windings, WP33 (layers = hairpin layers, Nc = 1)
    bar: bool = False
    bar_width_mm: Optional[float] = None            # as entered (None = fills the slot)
    bar_height_mm: Optional[float] = None
    bar_size: str = ""                              # bar actually used, "w x h mm"
    ac_base: float = float("nan")                   # R_ac / R_dc of the in-slot length at base speed
    ac_max: float = float("nan")                    # ... at maximum speed
    base_rpm: float = float("nan")
    base_source: str = ""                           # "run" (scaled to this Nph) | "n0" (no-load voltage-limit speed)
    f_max_Hz: float = float("nan")
    paths_balanced: Optional[bool] = None
    welds: int = 0                                  # per phase (D117: all of one span per hairpin layer)
    special_pins: int = 0                           # per phase: steps, layer changes, jumper (crown end)
    special_shapes: int = 0                         # distinct special pin shapes
    i_pins: int = 0                                 # per phase: single-sided pins at the leads and star ends
    errors: list = field(default_factory=list)      # messages that stop Apply
    warnings: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def ke(self, poles: int) -> float:
        """Back-EMF constant: fundamental line-line rms per 1000 rpm (V/krpm), NaN if unknown."""
        return ke_from_psi(self.psi_1_Wb, poles)


def ke_from_psi(psi_1_Wb: float, poles: int) -> float:
    """Line-line rms back-EMF (fundamental) at 1000 rpm for a phase flux-linkage amplitude psi_1."""
    return SQRT3 * (poles // 2) * 1000 * 2 * math.pi / 60 * psi_1_Wb / SQRT2


def psi_per_turn(design, layers: int, pitch: Optional[int]) -> float:
    """No-load fundamental flux linkage per turn per coil (Nc = 1, a = 1) from the MEC, Wb; NaN if it cannot be
    solved. psi_1(Nc, a) = psi_per_turn x Nc / a exactly (no current flows at no load, so saturation does not
    depend on the turns). About 0.2 s (one no-load over ``NOLOAD_POSITIONS`` positions)."""
    Q, poles = design.stator.Q, design.winding.poles
    if pitch is None:
        pitch = default_pitch(Q, poles, layers)
    try:
        cpp = build_layout(Q, poles, layers, pitch).coils_per_phase
        from fluxpathsim.mec import machine as M
        d = design.model_copy(deep=True)
        d.winding.layers, d.winding.coil_pitch_slots, d.winding.a, d.winding.Nph = layers, pitch, 1, cpp
        sp, rp = M.machine_parts(d)
        return float(M.no_load(sp, rp, n=NOLOAD_POSITIONS).psi_1)
    except Exception:
        return float("nan")


def nph_for_target(ke_target: float, psi_unit: float, poles: int, coils_per_phase: int) -> float:
    """Series turns per phase giving the target back-EMF constant (V LL rms per krpm); NaN if unknown."""
    k1 = ke_from_psi(psi_unit, poles) / coils_per_phase if coils_per_phase else float("nan")   # per series turn
    return ke_target / k1 if k1 and math.isfinite(k1) and k1 > 0 else float("nan")


def default_pitch(Q: int, poles: int, layers: int) -> int:
    """The program's default coil pitch (the auto value of the Winding tab)."""
    from fluxpathsim.model import default_coil_pitch
    return int(default_coil_pitch(Q, poles, layers))


def evaluate(design, layers: int, pitch: Optional[int], Nc: int, a: int, wire_awg: Optional[float] = None,
             wire_strands: Optional[int] = None, psi_unit: Optional[float] = None) -> WizardResult:
    """Everything the wizard shows for one choice. ``pitch`` None = the default pitch; ``wire_awg`` /
    ``wire_strands`` None = chosen from kfill; ``psi_unit`` (from :func:`psi_per_turn`) gives the back-EMF."""
    Q, poles = design.stator.Q, design.winding.poles
    auto = pitch is None
    if auto:
        pitch = default_pitch(Q, poles, layers)
    r = WizardResult(int(layers), int(pitch), auto, int(Nc), int(a), wire_awg, wire_strands)
    if wire_awg is not None and (not 10 <= wire_awg <= 40 or abs(2 * wire_awg - round(2 * wire_awg)) > 1e-9):
        r.errors.append("Wire size must be a whole or half AWG size from 10 to 40.")
        return r
    if wire_strands is not None and not 1 <= wire_strands <= 200:
        r.errors.append("Strands in hand must be 1 to 200.")
        return r
    if Nc < 1 or a < 1:
        r.errors.append("Turns per coil and parallel paths must be at least 1.")
        return r
    if not 1 <= pitch <= Q // 2:                                        # the check() rule
        r.errors.append(f"The coil pitch must be between 1 and {Q // 2} slots (half the slots).")
        return r
    try:
        lay = build_layout(Q, poles, layers, pitch)
    except ValueError as e:
        r.errors.append(str(e))
        return r
    cpp = lay.coils_per_phase
    r.coils_per_phase = cpp
    r.conductors_per_slot = Nc * lay.positions
    if cpp % a:
        r.errors.append(f"{a} parallel paths do not divide the {cpp} coils per phase "
                        f"(choose a from {divisors(cpp)}).")
        return r
    r.Nph = cpp * Nc // a
    if psi_unit is not None and math.isfinite(psi_unit):
        r.psi_1_Wb = psi_unit * Nc / a
    r.kw = {n: abs(lay.winding_factor(n * lay.p)) for n in (1, 5, 7)}      # electrical harmonic n
    q = lay.q
    r.q = f"{q.numerator}/{q.denominator}" if q.denominator != 1 else str(q.numerator)
    r.winding_type = "tooth coil" if pitch == 1 else "distributed"
    for i in winding_issues(Q, poles, layers, pitch, r.Nph, a):            # the same rules as check()
        (r.errors if i.level == "error" else r.warnings).append(i.message)
    if r.errors:
        return r
    from fluxpathsim.model import derived
    d = design.model_copy(deep=True)
    d.winding.layers, d.winding.coil_pitch_slots, d.winding.a, d.winding.Nph = layers, pitch, a, r.Nph
    d.overrides.wire_awg, d.overrides.wire_strands = wire_awg, wire_strands
    w = derived(d).winding
    if w is None:
        r.errors.append("The winding cannot be analysed with these values (see the Winding tab).")
        return r
    r.wire = w.wire.label if w.wire is not None else "none fits"
    r.fill, r.fill_gross, r.J_rms, r.Rs_ohm = w.fill_achieved, w.fill_gross, w.J_rms_A_mm2, w.Rs_ohm
    if w.wire is not None:
        r.wire_gauge, r.wire_n = w.wire.gauge, w.wire.strands
    r.errors += [i.message for i in w.issues if i.level == "error"]                  # e.g. the wire does not fit
    r.warnings += [i.message for i in w.issues if i.level == "warning"]
    if r.J_rms > J_SHORT_TIME_A_MM2:
        r.warnings.append(short_time_message(r.J_rms))
    return r


def short_time_message(J_rms: float) -> str:
    return (f"Current density at Imax is {J_rms:.1f} A/mm2 rms, above {J_SHORT_TIME_A_MM2:g} A/mm2: "
            f"the maximum current can be sustained for only a few seconds.")


def positions(design, layers: int, pitch: Optional[int]) -> int:
    """Conductor positions per slot (1 single layer, 2 double layer); 0 if the layout is impossible."""
    Q, poles = design.stator.Q, design.winding.poles
    try:
        return build_layout(Q, poles, layers, default_pitch(Q, poles, layers) if pitch is None else pitch).positions
    except ValueError:
        return 0


def nc_from_z(design, layers: int, pitch: Optional[int], z: int):
    """(Nc, None) for z conductors per slot, or (None, message) when z does not fit the layers."""
    pos = positions(design, layers, pitch)
    if pos == 0:
        return None, "The layout is not possible with this pitch."
    if z < pos or z % pos:
        return None, (f"With a double layer the conductors per slot z must be even (two coil sides per slot, "
                      f"Nc = z / 2)." if pos == 2 else f"z must be a multiple of {pos}.")
    return z // pos, None

def divisors(n: int) -> list:
    return [k for k in range(1, n + 1) if n % k == 0]


def options(design, layers: int, pitch: Optional[int], target_Nph: Optional[float] = None, n: int = 8,
            psi_unit: Optional[float] = None) -> list:
    """Up to ``n`` valid (Nc, a, Nph, z) choices nearest ``target_Nph`` (default: the design's Nph), for the table;
    with ``psi_unit`` also the back-EMF constant "Ke" (V LL rms per krpm)."""
    Q, poles = design.stator.Q, design.winding.poles
    if pitch is None:
        pitch = default_pitch(Q, poles, layers)
    try:
        lay = build_layout(Q, poles, layers, pitch)
    except ValueError:
        return []
    cpp, pos = lay.coils_per_phase, lay.positions
    target = target_Nph if target_Nph and math.isfinite(target_Nph) else design.winding.Nph
    rows = []
    for a in divisors(cpp):
        nc0 = max(1, round(target * a / cpp))
        for Nc in range(max(1, nc0 - 2), nc0 + 3):
            rows.append((abs(cpp * Nc // a - target), a, Nc, cpp * Nc // a, Nc * pos))
    rows.sort()
    seen, out = set(), []
    for _, a, Nc, Nph, z in rows:
        if (Nc, a) not in seen:
            seen.add((Nc, a))
            out.append({"Nc": Nc, "a": a, "Nph": Nph, "z": z,
                        "Ke": ke_from_psi(psi_unit * Nc / a, poles) if psi_unit is not None else float("nan")})
        if len(out) == n:
            break
    return out


def same_z_options(design, layers: int, pitch: Optional[int], z: Optional[int] = None, spread: int = 1,
                   wire_awg: Optional[float] = None, wire_strands: Optional[int] = None,
                   psi_unit: Optional[float] = None) -> list:
    """Reverse engineering: the windings with about the same conductors per slot z but different Nph.

    For z (default: the design's) and z +- ``spread`` steps (one step = one turn per coil), every parallel-path count
    a that divides the coils per phase. Nph = coils per phase x Nc / a = Q z / (2 m a). The wire depends only on z,
    so one engine evaluation per z gives the current density J (proportional to 1 / a at the same Imax) and Rs
    (proportional to 1 / a^2) exactly. Rows: z as asked first, then the neighbours; within a z, by a."""
    Q, poles = design.stator.Q, design.winding.poles
    if pitch is None:
        pitch = default_pitch(Q, poles, layers)
    try:
        lay = build_layout(Q, poles, layers, pitch)
    except ValueError:
        return []
    cpp, pos = lay.coils_per_phase, lay.positions
    if z is None:
        z = from_design(design).conductors_per_slot or pos
    Nc0 = max(1, round(z / pos))
    rs_override = design.overrides.Rs_ohm is not None
    out = []
    for Nc in sorted(range(max(1, Nc0 - spread), Nc0 + spread + 1), key=lambda n: (n != Nc0, n)):
        base = evaluate(design, layers, pitch, Nc, 1, wire_awg, wire_strands)   # a = 1 meets the divisibility rules
        if not base.ok:
            continue
        for a in divisors(cpp):
            ke = ke_from_psi(psi_unit * Nc / a, poles) if psi_unit is not None else float("nan")
            out.append({"z": Nc * pos, "Nc": Nc, "a": a, "Nph": cpp * Nc // a, "J": base.J_rms / a,
                        "Rs": None if rs_override else base.Rs_ohm / a ** 2, "wire": base.wire, "Ke": ke})
    return out


def from_design(design) -> WizardResult:
    """The wizard's starting point: the design's own winding (Nc = Nph a / coils per phase)."""
    w = design.winding
    layers, pitch = w.layers, w.coil_pitch_slots
    auto = pitch is None
    if auto:
        pitch = default_pitch(design.stator.Q, w.poles, layers)
    try:
        cpp = build_layout(design.stator.Q, w.poles, layers, pitch).coils_per_phase
        Nc = max(1, (w.Nph * w.a) // cpp)
    except ValueError:
        Nc = 1
    o = design.overrides
    return evaluate(design, layers, None if auto else pitch, Nc, w.a, o.wire_awg, o.wire_strands)


def apply(vm, r: WizardResult) -> None:
    """Write the wizard's choice to the design through the view-model (the window and checks update)."""
    if not r.ok:
        raise ValueError("The winding has errors: " + "; ".join(r.errors))
    vm.set_value("winding.layers", r.layers)
    if r.pitch_auto:
        vm.set_override("winding.coil_pitch_slots", False)
    else:
        vm.set_override("winding.coil_pitch_slots", True)
        vm.set_value("winding.coil_pitch_slots", r.pitch)
    vm.set_value("winding.a", r.a)
    vm.set_value("winding.Nph", r.Nph)
    for path, v in (("overrides.wire_awg", r.wire_awg), ("overrides.wire_strands", r.wire_strands)):
        if v is None:
            vm.set_override(path, False)
        else:
            vm.set_override(path, True)
            vm.set_value(path, v)


def summary_rows(r: WizardResult, Imax_A_peak: float, poles: Optional[int] = None) -> list:
    """(label, value) rows for the dialog."""
    f = lambda v, s: "-" if v is None or (isinstance(v, float) and not math.isfinite(v)) else s.format(v)
    rows = [("Winding type", r.winding_type or "-"), ("Slots per pole per phase q", r.q or "-"),
            ("Coils per phase", str(r.coils_per_phase or "-")),
            ("Conductors per slot z", str(r.conductors_per_slot or "-")),
            ("Series turns per phase Nph", str(r.Nph or "-"))]
    if r.kw:
        rows.append(("Winding factor kw1 / kw5 / kw7", " / ".join(f"{r.kw[k]:.4f}" for k in (1, 5, 7))))
    rows += [("Wire (as entered)" if (r.wire_awg is not None or r.wire_strands is not None)
              else "Wire (auto from fill)", r.wire or "-"), ("Copper fill achieved", f(r.fill, "{:.1%}")),
             ("Insulated wire fill", f(r.fill_gross, "{:.1%}")),
             (f"Current density at Imax ({Imax_A_peak / SQRT2:.4g} A rms)",
              f(r.J_rms, "{:.2f} A/mm2 rms") + (" (a few seconds only)" if r.J_rms > J_SHORT_TIME_A_MM2 else "")),
             ("Phase resistance Rs (winding temperature)", f(r.Rs_ohm * 1e3 if r.Rs_ohm == r.Rs_ohm else r.Rs_ohm,
                                                            "{:.4g} mOhm"))]
    if poles:
        rows.append(("Back-EMF constant (MEC no load)", f(r.ke(poles), "{:.4g} V LL rms per 1000 rpm")))
    return rows


# ---------------------------------------------------------------------------
# Bar (hairpin) windings (WP33)
# ---------------------------------------------------------------------------

def bar_default_pitch(Q: int, poles: int) -> int:
    """Default bar pitch: full pitch, one phase per slot (D110)."""
    return default_pitch(Q, poles, 1)


def bar_psi_per_turn(design, pitch: Optional[int]) -> float:
    """No-load fundamental flux linkage of one hairpin layer, one path (Nph = Q / 3), Wb; psi_1(L, a) =
    bar_psi_per_turn x L / a exactly. NaN if it cannot be solved."""
    Q, poles = design.stator.Q, design.winding.poles
    if pitch is None:
        pitch = bar_default_pitch(Q, poles)
    try:
        from fluxpathsim.mec import machine as M
        d = design.model_copy(deep=True)
        d.winding.hairpin_layers, d.winding.coil_pitch_slots, d.winding.a, d.winding.Nph = 1, pitch, 1, Q // 3
        sp, rp = M.machine_parts(d)
        return float(M.no_load(sp, rp, n=NOLOAD_POSITIONS).psi_1)
    except Exception:
        return float("nan")


def vmax_peak(design) -> float:
    from fluxpathsim.performance import v_max
    return float(v_max(design))


def evaluate_bar(design, hairpin_layers: int, pitch: Optional[int], a: int, bar_width_mm: Optional[float] = None,
                 bar_height_mm: Optional[float] = None, psi_unit: Optional[float] = None,
                 base_ref: Optional[tuple] = None) -> WizardResult:
    """Everything the wizard shows for one bar-winding choice. ``psi_unit`` from :func:`bar_psi_per_turn`;
    ``base_ref`` = (base speed rpm, Nph) of an up-to-date run, else the base speed is estimated by n0."""
    from fluxpathsim.winding import MAX_HAIRPIN_LAYERS, hairpin_scheme
    Q, poles = design.stator.Q, design.winding.poles
    auto = pitch is None
    if auto:
        pitch = bar_default_pitch(Q, poles)
    L = int(hairpin_layers)
    r = WizardResult(L, int(pitch), auto, 1, int(a), bar=True, bar_width_mm=bar_width_mm,
                     bar_height_mm=bar_height_mm)
    if not 1 <= L <= MAX_HAIRPIN_LAYERS:
        r.errors.append(f"Hairpin layers must be 1 to {MAX_HAIRPIN_LAYERS}.")
        return r
    if a < 1:
        r.errors.append("Parallel paths must be at least 1.")
        return r
    for v, what in ((bar_width_mm, "Bar width"), (bar_height_mm, "Bar height")):
        if v is not None and not v > 0:
            r.errors.append(f"{what} must be positive (or empty to fill the slot).")
            return r
    if not 1 <= pitch <= Q // 2:
        r.errors.append(f"The coil pitch must be between 1 and {Q // 2} slots (half the slots).")
        return r
    try:
        lay = build_layout(Q, poles, L, pitch, bar=True)
    except ValueError as e:
        r.errors.append(str(e))
        return r
    cpp = lay.coils_per_phase                       # hairpins per phase
    r.coils_per_phase = cpp
    r.conductors_per_slot = 2 * L
    if cpp % a:
        r.errors.append(f"{a} parallel paths do not divide the {cpp} hairpins per phase "
                        f"(choose a from {divisors(cpp)}).")
        return r
    r.Nph = cpp // a
    r.kw = {n: abs(lay.winding_factor(n * lay.p)) for n in (1, 5, 7)}
    q = lay.q
    r.q = f"{q.numerator}/{q.denominator}" if q.denominator != 1 else str(q.numerator)
    r.winding_type = "hairpin (bar), wave"
    for i in winding_issues(Q, poles, L, pitch, r.Nph, a, bar=True):
        (r.errors if i.level == "error" else r.warnings).append(i.message)
    if r.errors:
        return r
    shared = sum(1 for k in range(Q) if sum(1 for m in range(3) if lay.C[m, k].any()) > 1)
    if shared:
        r.warnings.append(f"Pitch {pitch} puts two phases in {shared} of the {Q} slots (bars of different phases side "
                          f"by side); production hairpin stators use full pitch (D110).")
    try:
        sch = hairpin_scheme(lay, a)
    except ValueError as e:                         # no fixed-twist connection for this layout (D117)
        r.warnings.append(str(e))
        sch = None
    if sch is not None:
        r.paths_balanced = sch.balanced
        cnt = sch.counts(0)
        r.welds, r.special_pins, r.i_pins = cnt["weld"], cnt["special"], cnt["I-pin"]
        r.special_shapes = len(sch.special_pins(0))
    if sch is not None and not sch.balanced:
        r.warnings.append(f"With {a} parallel paths the generated connection does not give every path the same "
                          f"EMF (circulating currents); choose a so that each path can take the same share of "
                          f"every slot of a phase belt.")
    if psi_unit is not None and math.isfinite(psi_unit):
        r.psi_1_Wb = psi_unit * L / a
    from fluxpathsim.model import derived
    d = design.model_copy(deep=True)
    w = d.winding
    w.hairpin_layers, w.coil_pitch_slots, w.a, w.Nph = L, pitch, a, r.Nph
    w.bar_width_mm, w.bar_height_mm = bar_width_mm, bar_height_mm
    der = derived(d).winding
    if der is None:
        r.errors.append("The winding cannot be analysed with these values (see the Winding tab).")
        return r
    r.errors += [i.message for i in der.issues if i.level == "error"]
    r.warnings += [i.message for i in der.issues if i.level == "warning"]
    if der.bars is not None:
        r.bar_size = f"{der.bars.width_mm:.3g} x {der.bars.height_mm:.3g} mm"
    r.wire = r.bar_size or "none fits"
    r.fill, r.fill_gross, r.J_rms, r.Rs_ohm = der.fill_achieved, der.fill_gross, der.J_rms_A_mm2, der.Rs_ohm
    p = poles // 2
    nmax = float(design.operating.speed_max_rpm)
    r.f_max_Hz = p * nmax / 60
    if base_ref is not None and all(math.isfinite(float(v)) and v > 0 for v in base_ref):
        r.base_rpm, r.base_source = float(base_ref[0]) * float(base_ref[1]) / r.Nph, "run"
    elif math.isfinite(r.psi_1_Wb) and r.psi_1_Wb > 0:
        r.base_rpm, r.base_source = vmax_peak(design) * 60 / (2 * math.pi * p * r.psi_1_Wb), "n0"
    if der.ac is not None:
        r.ac_max = float(der.ac_factor(r.f_max_Hz))
        if math.isfinite(r.base_rpm):
            r.ac_base = float(der.ac_factor(p * min(r.base_rpm, nmax) / 60))
    if r.J_rms > J_SHORT_TIME_A_MM2:
        r.warnings.append(short_time_message(r.J_rms))
    return r


def bar_options(design, pitch: Optional[int], target_Nph: Optional[float] = None, psi_unit: Optional[float] = None,
                bar_width_mm: Optional[float] = None, bar_height_mm: Optional[float] = None, n: int = 14) -> list:
    """Every valid (hairpin layers, a) for the pitch, nearest ``target_Nph`` first (default: the design's Nph), with
    z, Nph, bar size, J (A/mm2 rms at Imax), Rs, the AC factor at maximum speed and Ke. One engine evaluation per
    layer count (the bar size does not depend on a: J goes as 1 / a, Rs as 1 / a^2)."""
    Q, poles = design.stator.Q, design.winding.poles
    if pitch is None:
        pitch = bar_default_pitch(Q, poles)
    from fluxpathsim.winding import MAX_HAIRPIN_LAYERS
    target = target_Nph if target_Nph and math.isfinite(target_Nph) else design.winding.Nph
    rows = []
    for L in range(1, MAX_HAIRPIN_LAYERS + 1):
        base = evaluate_bar(design, L, pitch, 1, bar_width_mm, bar_height_mm)
        if not base.ok:
            continue
        for a in divisors(base.coils_per_phase):
            Nph = base.coils_per_phase // a
            r = evaluate_bar(design, L, pitch, a, bar_width_mm, bar_height_mm) if a > 1 else base
            if not r.ok:
                continue
            rows.append({"L": L, "a": a, "Nph": Nph, "z": 2 * L, "bar": base.bar_size, "J": base.J_rms / a,
                         "special": r.special_pins, "shapes": r.special_shapes,
                         "Rs": None if design.overrides.Rs_ohm is not None else base.Rs_ohm / a ** 2,
                         "ac_max": base.ac_max, "balanced": r.paths_balanced,
                         "Ke": ke_from_psi(psi_unit * L / a, poles) if psi_unit is not None else float("nan")})
    rows.sort(key=lambda o: (abs(o["Nph"] - target), o["L"], o["a"]))
    return rows[:n]


def bar_from_design(design, base_ref: Optional[tuple] = None, psi_unit: Optional[float] = None) -> WizardResult:
    w = design.winding
    return evaluate_bar(design, w.hairpin_layers, w.coil_pitch_slots, w.a, w.bar_width_mm, w.bar_height_mm,
                        psi_unit=psi_unit, base_ref=base_ref)


def apply_bar(vm, r: WizardResult) -> None:
    """Write a bar-winding choice through the view-model: hairpin layers, pitch, a, bar size (Nph follows, D108)."""
    if not r.ok:
        raise ValueError("The winding has errors: " + "; ".join(r.errors))
    vm.set_value("winding.hairpin_layers", r.layers)
    if r.pitch_auto:
        vm.set_override("winding.coil_pitch_slots", False)
    else:
        vm.set_override("winding.coil_pitch_slots", True)
        vm.set_value("winding.coil_pitch_slots", r.pitch)
    vm.set_value("winding.a", r.a)
    for path, v in (("winding.bar_width_mm", r.bar_width_mm), ("winding.bar_height_mm", r.bar_height_mm)):
        if v is None:
            vm.set_override(path, False)
        else:
            vm.set_override(path, True)
            vm.set_value(path, v)


def bar_summary_rows(r: WizardResult, Imax_A_peak: float, poles: Optional[int] = None) -> list:
    """(label, value) rows for the dialog, bar windings."""
    f = lambda v, s: "-" if v is None or (isinstance(v, float) and not math.isfinite(v)) else s.format(v)
    rows = [("Winding type", r.winding_type or "-"), ("Slots per pole per phase q", r.q or "-"),
            ("Hairpins (turns) per phase", str(r.coils_per_phase or "-")),
            ("Conductors (bars) per slot z", str(r.conductors_per_slot or "-")),
            ("Series turns per phase Nph", str(r.Nph or "-"))]
    if r.kw:
        rows.append(("Winding factor kw1 / kw5 / kw7", " / ".join(f"{r.kw[k]:.4f}" for k in (1, 5, 7))))
    rows += [("Bar (copper)" + (" as entered" if (r.bar_width_mm or r.bar_height_mm) else ", fills the slot"),
              r.bar_size or "-"),
             ("Copper fill achieved", f(r.fill, "{:.1%}")),
             (f"Current density at Imax ({Imax_A_peak / SQRT2:.4g} A rms)",
              f(r.J_rms, "{:.2f} A/mm2 rms") + (" (a few seconds only)" if r.J_rms > J_SHORT_TIME_A_MM2 else "")),
             ("Phase resistance Rs, DC (winding temperature)",
              f(r.Rs_ohm * 1e3 if r.Rs_ohm == r.Rs_ohm else r.Rs_ohm, "{:.4g} mOhm"))]
    base_lab = ("base speed (last run, scaled to this Nph)" if r.base_source == "run" else
                "no-load voltage-limit speed n0 (above base speed)" if r.base_source == "n0" else "base speed")
    rows += [(f"AC factor at {base_lab}", f(r.ac_base, "{:.3f}") + (
                 f"  ({r.base_rpm:.0f} rpm)" if math.isfinite(r.base_rpm) else "")),
             ("AC factor at maximum speed", f(r.ac_max, "{:.3f}") + (
                 f"  ({r.f_max_Hz:.0f} Hz)" if math.isfinite(r.f_max_Hz) else "")),
             ("Parallel paths in the generated connection", "-" if r.paths_balanced is None else (
                 "equal EMFs" if r.paths_balanced else "UNEQUAL EMFs")),
             ("Pins per phase (generated connection)", "-" if r.paths_balanced is None else
              f"{r.coils_per_phase - r.a - r.special_pins} standard, {r.special_pins} special "
              f"({r.special_shapes} shape{'s' if r.special_shapes != 1 else ''}), {r.i_pins} I-pins; "
              f"{r.welds} welds")]
    if poles:
        rows.append(("Back-EMF constant (MEC no load)", f(r.ke(poles), "{:.4g} V LL rms per 1000 rpm")))
    return rows
