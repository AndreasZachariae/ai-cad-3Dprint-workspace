"""Strength hand calculations (spec §9.4) against hand-calculated reference values.

Every expected number below was worked out by hand (shown in the comments), not by
running the code.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from cadlib import config
from cadlib import strength as st
from cadlib.config import Sourced
from cadlib.schema import LoadCheck

PETG = config.materials().materials["PETG"]  # σ_XY 51, σ_Z 35, E 2780, derating 0.5


# --- sections ---------------------------------------------------------------------------


def test_rect_section():
    s = st.Rect(b=30, h=5)
    assert s.area == 150
    assert s.inertia == pytest.approx(312.5)  # 30·5³/12
    assert st.section_modulus(s) == pytest.approx(125)  # 312.5 / 2.5


def test_round_and_tube_sections():
    assert st.Round(10).inertia == pytest.approx(490.8739, rel=1e-6)  # π·10⁴/64
    assert st.section_modulus(st.Round(10)) == pytest.approx(98.1748, rel=1e-6)
    tube = st.Tube(D=10, d=6)
    assert tube.inertia == pytest.approx(427.2566, rel=1e-6)  # π·(10⁴ − 6⁴)/64
    assert tube.area == pytest.approx(50.2655, rel=1e-6)  # π·(100 − 36)/4
    with pytest.raises(ValueError):
        st.Tube(D=6, d=6)


def test_rect_tube_section():
    s = st.RectTube(b=20, h=30, t=2)
    assert s.inertia == pytest.approx(21565.333, rel=1e-6)  # (20·30³ − 16·26³)/12
    assert s.area == 20 * 30 - 16 * 26
    with pytest.raises(ValueError):
        st.RectTube(b=20, h=30, t=10)


# --- formulas ---------------------------------------------------------------------------


def test_cantilever_point_load():
    r = st.cantilever(20, 80, st.Rect(30, 5), E=2780)
    assert r["moment_Nmm"] == pytest.approx(1600)  # 20·80
    assert r["stress_MPa"] == pytest.approx(12.8)  # 1600 / 125
    assert r["deflection_mm"] == pytest.approx(3.92902, rel=1e-5)  # 20·80³/(3·2780·312.5)


def test_cantilever_uniform_load():
    r = st.cantilever(20, 80, st.Rect(30, 5), E=2780, load="uniform")
    assert r["moment_Nmm"] == pytest.approx(800)  # 20·80/2
    assert r["stress_MPa"] == pytest.approx(6.4)
    assert r["deflection_mm"] == pytest.approx(1.47338, rel=1e-5)  # 20·80³/(8·2780·312.5)


def test_simply_supported():
    r = st.simply_supported(100, 200, st.Round(10), E=2000)
    assert r["moment_Nmm"] == pytest.approx(5000)  # 100·200/4
    assert r["stress_MPa"] == pytest.approx(50.9296, rel=1e-5)  # 5000 / 98.1748
    assert r["deflection_mm"] == pytest.approx(16.9765, rel=1e-5)  # 100·200³/(48·2000·490.874)
    u = st.simply_supported(100, 200, st.Round(10), E=2000, load="uniform")
    assert u["moment_Nmm"] == pytest.approx(2500)  # 100·200/8
    assert u["deflection_mm"] == pytest.approx(10.6103, rel=1e-5)  # 5·100·200³/(384·2000·490.874)


def test_axial_bearing_shear():
    assert st.axial(1000, 50)["stress_MPa"] == pytest.approx(20)
    assert st.bearing(300, 5, 6)["stress_MPa"] == pytest.approx(10)  # 300/(5·6)
    assert st.shear_cylinder(500, 8, 5)["stress_MPa"] == pytest.approx(3.97887, rel=1e-5)


def test_no_deflection_without_modulus():
    assert "deflection_mm" not in st.cantilever(20, 80, st.Rect(30, 5))


# --- allowable stress and layers ---------------------------------------------------------------


def test_layer_factor_interpolates():
    # PETG: cross_layer_factor 0.5 is lower than TDS Z/XY = 35/51 = 0.686, so it governs.
    assert st.layer_factor(PETG, 0.0)[0] == pytest.approx(1.0)
    assert st.layer_factor(PETG, 1.0)[0] == pytest.approx(0.5)
    assert st.layer_factor(PETG, math.cos(math.radians(45)))[0] == pytest.approx(0.75)


def test_layer_factor_uses_tds_z_when_lower():
    weak = PETG.model_copy(update={"tensile_strength_z_mpa": Sourced(value=20, source="test")})
    factor, f_z, why = st.layer_factor(weak, 1.0)
    assert factor == pytest.approx(20 / 51) and f_z == pytest.approx(20 / 51)
    assert "TDS Z/X-Y" in why


def _cantilever(**kw):
    args = dict(length=80, section=st.Rect(30, 5), stress_axis="X", requirement="R2")
    args.update(kw)
    return st.cantilever_bending("arm", "bracket", **args)


def test_resolve_in_plane_and_across_layers():
    reqs = {"R2": LoadCheck(type="load", force_N=20, safety_factor=2.0)}
    [ev] = st.evaluate([_cantilever()], reqs, PETG)
    assert ev.force_N == 20 and ev.stress == pytest.approx(12.8)

    flat = st.resolve(ev, PETG, (0, 0, 0))  # stress along X, layers in XY
    assert flat["allowable"]["value_MPa"] == pytest.approx(25.5)  # 51·0.5
    assert flat["utilization"] == pytest.approx(12.8 / 25.5, abs=1e-4)  # 0.502 > 0.5
    assert flat["status"] == "fail" and flat["limit"] == 0.5

    standing = st.resolve(ev, PETG, (0, 90, 0))  # X turned to print Z
    assert standing["allowable"]["value_MPa"] == pytest.approx(12.75)  # 51·0.5·0.5
    assert standing["utilization"] == pytest.approx(12.8 / 12.75, abs=1e-4)
    assert "across the layers" in standing["allowable"]["layer_note"]


def test_force_factor_and_shear():
    reqs = {"R2": LoadCheck(type="load", force_N=20, safety_factor=3.0)}
    case = st.pullout(
        "screw",
        "bracket",
        diameter=7,
        length=6,
        stress_axis="X",
        requirement="R2",
        force_factor=2.5,
        what="screw head",
    )
    [ev] = st.evaluate([case], reqs, PETG)
    assert ev.force_N == pytest.approx(50)  # 20·2.5
    assert "× 2.5" in ev.force_text
    rec = st.resolve(ev, PETG, None)
    # τ = 50/(π·7·6) = 0.37894; τ_allow = 0.5·25.5 = 12.75
    assert rec["results"]["stress_MPa"] == pytest.approx(0.3789, abs=1e-4)
    assert rec["allowable"]["value_MPa"] == pytest.approx(12.75)
    assert rec["limit"] == pytest.approx(1 / 3, abs=1e-4)
    assert rec["status"] == "pass"


def test_given_force_and_default_safety_factor():
    case = st.tension("rod", "p", area=10, stress_axis=(0, 0, 2), force_N=51)
    assert case.stress_axis == (0.0, 0.0, 1.0)
    [ev] = st.evaluate([case], {}, PETG)
    rec = st.resolve(ev, PETG, None)
    assert rec["safety_factor"] == st.DEFAULT_SAFETY_FACTOR
    assert rec["utilization"] == pytest.approx(5.1 / 12.75, abs=1e-4)  # along print Z


def test_requirement_without_load_check_is_an_error():
    [ev] = st.evaluate([_cantilever(requirement="R9")], {"R9": None}, PETG)
    rec = st.resolve(ev, PETG, None)
    assert rec["status"] == "error" and rec["utilization"] is None
    assert "no load check" in rec["error"]


def test_load_case_needs_a_force():
    with pytest.raises(ValueError, match="force_N or a load requirement"):
        st.tension("rod", "p", area=10, stress_axis="X")
    with pytest.raises(ValueError, match="stress_axis"):
        st.tension("rod", "p", area=10, stress_axis="W", force_N=1)


def test_utilization_for_orientation_scoring():
    reqs = {"R2": LoadCheck(type="load", force_N=20)}
    [ev] = st.evaluate([_cantilever(stress_axis="Z")], reqs, PETG)
    util, cos_z = ev.utilization(PETG, np.eye(3))
    assert cos_z == pytest.approx(1.0) and util == pytest.approx(12.8 / 12.75)
    util, cos_z = ev.utilization(PETG, st.rotation_matrix((90, 0, 0)))
    assert cos_z == pytest.approx(0.0, abs=1e-9) and util == pytest.approx(12.8 / 25.5)
