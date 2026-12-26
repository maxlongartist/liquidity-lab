import unittest
from math_v3 import (
    amounts_for_liquidity,
    liquidity_for_amounts,
    price_to_tick,
    range_from_sigma,
    sigma_from_closes,
    snap_tick,
    tick_to_price,
)


class PoolMath(unittest.TestCase):
    def test_round_trip(self):
        for price in (0.5, 1, 1.5, 2, 3):
            amounts = amounts_for_liquidity(price, 1, 2, 500)
            self.assertAlmostEqual(liquidity_for_amounts(price, 1, 2, *amounts), 500)

    def test_one_sided(self):
        self.assertEqual(amounts_for_liquidity(0.5, 1, 2, 100)[1], 0)
        self.assertEqual(amounts_for_liquidity(3, 1, 2, 100)[0], 0)

    def test_pool_math_rejects_invalid_values(self):
        for args in (
            (float("nan"), 1, 2, 100),
            (1, 0, 2, 100),
            (1, 1, float("inf"), 100),
            (1, 1, 2, -1),
            (1, 1, 2, float("nan")),
            (1, 1, 2, True),
            (True, 1, 2, 100),
            (1, False, 2, 100),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                amounts_for_liquidity(*args)
        for args in (
            (1, 1, 2, -1, 10),
            (1, 1, 2, float("nan"), 10),
            (1, 1, 2, 10, float("inf")),
            (0, 1, 2, 10, 10),
            (1, 1, 2, True, 10),
            (1, 1, 2, 10, False),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                liquidity_for_amounts(*args)
        self.assertEqual(amounts_for_liquidity(1, 1, 2, 0), (0.0, 0.0))
        self.assertEqual(liquidity_for_amounts(1, 1, 2, 0, 0), 0.0)

    def test_ticks(self):
        for tick in (-1200, 0, 700):
            self.assertLessEqual(abs(price_to_tick(tick_to_price(tick)) - tick), 1)

    def test_range_minimum_half_width_not_rounded_down(self):
        # 14 is not a multiple of spacing 10; rounding down would give a
        # half-width of 10 and break the documented minimum.
        lower, upper = range_from_sigma(1000, 10, 0.0, min_half_ticks=14)
        self.assertGreaterEqual((upper - lower) / 2, 14)
        self.assertEqual(lower, 980)
        self.assertEqual(upper, 1020)

    def test_range_half_width_aligns_to_spacing(self):
        for sigma, spacing, minimum in ((0.0, 5, 12), (0.08, 10, 0), (0.3, 1, 7)):
            lower, upper = range_from_sigma(500, spacing, sigma, min_half_ticks=minimum or None)
            self.assertEqual((upper - lower) % (2 * spacing), 0)
            self.assertGreaterEqual((upper - lower) / 2, max(spacing, minimum))
            self.assertLessEqual(lower, 500)
            self.assertGreaterEqual(upper, 500)


    def test_non_finite_or_invalid_inputs_raise(self):
        for bad_sigma in (float("nan"), float("inf"), -0.1):
            with self.assertRaises(ValueError):
                range_from_sigma(1000, 10, bad_sigma)
        for bad_mult in (float("nan"), float("inf"), -1.0):
            with self.assertRaises(ValueError):
                range_from_sigma(1000, 10, 0.1, mult=bad_mult)
        for bad_spacing in (0, -5):
            with self.assertRaises(ValueError):
                range_from_sigma(1000, bad_spacing, 0.1)
            with self.assertRaises(ValueError):
                snap_tick(1000, bad_spacing)
        for bad_closes in ([1.0, float("nan"), 2.0], [1.0, float("inf"), 2.0]):
            with self.assertRaises(ValueError):
                sigma_from_closes(bad_closes)

    def test_sigma_rejects_invalid_closes_even_for_short_histories(self):
        self.assertEqual(sigma_from_closes([100.0, 101.0]), 0.0)
        self.assertEqual(sigma_from_closes([100.0, 100.0, 100.0]), 0.0)
        for bad_closes in (
            [float("nan"), 1.0],
            [1.0, float("inf")],
            [1.0, 0.0, 2.0],
            [1.0, -1.0, 2.0],
            ["1", 2.0, 3.0],
            [True, 2.0, 3.0],
        ):
            with self.subTest(bad_closes=bad_closes), self.assertRaises(ValueError):
                sigma_from_closes(bad_closes)
