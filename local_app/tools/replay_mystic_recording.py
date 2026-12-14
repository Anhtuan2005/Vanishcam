"""Local-only replay of the supplied screen recording, without opening a camera.

Diagnostic artifacts contain user footage and stay under .diagnostics, outside
the distributable app. Only aggregate observations are printed.
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

import cv2
import mediapipe as mp
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from local_app.person_instances import InstanceSegmenter
from local_app.vanish_cam import create_tasks
from local_app.gestures import target_image, filter_owned_result
from local_app.gestures import target_context_image
from local_app.mystic_gesture import MysticMotion
from local_app.mystic_sequence import DoctorStrange
from local_app.background import build_background
from local_app.matte import replace_region
from local_app.pipeline import Pipeline
from local_app.session_identity import SessionIdentity, FaceEncoder
from local_app.settings import Settings


def replay(source, output, step=.1):
    cv2.setNumThreads(2)
    output.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(source))
    fps = cap.get(cv2.CAP_PROP_FPS)
    segmenter, recognizer = create_tasks("mystic")
    instance = InstanceSegmenter()
    motions = {name: MysticMotion() for name in ("raw", "isolated")}
    observations = []
    next_at = 0.
    frame_index = 0
    try:
        while True:
            ok, screen = cap.read()
            if not ok:
                break
            at = frame_index/fps
            frame_index += 1
            if at+.001 < next_at:
                continue
            next_at += step
            frame = cv2.resize(screen[146:884, 604:1916], (960, 540))
            people = instance.detect(frame)
            target = max(people, key=lambda p: np.count_nonzero(p.mask > .5)) if people else None
            others = [p for p in people if p is not target]
            rgb = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            raw = recognizer.primary.detect_for_video(rgb, round(at*1000)+1)
            row = {"at": at, "people": len(people), "raw": [], "isolated": []}
            for hand in raw.hand_landmarks:
                row["raw"].append([[p.x, p.y] for p in hand])
            if target is not None:
                image, rect = target_image(frame, target, others, with_rect=True)
                result = recognizer.alternate.detect(image)
                owned = filter_owned_result(image, result)
                x1, y1, x2, y2 = rect
                for hand in owned.hand_landmarks:
                    row["isolated"].append([[(x1+p.x*(x2-x1))/960, (y1+p.y*(y2-y1))/540] for p in hand])
                row["box"] = target.box
                if len(observations) in (0, 11, 34, 73, 120):
                    cv2.imwrite(str(output/f"camera-{at:.1f}.jpg"), frame)
                    cv2.imwrite(str(output/f"isolated-{at:.1f}.jpg"), cv2.cvtColor(image.numpy_view(), cv2.COLOR_RGB2BGR))
                    np.savez_compressed(output/f"mask-{at:.1f}.npz", mask=target.mask)
            for name, motion in motions.items():
                event = motion.update(row[name], at+.001, "ready", frame.shape)
                row[name+"_event"] = event.kind if event else None
            observations.append(row)
        (output/"observations-before.json").write_text(json.dumps(observations), encoding="utf-8")
        for name in motions:
            print(name, "frames with hands", sum(bool(r[name]) for r in observations), "/", len(observations),
                  "two hands", sum(len(r[name]) == 2 for r in observations),
                  "clap events", [round(r["at"], 2) for r in observations if r[name+"_event"]])
    finally:
        cap.release()
        recognizer.close()
        segmenter.close()
        instance.close()


def replay_fixed(source, output, step=.1):
    cv2.setNumThreads(2)
    cap = cv2.VideoCapture(str(source))
    fps = cap.get(cv2.CAP_PROP_FPS)
    segmenter, recognizer = create_tasks("mystic")
    recognizer.ownership_required = True
    instance = InstanceSegmenter()
    output.mkdir(parents=True, exist_ok=True)
    rows, next_at, index = [], 0., 0
    stage, started, effect = "ready", None, None
    plate = None
    writer = cv2.VideoWriter(str(output/"fixed-recording-silent.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                             1/step, (960, 540))
    try:
        while True:
            ok, screen = cap.read()
            if not ok:
                break
            at = index/fps
            index += 1
            if at+.001 < next_at:
                continue
            next_at += step
            frame = cv2.resize(screen[146:884, 604:1916], (960, 540))
            people = instance.detect(frame)
            owner = max(people, key=lambda p: np.count_nonzero(p.mask > .5)) if people else None
            others = [p for p in people if p is not owner]
            if owner is None:
                continue
            if plate is None:
                plate = build_background([frame], [owner.mask]).image
            image, rect = target_context_image(frame, owner, others)
            event = recognizer.recognize_mystic(image, round(at*1000)+1, rect, frame.shape, stage,
                                               owner=owner, others=others)
            row = {"at": at, "stage": stage, "hands": recognizer.last_hand_count,
                   "detected": recognizer.last_detected_count, "event": event.kind if event else None}
            row["tracks"] = [[(float(t), list(map(float, p))) for t, p in track["finger"]]
                             for track in recognizer.motion.tracks]
            if event and event.kind == "clap" and stage == "ready":
                started, effect = at, DoctorStrange(owner.mask)
            if effect is not None:
                effect.gesture(event, at-started)
                clean = replace_region(frame, plate, owner.mask)
                rendered = effect.render(frame, clean, owner.mask, at-started, body_pose=recognizer.body_pose)
                stage = effect.stage
                if stage == "portal" and not any(r["stage"] == "portal" for r in rows):
                    cv2.imwrite(str(output/"portal-triggered.jpg"), rendered)
                writer.write(rendered)
            else:
                writer.write(frame)
            if recognizer.body_pose is not None:
                pose = recognizer.body_pose
                row["shoulders"] = [pose.left, pose.right]
                if len(rows) in (0, 11, 34, 73, 120):
                    fitted = DoctorStrange(owner.mask).render(frame, frame, owner.mask, 1.1, body_pose=pose)
                    cv2.imwrite(str(output/f"fitted-{at:.1f}.jpg"), fitted)
            rows.append(row)
        (output/"observations-after.json").write_text(json.dumps(rows), encoding="utf-8")
        print("fixed frames with owned hands", sum(bool(r["hands"]) for r in rows), "/", len(rows),
              "two hands", sum(r["hands"] == 2 for r in rows),
              "clap events", [round(r["at"], 2) for r in rows if r["event"] == "clap"],
              "pose frames", sum("shoulders" in r for r in rows))
        print("drawing / circle / flick events", [(round(r["at"], 2), r["event"]) for r in rows
                                                 if r["event"] in ("drawing", "circle", "flick")])
    finally:
        writer.release()
        cap.release()
        recognizer.close()
        segmenter.close()
        instance.close()


def replay_pipeline(source, output, step=.1, mask_jitter=False, assert_complete=False):
    """Exercise actual target tracking, identity, background, gestures and render."""
    output.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(2)
    cap = cv2.VideoCapture(str(source))
    fps = cap.get(cv2.CAP_PROP_FPS)
    segmenter, recognizer = create_tasks("mystic")
    instance = InstanceSegmenter()
    identity = SessionIdentity(FaceEncoder())
    at = 0.
    observation = {}
    motion_update = recognizer.motion.update
    def observe_motion(hands, sample_at, *args, **kwargs):
        event = motion_update(hands, sample_at, *args, **kwargs)
        observation.update(at=sample_at, points=[np.asarray(h).tolist() for h in hands],
                           event=event.kind if event else None,
                           progress=event.progress if event else 0.)
        return event
    recognizer.motion.update = observe_motion
    pipeline = Pipeline(Settings(mode="mystic"), segmenter, recognizer, clock=lambda: at, identity=identity)
    next_at, index, rows, timings = 0., 0, [], []
    seen_vanish = False
    writer = cv2.VideoWriter(str(output/"pipeline-recording-silent.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                             1/step, (960, 540))
    try:
        while True:
            ok, screen = cap.read()
            if not ok:
                break
            at = index/fps
            index += 1
            if at+.001 < next_at:
                continue
            next_at += step
            frame = cv2.resize(screen[146:884, 604:1916], (960, 540))
            people = instance.detect(frame)
            if pipeline.shape is None:
                mask = np.maximum.reduce([p.mask for p in people])
                pipeline.shape = frame.shape
                pipeline.background.install(build_background([frame], [mask]))
            detection_at = at-(.34 if mask_jitter and len(rows) % 8 in (3, 4) else .04)
            tick = time.perf_counter()
            result = pipeline.process(frame, people, at, round(at*1000)+1, now=at, detection_at=detection_at)
            timings.append((time.perf_counter()-tick)*1000)
            stage = pipeline.magic.stage if pipeline.magic else None
            rows.append({"at": at, "phase": pipeline.phase, "stage": stage,
                         "body_fit_ready": pipeline.body_calibration.ready,
                         "body_fit_progress": pipeline.body_calibration.progress,
                         "tracking": pipeline.tracker.state, "identity": identity.state,
                         "hands": recognizer.last_hand_count, "background": pipeline.background_ready(),
                         "reason": pipeline.tracker.reason, "identity_reason": identity.reason,
                         "motion": dict(observation),
                         "wrists": recognizer.body_pose.wrists if recognizer.body_pose else [],
                         "shoulders": [recognizer.body_pose.left, recognizer.body_pose.right] if recognizer.body_pose else []})
            seen_vanish = seen_vanish or pipeline.phase == "vanished"
            if seen_vanish:
                rows[-1]["output_faces"] = len(identity.encoder.detect(result.image))
            writer.write(result.image)
            if len(rows) % 120 == 0:
                print(f"Replayed {at:.1f}s: stage={stage}, tracking={pipeline.tracker.state}", flush=True)
        (output/"pipeline-observations.json").write_text(json.dumps(rows), encoding="utf-8")
        transitions = [row for i, row in enumerate(rows) if i == 0 or
                       (row["stage"], row["tracking"]) != (rows[i-1]["stage"], rows[i-1]["tracking"])]
        print("Pipeline state changes:", [(r["at"], r["stage"], r["tracking"]) for r in transitions])
        ready_at = next((r["at"] for r in rows if r["body_fit_ready"]), None)
        print("Body measurement completed at:", ready_at, "profile:", pipeline.body_calibration.profile)
        print("Pipeline processing ms, median/p95:", np.percentile(timings, (50, 95)).round(1).tolist())
        leaks = [round(r["at"], 2) for r in rows if r.get("output_faces", 0)]
        print("Detected faces after disappearance:", leaks)
        if assert_complete:
            summon_at = next((r["at"] for r in rows if r["stage"] == "summoning"), None)
            if ready_at is None or summon_at is None or ready_at > summon_at:
                raise RuntimeError("Cloak was summoned without prior body measurement")
            if not seen_vanish or not any(r["stage"] == "portal" for r in rows):
                raise RuntimeError("Replay did not automatically complete the cloak/portal sequence")
            if leaks:
                raise RuntimeError(f"Owner reappeared after disappearance at {leaks}")
            print("PASS: automatic summon, complete circle, suction and persistent disappearance; no buttons")
    finally:
        writer.release()
        cap.release()
        identity.close()
        recognizer.close()
        segmenter.close()
        instance.close()


def cache_landmarks(source, output, step=1/15):
    """Cache native observations once for quick, deterministic temporal replays."""
    cv2.setNumThreads(2)
    output.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(source))
    fps = cap.get(cv2.CAP_PROP_FPS)
    segmenter, recognizer = create_tasks("mystic")
    rows, index, next_at = [], 0, 0.
    current = {}
    original = recognizer.motion.update
    def observe(hands, now, *args, **kwargs):
        current["hands"] = [np.asarray(hand).tolist() for hand in hands]
        return original(hands, now, *args, **kwargs)
    recognizer.motion.update = observe
    try:
        while True:
            ok, screen = cap.read()
            if not ok:
                break
            at = index/fps
            index += 1
            if at+.001 < next_at:
                continue
            next_at += step
            frame = cv2.resize(screen[146:884, 604:1916], (960, 540))
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            recognizer.recognize_mystic(image, round(at*1000)+1, (0, 0, 960, 540), frame.shape, "ready")
            rows.append({"at": at, "hands": current.get("hands", []),
                         "pose": asdict(recognizer.body_pose) if recognizer.body_pose else None,
                         "pose_at": recognizer.pose_tracker.last_good})
        (output/"native-landmarks.json").write_text(json.dumps(rows), encoding="utf-8")
        print("Cached native frames:", len(rows))
    finally:
        cap.release()
        recognizer.close()
        segmenter.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--after", action="store_true")
    parser.add_argument("--pipeline", action="store_true")
    parser.add_argument("--cache-landmarks", action="store_true")
    parser.add_argument("--step", type=float, default=.1)
    parser.add_argument("--jitter-masks", action="store_true")
    parser.add_argument("--assert-complete", action="store_true")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[2]/".diagnostics"/"mystic-fix")
    args = parser.parse_args()
    if args.pipeline:
        replay_pipeline(args.source, args.output, args.step, args.jitter_masks, args.assert_complete)
    else:
        (cache_landmarks if args.cache_landmarks else replay_fixed if args.after else replay)(args.source, args.output)
