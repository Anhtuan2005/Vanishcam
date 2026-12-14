"""Procedural silk shot and a perforated, full-frame web. No external assets."""
from __future__ import annotations
from functools import lru_cache

import cv2
import numpy as np

EFFECT_SECONDS = .65
POSE_HOLD_SECONDS = .09


def ease(a, b, value):
    t = np.clip((value-a)/max(1e-6, b-a), 0, 1)
    return t*t*(3-2*t)


class SpiderWeb:
    """Generate silk once per shot; keep real holes and reuse it on live video."""
    def __init__(self, width, height, origin=(.5, .72)):
        self.__dict__.update(self.template(width, height).__dict__)
        self.origin = tuple(float(np.clip(v, 0, 1)) for v in origin)

    @classmethod
    @lru_cache(maxsize=1)
    def template(cls, width, height):
        prepared = cls.__new__(cls)
        prepared._build(width, height)
        return prepared

    def _build(self, width, height):
        self.width, self.height = width, height
        self.impact = (.50, .48)
        scale = min(1., 640/width)
        w, h = max(64, round(width*scale)), max(36, round(height*scale))
        rng = np.random.default_rng(731)
        silk, shadow = np.zeros((h, w), np.uint8), np.zeros((h, w), np.uint8)
        center = np.float32([self.impact[0]*w, self.impact[1]*h])
        radius = max(np.linalg.norm(center-np.float32(p)) for p in ((0, 0), (w, 0), (0, h), (w, h)))+16
        # One coherent orb web: radial tension lines and sagging curved links.
        # The slight asymmetry follows the references without copying pixels.
        spokes = 20
        angles = np.linspace(-np.pi/2, 3*np.pi/2, spokes, endpoint=False)+rng.normal(0, .008, spokes)
        directions = np.column_stack((np.cos(angles), np.sin(angles))).astype(np.float32)
        tension = 1+.022*np.sin(angles*3+.6)
        t = np.linspace(0, 1, 18, dtype=np.float32)[:, None]
        def curve(a, control, b, thickness):
            points = (1-t)**2*a+2*(1-t)*t*control+t*t*b
            pts = np.rint(points).astype(np.int32).reshape((-1, 1, 2))
            cv2.polylines(shadow, [pts], False, 235, thickness+2, cv2.LINE_AA)
            cv2.polylines(silk, [pts], False, 250, thickness, cv2.LINE_AA)
        for direction in directions:
            end = center+direction*radius
            sideways = np.float32([-direction[1], direction[0]])
            curve(center, (center+end)/2+sideways*rng.uniform(-2, 2), end, 2)
        for r in radius*np.linspace(.025, 1.04, 25, dtype=np.float32)**1.18:
            anchors = center+directions*(r*tension[:, None])
            for i in range(spokes):
                a, b = anchors[i], anchors[(i+1) % spokes]
                inward = (a+b)/2-center
                inward /= max(1e-6, float(np.linalg.norm(inward)))
                control = (a+b)/2-inward*r*.065
                curve(a, control, b, 1)
        # A subtle dark rim keeps pale silk legible on bright walls. The pearl
        # core remains clear on a dark room, without an opaque white sheet.
        core = silk.astype(np.float32)/255*.95
        rim = shadow.astype(np.float32)/255*.34
        alpha = core+rim*(1-core)
        premult = core[:, :, None]*np.float32([246, 248, 250])+\
            (rim*(1-core))[:, :, None]*np.float32([43, 50, 56])
        self.alpha = cv2.resize(alpha, (width, height), interpolation=cv2.INTER_LINEAR)
        self.premultiplied = cv2.resize(premult, (width, height), interpolation=cv2.INTER_LINEAR)
        self.color = self.premultiplied/np.maximum(self.alpha[:, :, None], 1e-6)
        self.keep = np.repeat((1-self.alpha)[:, :, None], 3, axis=2)
        yy, xx = np.mgrid[:height, :width].astype(np.float32)
        self.distance = np.hypot(xx-self.impact[0]*width, yy-self.impact[1]*height)
        self.radius = float(self.distance.max())

    def render(self, frame, clean, progress):
        """The target disappears behind the growing mesh; holes stay live."""
        p = float(np.clip(progress, 0, 1))
        if p <= 0:
            return frame.copy()
        hidden = float(ease(.18, .58, p))
        base = clean if hidden >= 1 else cv2.addWeighted(frame, 1-hidden, clean, hidden, 0)
        if p >= .86:
            mixed = cv2.multiply(base, self.keep, dtype=cv2.CV_32F)+self.premultiplied
        else:
            reach = (self.radius+16)*float(1-(1-np.clip((p-.04)/.68, 0, 1))**3)
            gate = ease(-12, 12, reach-self.distance)
            alpha = (self.alpha*gate)[:, :, None]
            mixed = base.astype(np.float32)*(1-alpha)+self.color*alpha
        output = np.rint(mixed).clip(0, 255).astype(np.uint8)
        if p < .25:
            start = np.float32([self.origin[0]*self.width, self.origin[1]*self.height])
            impact = np.float32([self.impact[0]*self.width, self.impact[1]*self.height])
            flight = float(np.clip(p/.11, 0, 1))
            tip = start+(impact-start)*(1-(1-flight)**3)
            bend = (start+tip)/2+np.float32([.018*self.width, -.02*self.height])*np.sin(np.pi*flight)
            t = np.linspace(0, 1, 30)[:, None]
            curve = (1-t)**2*start+2*(1-t)*t*bend+t*t*tip
            beam = output.copy()
            pts = np.rint(curve).astype(np.int32).reshape((-1, 1, 2))
            cv2.polylines(beam, [pts], False, (184, 195, 203), max(3, round(self.width/120)), cv2.LINE_AA)
            cv2.polylines(beam, [pts], False, (252, 253, 255), max(1, round(self.width/260)), cv2.LINE_AA)
            opacity = 1-float(ease(.12, .25, p))
            output = cv2.addWeighted(beam, opacity, output, 1-opacity, 0)
        return output
