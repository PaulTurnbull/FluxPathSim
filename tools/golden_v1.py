"""v1 golden guard (WP28): the recorded behaviour of the v1 engine on the Prius (Ref-V) and Ref-I.

``compute()`` runs both reference designs on a coarse saturable flux map (11 x 11 x 3, no cache) and returns the
quantities the guard fixes: psi_m, Rs, MTPA angle / currents / torque and apparent Ld, Lq at 25 / 50 / 75 / 100 %
Imax, flux linkages / torque / apparent Ld, Lq at three fixed currents, base speed, and the envelope (EM and shaft
torque, current, voltage, efficiency) at 5 speeds. About 4 s.

``tests/test_golden_v1.py`` compares ``compute()`` with ``tests/golden_v1.json`` to a relative 1e-9, and 1e-6 for the
quantities located by the MTPA search (see ``LOCATED``).

Regenerating the golden values is a deliberate, logged act, never automatic (v1.1 plan §4). It needs the
decision number that approves the change, which is written into the file with the date:

    python -m tools.golden_v1 --write --decision D94 --reason "why v1 behaviour changed"

Changing only the tolerance classes (a platform difference, not a change of behaviour) is also a decision, and keeps
the recorded values as they are:

    python -m tools.golden_v1 --settings-only --decision D134 --reason "why the classes changed"

Without ``--write`` / ``--settings-only`` the script prints the differences against the recorded file and exits 1 if
any exceed the tolerance.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_FILE = ROOT / "tests" / "golden_v1.json"
DESIGNS = {"ref_v": ROOT / "benchmarks" / "ref_v_prius2004.ipm.json",
           "ref_i": ROOT / "benchmarks" / "ref_i_oilpump.ipm.json"}
MAP = dict(n_id=11, n_iq=11, n_theta=3)
FRACTIONS = (0.25, 0.5, 0.75, 1.0)
N_SPEEDS = 5
RTOL = 1e-9          # relative tolerance of the guard
ATOL = 1e-12         # absolute floor (values that are exactly 0)
# Quantities located by a maximum search (MTPA angle, its currents and what is evaluated there): the torque is flat at
# its maximum, so the location is only defined to about sqrt(machine epsilon) = 1.5e-8 and moves by that much between
# platforms (Paul's Windows PC vs Claude's Linux, D95). They get RTOL_LOCATED; the values at the optimum (torque) and
# everything at fixed currents keep RTOL. The envelope current and efficiency joined the class under D134: in MTPV the
# envelope point is located by the same kind of search (maximum torque over the current angle), and GitHub CI on
# Python 3.11 moved Ref-I's 3600 rpm current by 2.5e-8 and its efficiency by 1.0e-8 (torque unchanged to 1e-9).
RTOL_LOCATED = 1e-6
LOCATED = ("*.mtpa_*.gamma_deg", "*.mtpa_*.id_A", "*.mtpa_*.iq_A", "*.mtpa_*.Ld_H", "*.mtpa_*.Lq_H",
           "*.base_speed_rpm", "*.envelope[[]*].V_V", "*.envelope[[]*].I_A", "*.envelope[[]*].efficiency")
# Fixed (id, iq) points as fractions of Imax: flux linkages, torque and apparent inductances need no search, so the
# inductances stay guarded at RTOL.
FIXED = ((-0.2, 0.3), (-0.5, 0.5), (-0.7, 0.9))


def rtol_for(key: str) -> float:
    import fnmatch
    return RTOL_LOCATED if any(fnmatch.fnmatchcase(key, p) for p in LOCATED) else RTOL


def _design_values(path: Path) -> dict:
    import numpy as np

    from fluxpathsim import api
    from fluxpathsim.fluxmap import FluxMapSettings
    from fluxpathsim.model import derived
    from fluxpathsim.performance import envelope, machine_model

    d = api.load(path)
    m = machine_model(d, map_settings=FluxMapSettings(**MAP), cache=False)
    fm = m.fm
    out = {"psi_m_Wb": float(fm.psi_m), "Rs_ohm": float(derived(d).winding.Rs_ohm), "Vmax_V": float(m.Vmax)}
    for k in FRACTIONS:
        g, i_d, i_q, T = m.mtpa(k * m.Imax)
        Ld, Lq = fm.apparent_inductances(i_d, i_q)
        out[f"mtpa_{int(k * 100)}"] = {"gamma_deg": float(g), "id_A": float(i_d), "iq_A": float(i_q),
                                       "T_Nm": float(T), "Ld_H": float(Ld), "Lq_H": float(Lq)}
    for k, (fd, fq) in enumerate(FIXED):
        i_d, i_q = fd * m.Imax, fq * m.Imax
        ld, lq = fm.lambda_dq(i_d, i_q)
        Ld, Lq = fm.apparent_inductances(i_d, i_q)
        out[f"fixed_{k}"] = {"id_A": float(i_d), "iq_A": float(i_q), "lambda_d_Wb": float(ld),
                             "lambda_q_Wb": float(lq), "T_Nm": float(fm.torque(i_d, i_q)),
                             "Ld_H": float(Ld), "Lq_H": float(Lq)}
    out["base_speed_rpm"] = float(m.base_speed())
    rpm = np.linspace(0.0, float(d.operating.speed_max_rpm), N_SPEEDS + 1)[1:]
    env = envelope(m, rpm=rpm, refine=False)
    out["envelope"] = [{"rpm": float(r), "T_em_Nm": float(p.T_em), "T_shaft_Nm": float(p.T_shaft),
                        "I_A": float(p.I), "V_V": float(p.V), "efficiency": float(p.efficiency),
                        "region": p.region}
                       for r, p in zip(env.rpm, env.points)]
    return out


def compute() -> dict:
    """The guarded quantities for both reference designs."""
    return {name: _design_values(path) for name, path in DESIGNS.items()}


def _flatten(x, prefix=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _flatten(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, x


def compare(recorded: dict, now: dict, rtol: float | None = None, atol: float = ATOL) -> list[str]:
    """Differences between two value trees, one line each (empty list: equal within tolerance). The tolerance is
    ``rtol_for(key)`` unless ``rtol`` is given."""
    a, b = dict(_flatten(recorded)), dict(_flatten(now))
    msgs = [f"{k}: missing now" for k in a if k not in b] + [f"{k}: new (not recorded)" for k in b if k not in a]
    for k in a:
        if k not in b:
            continue
        x, y = a[k], b[k]
        if isinstance(x, str) or isinstance(y, str):
            if x != y:
                msgs.append(f"{k}: {x!r} -> {y!r}")
        else:
            tol = rtol if rtol is not None else rtol_for(k)
            if not math.isclose(x, y, rel_tol=tol, abs_tol=atol):
                rel = abs(y - x) / max(abs(x), 1e-300)
                msgs.append(f"{k}: {x!r} -> {y!r} (rel {rel:.2e}, tol {tol:.0e})")
    return msgs


def load_recorded(path: Path | None = None) -> dict:
    return json.loads(Path(path or GOLDEN_FILE).read_text(encoding="utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--write", action="store_true", help="record new golden values (needs --decision)")
    ap.add_argument("--settings-only", action="store_true",
                    help="rewrite the tolerance settings, keep the recorded values (needs --decision)")
    ap.add_argument("--decision", help="decision number approving the change, e.g. D94")
    ap.add_argument("--reason", default="", help="one line: why v1 behaviour changed")
    a = ap.parse_args(argv)
    if a.write and a.settings_only:
        ap.error("--write and --settings-only exclude each other")
    if a.settings_only:
        return _write_settings_only(ap, a)
    now = compute()
    if not a.write:
        if not GOLDEN_FILE.exists():
            print(f"No recorded values ({GOLDEN_FILE}).")
            return 1
        msgs = compare(load_recorded()["values"], now)
        print("\n".join(msgs) if msgs else "v1 golden guard: all values within tolerance.")
        return 1 if msgs else 0
    _check_decision(ap, a)
    old = load_recorded() if GOLDEN_FILE.exists() else {"log": []}
    changes = compare(old["values"], now) if "values" in old else ["first recording"]
    _write(old, now, a, len(changes))
    print(f"Wrote {GOLDEN_FILE} ({len(changes)} change(s)); log entry {a.decision.upper()}.")
    return 0


def _settings() -> dict:
    return {"map": MAP, "mtpa_fractions_of_Imax": list(FRACTIONS), "speeds": N_SPEEDS,
            "rtol": RTOL, "atol": ATOL,
            "rtol_located": RTOL_LOCATED, "located": list(LOCATED),
            "fixed_fractions_of_Imax": [list(f) for f in FIXED]}


def _check_decision(ap, a) -> None:
    if not (a.decision and a.decision.upper().startswith("D") and a.decision[1:].isdigit()):
        ap.error("--write / --settings-only need --decision Dnn (changing the golden file is a logged decision)")


def _write(old: dict, values: dict, a, changed: int) -> None:
    log = old.get("log", []) + [{"decision": a.decision.upper(), "date": _dt.date.today().isoformat(),
                                 "reason": a.reason, "changed": changed}]
    doc = {"about": "v1 golden guard values (WP28). Regenerate only with tools/golden_v1.py --write --decision Dnn.",
           "settings": _settings(), "log": log, "values": values}
    GOLDEN_FILE.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def _write_settings_only(ap, a) -> int:
    """New tolerance settings, recorded values untouched (D134)."""
    _check_decision(ap, a)
    if not GOLDEN_FILE.exists():
        ap.error(f"--settings-only needs recorded values ({GOLDEN_FILE})")
    old = load_recorded()
    _write(old, old["values"], a, 0)
    print(f"Wrote the settings of {GOLDEN_FILE} (values unchanged); log entry {a.decision.upper()}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
