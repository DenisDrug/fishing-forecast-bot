import unittest

from src.rate_limit import PerUserRateLimiter


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class PerUserRateLimiterTest(unittest.TestCase):
    def test_allows_limit_then_blocks(self):
        clock = FakeClock()
        limiter = PerUserRateLimiter(2, 60, clock=clock)

        self.assertIsNone(limiter.hit(1))
        self.assertIsNone(limiter.hit(1))

        wait = limiter.hit(1)
        self.assertIsNotNone(wait)
        self.assertAlmostEqual(wait, 60.0)

    def test_users_are_limited_independently(self):
        limiter = PerUserRateLimiter(1, 60)
        self.assertIsNone(limiter.hit(1))
        self.assertIsNotNone(limiter.hit(1))
        self.assertIsNone(limiter.hit(2))

    def test_blocked_request_does_not_extend_window(self):
        clock = FakeClock()
        limiter = PerUserRateLimiter(1, 60, clock=clock)
        self.assertIsNone(limiter.hit(1))

        clock.now = 30.0
        self.assertAlmostEqual(limiter.hit(1), 30.0)

        clock.now = 60.0
        self.assertIsNone(limiter.hit(1))

    def test_window_slides_after_oldest_request_expires(self):
        clock = FakeClock()
        limiter = PerUserRateLimiter(2, 60, clock=clock)
        limiter.hit(1)
        clock.now = 20.0
        limiter.hit(1)

        clock.now = 60.0
        self.assertIsNone(limiter.hit(1))
        self.assertAlmostEqual(limiter.hit(1), 20.0)

    def test_invalid_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            PerUserRateLimiter(0)
        with self.assertRaises(ValueError):
            PerUserRateLimiter(1, 0)


if __name__ == '__main__':
    unittest.main()
