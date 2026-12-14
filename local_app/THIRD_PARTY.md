# Third-party components and model provenance

VanishCam processes camera frames on the local computer. It contains no telemetry,
identity database, video uploader, or recording feature. A temporary face reference
for the running app session stays in RAM and is cleared on exit. Model downloads occur only
through the explicit setup/build action in the desktop workflow. The optional
legacy OpenCV workflow retains its original missing-model download behavior.

## RTMDet instance model

- Upstream: https://github.com/open-mmlab/mmdetection
- Original checkpoint: `rtmdet-ins_tiny_8xb32-300e_coco_20221130_151727-ec670f7e.pth`
- Checkpoint URL: https://download.openmmlab.com/mmdetection/v3.0/rtmdet/rtmdet-ins_tiny_8xb32-300e_coco/rtmdet-ins_tiny_8xb32-300e_coco_20221130_151727-ec670f7e.pth
- Converted artifact: https://huggingface.co/tori29umai/rtmdet-ins-onnx-person-masks
- Pinned revision: `e5218e8d47d7c50077f27f9893a28e0ef2ad5656`
- File: `models/tiny/rtmdet-ins_tiny_640x640.onnx`, 24,032,356 bytes.
- SHA-256: `99ee670820c4493aa13e20578b6a8e39781c319846dc41796a77765734beac5c`
- License and conversion notice: bundled `models/RTMDet-LICENSE.txt`, `models/RTMDet-NOTICE.md`.
- Conversion: MMDeploy 1.3.1, MMDetection 3.3.0, opset 11, fixed 640x640,
  postprocessed masks. Upstream converter patched `single_level_grid_priors`
  to use `device=mask_feat.device` for CPU export (see conversion notice).
- Runtime input: normalized BGR, top-left letterbox with padding 114;
  mean `[103.53,116.28,123.675]`, std `[57.375,57.12,58.395]`.
- Runtime outputs: `dets`, `labels`, `masks`; only COCO class 0 is selectable.
- This is a third-party conversion, not an ONNX file published by OpenMMLab.
  Checksum verifies artifact identity, not model quality or upstream equivalence.

### VanishCam CPU specialization

`tools/prepare_model.py` changes exactly two constants (`Constant_491` and
`/Constant_41`) from 100 to 20, limiting post-NMS mask decoding. Weights, NMS
thresholds and class scores remain unchanged. The source model is preserved.
The runtime file is `rtmdet-ins_tiny_640x640_top20.onnx`, SHA-256
`f89c40402f182268861b354425a3321b9e2cdcf377b7e400c9d1774724885e33`.
Regenerate with ONNX 1.17.0 and the source checksum above. Runtime uses only ONNX
Runtime, not ONNX/PyTorch/MMDetection. Saturated high-confidence top-20 output
disables hiding rather than assuming that all people were detected.

## Temporary session face verification

YuNet finds faces and SFace supplies a normalized feature for similarity verification.
The session owner reference is fixed after three consistent observations, kept in
RAM, never written to preferences, and cleared on exit or explicit reset. This
is a local reference for recognizing the returning user, not a name/identity service.
The app performs no model training. A missing face after body tracking is lost
does not authorize recovery. The cosine thresholds (0.65 initial consistency,
0.55 recovery, 0.12 separation from another match) are conservative development
choices; they are not a verified biometric security guarantee.

- Official source: https://github.com/opencv/opencv_zoo
- Pinned revision: `48b10fa505aeb51fbd127fc60a5c660040e823b7`.
- `models/face_detection_yunet/face_detection_yunet_2023mar.onnx`:
  232,589 bytes, SHA-256
  `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`.
  Model license: MIT, bundled as `models/YuNet-LICENSE.txt`.
- `models/face_recognition_sface/face_recognition_sface_2021dec.onnx`:
  38,696,353 bytes, SHA-256
  `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`.
  Model license: Apache-2.0, bundled as `models/SFace-LICENSE.txt`.
- Model files are obtained from `media.githubusercontent.com/media/opencv/opencv_zoo/`
  at that revision only during explicit setup/build. Desktop execution verifies
  the checksums and uses local files; it never downloads from a camera session.
- Implementation reference:
  https://docs.opencv.org/5.0/tutorials/dnn/dnn_face/dnn_face.html

## Windows acceleration

Windows pins `onnxruntime-directml==1.23.0`, including CPU fallback, instead of
installing overlapping CPU and DirectML Python wheels. DirectML sessions use
sequential execution with memory patterns disabled. Startup probes device IDs
0 and 1 and keeps a working fast adapter; device IDs do not imply a GPU brand.
Initialization/device failure falls back to CPU. YuNet/SFace remain OpenCV CPU.
Reference: https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html

## Runtime distribution inventory

Check the actual wheels and notices included in a release before redistribution:

| Component | License family / reference |
| --- | --- |
| MediaPipe and bundled Google models | Apache-2.0; https://github.com/google-ai-edge/mediapipe |
| OpenCV | Apache-2.0 and bundled third-party notices; https://opencv.org/license/ |
| NumPy | BSD-3-Clause and bundled notices; https://numpy.org/doc/stable/license.html |
| ONNX Runtime / Windows DirectML wheel | MIT and bundled third-party notices; https://github.com/microsoft/onnxruntime |
| YuNet / SFace model weights | MIT / Apache-2.0; pinned OpenCV Zoo licenses bundled in `models/` |
| PySide6 / Qt | LGPL-3.0 / GPL / commercial depending on modules; https://doc.qt.io/qtforpython-6/licenses.html |
| pyvirtualcam 0.15.0 | GPL v2; https://github.com/letmaik/pyvirtualcam/blob/v0.15.0/LICENSE |
| pygame | LGPL-2.1 and bundled notices; https://www.pygame.org/docs/LGPL.html |
| psutil | BSD-3-Clause; https://github.com/giampaolo/psutil |
| pygrabber / comtypes | MIT; inspect installed package notices |
| PyInstaller | GPL with bootloader exception; https://pyinstaller.org/en/stable/license.html |
| ModernGL 5.12.0 / glcontext 3.0.0 | MIT; bundled notices in `assets/OpenGL-LICENSES.txt`; https://github.com/moderngl/moderngl and https://github.com/moderngl/glcontext |

The local onedir executable is a development build, not a declaration that every
redistribution obligation has been satisfied. No OBS driver installer is bundled.
Keep the original sprite/audio provenance in `assets/README.md` and project history.

## Doctor Strange reference assets

The supplied GLBs identify CAPTAAINR (cloak) and Marc Wheeler (portal) as their
authors under CC BY 4.0. Textured cloak views and portal spark animation derived
from them are bundled in `assets/mystic-models.npz`. Full titles, source links,
license and adaptation notices are in `assets/README.md`; the embedded metadata
and original SHA-256 hashes are preserved in `assets/mystic-sources.json`.
The three Mystic WAV cues are excerpts of the user's supplied portal MP4.
The current GPU cloak mesh is extracted into `assets/mystic-cloak-mesh.npz`
with the same author, source and CC BY 4.0 attribution. It contains the original
geometry, UV coordinates and texture rather than a new authored 3D model.

## Shoulder pose model

- MediaPipe Pose Landmarker Lite, float16 revision 1, 5,777,746 bytes.
- Source: https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task
- SHA-256: `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a`.
- Documentation: https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker
- Bundled as `models/pose_landmarker_lite.task`. Setup/build verifies the pinned
  hash; running the app does not download it or upload camera pixels.
- Shoulder joints 11/12 control cloak placement, scale and tilt. Visible pose
  wrists help associate temporarily unsegmented hands with the tracked owner.
