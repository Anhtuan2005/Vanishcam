"""Opaque body core, narrow feather, motion-aware history and bystander protection."""
from __future__ import annotations
import cv2
import numpy as np


class MatteRefiner:
    def __init__(self):
        self.previous_gray = None
        self.previous_alpha = None

    def reset(self):
        self.__init__()

    def refine(self, frame, mask, protected=None):
        binary = (mask > .35).astype(np.uint8)
        core = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        radius = max(3, round(min(mask.shape) * .009) | 1)
        core = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius, radius)))
        alpha = cv2.GaussianBlur(core.astype(np.float32), (0, 0), 1.1)
        gray = cv2.cvtColor(cv2.resize(frame, (240, 135)), cv2.COLOR_BGR2GRAY)
        small = cv2.resize(alpha, (240, 135))
        if self.previous_gray is not None:
            flow = cv2.calcOpticalFlowFarneback(gray, self.previous_gray, None, .5, 2, 13, 2, 5, 1.1, 0)
            yy, xx = np.mgrid[:135, :240].astype(np.float32)
            warped = cv2.remap(self.previous_alpha, xx + flow[:, :, 0], yy + flow[:, :, 1], cv2.INTER_LINEAR)
            history = cv2.resize(warped, (mask.shape[1], mask.shape[0]))
            # History may stabilize only the current narrow boundary, never a trailing silhouette.
            boundary = (alpha > .01) & (alpha < .99)
            alpha[boundary] = .8 * alpha[boundary] + .2 * history[boundary]
        alpha[core > 0] = 1.0
        if protected is not None:
            guard = cv2.dilate((protected > .15).astype(np.uint8), np.ones((5, 5), np.uint8))
            alpha[guard > 0] = 0.0
        self.previous_gray, self.previous_alpha = gray, small
        return np.clip(alpha, 0, 1)


def replace_region(frame, background, alpha):
    output = frame.copy()
    cv2.copyTo(background, (alpha >= 1).astype(np.uint8), output)
    edge = (alpha > 0) & (alpha < 1)
    if edge.any():
        a = alpha[edge, None]
        output[edge] = np.rint(frame[edge].astype(np.float32)*(1-a) + background[edge].astype(np.float32)*a).clip(0, 255).astype(np.uint8)
    return output
