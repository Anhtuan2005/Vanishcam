"""Connected collar geometry and exact face/hand occlusion on the shipped mesh."""
import unittest
import cv2
import numpy as np

from local_app.test_cloak_calibration import body_sample
from local_app.cloak_fit import measure_body
from local_app.mystic_sequence import DoctorStrange
from local_app.cloak_mesh import get_renderer
from local_app.mystic_effect import VoidPortal


class CloakMeshTests(unittest.TestCase):
    def test_gpu_suction_matches_the_original_body_bend(self):
        yy,xx=np.mgrid[:180,:320]
        frame=np.stack((xx%256,yy%256,(xx+yy)%256),axis=2).astype(np.uint8)
        mask=np.zeros((180,320),np.float32);mask[20:170,80:180]=1.
        base=np.full_like(frame,30)
        portal=VoidPortal.from_mask(mask)
        for progress in (.2,.5,.8):
            expected=portal._bend_wearer(base,frame,mask,progress)
            actual=get_renderer().bend(base,frame,mask,portal,progress)
            error=np.abs(actual.astype(np.int16)-expected.astype(np.int16))
            self.assertLess(float(error.mean()),1.)
            self.assertLess(float(np.percentile(error,99.9)),6.)

    def test_face_and_owned_hand_pixels_occlude_the_mesh(self):
        pose, mask = body_sample()
        frame = np.full((540,960,3),70,np.uint8)
        effect = DoctorStrange(mask,body_profile=measure_body(pose,mask))
        effect.face_box = (410.,25.,540.,235.)
        effect.hand_mask = np.zeros_like(mask)
        effect.hand_mask[300:390,560:660] = 1.
        output = effect.render(frame,frame,mask,1.1,body_pose=pose)
        self.assertIsNotNone(effect.mesh, "This test must exercise the real GPU mesh")
        np.testing.assert_array_equal(output[60:210,430:520],frame[60:210,430:520])
        np.testing.assert_array_equal(output[300:390,560:660],frame[300:390,560:660])

    def test_missing_segmentation_pixels_do_not_allow_fabric_on_the_face(self):
        pose,mask=body_sample()
        profile=measure_body(pose,mask)
        mask[60:215,430:520]=0.
        frame=np.full((540,960,3),70,np.uint8)
        effect=DoctorStrange(mask,body_profile=profile)
        effect.face_box=(410.,25.,540.,235.)
        output=effect.render(frame,frame,mask,1.1,body_pose=pose)
        np.testing.assert_array_equal(output[60:215,430:520],frame[60:215,430:520])

    def test_visible_collar_sides_connect_to_the_shoulder_fabric(self):
        pose, mask = body_sample()
        frame = np.full((540, 960, 3), 70, np.uint8)
        effect = DoctorStrange(mask, body_profile=measure_body(pose, mask))
        effect.face_box = (410., 25., 540., 235.)
        output = effect.render(frame, frame, mask, 1.1, body_pose=pose)
        red = ((output[:, :, 2] > output[:, :, 0]*1.4)&
               (output[:, :, 2] > output[:, :, 1]*1.4)).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(red)
        isolated = [row for row in stats[1:] if row[4] > 25 and row[1]+row[3] < 300]
        self.assertFalse(isolated, "A visible collar tip must not float above the shoulder panel")


if __name__ == "__main__":
    unittest.main()
