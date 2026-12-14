"""Bounded Naruto hand inference over owner-isolated images, off the video thread."""
import threading

try:
    from .gestures import reset_recognizer
except ImportError:
    from gestures import reset_recognizer


class AsyncNarutoRecognizer:
    def __init__(self, native):
        self.native = native
        self.native.ownership_required = True
        self.tolerance = 1.0
        self.last_hand_count = 0
        self.condition = threading.Condition()
        self.generation = 0
        self.pending = self.event = None
        self.completed_ms = -1
        self.error = None
        self.stopping = False
        self.thread = threading.Thread(target=self._run, name="VanishCam-naruto-hands", daemon=True)
        self.thread.start()

    def reset(self):
        with self.condition:
            self.generation += 1
            self.pending = self.event = None
            self.completed_ms = -1
            self.last_hand_count = 0

    def recognize_joined_hands(self, image, timestamp_ms):
        with self.condition:
            if self.error is not None:
                raise RuntimeError("Naruto hand inference: " + self.error)
            if self.stopping:
                return False
            event, self.event = self.event, None
            self.pending = (self.generation, image, timestamp_ms, self.tolerance)
            self.condition.notify()
            return (event is not None and event[0] == self.generation
                    and 0 <= timestamp_ms-event[1] <= 250)

    def _run(self):
        generation = 0
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.stopping or self.pending is not None)
                    if self.stopping:
                        return
                    job, self.pending = self.pending, None
                current, image, stamp, tolerance = job
                if current != generation:
                    reset_recognizer(self.native)
                    generation = current
                self.native.tolerance = tolerance
                matched = self.native.recognize_joined_hands(image, stamp)
                with self.condition:
                    if current != self.generation:
                        continue
                    self.completed_ms = stamp
                    self.last_hand_count = self.native.last_hand_count
                    if matched:
                        self.event = (current, stamp)
                    self.condition.notify_all()
        except Exception as error:
            with self.condition:
                self.error = str(error)
                self.condition.notify_all()

    def close(self):
        with self.condition:
            self.stopping = True
            self.pending = self.event = None
            self.condition.notify_all()
        self.thread.join(timeout=5.)
        if self.thread.is_alive():
            raise RuntimeError("Naruto hand worker did not finish")
        self.native.close()
