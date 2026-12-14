"""Paced recording input through the actual desktop worker, without camera/audio/output devices."""
import argparse
from pathlib import Path
import sys
import time
from unittest.mock import Mock,patch
import json

import cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from local_app.desktop_worker import DesktopWorker
from local_app.settings import Settings
from local_app.session_identity import IdentityMemory,FaceEncoder
from local_app.pipeline import Pipeline
from local_app.person_instances import InstanceSegmenter
from local_app.background import build_background


class RecordingCamera:
    backend = 'Recorded camera at source frame rate'
    def __init__(self,path):
        self.cap = cv2.VideoCapture(str(path))
        self.interval = 1/self.cap.get(cv2.CAP_PROP_FPS)
        self.deadline = time.perf_counter()
        self.captured_at = 0.
        self.closed = False

    def read(self):
        if self.closed:return False,None
        time.sleep(max(0,self.deadline-time.perf_counter()))
        self.deadline += self.interval
        ok,screen = self.cap.read()
        if not ok:return False,None
        frame = cv2.resize(screen[146:884,604:1916],(960,540))
        self.captured_at = time.perf_counter()
        return True,frame

    def release(self):
        self.closed = True
        self.cap.release()

    def interrupt(self):
        self.closed = True


def benchmark(source,seconds,output,assert_complete=False,assert_bare=False):
    output.mkdir(parents=True,exist_ok=True)
    # The reported bug is an already-prepared, worn-cloak state. Prepare the
    # background before playback so setup does not consume the recorded claps.
    cap=cv2.VideoCapture(str(source));ok,screen=cap.read();cap.release()
    if not ok:raise RuntimeError('Recording is empty')
    reference=cv2.resize(screen[146:884,604:1916],(960,540))
    instance=InstanceSegmenter();people=instance.detect(reference);instance.close()
    import numpy as np
    plate=build_background([reference],[np.maximum.reduce([p.mask for p in people])])
    def pipeline_factory(*args,**kwargs):
        pipeline=Pipeline(*args,**kwargs)
        pipeline.shape=reference.shape
        pipeline.background.install(plate)
        return pipeline
    camera = None
    def opener(*args,**kwargs):
        nonlocal camera
        camera = RecordingCamera(source)
        ok,frame = camera.read()
        if not ok:raise RuntimeError('Recording has no camera frame')
        return camera,frame
    args = Mock(virtual_backend=None,virtual_device=None,diagnostics=False)
    worker = DesktopWorker(Settings(mode='mystic',mirror=False,virtual_camera=False),args,IdentityMemory())
    rows=[]
    sound=Mock()
    output_faces = FaceEncoder() if assert_complete else None
    seen_vanished = False
    with patch('local_app.desktop_worker.open_desktop_camera',side_effect=opener), \
         patch('local_app.desktop_worker.legacy.MysticSounds',return_value=sound), \
         patch('local_app.desktop_worker.Pipeline',side_effect=pipeline_factory):
        worker.start()
        started=time.perf_counter();play_started=None;last_frame=-1;last_print=-1
        try:
            while time.perf_counter()-started < seconds+30:
                item=worker.preview.get();status=worker.status.get() or {}
                if status.get('error'):raise RuntimeError(status['message'])
                if item is not None:
                    if play_started is None:play_started=time.perf_counter()
                    elapsed=time.perf_counter()-play_started
                    if item[0].frame_id != last_frame:
                        last_frame=item[0].frame_id
                        rows.append({'at':elapsed,'frame':last_frame,'stage':status.get('magic_stage'),
                                     'phase':status.get('phase'),'fit':status.get('body_fit_ready'),
                                     'wear_cloak':status.get('magic_has_cloak',False),
                                     'tracking':status.get('tracking'),'identity_hint':status.get('identity_hint'),
                                     'tracking_hint':status.get('tracking_hint'),'hands':status.get('hands_seen'),
                                     'diagnostics':status.get('diagnostics',{})})
                        seen_vanished = seen_vanished or status.get('phase') == 'vanished'
                        if seen_vanished and output_faces is not None:
                            rows[-1]['output_faces'] = len(output_faces.detect(item[0].image))
                    if int(elapsed)//2 != last_print:
                        last_print=int(elapsed)//2
                        print(round(elapsed,1),status.get('magic_stage'),status.get('diagnostics',{}).get('processed_fps'),flush=True)
                    if elapsed>=seconds:break
                if not worker.is_alive():raise RuntimeError('Worker stopped unexpectedly')
                time.sleep(.01)
        finally:
            worker.stop();worker.join(timeout=15)
    if worker.is_alive():raise RuntimeError('Worker did not stop')
    stable=[r for r in rows if r['at']>=4]
    fps=(len(stable)-1)/(stable[-1]['at']-stable[0]['at']) if len(stable)>1 else 0
    print('MEASURED fresh desktop output FPS:',round(fps,2))
    print('Stages:',sorted({str(r['stage']) for r in rows}))
    (output/'desktop-timings.json').write_text(json.dumps(rows),encoding='utf-8')
    if assert_bare:
        if any(r['wear_cloak'] or r['stage']=='summoning' for r in rows):
            raise RuntimeError('Bare portal replay unexpectedly equipped a cloak')
        if any(c.args and c.args[0] in ('cloak','pull') for c in sound.play.call_args_list):
            raise RuntimeError('Bare portal replay played a cloak sound')
    if assert_complete:
        output_faces.close()
        if not seen_vanished or not any(r['stage']=='portal' for r in rows):
            raise RuntimeError('Automatic clap/circle did not complete through the desktop worker')
        leaks=[r['at'] for r in rows if r.get('output_faces',0)]
        if leaks:raise RuntimeError('Faces reappeared after disappearance: '+str(leaks))
        print('PASS: async desktop opened portal and stayed hidden'+(' without a cloak' if assert_bare else ''))


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser();parser.add_argument('source',type=Path)
    parser.add_argument('--seconds',type=float,default=12.);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--assert-complete',action='store_true')
    parser.add_argument('--assert-bare-portal',action='store_true')
    a=parser.parse_args();benchmark(a.source,a.seconds,a.output,a.assert_complete,a.assert_bare_portal)
