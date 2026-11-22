"""Permanent magnets and conductors at temperature.

Magnet model (linear recoil line, spec §2.1): in the operating region the
magnet is B = Br(T) + mu0 mu_r H. In the MEC it is an MMF source
Fc = Hc lm in series with the internal reluctance lm / (mu0 mu_r Am), where
Hc = Br / (mu0 mu_r) is the coercivity of the straight recoil line (not the
datasheet HcB, which includes the bend of the curve near the knee).

Temperature: Br(T) = Br20 (1 + aBr (T - Tref)), HcJ(T) = HcJ20 (1 + aHcJ (T - Tref)),
mu_r constant. The knee is placed at Hk = (Hk/HcJ) * HcJ(T); the linear model
is valid while H > -Hk, i.e. while B > B_knee = Br - mu0 mu_r Hk. A positive
B_knee means the knee lies in the second quadrant and the magnet can be
irreversibly demagnetized if any part of it is driven below B_knee.
"""

from __future__ import annotations

from dataclasses import dataclass

MU0 = 4e-7 * 3.141592653589793


@dataclass(frozen=True)
class MagnetState:
    """Magnet properties at one temperature (SI units)."""

    name: str
    T_C: float
    Br_T: float
    mu_r: float
    Hc_A_per_m: float        # coercivity of the linear recoil line, Br / (mu0 mu_r)
    Hcj_A_per_m: float       # intrinsic coercivity at T
    Hk_A_per_m: float        # knee field at T
    B_knee_T: float          # flux density at the knee (B < this -> irreversible loss)
    above_Tmax: bool


@dataclass(frozen=True)
class Magnet:
    name: str
    description: str
    Br_T: float
    Hcb_kA_per_m: float
    Hcj_kA_per_m: float
    mu_r: float
    alpha_Br_pct_per_K: float
    alpha_Hcj_pct_per_K: float
    T_ref_C: float = 20.0
    Tmax_C: float = 150.0
    Hk_over_Hcj: float = 0.9
    density_kg_m3: float = 7500.0
    resistivity_ohm_m: float = 1.5e-6
    source: str = ""
    status: str = ""

    def __post_init__(self):
        if not (self.Br_T > 0 and self.mu_r >= 1 and self.Hcj_kA_per_m > 0):
            raise ValueError(f"Magnet {self.name}: Br, HcJ must be positive and mu_r >= 1.")
        if not 0 < self.Hk_over_Hcj <= 1:
            raise ValueError(f"Magnet {self.name}: Hk/HcJ must be in (0, 1].")

    def Br(self, T_C: float) -> float:
        return self.Br_T * (1 + self.alpha_Br_pct_per_K / 100 * (T_C - self.T_ref_C))

    def Hcj(self, T_C: float) -> float:
        """Intrinsic coercivity in A/m."""
        return self.Hcj_kA_per_m * 1e3 * (1 + self.alpha_Hcj_pct_per_K / 100 * (T_C - self.T_ref_C))

    def Hc(self, T_C: float) -> float:
        """Coercivity of the linear recoil line in A/m (MMF source per metre of thickness)."""
        return self.Br(T_C) / (MU0 * self.mu_r)

    def at(self, T_C: float) -> MagnetState:
        Br = self.Br(T_C)
        Hcj = self.Hcj(T_C)
        Hk = self.Hk_over_Hcj * Hcj
        return MagnetState(name=self.name, T_C=float(T_C), Br_T=Br, mu_r=self.mu_r,
                           Hc_A_per_m=Br / (MU0 * self.mu_r), Hcj_A_per_m=Hcj, Hk_A_per_m=Hk,
                           B_knee_T=Br - MU0 * self.mu_r * Hk, above_Tmax=T_C > self.Tmax_C)


@dataclass(frozen=True)
class Conductor:
    name: str
    resistivity_20C_ohm_m: float
    alpha_per_K: float
    density_kg_m3: float
    source: str = ""

    def resistivity(self, T_C: float) -> float:
        return self.resistivity_20C_ohm_m * (1 + self.alpha_per_K * (T_C - 20.0))
