from __future__ import annotations

import sys
from math import inf
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDoubleValidator, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from bracing_calcs import (
    DEFAULT_E,
    CalculationError,
    ContinuousTorsionalInputs,
    TorsionalInputs,
    beta_sec_continuous,
    beta_sec_point,
    iy_eff_from_components,
    lateral_panel_bracing,
    lateral_point_bracing,
    torsional_continuous_bracing,
    torsional_point_bracing,
)


KN_M_TO_N_MM = 1_000_000.0
APP_ICON_PATH = Path(__file__).resolve().parent / "assets" / "app_icon.svg"


class NumberInput(QLineEdit):
    def __init__(self, value: float | str = "", tooltip: str = "") -> None:
        super().__init__(str(value))
        validator = QDoubleValidator(0.0, 1.0e18, 8, self)
        validator.setNotation(QDoubleValidator.StandardNotation)
        self.setValidator(validator)
        self.setAlignment(Qt.AlignRight)
        if tooltip:
            self.setToolTip(tooltip)

    def number(self, name: str) -> float:
        text = self.text().strip()
        if not text:
            raise CalculationError(f"{name} is required.")
        try:
            value = float(text)
        except ValueError as exc:
            raise CalculationError(f"{name} must be a number.") from exc
        if value <= 0:
            raise CalculationError(f"{name} must be greater than zero.")
        return value

    def nonnegative_number(self, name: str) -> float:
        text = self.text().strip()
        if not text:
            return 0.0
        try:
            value = float(text)
        except ValueError as exc:
            raise CalculationError(f"{name} must be a number.") from exc
        if value < 0:
            raise CalculationError(f"{name} cannot be negative.")
        return value


class ResultBox(QTextEdit):
    def __init__(self) -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def show_result(self, result: dict[str, float | str | bool]) -> None:
        strength_value, strength_unit = display_value(
            float(result["strength"]), str(result["strength_unit"])
        )
        stiffness_value, stiffness_unit = display_value(
            float(result["stiffness"]), str(result["stiffness_unit"])
        )
        lines = [
            str(result["equations"]),
            "",
            f"{result['strength_name']}: {format_number(strength_value)} {strength_unit}",
            f"{result['stiffness_name']}: {format_number(stiffness_value)} {stiffness_unit}",
        ]
        if "elastic_strength" in result:
            elastic_strength, elastic_unit = display_value(
                float(result["elastic_strength"]), "N-mm"
            )
            minimum_strength, minimum_unit = display_value(
                float(result["minimum_strength"]), "N-mm"
            )
            lines.extend(
                [
                    "",
                    f"A-6-9 calculated value: {format_number(elastic_strength)} {elastic_unit}",
                    f"A-6-9 minimum, 0.02 Mr: {format_number(minimum_strength)} {minimum_unit}",
                ]
            )
        if "point_strength_basis" in result:
            point_strength, point_unit = display_value(float(result["point_strength_basis"]), "N-mm")
            lines.extend(
                [
                    "",
                    f"Point brace basis before dividing by Lb,max: {format_number(point_strength)} {point_unit}",
                ]
            )
        if "beta_t" in result:
            beta_t, beta_unit = display_value(float(result["beta_t"]), str(result["stiffness_unit"]))
            lines.append(f"beta_T: {format_number(beta_t)} {beta_unit}")
        if result.get("web_distortion_ok") is True:
            lines.append("Web distortional stiffness check: OK for the values entered.")
        if "steps" in result:
            lines.extend(["", "Back-check steps", "----------------"])
            lines.extend(str(step) for step in result["steps"])
        self.setPlainText("\n".join(lines))

    def show_error(self, message: str) -> None:
        self.setPlainText(f"Check input:\n\n{message}")


class MethodBox(QComboBox):
    def __init__(self) -> None:
        super().__init__()
        self.addItems(["LRFD", "ASD"])

    def method(self) -> str:
        return self.currentText()


class LateralTab(QWidget):
    def __init__(self, point: bool) -> None:
        super().__init__()
        self.point = point
        self.method = MethodBox()
        self.mr = NumberInput(1000, "Required flexural strength within the applicable unbraced length.")
        self.cd = NumberInput(1.0, "Use 2.0 for the brace closest to an inflection point in double curvature bending.")
        self.ho = NumberInput(450.0, "Distance between flange centroids.")
        self.lbr = NumberInput(3000.0, "Unbraced length within or adjacent to the braced panel.")
        self.result = ResultBox()
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Lateral bracing attached at or near the compression flange, except the cantilever and double-curvature cases noted in AISC 360-22 Appendix 6.3.1."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form_group = QGroupBox("Inputs")
        form = QFormLayout(form_group)
        form.addRow("Design method", self.method)
        form.addRow("Mr (kN-m)", self.mr)
        form.addRow("Cd", self.cd)
        form.addRow("ho (mm)", self.ho)
        form.addRow("Lbr (mm)", self.lbr)
        layout.addWidget(form_group)

        button = QPushButton("Calculate")
        button.clicked.connect(self.calculate)
        layout.addWidget(button, alignment=Qt.AlignLeft)
        layout.addWidget(self.result)
        layout.addStretch()

    def calculate(self) -> None:
        try:
            function = lateral_point_bracing if self.point else lateral_panel_bracing
            mr_kn_m = self.mr.number("Mr")
            cd = self.cd.number("Cd")
            ho = self.ho.number("ho")
            lbr = self.lbr.number("Lbr")
            method = self.method.method()
            result = function(
                mr=kn_m_to_n_mm(mr_kn_m),
                cd=cd,
                ho=ho,
                lbr=lbr,
                method=method,
            )
            result["steps"] = lateral_steps(
                point=self.point,
                method=method,
                mr_kn_m=mr_kn_m,
                cd=cd,
                ho=ho,
                lbr=lbr,
                strength_kn=float(result["strength"]) / 1000.0,
                stiffness_kn_per_mm=float(result["stiffness"]) / 1000.0,
            )
            self.result.show_result(result)
        except CalculationError as exc:
            self.result.show_error(str(exc))


class TorsionalPointTab(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.method = MethodBox()
        self.mr = NumberInput(1000)
        self.cb = NumberInput(1.0)
        self.l_span = NumberInput(9000)
        self.lbr = NumberInput(3000)
        self.ho = NumberInput(450)
        self.n = NumberInput(2)
        self.e = NumberInput(DEFAULT_E)
        self.iy_eff = NumberInput(40_000_000)
        self.iyc = NumberInput(20_000_000)
        self.iyt = NumberInput(20_000_000)
        self.c = NumberInput(225)
        self.t = NumberInput(225)
        self.tw = NumberInput(10)
        self.bs = NumberInput(0.0)
        self.tst = NumberInput(0.0)
        self.use_components = QCheckBox("Calculate Iyeff from Iyc, Iyt, c, and t")
        self.use_infinite_beta_sec = QCheckBox("Cross-frame near both flanges or full-depth diaphragm: take beta_sec as infinity")
        self.use_infinite_beta_sec.setChecked(True)
        self.result = ResultBox()
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Torsional point bracing may be attached at any cross-section location and is checked about the beam longitudinal axis."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        grid = QGridLayout()
        general = QGroupBox("Beam and Brace Inputs")
        form = QFormLayout(general)
        form.addRow("Design method", self.method)
        form.addRow("Mr (kN-m)", self.mr)
        form.addRow("Cb", self.cb)
        form.addRow("L span (mm)", self.l_span)
        form.addRow("Lbr (mm)", self.lbr)
        form.addRow("ho (mm)", self.ho)
        form.addRow("Number of braced points, n", self.n)
        form.addRow("E (MPa)", self.e)
        grid.addWidget(general, 0, 0)

        inertia = QGroupBox("Effective Out-of-Plane Inertia")
        inertia_form = QFormLayout(inertia)
        inertia_form.addRow("Iyeff directly (mm^4)", self.iy_eff)
        inertia_form.addRow(self.use_components)
        inertia_form.addRow("Iyc (mm^4)", self.iyc)
        inertia_form.addRow("Iyt (mm^4)", self.iyt)
        inertia_form.addRow("c (mm)", self.c)
        inertia_form.addRow("t (mm)", self.t)
        grid.addWidget(inertia, 0, 1)

        web = QGroupBox("Web Distortional Stiffness")
        web_form = QFormLayout(web)
        web_form.addRow(self.use_infinite_beta_sec)
        web_form.addRow("tw (mm)", self.tw)
        web_form.addRow("bs (mm)", self.bs)
        web_form.addRow("tst (mm)", self.tst)
        grid.addWidget(web, 1, 0, 1, 2)
        layout.addLayout(grid)

        button = QPushButton("Calculate")
        button.clicked.connect(self.calculate)
        layout.addWidget(button, alignment=Qt.AlignLeft)
        layout.addWidget(self.result)

    def calculate(self) -> None:
        try:
            iy_eff = self._iy_eff()
            beta_sec = self._beta_sec()
            mr_kn_m = self.mr.number("Mr")
            cb = self.cb.number("Cb")
            l_span = self.l_span.number("L span")
            lbr = self.lbr.number("Lbr")
            ho = self.ho.number("ho")
            n = self.n.number("n")
            e = self.e.number("E")
            method = self.method.method()
            result = torsional_point_bracing(
                TorsionalInputs(
                    mr=kn_m_to_n_mm(mr_kn_m),
                    cb=cb,
                    l_span=l_span,
                    lbr=lbr,
                    ho=ho,
                    n=n,
                    iy_eff=iy_eff,
                    method=method,
                    e=e,
                    beta_sec=beta_sec,
                )
            )
            result["steps"] = torsional_point_steps(
                method=method,
                mr_kn_m=mr_kn_m,
                cb=cb,
                l_span=l_span,
                lbr=lbr,
                ho=ho,
                n=n,
                e=e,
                iy_eff=iy_eff,
                beta_sec=beta_sec,
                result=result,
            )
            self.result.show_result(result)
        except CalculationError as exc:
            self.result.show_error(str(exc))

    def _iy_eff(self) -> float:
        if self.use_components.isChecked():
            return iy_eff_from_components(
                self.iyc.number("Iyc"),
                self.iyt.number("Iyt"),
                self.c.number("c"),
                self.t.number("t"),
            )
        return self.iy_eff.number("Iyeff")

    def _beta_sec(self) -> float:
        if self.use_infinite_beta_sec.isChecked():
            return inf
        return beta_sec_point(
            self.e.number("E"),
            self.ho.number("ho"),
            self.tw.number("tw"),
            self.bs.nonnegative_number("bs"),
            self.tst.nonnegative_number("tst"),
        )


class ContinuousTorsionalTab(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.method = MethodBox()
        self.mr = NumberInput(1000)
        self.cb = NumberInput(1.0)
        self.lb_max = NumberInput(3000)
        self.ho = NumberInput(450)
        self.e = NumberInput(DEFAULT_E)
        self.iy_eff = NumberInput(40_000_000)
        self.tw = NumberInput(10)
        self.use_infinite_beta_sec = QCheckBox("Continuous system prevents web distortion: take beta_sec as infinity")
        self.result = ResultBox()
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Continuous torsional bracing reports requirements per unit length along the beam, using L/n = 1.0 for stiffness."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form_group = QGroupBox("Inputs")
        form = QFormLayout(form_group)
        form.addRow("Design method", self.method)
        form.addRow("Mr max throughout span (kN-m)", self.mr)
        form.addRow("Cb", self.cb)
        form.addRow("Lb,max divisor (mm)", self.lb_max)
        form.addRow("ho (mm)", self.ho)
        form.addRow("Iyeff (mm^4)", self.iy_eff)
        form.addRow("E (MPa)", self.e)
        form.addRow(self.use_infinite_beta_sec)
        form.addRow("tw (mm) for A-6-13", self.tw)
        layout.addWidget(form_group)

        button = QPushButton("Calculate")
        button.clicked.connect(self.calculate)
        layout.addWidget(button, alignment=Qt.AlignLeft)
        layout.addWidget(self.result)
        layout.addStretch()

    def calculate(self) -> None:
        try:
            mr_kn_m = self.mr.number("Mr")
            cb = self.cb.number("Cb")
            lb_max = self.lb_max.number("Lb,max")
            ho = self.ho.number("ho")
            iy_eff = self.iy_eff.number("Iyeff")
            e = self.e.number("E")
            method = self.method.method()
            beta_sec = (
                inf
                if self.use_infinite_beta_sec.isChecked()
                else beta_sec_continuous(
                    e,
                    ho,
                    self.tw.number("tw"),
                )
            )
            result = torsional_continuous_bracing(
                ContinuousTorsionalInputs(
                    mr=kn_m_to_n_mm(mr_kn_m),
                    cb=cb,
                    lb_max=lb_max,
                    ho=ho,
                    iy_eff=iy_eff,
                    method=method,
                    e=e,
                    beta_sec=beta_sec,
                )
            )
            result["steps"] = torsional_continuous_steps(
                method=method,
                mr_kn_m=mr_kn_m,
                cb=cb,
                lb_max=lb_max,
                ho=ho,
                e=e,
                iy_eff=iy_eff,
                beta_sec=beta_sec,
                result=result,
            )
            self.result.show_result(result)
        except CalculationError as exc:
            self.result.show_error(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("AISC 360-22 Beam Bracing Calculator")
        self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.resize(980, 720)

        tabs = QTabWidget()
        tabs.addTab(LateralTab(point=False), "Lateral Panel")
        tabs.addTab(LateralTab(point=True), "Lateral Point")
        tabs.addTab(TorsionalPointTab(), "Torsional Point")
        tabs.addTab(ContinuousTorsionalTab(), "Continuous Torsional")

        logo = QLabel()
        logo.setPixmap(QIcon(str(APP_ICON_PATH)).pixmap(48, 48))
        logo.setFixedSize(56, 56)
        logo.setAlignment(Qt.AlignCenter)
        header = QLabel("AISC 360-22 Appendix 6.3 Beam Bracing")
        header.setObjectName("Header")
        note = QLabel(
            "Use for doubly or singly symmetric I-shaped members in flexure within a plane of symmetry and zero net axial force. Review support rotation restraint and bracing location requirements before final design."
        )
        note.setWordWrap(True)
        title_column = QVBoxLayout()
        title_column.addWidget(header)
        title_column.addWidget(note)
        title_column.setSpacing(4)
        header_row = QHBoxLayout()
        header_row.addWidget(logo)
        header_row.addLayout(title_column)
        header_row.setSpacing(12)

        rule = QFrame()
        rule.setFrameShape(QFrame.HLine)
        rule.setFrameShadow(QFrame.Sunken)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addLayout(header_row)
        layout.addWidget(rule)
        layout.addWidget(tabs)
        self.setCentralWidget(container)
        self._apply_style()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QWidget {
                font-family: "Minecraft", "Minecraftia", "Monocraft", "Press Start 2P", Consolas, monospace;
                font-size: 13px;
            }
            QLabel#Header {
                font-size: 22px;
                font-weight: 700;
                margin-top: 8px;
            }
            QGroupBox {
                font-weight: 600;
                border: 1px solid #c7ccd4;
                border-radius: 6px;
                margin-top: 12px;
                padding: 12px 10px 10px 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
            QLineEdit, QComboBox {
                min-height: 26px;
            }
            QPushButton {
                min-height: 30px;
                padding: 4px 14px;
                font-weight: 600;
            }
            QTextEdit {
                background: #f7f9fb;
                color: #172033;
                border: 1px solid #c7ccd4;
                border-radius: 6px;
                padding: 10px;
                font-family: "Minecraft", "Minecraftia", "Monocraft", "Press Start 2P", Consolas, monospace;
                selection-background-color: #2f6fed;
                selection-color: #ffffff;
            }
            """
        )


def format_number(value: float) -> str:
    if abs(value) >= 1000:
        return f"{value:,.3f}"
    return f"{value:.4g}"


def kn_m_to_n_mm(value: float) -> float:
    return value * KN_M_TO_N_MM


def display_value(value: float, unit: str) -> tuple[float, str]:
    conversions = {
        "N": (value / 1000.0, "kN"),
        "N/mm": (value / 1000.0, "kN/mm"),
        "N-mm": (value / KN_M_TO_N_MM, "kN-m"),
        "N-mm/rad": (value / KN_M_TO_N_MM, "kN-m/rad"),
        "N-mm/mm": (value / 1000.0, "kN-m/m"),
        "N-mm/rad/mm": (value / 1000.0, "kN-m/rad/m"),
    }
    return conversions.get(unit, (value, unit))


def lateral_steps(
    point: bool,
    method: str,
    mr_kn_m: float,
    cd: float,
    ho: float,
    lbr: float,
    strength_kn: float,
    stiffness_kn_per_mm: float,
) -> list[str]:
    mr_n_mm = kn_m_to_n_mm(mr_kn_m)
    if point:
        strength_formula = "Pbr = 0.02 Mr Cd / ho"
        stiffness_formula = (
            "beta_br = (10 Mr Cd / (Lbr ho)) / phi"
            if method == "LRFD"
            else "beta_br = Omega (10 Mr Cd / (Lbr ho))"
        )
        base_n_per_mm = 10.0 * mr_n_mm * cd / (lbr * ho)
        base_label = "10 Mr Cd / (Lbr ho)"
        base_multiplier = 10.0
    else:
        strength_formula = "Vbr = 0.01 Mr Cd / ho"
        stiffness_formula = (
            "beta_br = (4 Mr Cd / (Lbr ho)) / phi"
            if method == "LRFD"
            else "beta_br = Omega (4 Mr Cd / (Lbr ho))"
        )
        base_n_per_mm = 4.0 * mr_n_mm * cd / (lbr * ho)
        base_label = "4 Mr Cd / (Lbr ho)"
        base_multiplier = 4.0
    strength_factor = 0.02 if point else 0.01
    base_kn_per_mm = base_n_per_mm / 1000.0
    multiplier = "divide by phi = 0.75" if method == "LRFD" else "multiply by Omega = 2.00"
    stiffness_substitution = (
        f"{format_number(base_kn_per_mm)} / 0.75"
        if method == "LRFD"
        else f"2.00 x {format_number(base_kn_per_mm)}"
    )
    return [
        f"1. Convert Mr: {format_number(mr_kn_m)} kN-m = {format_number(mr_n_mm)} N-mm.",
        f"2. Strength: {strength_formula}.",
        f"   = {strength_factor:g} x {format_number(mr_n_mm)} x {format_number(cd)} / {format_number(ho)} / 1000",
        f"   = {format_number(strength_kn)} kN.",
        f"3. Stiffness base: {base_label}.",
        f"   = {format_number(base_multiplier)} x {format_number(mr_n_mm)} x {format_number(cd)} / ({format_number(lbr)} x {format_number(ho)})",
        f"   = {format_number(base_n_per_mm)} N/mm = {format_number(base_kn_per_mm)} kN/mm.",
        f"4. {method} stiffness: {stiffness_formula}; {multiplier}.",
        f"   = {stiffness_substitution}",
        f"   beta_br = {format_number(stiffness_kn_per_mm)} kN/mm.",
    ]


def torsional_point_steps(
    method: str,
    mr_kn_m: float,
    cb: float,
    l_span: float,
    lbr: float,
    ho: float,
    n: float,
    e: float,
    iy_eff: float,
    beta_sec: float,
    result: dict[str, float | str | bool],
) -> list[str]:
    mr_n_mm = kn_m_to_n_mm(mr_kn_m)
    m_over_cb = mr_n_mm / cb
    elastic_kn_m = float(result["elastic_strength"]) / KN_M_TO_N_MM
    minimum_kn_m = float(result["minimum_strength"]) / KN_M_TO_N_MM
    governing_kn_m = float(result["strength"]) / KN_M_TO_N_MM
    beta_t_kn_m = float(result["beta_t"]) / KN_M_TO_N_MM
    beta_br_kn_m = float(result["stiffness"]) / KN_M_TO_N_MM
    beta_factor = "3.6 / phi" if method == "LRFD" else "Omega x 3.6"
    beta_factor_substitution = "3.6 / 0.75" if method == "LRFD" else "3.00 x 3.6"
    beta_sec_text = (
        "infinity, so beta_br = beta_T"
        if beta_sec == inf
        else f"{format_number(beta_sec / KN_M_TO_N_MM)} kN-m/rad"
    )
    beta_br_substitution = (
        f"{format_number(beta_t_kn_m)}"
        if beta_sec == inf
        else (
            f"{format_number(beta_t_kn_m)} / "
            f"(1 - {format_number(beta_t_kn_m)} / {format_number(beta_sec / KN_M_TO_N_MM)})"
        )
    )
    return [
        f"1. Convert Mr: {format_number(mr_kn_m)} kN-m = {format_number(mr_n_mm)} N-mm.",
        f"2. Moment gradient term: Mr / Cb = {format_number(mr_n_mm)} / {format_number(cb)} = {format_number(m_over_cb)} N-mm.",
        "3. Strength per A-6-9:",
        "   Mbr = (3.6 L / (n E Iyeff)) (Mr/Cb)^2 (Lbr / (500 ho)).",
        f"   = (3.6 x {format_number(l_span)} / ({format_number(n)} x {format_number(e)} x {format_number(iy_eff)}))",
        f"     x ({format_number(m_over_cb)})^2 x ({format_number(lbr)} / (500 x {format_number(ho)}))",
        f"   = {format_number(elastic_kn_m)} kN-m.",
        f"4. Minimum strength: 0.02 Mr = 0.02 x {format_number(mr_kn_m)} = {format_number(minimum_kn_m)} kN-m.",
        f"5. Governing Mbr = max(step 3, step 4) = {format_number(governing_kn_m)} kN-m.",
        f"6. beta_T per A-6-11: beta_T = ({beta_factor}) x (L/n) x (Mr/Cb)^2 / (E Iyeff).",
        f"   = ({beta_factor_substitution}) x ({format_number(l_span)} / {format_number(n)})",
        f"     x ({format_number(m_over_cb)})^2 / ({format_number(e)} x {format_number(iy_eff)})",
        f"   beta_T = {format_number(beta_t_kn_m)} kN-m/rad.",
        f"7. Web distortion: beta_sec = {beta_sec_text}.",
        "8. beta_br = beta_T / (1 - beta_T / beta_sec).",
        f"   = {beta_br_substitution}",
        f"   = {format_number(beta_br_kn_m)} kN-m/rad.",
    ]


def torsional_continuous_steps(
    method: str,
    mr_kn_m: float,
    cb: float,
    lb_max: float,
    ho: float,
    e: float,
    iy_eff: float,
    beta_sec: float,
    result: dict[str, float | str | bool],
) -> list[str]:
    mr_n_mm = kn_m_to_n_mm(mr_kn_m)
    m_over_cb = mr_n_mm / cb
    point_elastic_n_mm = (
        (3.6 * lb_max / (e * iy_eff))
        * m_over_cb**2
        * (lb_max / (500.0 * ho))
    )
    point_minimum_n_mm = 0.02 * mr_n_mm
    point_elastic_kn_m = point_elastic_n_mm / KN_M_TO_N_MM
    point_minimum_kn_m = point_minimum_n_mm / KN_M_TO_N_MM
    point_basis_kn_m = float(result["point_strength_basis"]) / KN_M_TO_N_MM
    strength_kn_m_per_m = float(result["strength"]) / 1000.0
    beta_t_kn_m_per_m = float(result["beta_t"]) / 1000.0
    beta_br_kn_m_per_m = float(result["stiffness"]) / 1000.0
    beta_factor = "3.6 / phi" if method == "LRFD" else "Omega x 3.6"
    beta_factor_substitution = "3.6 / 0.75" if method == "LRFD" else "3.00 x 3.6"
    beta_sec_text = (
        "infinity, so beta_br = beta_T"
        if beta_sec == inf
        else f"{format_number(beta_sec / 1000.0)} kN-m/rad/m"
    )
    beta_br_substitution = (
        f"{format_number(beta_t_kn_m_per_m)}"
        if beta_sec == inf
        else (
            f"{format_number(beta_t_kn_m_per_m)} / "
            f"(1 - {format_number(beta_t_kn_m_per_m)} / {format_number(beta_sec / 1000.0)})"
        )
    )
    return [
        f"1. Convert Mr: {format_number(mr_kn_m)} kN-m = {format_number(mr_n_mm)} N-mm.",
        f"2. Use A-6-9 with L = Lbr = Lb,max = {format_number(lb_max)} mm to get point brace basis.",
        "   Mbr = (3.6 L / (E Iyeff)) (Mr/Cb)^2 (Lbr / (500 ho)).",
        f"   = (3.6 x {format_number(lb_max)} / ({format_number(e)} x {format_number(iy_eff)}))",
        f"     x ({format_number(m_over_cb)})^2 x ({format_number(lb_max)} / (500 x {format_number(ho)}))",
        f"   = {format_number(point_elastic_kn_m)} kN-m.",
        f"   Minimum = 0.02 x {format_number(mr_kn_m)} = {format_number(point_minimum_kn_m)} kN-m.",
        f"   Point brace basis Mbr = {format_number(point_basis_kn_m)} kN-m.",
        f"3. Continuous strength per unit length = Mbr / Lb,max.",
        f"   = {format_number(point_basis_kn_m)} / {format_number(lb_max / 1000.0)} = {format_number(strength_kn_m_per_m)} kN-m/m.",
        f"4. For stiffness, A-6-11 uses L/n = 1.0 mm and Mr/Cb = {format_number(m_over_cb)} N-mm.",
        f"   beta_T = ({beta_factor}) x 1.0 x (Mr/Cb)^2 / (E Iyeff).",
        f"   = ({beta_factor_substitution}) x 1.0 x ({format_number(m_over_cb)})^2 / ({format_number(e)} x {format_number(iy_eff)})",
        f"   beta_T = {format_number(beta_t_kn_m_per_m)} kN-m/rad/m.",
        f"5. Web distortion: beta_sec = {beta_sec_text}.",
        "6. beta_br = beta_T / (1 - beta_T / beta_sec).",
        f"   = {beta_br_substitution}",
        f"   = {format_number(beta_br_kn_m_per_m)} kN-m/rad/m.",
    ]


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
