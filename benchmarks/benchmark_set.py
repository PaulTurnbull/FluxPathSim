"""The WP25 benchmark set (both rotor topologies, distributed and concentrated windings). D87: FEMM validation runs
on two of them (``VALIDATION``: Prius and Ref-I, about 3 hours of FEMM); the whole set is checked with the MEC alone
(``benchmarks.mec_checks``: converges, plausible results, design checks).

Each entry names its design file, what it covers, where its inputs come from, and the folders where FEMM results
may already be (``femm_runs/<run_dir>``; older runs used the design file's name). Designs live in ``benchmarks/``
(the reference designs) and ``benchmarks/set/`` (WP25). No proprietary designs (D3).

    from benchmarks.benchmark_set import BENCHMARKS, load, coverage
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


@dataclass(frozen=True)
class Benchmark:
    key: str                  # short name; FEMM results go to femm_runs/<key>
    file: str                 # design file, relative to benchmarks/
    topology: str             # "V", "I" (bar), "VV" (double V, WP35) or "SPM" (surface magnets, WP36)
    winding: str              # "ISDW" (integer-slot distributed) or "FSCW" (fractional-slot concentrated)
    post: bool                # V rotor with a centre post
    provenance: str           # "published", "estimated" or "made-up"
    notes: str = ""
    run_dirs: tuple = field(default_factory=tuple)   # older femm_runs folder names, searched after <key>
    half: int = 0             # calibration half (0 / 1): a global factor is fitted on one half, checked on the other
    slot: str = "round_wire"  # "round_wire" or "bar" (hairpin, WP33)

    @property
    def path(self) -> Path:
        return HERE / self.file

    def design(self):
        from fluxpathsim import api
        return api.load(self.path)

    def run_dir(self, femm_runs=None) -> Path:
        """Folder holding this motor's FEMM results: femm_runs/<key> unless only an older folder exists."""
        base = Path(femm_runs) if femm_runs else ROOT / "femm_runs"
        for name in (self.key,) + tuple(self.run_dirs):
            if (base / name).is_dir():
                return base / name
        return base / self.key


BENCHMARKS: tuple = (
    Benchmark("ref_v_prius2004", "ref_v_prius2004.ipm.json", "V", "ISDW", False, "published",
              "2004 Prius, 48 / 8; ORNL dimensions and tests (D45, D51); no centre post",
              half=0),
    Benchmark("bench_v10_fscw", "set/bench_v10_fscw.ipm.json", "V", "FSCW", True, "made-up",
              "12 / 10 tooth coils, 48 V (WP25)", half=0),
    Benchmark("ref_i_oilpump", "ref_i_oilpump.ipm.json", "I", "FSCW", False, "made-up",
              "9 / 6 tooth coils, 48 V oil pump (CP1)", half=1),
    Benchmark("bench_i4_industrial", "set/bench_i4_industrial.ipm.json", "I", "ISDW", False, "made-up",
              "36 / 4 distributed, 560 V DC industrial (WP25)", half=1),
    # WP33: bar (hairpin) stators
    Benchmark("ref_h_hairpin", "ref_h_hairpin.ipm.json", "V", "ISDW", True, "made-up",
              "48 / 8, 6 hairpin layers, a = 4, 400 V (WP33); the CP-D FEMM case", half=1, slot="bar"),
    # WP35: double V (D122)
    Benchmark("ref_w_doublev", "ref_w_doublev.ipm.json", "VV", "ISDW", True, "made-up",
              "48 / 8 double V on the Ref-H hairpin stator and winding (only the rotor differs), 400 V (WP35); the "
              "CP-E FEMM case", half=0, slot="bar"),
    # WP36: surface magnets
    Benchmark("ref_s_servo", "ref_s_servo.ipm.json", "SPM", "FSCW", False, "made-up",
              "12 / 10 tooth coils, radial surface magnets under a 0.3 mm bandage, 320 V servo (WP36); the CP-F FEMM "
              "case", half=1),
)

# Paul's private example designs (estimated from memory or home-made, used only to exercise the program; not part of
# the public release, D132) are added when their folder is present.
try:
    from benchmarks.private import PRIVATE_BENCHMARKS
except ImportError:
    PRIVATE_BENCHMARKS = ()
PUBLIC = BENCHMARKS
BENCHMARKS = BENCHMARKS + tuple(PRIVATE_BENCHMARKS)

BY_KEY = {b.key: b for b in BENCHMARKS}

# The FEMM validation pair (D87): the rest of the set is checked with the MEC only (``mec_checks``).
VALIDATION = ("ref_v_prius2004", "ref_i_oilpump")
# CP-D (WP33): the hairpin benchmark against FEMM (noload + MTPA)
CP_D = ("ref_h_hairpin",)
# CP-E (WP35): the double-V benchmark against FEMM (noload + MTPA + envelope)
CP_E = ("ref_w_doublev",)
# CP-F (WP36): the surface-magnet benchmark against FEMM (noload + MTPA)
CP_F = ("ref_s_servo",)


def get(key: str) -> Benchmark:
    try:
        return BY_KEY[key]
    except KeyError:
        raise KeyError(f"No benchmark '{key}'. Known: {', '.join(BY_KEY)}") from None


def load(key: str):
    return get(key).design()


def select(keys=None) -> list:
    """Benchmarks by key (comma-separated string or list); None or 'all' gives the whole set, 'validation' the
    FEMM validation pair (D87), 'cp-d' the hairpin FEMM case (WP33), 'cp-e' the double-V case (WP35), 'cp-f' the
    surface-magnet case (WP36), 'public' the set without Paul's private examples (D132)."""
    if keys is None or keys == "all" or keys == ["all"]:
        return list(BENCHMARKS)
    if keys == "public" or keys == ["public"]:
        return list(PUBLIC)
    if keys == "validation" or keys == ["validation"]:
        return [BY_KEY[k] for k in VALIDATION]
    if keys == "cp-d" or keys == ["cp-d"]:
        return [BY_KEY[k] for k in CP_D]
    if keys == "cp-e" or keys == ["cp-e"]:
        return [BY_KEY[k] for k in CP_E]
    if keys == "cp-f" or keys == ["cp-f"]:
        return [BY_KEY[k] for k in CP_F]
    if isinstance(keys, str):
        keys = [k.strip() for k in keys.split(",") if k.strip()]
    return [get(k) for k in keys]


def winding_kind(design) -> str:
    """ISDW / FSCW from the design: slots per pole per phase a whole number (and > 0) = ISDW."""
    q = design.stator.Q / (design.winding.poles * 3)
    return "ISDW" if q >= 1 and abs(q - round(q)) < 1e-9 else "FSCW"


def input_hash(design) -> str:
    """Hash of the inputs that change the FEMM model or the MEC solution (everything except name, description and
    source; operating inputs other than Imax do not change the solved points but are kept: a changed design is a
    changed benchmark). Written into FEMM CSV headers so the harness can tell a stale result."""
    data = json.loads(design.to_json())
    for k in ("name", "description", "source"):
        data.pop(k, None)
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]


def coverage(benchmarks=None) -> dict:
    """Counts by topology x winding, and whether the spec §7 coverage holds (>= 6 motors, both topologies, both
    winding types)."""
    bs = list(benchmarks or BENCHMARKS)
    combos = {}
    for b in bs:
        combos[(b.topology, b.winding)] = combos.get((b.topology, b.winding), 0) + 1
    ok = (len(bs) >= 6 and {b.topology for b in bs} >= {"V", "I"} and {b.winding for b in bs} >= {"ISDW", "FSCW"})
    return {"n": len(bs), "combos": combos, "ok": ok}


def table_rows(benchmarks=None) -> list:
    """(key, name, topology, winding, slots / poles, post, provenance, notes) for reports."""
    rows = []
    for b in benchmarks or BENCHMARKS:
        d = b.design()
        sp = f"{d.stator.Q} / {d.winding.poles}"
        rows.append((b.key, d.name, b.topology + (" + post" if b.post else ""), b.winding, sp, b.provenance,
                     b.notes))
    return rows


if __name__ == "__main__":
    c = coverage()
    for r in table_rows():
        print(" | ".join(str(x) for x in r))
    print(f"{c['n']} motors; coverage {'OK' if c['ok'] else 'incomplete'}: {c['combos']}")
