"""One Doctor Strange effect: summon, wear, then portal OR directional escape."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import math

import cv2
import numpy as np

try:
    from .mystic_effect import VoidPortal, _subject_bounds, _mix_under, _mix_region, _translate_and_scale, ease
    from .body_pose import BodyPose, silhouette_shoulders
    from .cloak_fit import BodyProfile, measure_body
    from .cloak_mesh import get_renderer
except ImportError:
    from mystic_effect import VoidPortal, _subject_bounds, _mix_under, _mix_region, _translate_and_scale, ease
    from body_pose import BodyPose, silhouette_shoulders
    from cloak_fit import BodyProfile, measure_body
    from cloak_mesh import get_renderer


MODEL_ASSET = Path(__file__).resolve().parent/"assets"/"mystic-models.npz"
OUTER_ASSET = MODEL_ASSET.with_name("mystic-cloak-outer.npz")
SUMMON_SECONDS = .95
DRAWING_GRACE = 2.2


@lru_cache(maxsize=1)
def model_assets():
    if not MODEL_ASSET.is_file():
        raise RuntimeError(f"Thiếu dữ liệu áo choàng / portal: {MODEL_ASSET.name}")
    with np.load(MODEL_ASSET, allow_pickle=False) as data:
        return data["cloak"].copy(), data["portal"].copy()


@lru_cache(maxsize=1)
def outer_cloak():
    if not OUTER_ASSET.is_file():
        raise RuntimeError(f"Thiếu lớp vải áo choàng: {OUTER_ASSET.name}")
    with np.load(OUTER_ASSET, allow_pickle=False) as data:
        return data["cloak"].copy()


def _place(frame, sprite, center, size, alpha=1., protect=None, additive=False):
    """Clip before resizing/compositing; all animation work stays in this patch."""
    width, height = max(2, round(size[0])), max(2, round(size[1]))
    left, top = round(center[0]-width*.5), round(center[1]-height*.5)
    x0, y0 = max(0, left), max(0, top)
    x1, y1 = min(frame.shape[1], left+width), min(frame.shape[0], top+height)
    if x1 <= x0 or y1 <= y0:
        return frame
    scaled = cv2.resize(sprite, (width, height), interpolation=cv2.INTER_LINEAR)
    patch = scaled[y0-top:y1-top, x0-left:x1-left]
    base = frame[y0:y1, x0:x1]
    opacity = np.full(base.shape[:2], alpha, np.float32)
    if protect is not None:
        opacity *= 1-np.clip(protect[y0:y1, x0:x1], 0, 1)
    if additive:
        frame[y0:y1, x0:x1] = np.clip(base.astype(np.float32)+patch[:, :, :3]*opacity[:, :, None], 0, 255).astype(np.uint8)
    else:
        if patch.shape[2] == 4:
            opacity *= patch[:, :, 3]/255.
        frame[y0:y1, x0:x1] = _mix_under(base, patch[:, :, :3], opacity)
    return frame


def fitted_cloth(sprite, left, right, profile, shape):
    """Warp neck, shoulder seam and hem independently in the shoulder plane."""
    sh, sw = sprite.shape[:2]
    span = max(20., float(np.linalg.norm(right-left)))
    ex = (right-left)/span
    ey = np.float32([-ex[1], ex[0]])
    midpoint = (left+right)*.5
    neck_y = -profile.neck_rise*span
    neck_width = profile.neck_width*span
    target_y = np.float32([neck_y-neck_width*.85, neck_y, -profile.shoulder_lift*span, profile.length*span])
    source_y = np.float32([0., sh*.105, sh*.18, sh])
    neck_scale = neck_width/(sw*.15)
    scales = np.float32([neck_scale, neck_scale, span/(sw*.38),
                         span*max(1.25, profile.torso_width*1.15)/(sw*.60)])
    centers = np.float32([profile.neck_offset*span, profile.neck_offset*span, 0., 0.])
    # Work only inside the visible surface bounds, not an offscreen full cape.
    corners = np.float32([midpoint+ex*(centers[i]+side*sw*.5*scales[i])+ey*target_y[i]
                          for i in range(4) for side in (-1, 1)])
    x0, y0 = np.maximum(0, np.floor(corners.min(axis=0)).astype(int))
    x1, y1 = np.minimum([shape[1], shape[0]], np.ceil(corners.max(axis=0)).astype(int))
    if x1 <= x0 or y1 <= y0:
        return None
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xx-midpoint[0], yy-midpoint[1]
    along, depth = dx*ex[0]+dy*ex[1], dx*ey[0]+dy*ey[1]
    mapped_y = np.interp(depth, target_y, source_y).astype(np.float32)
    scale = np.interp(depth, target_y, scales).astype(np.float32)
    center = np.interp(depth, target_y, centers).astype(np.float32)
    mapped_x = (sw*.5+(along-center)/scale).astype(np.float32)
    mapped_y[(depth < target_y[0]) | (depth >= target_y[-1])] = -1.
    patch = cv2.remap(sprite, mapped_x, mapped_y, cv2.INTER_LINEAR,
                      borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return patch, (x0, y0, x1, y1), mapped_x/sw, mapped_y/sh, depth >= neck_y


class DoctorStrange:
    def __init__(self, mask, body_profile=None, wear_cloak=True):
        self.height, self.width = mask.shape
        self.box = _subject_bounds(mask)
        self.wear_cloak = bool(wear_cloak)
        self.stage = "summoning" if self.wear_cloak else "ready"
        self.stage_at = 0.
        self.direction = 1
        self.portal = None
        self.trace = None
        self.trace_at = 0.
        self.done = False
        self.shoulder_x = None
        self.body_pose = None
        self.last_body_pose = None
        self.body_profile = body_profile
        self.face_box = None
        self.hand_mask = None
        self.mesh_error = None
        try:
            self.mesh = get_renderer()
            self.renderer_backend = "3D GPU · " + self.mesh.backend
        except Exception as error:
            self.mesh = None
            self.mesh_error = str(error)
            self.renderer_backend = "2D CPU dự phòng"
        self.fit = None
        self._cloth_y, self._cloth_x = np.mgrid[:384, :320].astype(np.float32)
        model_assets()  # Decode once while preparing; cached across sessions.
        outer_cloak()

    def gesture(self, event, elapsed):
        """Return a sound cue only for a new transition, never on held input."""
        if self.stage not in ("ready", "cloaked", "drawing") or event is None:
            return None
        if event.kind in ("drawing", "circle"):
            self.trace, self.trace_at = event, elapsed
            self.stage = "drawing"
            if event.kind == "circle":
                self.stage, self.stage_at = "portal", elapsed
                return "portal"
        elif event.kind == "flick" and self.stage == "cloaked" and self.wear_cloak:
            self.stage, self.stage_at = "escaping", elapsed
            self.direction = event.direction
            return "pull"
        return None

    def open_portal(self, mask, elapsed):
        """Manual button follows the same sequence as clap then circle."""
        if self.stage in ("ready", "cloaked", "drawing"):
            self.stage, self.stage_at = "portal", elapsed
            self._make_portal(mask)
            return "portal"
        return None

    def _make_portal(self, mask):
        self.portal = VoidPortal.from_mask(mask)
        if self.trace is not None and self.trace.center is not None:
            x, y = self.trace.center
            radius = float(np.clip(max(self.trace.radius*self.width*1.35, self.box[3]*.45),
                                   min(self.width, self.height)*.20, self.height*.44))
            self.portal.radius = radius
            self.portal.center = (float(np.clip(x*self.width, radius*.9, self.width-radius*.9)),
                                  float(np.clip(y*self.height, radius*1.09, self.height-radius*1.09)))
            self.portal._prepare_regions()

    def _cloak(self, frame, mask, elapsed, arrival=1., direction=0, protect_body=True):
        if self.mesh is None:
            return self._sprite_cloak(frame, mask, elapsed, arrival, direction, protect_body)
        measured = self.body_pose or self.last_body_pose or silhouette_shoulders(mask)
        if isinstance(self.body_pose, BodyPose):
            self.last_body_pose = self.body_pose
        desired = np.float32([measured.left, measured.right])
        self.fit = desired if self.fit is None else self.fit*.30+desired*.70
        left, right = self.fit.copy()
        span = max(20., float(np.linalg.norm(right-left)))
        offset = np.float32([-(1-arrival)**2*self.width*1.3,
                             -math.sin((1-arrival)*math.pi)*span*.42])
        left += offset
        right += offset
        profile = self.body_profile or measure_body(measured, mask) or BodyProfile()
        owner = mask.copy() if protect_body else np.zeros_like(mask)
        if protect_body:
            border = max(2, round(self.height*.035))
            owner[-border:] = np.maximum(owner[-border:], np.max(owner[-border:], axis=0))
        rgba = self.mesh.render(owner, left, right, profile, elapsed, direction,
                                hand_mask=self.hand_mask, face_box=self.face_box or
                                (0., -float(self.height), float(self.width), float(measured.neck_y)))
        cv2.copyTo(rgba[:, :, :3], rgba[:, :, 3], frame)
        return frame

    def _sprite_cloak(self, frame, mask, elapsed, arrival=1., direction=0, protect_body=True):
        measured = self.body_pose or self.last_body_pose or silhouette_shoulders(mask)
        if isinstance(self.body_pose, BodyPose):
            self.last_body_pose = self.body_pose
        desired = np.float32([measured.left, measured.right])
        self.fit = desired if self.fit is None else self.fit*.30+desired*.70
        left, right = self.fit.copy()
        span = max(20., float(np.linalg.norm(right-left)))
        # Joint spacing sets the actual model scale. Hips/feet may be outside
        # the camera: the visible bounding-box height is never used as body height.
        arrival_offset = np.float32([-(1-arrival)**2*self.width*1.3,
                                    -math.sin((1-arrival)*math.pi)*span*.42])
        left += arrival_offset
        right += arrival_offset
        source = outer_cloak()[0 if direction < 0 else 2 if direction > 0 else 1]
        # Animate the actual baked fabric, with displacement increasing toward
        # its hem. The high collar stays attached instead of wobbling like paper.
        sh, sw = source.shape[:2]
        yy, xx = self._cloth_y, self._cloth_x
        hem = np.clip((yy/sh-.18)/.82, 0, 1)**1.6
        wave = np.sin(yy/sh*8-elapsed*5.8)*hem*(3.+abs(direction)*8.)
        billowing = cv2.remap(source, xx+wave-direction*hem*sw*.13, yy,
                             cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        profile = self.body_profile or measure_body(measured, mask) or BodyProfile()
        fitted = fitted_cloth(billowing, left, right, profile, frame.shape)
        if fitted is None:
            return frame
        patch, (x0, y0, x1, y1), u, v, below_neck = fitted
        body_occlusion = None
        if protect_body:
            body_occlusion = mask.copy()
            # A seated torso continues beyond the camera edge; segmentation
            # often fades in the last few rows. Do not expose the cape through
            # that artificial bottom seam as a horizontal band across the shirt.
            border = max(2, round(self.height*.035))
            continuation = (np.max(mask[-border:], axis=0) > .65).astype(np.float32)
            body_occlusion[-border:] = np.maximum(body_occlusion[-border:], continuation)
        opacity = patch[:, :, 3].astype(np.float32)/255.
        visible = 1-np.clip(body_occlusion[y0:y1, x0:x1], 0, 1) if body_occlusion is not None else 1.
        if protect_body and arrival > .87:
            opening = .075+.13*np.clip((v-.13)/.39, 0, 1)
            # Subpixel edge coverage keeps the open front smooth at body scale.
            front = np.clip((np.abs(u-.5)-opening)*sw*.65, 0, 1)
            front *= (v < .70)&(v > .105)&below_neck
            if self.body_profile is None:
                front *= np.arange(y0, y1)[:, None] >= measured.neck_y
            visible = np.maximum(visible, front)
        opacity *= visible
        frame[y0:y1, x0:x1] = _mix_under(frame[y0:y1, x0:x1], patch[:, :, :3], opacity)
        return frame

    def _ring(self, base, elapsed, opening, sweep=1.):
        portal = self.portal
        x, y = portal.center
        radius = portal.radius
        px, py, pw, ph = portal.work_region
        # Beyond the aperture is a lensing accretion disk and a black event
        # horizon. Its center remains dark; only the surrounding dust rotates.
        distance = portal._portal_distance/max(.025, opening)
        angle = portal._portal_angle
        interior = np.clip((.95-distance)/.08, 0., 1.)*opening
        if sweep < 1.:
            interior *= 0.  # A tracing hand reveals sparks before opening space.
        disk = np.exp(-((distance-.47)/.095)**2)
        dust = (.5+.5*np.sin(angle*5-distance*25+elapsed*3.7))
        horizon = np.clip((distance-.27)/.10, 0., 1.)
        void = np.zeros((ph, pw, 3), np.float32)
        void[:, :, 0] = (4+disk*37+dust*8)*horizon
        void[:, :, 1] = (2+disk*94+dust*4)*horizon
        void[:, :, 2] = (8+disk*165+dust*12)*horizon
        patch = base[py:py+ph, px:px+pw]
        base[py:py+ph, px:px+pw] = _mix_under(patch, void.astype(np.uint8), interior)
        frames = model_assets()[1]
        # First 36 GLB frames draw the ring; the later frames sustain its sparks.
        index = min(35, round(sweep*35)) if sweep < 1 else 36+int(elapsed*24) % (len(frames)-36)
        sprite = frames[index]
        # The ring occupies ~62% of each texture's width/height; leave room for
        # its tangential spray, then add only emitted light to the live room.
        _place(base, sprite, (x, y), (radius*.62*3.15*opening, radius*3.15*opening), additive=True)
        return base

    def preview(self, frame, mask, elapsed, body_pose=None):
        """Keep decorative AR visible while waiting for a safe removal matte."""
        self.body_pose = body_pose if isinstance(body_pose, BodyPose) else None
        if self.stage in ("ready", "summoning", "cloaked", "drawing"):
            return self.render(frame, frame, mask, elapsed, body_pose=self.body_pose)
        output = frame.copy()
        if self.stage == "portal" and self.portal is not None:
            output = self._ring(output, elapsed, 1.)
            output = _mix_under(output, frame, mask)
        return self._cloak(output, mask, elapsed) if self.wear_cloak else output

    def render(self, frame, clean, mask, elapsed, portal_seconds=2.65, cloak_seconds=2.25, body_pose=None):
        self.body_pose = body_pose if isinstance(body_pose, BodyPose) else None
        if self.done:
            return clean.copy()
        elapsed = max(0., elapsed)
        if self.stage == "summoning" and elapsed >= SUMMON_SECONDS:
            self.stage, self.stage_at = "cloaked", elapsed
        if self.stage in ("ready", "summoning", "cloaked", "drawing"):
            current = np.array(_subject_bounds(mask))
            self.box = tuple(np.asarray(self.box)*.78+current*.22)
            if self.stage == "drawing" and elapsed-self.trace_at > DRAWING_GRACE:
                self.stage, self.trace = ("cloaked" if self.wear_cloak else "ready"), None
                self.portal = None
            output = frame.copy()
            if self.stage == "drawing":
                self._make_portal(mask)
                output = self._ring(output, elapsed, .98, self.trace.progress)
                # Keep the live wearer in front of a ring being drawn behind them.
                output = _mix_under(output, frame, mask)
            arrival = ease(0., SUMMON_SECONDS, elapsed)
            return self._cloak(output, mask, elapsed, arrival) if self.wear_cloak else output
        if self.stage == "portal":
            if self.portal is None:
                self._make_portal(mask)
            p = float(np.clip((elapsed-self.stage_at)/portal_seconds, 0, 1))
            if p >= 1:
                self.done, self.stage = True, "vanished"
                return clean.copy()
            # Cape and wearer share the same nonlinear suction map, so the cape
            # never detaches while the portal bends and compresses the silhouette.
            dressed = self._cloak(frame.copy(), mask, elapsed) if self.wear_cloak else frame
            combined = mask
            if self.wear_cloak:
                cloak_mask = np.any(dressed != frame, axis=2).astype(np.float32)
                combined = np.maximum(mask, cloak_mask)
            opening = ease(0, .18, p)*(1-ease(.84, 1., p))
            output = self._ring(clean.copy(), elapsed, opening)
            if self.mesh is not None:
                return self.mesh.bend(output,dressed,combined,self.portal,p)
            return self.portal._bend_wearer(output, dressed, combined, p)
        # A flick is the alternative departure, available only before a circle.
        p = float(np.clip((elapsed-self.stage_at)/cloak_seconds, 0, 1))
        if p >= 1:
            self.done, self.stage = True, "vanished"
            return clean.copy()
        dressed = self._cloak(frame.copy(), mask, elapsed, direction=self.direction)
        combined = np.maximum(mask, np.any(dressed != frame, axis=2).astype(np.float32))
        x, y, w, h = self.box
        center = (x+w*.5, y+h*.5)
        pull = ease(.08, .88, p)**2
        destination = (center[0]+self.direction*(self.width+w)*pull, center[1]-h*.12*pull)
        moved, alpha = _translate_and_scale(dressed, combined, center, destination, 1-.09*pull, -self.direction*9*pull)
        bounds = cv2.boundingRect((alpha > .001).astype(np.uint8))
        return _mix_region(clean, moved, alpha, bounds)
