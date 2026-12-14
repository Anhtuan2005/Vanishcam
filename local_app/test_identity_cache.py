"""Bounded reuse only for a geometrically and visually unchanged single face."""
import unittest
from unittest.mock import Mock,patch
import numpy as np

from local_app.session_identity import FaceEncoder,FaceSample


class FaceFeatureCacheTests(unittest.TestCase):
    def encoder(self):
        encoder = FaceEncoder.__new__(FaceEncoder)
        encoder.recognizer = Mock()
        encoder.recognizer.alignCrop.return_value = np.full((112,112,3),80,np.uint8)
        encoder.recognizer.feature.return_value = np.float32([[1.,0.,0.]])
        encoder.single_face = True
        encoder.feature_cache = None
        return encoder

    def face(self,box=(20.,20.,100.,120.)):
        return FaceSample(0,box,record=np.zeros(15,np.float32))

    def test_unchanged_face_can_reuse_but_does_not_extend_the_original_deadline(self):
        encoder = self.encoder()
        with patch('local_app.session_identity.time.perf_counter',side_effect=[1.,1.1,1.17]):
            for _ in range(3):encoder.feature(None,self.face())
        self.assertEqual(encoder.recognizer.feature.call_count,2)

    def test_changed_appearance_position_or_multiple_faces_forces_fresh_embedding(self):
        for kind in ('appearance','position','multiple'):
            with self.subTest(kind=kind):
                encoder = self.encoder()
                with patch('local_app.session_identity.time.perf_counter',side_effect=[1.,1.05]):
                    encoder.feature(None,self.face())
                    face = self.face()
                    if kind == 'appearance':encoder.recognizer.alignCrop.return_value[:] = 140
                    if kind == 'position':face = self.face((70.,20.,150.,120.))
                    if kind == 'multiple':encoder.single_face = False
                    encoder.feature(None,face)
                self.assertEqual(encoder.recognizer.feature.call_count,2)
