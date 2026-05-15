"""AISC 360-22 Appendix 6.3 beam bracing calculations.

All functions use consistent SI base units:
- moments: N-mm
- lengths: mm
- modulus: MPa = N/mm^2
- inertias: mm^4
- lateral brace force: N
- lateral brace stiffness: N/mm
- torsional brace moment: N-mm
- torsional brace stiffness: N-mm/rad
"""

from __future__ import annotations

from dataclasses import dataclass
from math import inf


PHI_LATERAL = 0.75
OMEGA_LATERAL = 2.00
PHI_TORSION = 0.75
OMEGA_TORSION = 3.00
DEFAULT_E = 200_000.0


class CalculationError(ValueError):
    """Raised when an input produces an invalid Appendix 6.3 calculation."""


def _require_positive(name: str, value: float) -> None:
    if value <= 0:
        raise CalculationError(f"{name} must be greater than zero.")


def lateral_panel_bracing(
    mr: float,
    cd: float,
    ho: float,
    lbr: float,
    method: str,
) -> dict[str, float | str]:
    """Return A-6-5 and A-6-6 lateral panel bracing requirements."""
    _validate_common_lateral(mr, cd, ho, lbr, method)

    strength = 0.01 * mr * cd / ho
    base = 4.0 * mr * cd / (lbr * ho)
    stiffness = base / PHI_LATERAL if method == "LRFD" else OMEGA_LATERAL * base

    return {
        "equations": "A-6-5, A-6-6a/b",
        "strength_name": "Required shear strength, Vbr",
        "strength": strength,
        "strength_unit": "N",
        "stiffness_name": "Required shear stiffness, beta_br",
        "stiffness": stiffness,
        "stiffness_unit": "N/mm",
    }


def lateral_point_bracing(
    mr: float,
    cd: float,
    ho: float,
    lbr: float,
    method: str,
) -> dict[str, float | str]:
    """Return A-6-7 and A-6-8 lateral point bracing requirements."""
    _validate_common_lateral(mr, cd, ho, lbr, method)

    strength = 0.02 * mr * cd / ho
    base = 10.0 * mr * cd / (lbr * ho)
    stiffness = base / PHI_LATERAL if method == "LRFD" else OMEGA_LATERAL * base

    return {
        "equations": "A-6-7, A-6-8a/b",
        "strength_name": "Required point brace strength, Pbr",
        "strength": strength,
        "strength_unit": "N",
        "stiffness_name": "Required point brace stiffness, beta_br",
        "stiffness": stiffness,
        "stiffness_unit": "N/mm",
    }


@dataclass(frozen=True)
class TorsionalInputs:
    mr: float
    cb: float
    l_span: float
    lbr: float
    ho: float
    n: float
    iy_eff: float
    method: str
    e: float = DEFAULT_E
    beta_sec: float = inf


def torsional_point_bracing(inputs: TorsionalInputs) -> dict[str, float | str | bool]:
    """Return A-6-9 through A-6-12 torsional point bracing requirements."""
    _validate_torsional(inputs)

    m_over_cb = inputs.mr / inputs.cb
    mbr_elastic = (
        (3.6 * inputs.l_span / (inputs.n * inputs.e * inputs.iy_eff))
        * m_over_cb**2
        * (inputs.lbr / (500.0 * inputs.ho))
    )
    mbr_minimum = 0.02 * inputs.mr
    mbr = max(mbr_elastic, mbr_minimum)
    beta_t = _beta_t(inputs.method, inputs.l_span / inputs.n, inputs.e, inputs.iy_eff, m_over_cb)
    beta_br, web_ok = _brace_stiffness_from_web(beta_t, inputs.beta_sec)

    return {
        "equations": "A-6-9, A-6-10, A-6-11a/b",
        "strength_name": "Required torsional brace flexural strength, Mbr",
        "strength": mbr,
        "strength_unit": "N-mm",
        "elastic_strength": mbr_elastic,
        "minimum_strength": mbr_minimum,
        "stiffness_name": "Required torsional brace flexural stiffness, beta_br",
        "stiffness": beta_br,
        "stiffness_unit": "N-mm/rad",
        "beta_t": beta_t,
        "web_distortion_ok": web_ok,
    }


@dataclass(frozen=True)
class ContinuousTorsionalInputs:
    mr: float
    cb: float
    lb_max: float
    ho: float
    iy_eff: float
    method: str
    e: float = DEFAULT_E
    beta_sec: float = inf


def torsional_continuous_bracing(
    inputs: ContinuousTorsionalInputs,
) -> dict[str, float | str | bool]:
    """Return A-6-9 through A-6-13 continuous torsional bracing per unit length."""
    _validate_continuous_torsional(inputs)

    point_inputs = TorsionalInputs(
        mr=inputs.mr,
        cb=inputs.cb,
        l_span=inputs.lb_max,
        lbr=inputs.lb_max,
        ho=inputs.ho,
        n=1.0,
        iy_eff=inputs.iy_eff,
        method=inputs.method,
        e=inputs.e,
        beta_sec=inputs.beta_sec,
    )
    point = torsional_point_bracing(point_inputs)
    strength_per_length = float(point["strength"]) / inputs.lb_max

    m_over_cb = inputs.mr / inputs.cb
    beta_t = _beta_t(inputs.method, 1.0, inputs.e, inputs.iy_eff, m_over_cb)
    beta_br, web_ok = _brace_stiffness_from_web(beta_t, inputs.beta_sec)

    return {
        "equations": "A-6-9 through A-6-13",
        "strength_name": "Required continuous brace strength per length",
        "strength": strength_per_length,
        "strength_unit": "N-mm/mm",
        "point_strength_basis": point["strength"],
        "stiffness_name": "Required continuous brace stiffness per length",
        "stiffness": beta_br,
        "stiffness_unit": "N-mm/rad/mm",
        "beta_t": beta_t,
        "web_distortion_ok": web_ok,
    }


def iy_eff_from_components(iyc: float, iyt: float, c: float, t: float) -> float:
    """Return Iyeff = Iyc + (c/t) Iyt from Section 6.3.2a."""
    for name, value in {"Iyc": iyc, "Iyt": iyt, "c": c, "t": t}.items():
        _require_positive(name, value)
    return iyc + (c / t) * iyt


def beta_sec_point(e: float, ho: float, tw: float, bs: float = 0.0, tst: float = 0.0) -> float:
    """Return web distortional stiffness from A-6-12."""
    for name, value in {"E": e, "ho": ho, "tw": tw}.items():
        _require_positive(name, value)
    if bs < 0 or tst < 0:
        raise CalculationError("Stiffener width and thickness cannot be negative.")
    return (3.3 * e / ho) * ((ho * tw**3) / 12.0 + (1.5 * bs * tst**3) / 12.0)


def beta_sec_continuous(e: float, ho: float, tw: float) -> float:
    """Return web distortional stiffness from A-6-13."""
    for name, value in {"E": e, "ho": ho, "tw": tw}.items():
        _require_positive(name, value)
    return 3.3 * e * tw**3 / (12.0 * ho)


def _beta_t(method: str, l_over_n: float, e: float, iy_eff: float, m_over_cb: float) -> float:
    if method == "LRFD":
        return (3.6 * l_over_n / (PHI_TORSION * e * iy_eff)) * m_over_cb**2
    return (OMEGA_TORSION * 3.6 * l_over_n / (e * iy_eff)) * m_over_cb**2


def _brace_stiffness_from_web(beta_t: float, beta_sec: float) -> tuple[float, bool]:
    if beta_sec == inf:
        return beta_t, True
    _require_positive("beta_sec", beta_sec)
    if beta_sec <= beta_t:
        raise CalculationError(
            "beta_sec is less than or equal to beta_T; torsional bracing is not effective."
        )
    return beta_t / (1.0 - beta_t / beta_sec), True


def _validate_method(method: str) -> None:
    if method not in {"LRFD", "ASD"}:
        raise CalculationError("Design method must be LRFD or ASD.")


def _validate_common_lateral(mr: float, cd: float, ho: float, lbr: float, method: str) -> None:
    _validate_method(method)
    for name, value in {"Mr": mr, "Cd": cd, "ho": ho, "Lbr": lbr}.items():
        _require_positive(name, value)


def _validate_torsional(inputs: TorsionalInputs) -> None:
    _validate_method(inputs.method)
    for name, value in {
        "Mr": inputs.mr,
        "Cb": inputs.cb,
        "L": inputs.l_span,
        "Lbr": inputs.lbr,
        "ho": inputs.ho,
        "n": inputs.n,
        "Iyeff": inputs.iy_eff,
        "E": inputs.e,
    }.items():
        _require_positive(name, value)


def _validate_continuous_torsional(inputs: ContinuousTorsionalInputs) -> None:
    _validate_method(inputs.method)
    for name, value in {
        "Mr": inputs.mr,
        "Cb": inputs.cb,
        "Lb,max": inputs.lb_max,
        "ho": inputs.ho,
        "Iyeff": inputs.iy_eff,
        "E": inputs.e,
    }.items():
        _require_positive(name, value)
