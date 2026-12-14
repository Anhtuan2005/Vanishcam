"""Motion compensation between asynchronous instance-model results and live frames."""
import cv2
import numpy as np

try:
    from .person_instances import PersonInstance
except ImportError:
    from person_instances import PersonInstance


class MaskProjector:
    def __init__(self):
        self.model_id = None
        self.previous_gray = None
        self.people = []
        self.grid = None
        self.reliable = True

    @staticmethod
    def gray(frame):
        return cv2.cvtColor(cv2.resize(frame, (240, 135)), cv2.COLOR_BGR2GRAY)

    def project(self, result, frame):
        current = self.gray(frame)
        if result.frame_id != self.model_id:
            source = self.gray(result.frame)
            people = result.people
            self.model_id = result.frame_id
            self.reliable = True
        else:
            source, people = self.previous_gray, self.people
        reliable = self.reliable
        if source is not None and people and not np.array_equal(source, current):
            flow = cv2.calcOpticalFlowFarneback(current, source, None, .5, 2, 15, 2, 5, 1.1, 0)
            h, w = frame.shape[:2]
            if self.grid is None or self.grid[0].shape != (h, w):
                yy, xx = np.mgrid[:h, :w].astype(np.float32)
                self.grid = xx, yy
            full = cv2.resize(flow, (w, h))
            map_x = self.grid[0] + full[:, :, 0]*(w/240)
            map_y = self.grid[1] + full[:, :, 1]*(h/135)
            projected = []
            union = np.zeros((135, 240), np.uint8)
            for person in people:
                mask = cv2.remap(person.mask, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
                x, y, bw, bh = cv2.boundingRect((mask > .35).astype(np.uint8))
                if bw*bh >= 32:
                    projected.append(PersonInstance(mask, (x, y, x+bw, y+bh), person.score))
                    union |= cv2.resize((mask > .5).astype(np.uint8), (240, 135), interpolation=cv2.INTER_NEAREST)
            yy, xx = np.mgrid[:135, :240].astype(np.float32)
            aligned = cv2.remap(source, xx+flow[:, :, 0], yy+flow[:, :, 1], cv2.INTER_LINEAR)
            if union.any():
                reliable = reliable and float(cv2.absdiff(current, aligned)[union > 0].mean()) < 25
            people = projected
        self.previous_gray, self.people = current, people
        self.reliable = reliable
        return people, reliable
