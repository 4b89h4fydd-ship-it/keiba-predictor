"""WIN5 / triple legs on an even blend of the original and the market (2026-12-09)."""
from unittest import TestCase

from scripts import arvexq_build_jushoshiki as b


class BlendTest(TestCase):
    def test_even_geometric_blend(self):
        p, ok = b._blend({1: 0.6, 2: 0.4}, {1: 0.2, 2: 0.8})
        self.assertTrue(ok)
        self.assertAlmostEqual(p[1] + p[2], 1.0)
        self.assertAlmostEqual(p[1] / p[2], (0.6 * 0.2) ** 0.5 / (0.4 * 0.8) ** 0.5)

    def test_market_alone_without_full_original(self):
        m = {1: 0.6, 2: 0.4}
        self.assertEqual(b._blend(m, None), (m, False))
        self.assertEqual(b._blend(m, {1: 0.5}), (m, False))
