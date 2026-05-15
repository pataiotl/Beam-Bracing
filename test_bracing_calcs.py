import math
import unittest

from bracing_calcs import (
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


class BeamBracingCalculationTests(unittest.TestCase):
    def test_lateral_panel_lrfd(self) -> None:
        result = lateral_panel_bracing(
            mr=1_000_000_000, cd=1.0, ho=450, lbr=3000, method="LRFD"
        )
        self.assertAlmostEqual(result["strength"], 22222.2222222222)
        self.assertAlmostEqual(result["stiffness"], 3950.6172839506)

    def test_lateral_point_asd(self) -> None:
        result = lateral_point_bracing(
            mr=1_000_000_000, cd=2.0, ho=450, lbr=3000, method="ASD"
        )
        self.assertAlmostEqual(result["strength"], 88888.8888888889)
        self.assertAlmostEqual(result["stiffness"], 29629.6296296296)

    def test_torsional_point_uses_minimum_strength_when_governing(self) -> None:
        result = torsional_point_bracing(
            TorsionalInputs(
                mr=1_000_000_000,
                cb=1.0,
                l_span=9000,
                lbr=3000,
                ho=450,
                n=2,
                iy_eff=40_000_000,
                method="LRFD",
            )
        )
        self.assertGreaterEqual(result["strength"], 0.02 * 1_000_000_000)
        expected_beta_t = (
            3.6
            * (9000 / 2)
            / (0.75 * 200_000 * 40_000_000)
            * (1_000_000_000 / 1.0) ** 2
        )
        self.assertAlmostEqual(result["beta_t"], expected_beta_t)
        self.assertTrue(math.isfinite(result["stiffness"]))

    def test_iy_eff_and_beta_sec_helpers(self) -> None:
        self.assertAlmostEqual(
            iy_eff_from_components(20_000_000, 10_000_000, 250, 200), 32_500_000
        )
        self.assertGreater(beta_sec_point(200000, 450, 10), 0)
        self.assertGreater(beta_sec_continuous(200000, 450, 10), 0)

    def test_continuous_torsional_returns_per_length_values(self) -> None:
        result = torsional_continuous_bracing(
            ContinuousTorsionalInputs(
                mr=1_000_000_000,
                cb=1.0,
                lb_max=3000,
                ho=450,
                iy_eff=40_000_000,
                method="ASD",
            )
        )
        self.assertGreater(result["strength"], 0)
        self.assertGreater(result["stiffness"], 0)


if __name__ == "__main__":
    unittest.main()
