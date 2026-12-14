"""Regression checks for the original cloak and void renderers."""
from __future__ import annotations

import unittest

import numpy as np

try:
    from .mystic_effect import MysticCloak, VoidPortal
except ImportError:
    from mystic_effect import MysticCloak, VoidPortal


class MysticEffectTests(unittest.TestCase):
    def setUp(self):
        self.clean = np.full((180, 320, 3), (28, 38, 47), np.uint8)
        self.frame = self.clean.copy()
        self.frame[28:165, 106:202] = (203, 88, 31)
        self.mask = np.zeros((180, 320), np.float32)
        self.mask[28:165, 106:202] = 1.

    def assert_renderer_lifecycle(self, effect):
        np.testing.assert_array_equal(effect.render(self.frame, self.clean, self.mask, 0.), self.frame)
        middle = effect.render(self.frame, self.clean, self.mask, .52)
        self.assertEqual(middle.shape, self.frame.shape)
        self.assertEqual(middle.dtype, np.uint8)
        self.assertGreater(np.count_nonzero(middle != self.clean), 250)
        np.testing.assert_array_equal(effect.render(self.frame, self.clean, self.mask, 1.), self.clean)

    def test_cloak_arrives_then_leaves_a_clean_room(self):
        self.assert_renderer_lifecycle(MysticCloak.from_mask(self.mask))

    def test_void_portal_pulls_then_closes_to_a_clean_room(self):
        self.assert_renderer_lifecycle(VoidPortal.from_mask(self.mask))

    def test_void_portal_keeps_its_procedural_work_inside_a_local_region(self):
        """A 960×540 portal must not recreate trig fields for every camera pixel."""
        portal = VoidPortal.from_mask(self.mask)
        _, _, width, height = portal.work_region
        self.assertLess(width*height, self.mask.size*.72)


if __name__ == "__main__":
    unittest.main()
