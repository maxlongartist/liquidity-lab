import unittest
from math_v3 import (
    amounts_for_liquidity,
    liquidity_for_amounts,
    tick_to_price,
    price_to_tick,
)


class PoolMath(unittest.TestCase):
    def test_round_trip(self):
        for price in (0.5, 1, 1.5, 2, 3):
            amounts = amounts_for_liquidity(price, 1, 2, 500)
            self.assertAlmostEqual(liquidity_for_amounts(price, 1, 2, *amounts), 500)

    def test_one_sided(self):
        self.assertEqual(amounts_for_liquidity(0.5, 1, 2, 100)[1], 0)
        self.assertEqual(amounts_for_liquidity(3, 1, 2, 100)[0], 0)

    def test_ticks(self):
        for tick in (-1200, 0, 700):
            self.assertLessEqual(abs(price_to_tick(tick_to_price(tick)) - tick), 1)
