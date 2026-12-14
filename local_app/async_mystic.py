"""Bounded native hand/pose inference; rendering never waits for its worker."""
from collections import deque
from types import SimpleNamespace
import threading
import numpy as np


class AsyncMysticRecognizer:
    def __init__(self,native):
        self.native = native
        self.native.ownership_required = True
        self.condition = threading.Condition()
        self.stopping = False
        self.generation = 0
        self.pending = None
        self.latest = None
        self.events = deque(maxlen=8)
        self.error = None
        self._clear()
        self.thread = threading.Thread(target=self._run,name='VanishCam-hand-pose',daemon=True)
        self.thread.start()

    def _clear(self):
        self.body_pose = None
        self.pose_tracker = SimpleNamespace(last_good=-float('inf'))
        self.owned_hands = []
        self.owned_hands_ms = -1
        self.last_hand_count = self.last_detected_count = 0
        self.face_occluded = False
        self.face_contact_ms = -float('inf')
        self.last_hint = 'Đưa hai bàn tay rõ trong hình rồi đập tay để gọi áo choàng.'

    def reset(self):
        with self.condition:
            self.generation += 1
            self.pending = self.latest = None
            self.events.clear()
            self._clear()

    def recognize_mystic(self,image,timestamp_ms,rect,frame_shape,stage,**kwargs):
        with self.condition:
            if self.error is not None:
                raise RuntimeError('Hand/pose inference: '+self.error)
            latest = self.latest
            if latest is not None and 0 <= timestamp_ms-latest['at'] <= 250:
                for key,value in latest['values'].items():
                    setattr(self,key,value)
            elif latest is not None:
                self._clear()
                self.last_hint = 'AI đang cập nhật tay và vai. Giữ động tác rõ trong hình.'
            # A previously owned hand reaches the face before the slower model
            # returns its contact frame. Its padded silhouette permits the
            # existing bounded owner-occlusion grace through that small delay.
            if self.owned_hands and len(frame_shape) >= 2 and 0 <= timestamp_ms-self.owned_hands_ms <= 180:
                h,w=frame_shape[:2]
                for hand in self.owned_hands:
                    points=np.asarray(hand)*np.float32([w,h])
                    low=points.min(axis=0)-min(w,h)*.07
                    high=points.max(axis=0)+min(w,h)*.07
                    for x1,y1,x2,y2 in kwargs.get('face_boxes',()):
                        overlap=max(0,min(high[0],x2)-max(low[0],x1))*max(0,min(high[1],y2)-max(low[1],y1))
                        if overlap/max(1.,(x2-x1)*(y2-y1)) > .02:
                            self.face_contact_ms=timestamp_ms
            self.face_occluded = self.face_occluded or timestamp_ms-self.face_contact_ms <= 350
            self.pending = (self.generation,image,timestamp_ms,rect,frame_shape,stage,kwargs)
            self.condition.notify()
            while self.events:
                generation,stamp,event = self.events.popleft()
                if generation == self.generation and 0 <= timestamp_ms-stamp <= 300:
                    return event
        return None

    def _run(self):
        generation = 0
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda:self.stopping or self.pending is not None)
                    if self.stopping:return
                    job,self.pending = self.pending,None
                current,image,stamp,rect,shape,stage,kwargs = job
                if current != generation:
                    self.native.reset()
                    generation = current
                event = self.native.recognize_mystic(image,stamp,rect,shape,stage,**kwargs)
                tracker = getattr(self.native,'pose_tracker',None)
                values = {key:getattr(self.native,key) for key in
                    ('body_pose','owned_hands','owned_hands_ms','last_hand_count',
                     'last_detected_count','face_occluded','last_hint')}
                values['pose_tracker'] = SimpleNamespace(last_good=getattr(tracker,'last_good',-float('inf')))
                with self.condition:
                    if current != self.generation:continue
                    self.latest = {'at':stamp,'values':values}
                    if event is not None:self.events.append((current,stamp,event))
        except Exception as error:
            with self.condition:self.error = str(error)

    def close(self):
        with self.condition:
            self.stopping = True
            self.condition.notify_all()
        self.thread.join(timeout=5.)
        if self.thread.is_alive():
            raise RuntimeError('Hand/pose worker did not finish')
        self.native.close()
