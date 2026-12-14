"""Render a repeatable, camera-free visual check of all Doctor Strange branches."""
from pathlib import Path
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from local_app.mystic_gesture import MagicGesture
from local_app.mystic_sequence import DoctorStrange


def mannequin():
    clean = np.full((540, 960, 3), (62, 68, 75), np.uint8)
    cv2.rectangle(clean, (0, 410), (960, 540), (42, 48, 56), -1)
    cv2.rectangle(clean, (60, 85), (270, 340), (90, 99, 104), -1)
    cv2.rectangle(clean, (72, 97), (258, 328), (72, 78, 83), -1)
    cv2.line(clean, (165, 97), (165, 328), (48, 55, 60), 7)
    cv2.rectangle(clean, (790, 265), (935, 410), (43, 56, 65), -1)
    frame, mask = clean.copy(), np.zeros(clean.shape[:2], np.float32)
    def ellipse(center, axes, color):
        cv2.ellipse(frame, center, axes, 0, 0, 360, color, -1, cv2.LINE_AA)
        cv2.ellipse(mask, center, axes, 0, 0, 360, 1., -1, cv2.LINE_AA)
    def poly(points, color):
        cv2.fillPoly(frame, [np.int32(points)], color, cv2.LINE_AA)
        cv2.fillPoly(mask, [np.int32(points)], 1., cv2.LINE_AA)
    poly(((330, 301), (360, 301), (358, 477), (326, 477)), (45, 43, 40))
    poly(((366, 301), (398, 301), (408, 477), (375, 477)), (50, 47, 44))
    poly(((325, 180), (395, 180), (410, 330), (318, 330)), (112, 81, 57))
    poly(((326, 184), (311, 192), (287, 309), (305, 315), (342, 213)), (118, 85, 60))
    poly(((391, 185), (411, 194), (449, 286), (431, 297), (380, 210)), (118, 85, 60))
    ellipse((295, 314), (12, 16), (129, 166, 194))
    ellipse((442, 292), (13, 15), (129, 166, 194))
    ellipse((360, 166), (16, 30), (122, 159, 184))
    ellipse((360, 133), (31, 43), (145, 181, 207))
    cv2.ellipse(frame, (360, 111), (31, 23), 0, 180, 360, (31, 33, 40), -1, cv2.LINE_AA)
    cv2.line(frame, (345, 135), (351, 135), (50, 60, 65), 2)
    cv2.line(frame, (369, 135), (375, 135), (50, 60, 65), 2)
    cv2.line(frame, (352, 158), (369, 158), (90, 110, 140), 2)
    return frame, clean, mask


def render(output):
    cv2.setNumThreads(2)
    output.mkdir(parents=True, exist_ok=True)
    frame, clean, mask = mannequin()
    writer = cv2.VideoWriter(str(output/"mystic-preview-silent.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24, (960, 540))
    samples, timings = [], []
    for branch in ("portal", "left", "right"):
        effect = DoctorStrange(mask)
        snapshots = (0.4, 1.2, 1.9, 2.9, 3.5, 5.2) if branch == "portal" else (1.2, 2.5, 3.2)
        captured = set()
        for index in range(132):
            t = index/24.
            if branch == "portal" and 1.4 < t < 2.35:
                effect.gesture(MagicGesture("drawing", (t-1.4)/.95, center=(.65, .5), radius=.105), t)
            if index == 57:
                event = (MagicGesture("circle", 1., center=(.65, .5), radius=.105) if branch == "portal" else
                         MagicGesture("flick", direction=-1 if branch == "left" else 1))
                effect.gesture(event, t)
            start = time.perf_counter()
            image = effect.render(frame, clean, mask, t)
            timings.append((time.perf_counter()-start)*1000)
            heading = {"portal": "CLAP > CLOAK > CIRCLE > BLACK HOLE", "left": "CLAP > CLOAK > FLICK LEFT",
                       "right": "CLAP > CLOAK > FLICK RIGHT"}[branch]
            cv2.putText(image, heading, (30, 35), cv2.FONT_HERSHEY_SIMPLEX, .75, (210, 221, 229), 1, cv2.LINE_AA)
            writer.write(image)
            for shot in snapshots:
                if shot not in captured and t >= shot:
                    captured.add(shot)
                    if branch == "portal":
                        samples.append(cv2.resize(image, (480, 270)))
                    if branch in ("left", "right") and shot == 2.5:
                        cv2.imwrite(str(output/f"mystic-{branch}.jpg"), image)
        if branch == "portal":
            cv2.imwrite(str(output/"mystic-storyboard.jpg"), np.vstack((np.hstack(samples[:3]), np.hstack(samples[3:6]))))
    writer.release()
    print(f"960x540 rendering, median {np.median(timings):.1f} ms, p95 {np.percentile(timings, 95):.1f} ms")


if __name__ == "__main__":
    render(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]/".diagnostics"/"mystic")
