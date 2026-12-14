# Substitution log sprite

`substitution_log.png` was generated with the built-in ImageGen tool. The user
image was used as a visual reference for object shape and mood, not as an edit
target. The sprite is an original transparent-background illustration.

Final prompt:

> Create a single ORIGINAL 2D hand-painted anime-style game sprite for live video compositing, using the user's attached image ONLY as a visual reference for the object and mood. Subject: one short thick wooden substitution log floating diagonally (bottom-left to top-right), soft desaturated pale sage-green bark with visible wood grain, dark ink cracks and small dark notches, round cut end with concentric wood rings visible at lower-left. Dramatic clean silhouette, strong cel shading and highlights, polished Japanese animation look. Center the entire log, leave a modest transparent margin around all edges. NO smoke, NO particles, NO background, NO scenery, NO shadow outside the object, NO people, NO text, NO symbols or logos. True transparent alpha background; isolated cutout. Asset should be immediately usable as a sprite over live webcam video.

For smoke, the app uses its own procedurally animated shapes in
`naruto_effect.py`. A [CC0 smoke sprite sheet](https://opengameart.org/content/smoke-sprite-sheet)
was reviewed but is not included because the procedural smoke scales and follows
the detected person dynamically.

## Teleport sound

`goku-teleport-sound.mp3` is the user-supplied file originally located at
`E:/goku-teleport-sound.mp3`, copied without audio edits. It is used by Teleport
Vanish on disappearance and bundled with the Windows app. Duration: about 3.109 s.
SHA-256 is recorded in the development validation notes. It is not generated audio.
Playback removes about 808 ms of leading silence only from decoded RAM samples,
preserving 10 ms before the attack. The source MP3 and its checksum stay unchanged.

## Spider web

The silk shot, single-center radial web, sagging curved links and transparent holes are
generated locally by `spider_effect.py`. Geometry is prepared while models load
and reused during video rendering. There are no additional bitmap/video assets;
gesture recognition reuses the existing MediaPipe hand model.

`spider-web-thwip.mp3` is a byte-for-byte copy of the user's
`E:/spider-man-customized-web-thwip-sound-effect-1_ybmate.mp3` (12,890 bytes,
~0.810 seconds). SHA-256:
`a6514f5a0dfb59e39c31d632183f39eebb772207e749c91de5900261d3baa3dc`.
The original asset is preserved. Playback trims ~169 ms of leading silence in
RAM (including a 10 ms attack pre-roll) for a ~0.641-second effect.
## Doctor Strange cloak, portal and audio

`mystic-models.npz` contains three transparent textured cloak views baked from
the actual mesh/UVs of `E:/cloak_of_levitation_doctor_strange.glb`, and 84 animated
spark textures from `E:/dr._strange_portal.glb`. The runtime adds fabric motion,
shoulder occlusion, a black-hole interior and subject suction. The source GLBs
are unchanged. The portal remains composited from the baked animated textures.

`mystic-cloak-mesh.npz` contains the actual 3,481 vertices, 6,043 triangles,
normals, UV coordinates and 512x512 fabric texture extracted from the supplied
cloak GLB. The current runtime renders this mesh with ModernGL on a worker-owned
OpenGL context. Its neck and shoulder geometry follows the measured body, with
depth-based wearer occlusion and explicit face/hand protection. It does not cut
the collar and chest panels from a single flat image. Cloth movement is a vertex
deformation, rather than a full physics simulation.

`mystic-cloak-outer.npz` adds three opposite-side mesh views (148°, 180°, 212°)
of the same cloak GLB. These retain the crimson outer fabric and its panel weave.
These baked views are retained for a CPU fallback when an OpenGL context cannot
be created; the UI explicitly identifies that fallback. All six cloak views use the
same source, author and CC BY 4.0 adaptation notices below.

Attribution from the supplied GLBs' embedded metadata, both CC BY 4.0:

- [Cloak oF Levitation (Doctor Strange)](https://sketchfab.com/3d-models/cloak-of-levitation-doctor-strange-01ae413ac5824c13843864e4f6ad5cc6)
  by [CAPTAAINR](https://sketchfab.com/CAPTAAINR). Adaptations: mesh renders,
  crimson grading, live deformation and body-relative compositing.
- [Dr. Strange Portal](https://sketchfab.com/3d-models/dr-strange-portal-d1e3da048b494800b7b7e83893c29740)
  by [Marc Wheeler](https://sketchfab.com/mw3dart). Adaptations: extracted/cropped
  spark animation, additive compositing, procedural black-hole interior;
  the original environment is excluded.
- License: [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/).

`mystic-portal.wav` replaces the earlier synthesized track. It and the new
`mystic-cloak.wav` / `mystic-pull.wav` are stereo PCM cuts from the user-supplied
`YTSave.to_Shorts_Media_BXRtgPctl5Y_Dr-strange-open-portal-scene-shorts_001_720p.mp4`.
They preserve the reference's audible mix, with short fades; these are not isolated
studio sound stems. Exact ranges, model attribution and source SHA-256 hashes are
recorded in `mystic-sources.json`. The original MP4 remains unchanged.

Rebuild from the original files, with the local Python environment and FFmpeg:

```powershell
.\.venv-local\Scripts\python.exe local_app\tools\prepare_mystic_assets.py --cloak E:/cloak_of_levitation_doctor_strange.glb --portal E:/dr._strange_portal.glb --video E:/YTSave.to_Shorts_Media_BXRtgPctl5Y_Dr-strange-open-portal-scene-shorts_001_720p.mp4
.\.venv-local\Scripts\python.exe local_app\tools\preview_mystic.py
```

