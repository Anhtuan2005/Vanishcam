"""Original, procedural magic disappearance effects.

The effects deliberately describe an animated cloak and a void portal rather
than a named film character or copied costume.  Everything is drawn from the
current subject matte, so it follows the selected person without a sprite
sheet or a remote asset.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import cv2
import numpy as np


CLOAK_SECONDS = 2.25
VOID_SECONDS = 2.65


def ease(start: float, end: float, value: float) -> float:
    """A clamped smoothstep, convenient for readable animation beats."""
    t = float(np.clip((value-start) / max(1e-6, end-start), 0., 1.))
    return t*t*(3.-2.*t)


def _subject_bounds(mask: np.ndarray) -> tuple[float, float, float, float]:
    """Return a stable, useful subject box even for a sparse first matte."""
    height, width = mask.shape[:2]
    binary = (mask > .42).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(binary)
    if count <= 1:
        return width*.30, height*.16, width*.40, height*.68
    label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, w, h, _ = stats[label]
    return float(x), float(y), float(max(1, w)), float(max(1, h))


def _mix_under(base: np.ndarray, foreground: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Composite a BGR frame using a soft matte without mutating inputs."""
    a = np.clip(alpha, 0., 1.).astype(np.float32)
    return cv2.blendLinear(base, foreground, 1.-a, a)


def _mix_region(base: np.ndarray, foreground: np.ndarray, alpha: np.ndarray,
                region: tuple[int, int, int, int]) -> np.ndarray:
    """Composite only the changing rectangle, not every camera pixel."""
    x, y, width, height = region
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(base.shape[1], x+width), min(base.shape[0], y+height)
    output = base.copy()
    if x1 <= x0 or y1 <= y0:
        return output
    output[y0:y1, x0:x1] = _mix_under(
        base[y0:y1, x0:x1], foreground[y0:y1, x0:x1], alpha[y0:y1, x0:x1]
    )
    return output


def _bounded_region(left: float, top: float, right: float, bottom: float,
                    width: int, height: int) -> tuple[int, int, int, int]:
    """Return a non-empty integer rectangle clipped to a video frame."""
    x0 = int(np.clip(math.floor(left), 0, max(0, width-1)))
    y0 = int(np.clip(math.floor(top), 0, max(0, height-1)))
    x1 = int(np.clip(math.ceil(right), x0+1, width))
    y1 = int(np.clip(math.ceil(bottom), y0+1, height))
    return x0, y0, x1-x0, y1-y0


def _translate_and_scale(frame: np.ndarray, mask: np.ndarray, center: tuple[float, float],
                         destination: tuple[float, float], scale: float, angle: float = 0.) -> tuple[np.ndarray, np.ndarray]:
    """Move the selected person while retaining the clean live room elsewhere."""
    matrix = cv2.getRotationMatrix2D(center, angle, scale)
    projected = matrix @ np.array([center[0], center[1], 1.], np.float32)
    matrix[:, 2] += np.array(destination, np.float32)-projected
    size = (frame.shape[1], frame.shape[0])
    subject = cv2.warpAffine(frame, matrix, size, flags=cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    subject_mask = cv2.warpAffine(mask.astype(np.float32), matrix, size, flags=cv2.INTER_LINEAR,
                                  borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return subject, subject_mask


@dataclass
class MysticCloak:
    """A self-directed crimson cloak that pulls its wearer out of frame."""
    width: int
    height: int
    box: tuple[float, float, float, float]
    direction: int

    @classmethod
    def from_mask(cls, mask: np.ndarray) -> "MysticCloak":
        height, width = mask.shape[:2]
        x, y, w, h = _subject_bounds(mask)
        # Pull toward the nearest edge. It keeps the full exit visible even
        # when the user starts far to one side of a vertical video frame.
        direction = -1 if x+w*.5 < width*.5 else 1
        return cls(width, height, (x, y, w, h), direction)

    def render(self, frame: np.ndarray, clean: np.ndarray, mask: np.ndarray, progress: float) -> np.ndarray:
        p = float(np.clip(progress, 0., 1.))
        if p <= 0.:
            return frame.copy()
        if p >= 1.:
            return clean.copy()

        x, y, w, h = self.box
        center = (x+w*.5, y+h*.49)
        pull = ease(.23, .90, p)
        destination = (center[0] + self.direction*self.width*1.10*pull*pull,
                       center[1] - self.height*.055*pull)
        subject, moved_mask = _translate_and_scale(
            frame, mask, center, destination, 1-.14*pull, self.direction*7.*pull
        )
        wearer_alpha = moved_mask*(1-ease(.63, .96, p))
        wearer_size = max(w, h)*(1-.14*pull)
        wearer_region = _bounded_region(destination[0]-wearer_size*.70, destination[1]-wearer_size*.72,
                                        destination[0]+wearer_size*.70, destination[1]+wearer_size*.72,
                                        self.width, self.height)
        output = _mix_region(clean, subject, wearer_alpha, wearer_region)

        arrival = ease(.02, .34, p)
        departure = 1-ease(.76, 1., p)
        cloak_alpha = arrival*departure
        if cloak_alpha <= 0.:
            return output

        # The GLB reference has a tall two-piece collar, wide shoulders, a dark
        # inner lining and layered crimson panels. Rebuild those readable traits
        # procedurally so this remains light enough for a live webcam.
        cx = destination[0]
        shoulder_y = center[1] - h*.31
        cape_w = max(w*.86, h*.28)
        cape_h = h*(.84+.10*pull)
        sway = self.height*(.025+.09*pull)
        layer = output.copy()
        def point(lateral: float, vertical: float) -> tuple[float, float]:
            return cx+self.direction*lateral*cape_w, shoulder_y+vertical*cape_h

        def polygon(points, color, rounded=True):
            transformed = np.asarray([point(*value) for value in points], np.float32)
            if rounded and len(transformed) >= 4:
                # A compact Catmull-Rom loop removes the cardboard-cutout look
                # of straight polygons while retaining the cloak's silhouette.
                smooth = []
                total = len(transformed)
                for index in range(total):
                    p0, p1 = transformed[(index-1) % total], transformed[index]
                    p2, p3 = transformed[(index+1) % total], transformed[(index+2) % total]
                    for t in np.linspace(0., 1., 7, endpoint=False):
                        smooth.append(.5*((2*p1)+(-p0+p2)*t+(2*p0-5*p1+4*p2-p3)*t*t+(-p0+3*p1-3*p2+p3)*t*t*t))
                transformed = np.asarray(smooth, np.float32)
            cv2.fillPoly(layer, [np.rint(transformed).astype(np.int32)], color, cv2.LINE_AA)

        def curve(points, color, thickness):
            pts = np.rint(np.asarray([point(*value) for value in points])).astype(np.int32).reshape((-1, 1, 2))
            cv2.polylines(layer, [pts], False, color, thickness, cv2.LINE_AA)

        # Deep wine back panel and high, two-wing collar.
        outer = ((-.70, .15), (-.45, -.15), (-.22, -.36), (.08, -.39),
                 (.49, -.18), (.78, .16), (.73, .61), (.43, 1.02),
                 (-.19, .91), (-.72, .58))
        polygon(outer, (18, 12, 74))
        polygon(((-.56, .16), (-.18, -.20), (.12, -.29), (.59, .12),
                 (.57, .65), (.20, .92), (-.35, .78), (-.60, .48)), (30, 18, 139))
        # Lifted collar: crimson outer shell, dark inner edge, then the second wing.
        polygon(((-.38, .20), (-.49, -.26), (-.27, -.57), (.00, -.28), (.05, .13)), (37, 28, 194), rounded=False)
        polygon(((-.34, .16), (-.39, -.21), (-.23, -.46), (-.05, -.23), (-.02, .08)), (24, 10, 92), rounded=False)
        polygon(((.00, .13), (.12, -.49), (.39, -.37), (.47, -.05), (.28, .20)), (34, 25, 180), rounded=False)
        # The inner panel has a darker lining and a small original weave, giving
        # depth as the cloak crosses the wearer rather than one flat red sheet.
        lining = ((-.18, .08), (.10, -.18), (.43, .10), (.48, .54), (.12, .72), (-.28, .52))
        polygon(lining, (15, 19, 75))
        for row in range(3):
            for column in range(3):
                lateral = -.08+column*.15+row*.035
                vertical = .12+row*.16
                diamond = ((lateral, vertical-.045), (lateral+.04, vertical),
                           (lateral, vertical+.045), (lateral-.04, vertical))
                polygon(diamond, (48, 50, 146) if (row+column) % 2 else (38, 33, 112), rounded=False)
        # Bright ridges and curved folds make the fabric appear to billow as it
        # pulls the user away. They intentionally follow the cloak, not a static
        # image texture.
        curve(((-.56, .17), (-.19, -.17), (.13, -.25), (.58, .12)), (42, 74, 221), max(1, round(self.width/640)))
        for index, lateral in enumerate((-.35, -.12, .13, .37)):
            bend = .08*np.sin(p*math.pi+index*.9)
            curve(((lateral, -.02), (lateral+self.direction*.04, .27+bend),
                   (lateral+self.direction*.12, .63), (lateral+self.direction*.18, .88)),
                  (26, 30, 113), max(1, round(self.width/860)))
        # A small warm clasp grounds the collar at the shoulder without using a
        # logo or the source texture directly.
        clasp = tuple(map(round, point(.03, .08)))
        cv2.circle(layer, clasp, max(3, round(cape_w*.055)), (30, 110, 202), -1, cv2.LINE_AA)
        cv2.circle(layer, clasp, max(1, round(cape_w*.023)), (28, 45, 89), -1, cv2.LINE_AA)
        edge = np.rint(np.asarray([point(*value) for value in outer])).astype(np.int32).reshape((-1, 1, 2))
        cv2.polylines(layer, [edge], True, (42, 89, 207), max(1, round(self.width/760)), cv2.LINE_AA)
        output = cv2.addWeighted(layer, cloak_alpha, output, 1-cloak_alpha, 0)

        # Wind and small embers travel with the pull. Seedless formulae make the
        # effect stable in a live camera stream rather than flickering randomly.
        streaks = output.copy()
        wind_strength = ease(.15, .78, p)*(1-ease(.82, 1., p))
        for i in range(11):
            offset_y = center[1] + (i-5)*h*.075
            span = self.width*(.045+.014*(i % 4))
            start_x = center[0] - self.direction*(w*.50 + i*span*.16)
            end_x = start_x + self.direction*span*(.7+pull*2.8)
            cv2.line(streaks, (round(start_x), round(offset_y)), (round(end_x), round(offset_y-self.height*.018*pull)),
                     (42, 83, 198), 1, cv2.LINE_AA)
        return cv2.addWeighted(streaks, .42*wind_strength, output, 1-.42*wind_strength, 0)


@dataclass
class VoidPortal:
    """A tall spark ring whose distant side is a compact, light-swallowing void."""
    width: int
    height: int
    box: tuple[float, float, float, float]
    center: tuple[float, float]
    radius: float
    direction: int

    @classmethod
    def from_mask(cls, mask: np.ndarray) -> "VoidPortal":
        height, width = mask.shape[:2]
        x, y, w, h = _subject_bounds(mask)
        subject_center = x+w*.5
        direction = 1 if subject_center < width*.54 else -1
        radius = float(np.clip(max(w, h)*.43, min(width, height)*.15, min(width, height)*.34))
        # A portrait ellipse reads as a doorway, matching the user's reference
        # much better than the earlier circular target.
        ellipse_x = radius*.62
        center_x = float(np.clip(subject_center+direction*max(ellipse_x*1.45, width*.19),
                                 ellipse_x*1.50, width-ellipse_x*1.50))
        center_y = float(np.clip(y+h*.49, radius*1.08, height-radius*1.08))
        portal = cls(width, height, (x, y, w, h), (center_x, center_y), radius, direction)
        portal._prepare_regions()
        return portal

    def _prepare_regions(self) -> None:
        """Cache coordinate fields once for this portal, never per video frame."""
        rx, ry = self.radius*.62, self.radius
        pad = max(9., self.radius*.46)
        self.work_region = _bounded_region(self.center[0]-rx-pad, self.center[1]-ry-pad,
                                           self.center[0]+rx+pad, self.center[1]+ry+pad,
                                           self.width, self.height)
        px, py, pw, ph = self.work_region
        gx, gy = np.meshgrid(np.arange(px, px+pw, dtype=np.float32),
                             np.arange(py, py+ph, dtype=np.float32))
        dx, dy = gx-self.center[0], gy-self.center[1]
        self._portal_x, self._portal_y = gx, gy
        self._portal_distance = np.hypot(dx/max(1., rx), dy/max(1., ry)).astype(np.float32)
        self._portal_angle = np.arctan2(dy/max(1., ry), dx/max(1., rx)).astype(np.float32)

        x, y, w, h = self.box
        margin = max(10., max(w, h)*.24)
        self.warp_region = _bounded_region(min(x-margin, self.center[0]-rx-margin),
                                           min(y-margin, self.center[1]-ry-margin),
                                           max(x+w+margin, self.center[0]+rx+margin),
                                           max(y+h+margin, self.center[1]+ry+margin),
                                           self.width, self.height)
        wx, wy, ww, wh = self.warp_region
        self._warp_x, self._warp_y = np.meshgrid(np.arange(wx, wx+ww, dtype=np.float32),
                                                  np.arange(wy, wy+wh, dtype=np.float32))

    def _portal_background(self, clean: np.ndarray, progress: float) -> np.ndarray:
        """Paint only the portal patch, leaving the rest of the camera untouched."""
        p = float(np.clip(progress, 0., 1.))
        opening = ease(.02, .22, p)
        closing = 1-ease(.84, 1., p)
        strength = opening*closing
        if strength <= 0.:
            return clean.copy()
        px, py, pw, ph = self.work_region
        portal = clean[py:py+ph, px:px+pw]
        scaled_distance = self._portal_distance/max(.001, opening)
        inside = np.clip((.93-scaled_distance)/.09, 0., 1.)*strength
        swirl = (np.sin(self._portal_angle*5-self._portal_distance*12-p*22)+1.)*.5
        void = np.empty((ph, pw, 3), np.float32)
        void[:, :, 0] = 10+39*swirl
        void[:, :, 1] = 2+9*swirl
        void[:, :, 2] = 17+48*swirl
        base = np.rint(portal.astype(np.float32)*(1-inside[:, :, None]*.94) + void*inside[:, :, None]*.94).clip(0, 255).astype(np.uint8)

        # An asymmetric shower of sparks makes the ellipse feel hand-cut rather
        # than like a static neon outline. It remains behind the wearer.
        ring = base.copy()
        local_center = (round(self.center[0]-px), round(self.center[1]-py))
        rx, ry = max(2, round(self.radius*.62*opening)), max(3, round(self.radius*opening))
        thickness = max(1, round(self.width/500))
        cv2.ellipse(ring, local_center, (rx, ry), 0, 0, 360, (20, 78, 218), thickness+4, cv2.LINE_AA)
        cv2.ellipse(ring, local_center, (rx, ry), 0, 0, 360, (51, 171, 255), thickness+1, cv2.LINE_AA)
        for i in range(42):
            theta = i*math.tau/42+p*.67
            flight = (i*.137+p*2.6) % 1.
            # The back side throws sparks farther out, echoing the reference's
            # directional spray without copying its exact artwork.
            spray = 1.05+.43*max(0., self.direction*math.cos(theta))
            outer = spray*(1.12-.56*flight)
            inner = spray*(1.02-.82*flight)
            a = (round(local_center[0]+math.cos(theta)*rx*outer), round(local_center[1]+math.sin(theta)*ry*outer))
            b = (round(local_center[0]+math.cos(theta+.10)*rx*inner), round(local_center[1]+math.sin(theta+.10)*ry*inner))
            cv2.line(ring, a, b, (35, 116+int(62*(i % 3 == 0)), 227+int(24*(i % 4 == 0))),
                     1 if i % 4 else thickness, cv2.LINE_AA)
        output = clean.copy()
        output[py:py+ph, px:px+pw] = cv2.addWeighted(ring, .58+.42*strength, base, .42-.42*strength, 0)
        return output

    def _bend_wearer(self, output: np.ndarray, frame: np.ndarray, mask: np.ndarray, progress: float) -> np.ndarray:
        """Continuously bend the live matte toward the void instead of sliding a cut-out."""
        p = float(np.clip(progress, 0., 1.))
        pull = ease(.18, .88, p)
        x, y, w, h = self.box
        source_x, source_y = x+w*.5, y+h*.49
        target_x = source_x+(self.center[0]-source_x)*pull
        target_y = source_y+(self.center[1]-source_y)*pull
        # First arc and stretch the wearer toward the aperture; only the last
        # beat compresses them into the singularity. This reads as suction,
        # rather than a small cut-out sliding across the screen.
        collapse = ease(.54, .90, p)
        scale = max(.22, 1-.80*collapse)
        relative_x, relative_y = self._warp_x-target_x, self._warp_y-target_y
        vertical = np.clip(relative_y/max(1., h*scale)+.5, 0., 1.)
        torso = np.sin(np.pi*vertical)
        front = np.clip(.5+self.direction*relative_x/max(1., w*scale), 0., 1.)
        # Torso and portal-facing side advance first; head/feet lag behind.
        # That differential is the visible bend during the suction, not a flat
        # affine translation of a frozen image.
        bend = pull*ease(.22, .72, p)
        source_map_x = source_x+relative_x/scale-(self.center[0]-source_x)*bend*(.28+.52*front+.34*torso)
        source_map_y = (source_y+relative_y/scale
                        + self.direction*h*.17*bend*torso*np.sin(relative_x/max(1., w*scale)*np.pi))
        wx, wy, ww, wh = self.warp_region
        source_frame = frame[wy:wy+wh, wx:wx+ww]
        source_mask = mask[wy:wy+wh, wx:wx+ww].astype(np.float32)
        warped = cv2.remap(source_frame, source_map_x-wx, source_map_y-wy, cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        warped_mask = cv2.remap(source_mask, source_map_x-wx, source_map_y-wy, cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        opacity = 1-ease(.65, .95, p)
        result = output.copy()
        result[wy:wy+wh, wx:wx+ww] = _mix_under(output[wy:wy+wh, wx:wx+ww], warped, warped_mask*opacity)
        return result

    def render(self, frame: np.ndarray, clean: np.ndarray, mask: np.ndarray, progress: float) -> np.ndarray:
        p = float(np.clip(progress, 0., 1.))
        if p <= 0.:
            return frame.copy()
        if p >= 1.:
            return clean.copy()
        output = self._portal_background(clean, p)
        return self._bend_wearer(output, frame, mask, p)
