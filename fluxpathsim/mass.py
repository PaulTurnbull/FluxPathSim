"""Active-part mass estimate (Paul, CP-C, D103 / D104): stator steel, rotor steel, winding conductor, magnets.

Every number comes from the same geometry the MEC and the loss model use:

- **Stator steel**: teeth + yoke lamination area (annulus less the slots) x stack length x stacking factor x steel
  density (`StatorGeometry.iron_mass_kg`, as the iron-loss model).
- **Rotor steel**: rotor lamination area (rotor disc less shaft bore and magnet pockets, exact partition of WP05)
  x stack length x stacking factor x steel density. The shaft is not included.
- **Winding**: 3 phases x Nph x a turns x mean turn length (active length + both end turns, as Rs) x conductor
  copper (or aluminium) area x conductor density. Insulation, slot liners, leads and varnish are not included.
- **Magnets**: magnet cross-section per pole x poles x stack length x magnet density.

Housing, shaft, bearings, end plates and the inverter are outside the model. Masses in kg.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

LABELS = {"stator_steel_kg": "Stator steel", "rotor_steel_kg": "Rotor steel", "winding_kg": "Winding",
          "magnets_kg": "Magnets", "total_kg": "Total active mass"}


@dataclass(frozen=True)
class Masses:
    stator_steel_kg: float
    rotor_steel_kg: float
    winding_kg: float               # conductor metal only (copper or aluminium, from the design)
    magnets_kg: float
    conductor: str = "copper"

    @property
    def total_kg(self) -> float:
        return self.stator_steel_kg + self.rotor_steel_kg + self.winding_kg + self.magnets_kg

    def as_dict(self) -> dict:
        out = {k: v for k, v in asdict(self).items() if k != "conductor"}
        out["total_kg"] = self.total_kg
        return out

    def rows(self) -> list:
        """(label, kg) for tables; the winding row names its conductor."""
        d = self.as_dict()
        return [(LABELS[k] + (f" ({self.conductor})" if k == "winding_kg" else ""), d[k]) for k in LABELS]


def masses(design, der=None) -> Masses:
    """Masses of the active parts; NaN for a part whose geometry or material cannot be built."""
    from fluxpathsim import materials
    from fluxpathsim.model import derived
    der = derived(design) if der is None else der
    lib = materials.library()
    nan = float("nan")
    kst = design.materials.kst
    try:
        rho_fe = lib.steel(design.materials.steel).density_kg_m3
    except KeyError:
        rho_fe = nan
    stator = nan
    if der.stator is not None:
        stator = sum(der.stator.iron_mass_kg(rho_fe, kst).values())
    rotor = magnets = nan
    if der.rotor is not None:
        rotor = der.rotor.iron_mass_kg(rho_fe, kst)
        try:
            magnets = der.rotor.magnet_mass_kg(lib.magnet(design.materials.magnet).density_kg_m3)
        except KeyError:
            pass
    winding = nan
    if der.winding is not None:
        try:
            rho_c = lib.conductor(design.materials.conductor).density_kg_m3
            winding = 3 * der.winding.conductor_volume_per_phase_m3 * rho_c
        except (KeyError, AttributeError):
            pass
    return Masses(*(float(x) if x is not None and math.isfinite(x) else nan
                    for x in (stator, rotor, winding, magnets)), conductor=design.materials.conductor)
