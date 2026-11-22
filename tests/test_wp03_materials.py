"""WP03: materials library — B-H curves, magnets at temperature, loss fitting, model integration."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import materials as mat
from fluxpathsim.materials import MU0, BHCurve, classical_eddy_coefficient, loss_points
from fluxpathsim.materials.steel import _rounding
from fluxpathsim.model import MotorDesign, check, derived

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
STEELS = ["M19-29G", "NO27-1450H", "NO20-1200H", "M270-35A"]
MAGNETS = ["N42SH", "N38UH", "Y30BH"]
B_DENSE = np.linspace(0.0, 3.0, 3001)


@pytest.fixture(scope="module")
def prius():
    return MotorDesign.load(BENCH / "ref_v_prius2004.ipm.json")


@pytest.fixture(scope="module")
def oilpump():
    return MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")


def _mod(d, group, **kw):
    return d.model_copy(update={group: getattr(d, group).model_copy(update=kw)})


# ---- library ----------------------------------------------------------------

def test_library_contents():
    assert set(STEELS) <= set(mat.steel_names())
    assert set(MAGNETS) <= set(mat.magnet_names())
    assert mat.conductor("Copper").name == "copper"


def test_reference_designs_use_library_grades(prius, oilpump):
    for d in (prius, oilpump):
        assert mat.library().has_steel(d.materials.steel)
        assert mat.library().has_magnet(d.materials.magnet)


def test_lookup_is_case_insensitive_and_unknown_names_list_options():
    assert mat.steel("m19-29g").name == "M19-29G"
    with pytest.raises(KeyError, match="Available: M19-29G"):
        mat.steel("M800-65A")
    with pytest.raises(KeyError, match="N42SH"):
        mat.magnet("N52")


def test_alias_shares_data_with_target():
    a, t = mat.steel("M270-35A"), mat.steel("M19-29G")
    assert a.alias_of == "M19-29G" and a.name == "M270-35A"
    assert a.bh is t.bh and a.loss is t.loss


def test_every_entry_has_a_source():
    data = json.loads(mat.BUILTIN_PATH.read_text())
    for group in ("steels", "magnets", "conductors"):
        for name, d in data[group].items():
            assert d.get("source"), f"{group}/{name} has no source"


def test_user_library_overrides_and_extends(tmp_path):
    user = {"magnets": {"N42SH": {"description": "custom", "Br_T": 1.20, "Hcb_kA_per_m": 900,
                                  "Hcj_kA_per_m": 1600, "mu_r": 1.04, "alpha_Br_pct_per_K": -0.1,
                                  "alpha_Hcj_pct_per_K": -0.5}},
            "conductors": {"silver": {"resistivity_20C_ohm_m": 1.59e-8, "alpha_per_K": 0.0038,
                                      "density_kg_m3": 10490}}}
    p = tmp_path / "mine.json"
    p.write_text(json.dumps(user))
    lib = mat.load_library(p)
    assert lib.magnet("N42SH").Br_T == 1.20
    assert lib.conductor("silver").resistivity(20) == pytest.approx(1.59e-8)
    assert mat.magnet("N42SH").Br_T == 1.31  # shared default library untouched


# ---- B-H curve ----------------------------------------------------------------

@pytest.mark.parametrize("name", STEELS)
def test_bh_monotone_and_mu_positive(name):
    bh = mat.steel(name).bh
    H = bh.H(B_DENSE)
    assert np.all(np.diff(H) > 0)
    assert np.all(bh.mu(B_DENSE) > 0)
    assert np.all(bh.dH_dB(B_DENSE) > 0)
    # dB/dH >= mu0 everywhere: polarization never decreases.
    assert np.all(bh.dH_dB(B_DENSE) <= 1 / MU0 * (1 + 1e-9))


@pytest.mark.parametrize("name", STEELS)
def test_bh_passes_through_data(name):
    bh = mat.steel(name).bh
    assert bh.H(bh.B_data) == pytest.approx(bh.H_data, rel=1e-9)


@pytest.mark.parametrize("name", STEELS)
def test_extrapolation_slope_is_mu0_and_continuous(name):
    bh = mat.steel(name).bh
    B = np.array([bh.B_last + 0.1, bh.B_last + 1.0, 5.0])
    slope = 0.01 / (bh.H(B + 0.01) - bh.H(B))  # dB/dH
    assert slope == pytest.approx(MU0, rel=1e-9)
    # H continuous at the junction; slope from the left within 1 % of mu0.
    eps = 1e-9
    assert bh.H(bh.B_last + eps) == pytest.approx(bh.H(bh.B_last - eps), rel=1e-8)
    assert 1 / bh.dH_dB(bh.B_last - eps) == pytest.approx(MU0, rel=0.01)
    assert 2.9 < bh.B_last < 3.1      # mu0-slope region starts near Js + 1 T


@pytest.mark.parametrize("name", STEELS)
def test_saturation_extension_approaches_Js(name):
    bh = mat.steel(name).bh
    J_far = bh.B_last - MU0 * bh.H_last
    assert J_far == pytest.approx(bh.Js, rel=0.005)
    assert np.all(np.diff(bh.B_knots - MU0 * bh.H_knots) > -1e-12)


@pytest.mark.parametrize("name", STEELS)
def test_symmetry(name):
    bh = mat.steel(name).bh
    B = np.linspace(0.05, 2.5, 50)
    assert bh.H(-B) == pytest.approx(-bh.H(B))
    assert bh.mu(-B) == pytest.approx(bh.mu(B))
    assert bh.dmu_dB(-B) == pytest.approx(-bh.dmu_dB(B))


@pytest.mark.parametrize("name", STEELS)
def test_dmu_and_dnu_match_finite_differences(name):
    bh = mat.steel(name).bh
    B = np.concatenate([np.linspace(0.02, 2.6, 300), bh.B_data * 1.0003])
    h = 1e-6
    fd_mu = (bh.mu(B + h) - bh.mu(B - h)) / (2 * h)
    fd_nu = (bh.nu(B + h) - bh.nu(B - h)) / (2 * h)
    scale_mu = np.max(np.abs(fd_mu))
    assert np.max(np.abs(bh.dmu_dB(B) - fd_mu)) < 1e-5 * scale_mu
    assert np.max(np.abs(bh.dnu_dB(B) - fd_nu)) < 1e-5 * np.max(np.abs(fd_nu))


@pytest.mark.parametrize("name", STEELS)
def test_mu_continuous_at_zero(name):
    bh = mat.steel(name).bh
    assert bh.mu(1e-6) == pytest.approx(bh.mu(0.0), rel=1e-3)
    assert bh.dmu_dB(0.0) == 0.0


@pytest.mark.parametrize("name", STEELS)
def test_inverse_round_trip(name):
    bh = mat.steel(name).bh
    H = np.logspace(0, 6.5, 200)
    assert bh.H(bh.B(H)) == pytest.approx(H, rel=1e-9)
    assert bh.B(-H) == pytest.approx(-bh.B(H))


def test_m19_hand_values():
    # Datasheet point: 1.5 T at 1109 A/m -> mu_r = 1.5 / (mu0 * 1109)
    bh = mat.steel("M19-29G").bh
    assert bh.mu_r(1.5) == pytest.approx(1.5 / (MU0 * 1109), rel=1e-9)


def test_polarization_data_is_converted_to_B():
    bh = mat.steel("NO20-1200H").bh
    assert bh.H(1.88 + MU0 * 20000) == pytest.approx(20000, rel=1e-9)


@pytest.mark.parametrize("H, v, q, Js, msg", [
    ([1, 2], [0.1, 0.2], "B", None, "at least three"),
    ([1, 3, 2], [0.1, 0.2, 0.3], "B", None, "strictly increasing"),
    ([1, 2, 3], [0.3, 0.2, 0.4], "B", None, "strictly increasing"),
    ([10, 1e5, 1e6], [1.0, 1.2, 1.3], "B", None, "not physical"),   # J falls: slope below mu0
    ([10, 100, 1000], [1.0, 1.5, 1.8], "J", 1.7, "must exceed"),
    ([10, 100, 1000], [1.0, 1.5, 1.8], "X", None, "quantity"),
])
def test_bad_bh_data_rejected(H, v, q, Js, msg):
    with pytest.raises(ValueError, match=msg):
        BHCurve(H, v, q, Js)


# ---- magnets and conductors -----------------------------------------------------

def test_n42sh_at_120C_hand_calc():
    s = mat.magnet("N42SH").at(120.0)
    Br = 1.31 * (1 - 0.0012 * 100)            # 1.1528 T
    Hcj = 1592e3 * (1 - 0.00549 * 100)        # 718 kA/m
    assert s.Br_T == pytest.approx(Br, rel=1e-12)
    assert s.Hc_A_per_m == pytest.approx(Br / (MU0 * 1.05), rel=1e-12)
    assert s.Hcj_A_per_m == pytest.approx(Hcj, rel=1e-12)
    assert s.B_knee_T == pytest.approx(Br - MU0 * 1.05 * 0.9 * Hcj, rel=1e-12)
    assert s.B_knee_T > 0 and not s.above_Tmax


def test_n38uh_prius_at_25C():
    s = mat.magnet("N38UH").at(25.0)
    assert s.Br_T == pytest.approx(1.26 * (1 - 0.0012 * 5), rel=1e-12)
    assert s.B_knee_T < 0      # knee in third quadrant: no demagnetization risk at 25 degC


def test_ferrite_coercivity_rises_with_temperature():
    m = mat.magnet("Y30BH")
    assert m.at(100).Hcj_A_per_m > m.at(20).Hcj_A_per_m > m.at(-40).Hcj_A_per_m
    assert m.at(100).Br_T < m.at(20).Br_T


def test_above_tmax_flag():
    assert mat.magnet("N42SH").at(160).above_Tmax


def test_bad_magnet_rejected():
    with pytest.raises(ValueError):
        mat.Magnet(name="x", description="", Br_T=1.2, Hcb_kA_per_m=900, Hcj_kA_per_m=1500,
                   mu_r=0.9, alpha_Br_pct_per_K=-0.1, alpha_Hcj_pct_per_K=-0.5)


@pytest.mark.parametrize("name, rho20, alpha", [("copper", 1.724e-8, 0.00393),
                                                ("aluminium", 2.826e-8, 0.00403)])
def test_conductor_resistivity_at_temperature(name, rho20, alpha):
    c = mat.conductor(name)
    assert c.resistivity(120) == pytest.approx(rho20 * (1 + alpha * 100), rel=1e-12)


# ---- iron loss ------------------------------------------------------------------

@pytest.mark.parametrize("name", STEELS)
def test_loss_fit_reproduces_datasheet_within_5_percent(name):
    st = mat.steel(name)
    f, B, p = loss_points(st.loss_table)
    resolved = _rounding(p) / p <= 0.02      # points printed to better than 2 %
    rel = st.loss_density(f, B) / p - 1
    assert np.max(np.abs(rel[resolved])) < 0.05
    assert st.loss.max_rel_error < 0.05


@pytest.mark.parametrize("name", STEELS)
def test_loss_monotone_and_components_positive(name):
    st = mat.steel(name)
    B = np.linspace(0.02, 2.2, 300)
    for f in (50, 400, 1000, 3000):
        assert np.all(np.diff(st.loss_density(f, B)) > 0)
        comps = st.loss.components(f, B)
        assert all(np.all(v >= 0) for v in comps.values())
        assert sum(comps.values()) == pytest.approx(st.loss_density(f, B))
    for b in (0.5, 1.0, 1.5):
        p = st.loss_density(np.array([50, 100, 400, 1000, 2000]), b)
        assert np.all(np.diff(p) > 0)
    assert st.loss_density(400, 0.0) == 0.0


def test_classical_eddy_coefficient_hand_calc():
    # M19: d = 0.36 mm, rho_e = 4.93e-7 ohm m, rho_m = 7650 kg/m3
    kc = math.pi ** 2 * 0.36e-3 ** 2 / (6 * 4.93e-7 * 7650)
    assert classical_eddy_coefficient(0.36e-3, 4.93e-7, 7650) == pytest.approx(kc)
    assert mat.steel("M19-29G").kc_classical == pytest.approx(kc)


@pytest.mark.parametrize("name", ["M19-29G", "NO27-1450H", "NO20-1200H"])
def test_global_fit_is_physically_plausible(name):
    st = mat.steel(name)
    g = st.loss_global
    assert 1.0 <= g.kc / st.kc_classical <= 2.0     # measured eddy >= classical (anomalous loss)
    assert g.max_rel_error < 0.10


def test_thinner_steel_has_lower_high_frequency_loss():
    p = [mat.steel(n).loss_density(1000, 1.0) for n in ("M19-29G", "NO27-1450H", "NO20-1200H")]
    assert p[0] > p[1] > p[2]


def test_loss_table_shape_error():
    with pytest.raises(ValueError, match="shape"):
        loss_points({"f_Hz": [50, 100], "B_T": [1.0], "p_W_per_kg": [[1.0]]})


# ---- model integration (S3 defaults, checks) ------------------------------------------

def test_derived_magnet_state(prius):
    d = derived(prius)
    s = mat.magnet("N28EH").at(25.0)                                 # Ref-V grade since CP5 (D51)
    assert d.Br_T == pytest.approx(s.Br_T) and d.Hc_kA_m == pytest.approx(s.Hc_A_per_m / 1e3)


def test_s3_defaults_prius_hand_calc(prius):
    d = derived(_mod(prius, "stator", wt_mm=None, hy_mm=None))
    Br, mur = 1.06 * (1 - 0.0011 * 5), 1.05                          # N28EH at 25 degC (D51)
    L = 83.56e-3
    Am = 2 * 18.9e-3 * L
    Ag = math.pi * (161.93 - 0.75) / 8 * 1e-3 * L
    kc = d.carter
    phi_m = Br * Am / (1 + mur * kc * 0.75 * Am / (6.5 * Ag))
    phi = 0.95 * phi_m - 2.0 * (2 * 1.5e-3) * L * 0.94               # S3 rule (D51): barriers 5 %, bridges at 2.0 T
    span = 2 * 18.9 * math.sin(math.radians(74.25)) + 0.0         # alpha 148.5 deg, no post (D45)
    alpha_i = span / (math.pi * 160.43 / 8)
    wt = phi / Ag / alpha_i * (math.pi * 161.93 / 48) / (1.6 * 0.94)
    hy = phi / (2 * 1.4 * L * 0.94) * 1e3
    assert d.noload.phi_pole_Wb == pytest.approx(phi, rel=1e-9)
    assert d.wt_mm == pytest.approx(wt, abs=0.006)
    assert d.hy_mm == pytest.approx(hy, abs=0.006)
    assert d.wt_source == "default"


def test_s3_inputs_take_precedence(prius):
    d = derived(prius)
    assert (d.wt_mm, d.hy_mm, d.wt_source) == (7.62, 20.1, "input")


def test_check_unknown_materials(oilpump):
    d = _mod(oilpump, "materials", steel="M800-65A", magnet="N99")
    fields = {i.field for i in check(d) if i.level == "error"}
    assert {"materials.steel", "materials.magnet"} <= fields


def test_check_magnet_over_temperature(oilpump):
    issues = check(_mod(oilpump, "materials", Tm_C=170.0))
    assert any(i.field == "materials.Tm_C" and i.level == "warning" for i in issues)


def test_reference_designs_still_clean(prius, oilpump):
    assert check(prius) == [] and [i for i in check(oilpump) if "stamping" not in i.message] == []   # D121
