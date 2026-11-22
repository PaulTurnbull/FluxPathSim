"""Steel and magnet library.

JSON material data; monotone B-H spline with mu0-slope extrapolation;
mu(B) and dmu/dB for the Newton Jacobian; magnet properties at temperature;
Steinmetz / Bertotti loss-coefficient fitting. Built in WP03.

Usage::

    from fluxpathsim import materials
    st = materials.steel("M19-29G")
    st.bh.mu(1.5), st.bh.dmu_dB(1.5), st.loss_density(400, 1.2)
    mg = materials.magnet("N42SH").at(120.0)   # Br, Hc, knee at 120 degC

The built-in library is ``library.json`` next to this file. Users can add
their own grades with :func:`load_library` (same JSON format); later files
override earlier ones by name.
"""

from __future__ import annotations

import json
from pathlib import Path

from fluxpathsim.materials.magnet import MU0, Conductor, Magnet, MagnetState
from fluxpathsim.materials.steel import (BHCurve, LossCoefficients, Steel, classical_eddy_coefficient,
                                     fit_loss, loss_points)

__all__ = ["MU0", "BHCurve", "Conductor", "LossCoefficients", "Magnet", "MagnetState", "Steel",
           "classical_eddy_coefficient", "fit_loss", "loss_points", "Library", "load_library",
           "library", "steel", "magnet", "conductor", "steel_names", "magnet_names", "BUILTIN_PATH"]

BUILTIN_PATH = Path(__file__).with_name("library.json")


class Library:
    """A set of named steels, magnets and conductors. Names are case-insensitive."""

    def __init__(self):
        self._steels: dict[str, Steel] = {}
        self._magnets: dict[str, Magnet] = {}
        self._conductors: dict[str, Conductor] = {}
        self._aliases: dict[str, str] = {}
        self.sources: list[Path] = []

    # -- loading -------------------------------------------------------------
    def add_file(self, path: str | Path) -> "Library":
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format_version", 1) > 1:
            raise ValueError(f"{path.name}: materials format version is newer than supported.")
        for name, d in data.get("steels", {}).items():
            self._steels[name.upper()] = Steel(
                name=name, description=d.get("description", ""), thickness_mm=d["thickness_mm"],
                density_kg_m3=d["density_kg_m3"], resistivity_ohm_m=d["resistivity_ohm_m"],
                bh_data=d["bh"], loss_table=d["loss"], Js_T=d.get("Js_T"),
                source=d.get("source", ""), status=d.get("status", ""))
        for alias, d in data.get("steel_aliases", {}).items():
            self._aliases[alias.upper()] = (alias, d["target"])
        for name, d in data.get("magnets", {}).items():
            fields = {k: v for k, v in d.items() if k in Magnet.__dataclass_fields__}
            self._magnets[name.upper()] = Magnet(name=name, **fields)
        for name, d in data.get("conductors", {}).items():
            fields = {k: v for k, v in d.items() if k in Conductor.__dataclass_fields__}
            self._conductors[name.upper()] = Conductor(name=name, **fields)
        self.sources.append(path)
        return self

    # -- lookup ----------------------------------------------------------------
    def steel(self, name: str) -> Steel:
        key = name.upper()
        if key in self._aliases and key not in self._steels:
            target = self.steel(self._aliases[key][1])
            base = {k: v for k, v in target.__dict__.items() if k in Steel.__dataclass_fields__}
            s = Steel(**{**base, "name": self._aliases[key][0], "alias_of": target.name})
            s.__dict__["bh"], s.__dict__["loss"] = target.bh, target.loss  # share fitted objects
            return s
        try:
            return self._steels[key]
        except KeyError:
            raise KeyError(f"Unknown lamination grade '{name}'. Available: {', '.join(self.steel_names())}") from None

    def magnet(self, name: str) -> Magnet:
        try:
            return self._magnets[name.upper()]
        except KeyError:
            raise KeyError(f"Unknown magnet grade '{name}'. Available: {', '.join(self.magnet_names())}") from None

    def conductor(self, name: str) -> Conductor:
        try:
            return self._conductors[name.upper()]
        except KeyError:
            raise KeyError(f"Unknown conductor '{name}'.") from None

    def has_steel(self, name: str) -> bool:
        return name.upper() in self._steels or name.upper() in self._aliases

    def has_magnet(self, name: str) -> bool:
        return name.upper() in self._magnets

    def steel_names(self) -> list[str]:
        """Grades with their own data, then aliases."""
        return [s.name for s in self._steels.values()] + [
            disp for key, (disp, _) in self._aliases.items() if key not in self._steels]

    def magnet_names(self) -> list[str]:
        return [m.name for m in self._magnets.values()]



def load_library(*extra: str | Path) -> Library:
    """Built-in library plus optional user files (later files override by name)."""
    lib = Library().add_file(BUILTIN_PATH)
    for p in extra:
        lib.add_file(p)
    return lib


_DEFAULT: Library | None = None


def library() -> Library:
    """The shared built-in library (loaded once; loss fits computed on first use)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = load_library()
    return _DEFAULT


def steel(name: str) -> Steel:
    return library().steel(name)


def magnet(name: str) -> Magnet:
    return library().magnet(name)


def conductor(name: str) -> Conductor:
    return library().conductor(name)


def steel_names() -> list[str]:
    return library().steel_names()


def magnet_names() -> list[str]:
    return library().magnet_names()
