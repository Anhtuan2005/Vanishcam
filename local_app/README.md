# VanishCam — webcam disappearance effects

Video is processed on your computer. It is neither recorded nor sent to a server. The preview window and virtual camera show only the video and effects, without overlaid menus, instructions, or text.

## ☕ Buy me a coffee

If you like this project and want to support it, you can buy me a coffee through [PayPal](https://paypal.me/nicovic17) or [Revolut](https://revolut.me/nicoauriemma).

## Download for Windows

[Download VanishCam.exe]( https://nicoaauriemma.vercel.app/shop ) and double-click it to run the app. You do not need to install Python.

The new desktop MVP built in this workspace is `local_app\dist\VanishCam\VanishCam.exe`; the public download above was not updated as part of this development work.

## Getting started

1. Double-click `AVVIA_LOCALE.bat`.
2. If the local person model is missing, run `SETUP_MODELS.bat` once, then start again.
3. Choose a physical camera and an effect, including **Doctor Strange · Áo choàng & Portal**, in the separate controls, then click **Mở camera**.
4. Follow the three steps above the viewfinder. Stay in frame while the automatic background is prepared. A saved image source without a file now uses automatic background when starting. Use **Thiết lập và kết nối → Nền** for empty-room capture or an image file. Unseen regions are still estimates.
5. At the start of a session, face the camera clearly for about half a second after background readiness. AI automatically establishes a temporary face reference and follows you. With people behind you, move closer so your face and visible body are clearly larger. A green box / **Đang theo dõi** confirms the target. Use a gesture or **Biến mất**; **Hiện lại** restores the live scene. There is no person-selection button or click requirement.

For complete disappearance into the **real room**, click **Quét nền sạch · vẫn ở trong hình**
after the green tracking box appears. Stay at your intended position for about one
second, shift your whole body to the left and hold, then to the right and hold.
You can remain in the camera view. Yellow in the control viewfinder marks the room
pixels still hidden; reveal those areas, including behind your shoulders/chair.
Return to your initial position when instructed. The percentage measures observed
pixels rather than a timer. Bystanders and unstable pixels do not count as clean
background. You can cancel with **Dừng quét nền**.

The completed scan uses real captured pixels, with an opaque body replacement.
It never fills missing regions with the old body-shaped inpainted estimate. Moving
outside the scanned area asks you to return or rescan; moving the camera invalidates
the background. The scan stays in RAM across effect switches with the same camera
settings (restart within 30 seconds), and is discarded on app exit. The quick
automatic background remains an estimate until you scan or select another source.

With several people initially visible, the app can establish the owner when one
person is clearly in the foreground: their face occupies at least 2% of the image,
its area is at least 2.25 times any other detected face, and their visible body
area is at least twice each other person's, without substantial conflicting body masks.
The combined overlap is measured against the owner's visible body: up to 12%
may be contested while the remaining owner area can still be tracked. All other
instance masks remain protected. Face associations must still be unambiguous;
larger combined overlap pauses the effect.
Back-turned bystanders do not require face recognition. If people are similarly
sized or overlapping, move closer or stand alone briefly to establish the owner.
After tracking loss or ambiguous overlap, everyone is shown
until AI verifies the original person again, then the interrupted disappearance
resumes automatically. A different lone person does not replace the owner. You do
not need to click the video. The reference stays only in RAM for this app session,
survives effect/camera restarts, and is cleared on exit. There are no names, identity
database, training or uploads. To intentionally change owner, use **Thiết lập và
kết nối → Quên mốc nhận diện phiên này**.

Normal, Naruto, Teleport and Spider modes also use a fresh owner face to retain
tracking through minor detector overlaps or appearance changes. Brief late
instance results retain the owner lock; during an active effect, the previous
processed frame may repeat for up to 180 ms. This can produce a short video pause
instead of flashing the live person. It never applies the old mask to new pixels,
and fresh output resumes immediately when the instance result is current again.
Longer delays show the live scene. An unknown face, ambiguous association, or
explicit **Hiện lại** cancels the held output.

While an effect is active, the embedded view switches to the actual meeting output,
so it no longer shows the raw person under a disappearance message. Use **Hiện lại**
to return to live video. On screens with enough room, the separate clean
preview is placed beside the controls; otherwise open it with **Video cuộc họp**.

The separate `Webcam - Preview` window and the virtual camera contain only video and effects. Selection boxes exist only in the control panel. Capture only `Webcam - Preview` if using OBS Window Capture. The camera is not opened until you click **Mở camera**.

Normal startup uses the desktop controls. The original OpenCV menu remains available with `--legacy-preview`, including its `1–5` effect selection. Doctor Strange opens the desktop controls so its staged actions and owner-only gestures use the same pipeline. **Other legacy modes do not support selecting a person and may hide every person in their semantic mask.**

**Normal Vanish:** Give a thumbs-up or show an open palm as if waving hello. The dissolve starts as soon as the gesture is recognized and lasts about 3.6 seconds. The previous V sign remains supported as a fallback.

**Teleport recognition:** Put the index and middle fingertips together at the side
of the forehead, keeping the eyes and most of the face visible. Hold for about one
second; the controls show the measured hold progress. A brief missed sample no
longer starts the hold over. After a confirmed pose, tightly paired fingertips
partly hidden against the forehead can maintain that pose. Lower the hand before
repeating: a rejected finger estimate while the hand is still at the forehead
does not count as release. Prolonged face occlusion or lost body tracking can
still pause disappearance until the session owner is verified again.

Once you have vanished, the room remains live: motion outside your silhouette continues normally, while your current silhouette is filled with the clean background. Objects passing directly behind you may be hidden until you reappear; this is what keeps you invisible without requiring you to leave the frame.

**Teleport Vanish:** Hold your index and middle fingers straight and close together against your forehead for 1 second. A brief gold flash and vertical energy streaks run through your silhouette as you teleport away. Lower your hand, then repeat the pose to reappear. The `V` and `R` keys stay disabled in this mode. The desktop buttons also provide manual disappearance and recovery.

`assets/goku-teleport-sound.mp3`, supplied by the user, plays once through the
computer speakers when Teleport disappearance starts, whether triggered by the
gesture or the desktop **Biến mất** button. It is preloaded and plays asynchronously.
The default transition now lasts **0.25 seconds** (previously 0.8 seconds). The
clip's ~0.82-second silent lead-in is trimmed from the RAM copy; its original file
is unchanged. Playback is released with the first rendered effect frame rather
than before gesture/render work, so the sound cue follows the actual video onset.
The old default duration migrates once; other custom durations remain saved.
Holding the pose, rendering subsequent frames or automatically resuming after
tracking recovery does not replay it. The virtual camera transports video only;
meeting audio still follows the meeting application's microphone configuration.

**Naruto Vanish:** Bring your palms together in front of the webcam, with your fingers side by side rather than interlaced. Keep both hands visible. As soon as the gesture is recognized, you vanish in a cloud of smoke and a wooden log appears, falls, and remains visible until you press `R`. No microphone is needed. Naruto mode uses `hand_landmarker.task` to track both hands. `assets/vanish.MP3` plays through your computer speakers when the disappearance starts, including when triggered with `V`. You can trigger it again after pressing `R`.

In the desktop app, Naruto hand inference runs in a separate worker so difficult
hand poses do not stop video and face tracking. Only the newest pending image is
retained; gesture results expire after 250 ms and are discarded on owner loss or
explicit reveal. A positive gesture requires a current owner-face confirmation
before starting the effect.

**Spider Web Vanish:** Extend your index and little finger, curl your middle and
ring finger, and hold the web-shoot pose briefly (about 0.1 seconds of recognized
pose). Keep your hand clearly in view. Silk shoots from the detected palm toward
the lens, expands into a classic single-center web with radial spokes and curved,
sagging links, and hides the tracked person behind it. Fine pale strands have a
subtle dark edge for contrast; open cells keep showing the live room. It stays
until **Hiện lại** / `R`. **Biến mất** / `V` also works, using the person's torso
as the starting point when no hand gesture is supplied. Adjust **Spider Web · giây**
in advanced settings (default **0.65 seconds**, previously 2 seconds). The old
default migrates once on restart; other custom durations are preserved. No extra
model download is needed.
The existing owner-only gesture filter and automatic identity recovery still apply;
other detected people are protected from the web overlay as well as disappearance.
The supplied **thwip** sound (`assets/spider-web-thwip.mp3`) plays once when a shot
starts, for gestures and the desktop button / `V`. Its ~169 ms silent lead-in is
removed only from the decoded RAM copy, keeping 10 ms before the attack. The
original MP3 stays unchanged. Held gestures and tracking recovery do not replay it.
Audio uses the computer's speakers/headphones; virtual-camera output remains video.

**Doctor Strange · Áo choàng & Portal:** Portal and cloak can be activated independently:

Open `DOCTOR_STRANGE.bat` to launch this mode directly using the Windows build
(or the local Python environment if no executable has been built yet).

1. After the owner is tracked, draw one clear circle with one index finger to
   open a portal immediately, with or without a cloak. No clap or garment
   measurement is needed. Clockwise and counterclockwise work over about
   1–3 seconds. The spark ring traces your movement, then the black hole sucks
   you in. Keep the hand path visible; a small wrist rotation is insufficient.
2. To wear the cloak, lower your hands, show the neck, both shoulders
   and upper chest, and hold still for about 1–2 seconds. **Đang đo áo …%**
   becomes ready to summon after at least seven fresh
   stable pose samples over 1.1 seconds. Then separate your hands and clap in view. The crimson cloak flies
   in and attaches to your shoulders. It stays on while you decide what to do.
3. While wearing the cloak, a circle sucks both you and the cloak into the
   portal. Alternatively, without drawing a portal, flick one hand sharply left or right.
   The cloak pulls you out of frame in that direction. Once the portal opens,
   the portal completes the disappearance; flicks no longer change the branch.

A coherent near-complete circle can close its last fifth automatically when blur
or the face hides the fingertip; half-circles and reversing waves do not open it.
An unfinished circle stays visible across short detection gaps and fades after
2.2 seconds without further drawing, allowing you to try again or
flick when wearing a cloak. A bare unfinished trace returns to the camera without
equipping anything. **Gọi áo choàng** and **Mở portal** are separate manual
actions; the portal button remains available while the garment is being measured. **Hiện lại**
cancels the effect and restores live video. Default departure durations remain
2.25 s for a cloak pull and 2.65 s for portal suction; the time wearing the cloak
is unlimited. Left/right follow the displayed camera view, including mirroring.

Body measurement runs before both the cloak clap and its manual summon button;
it never gates circle recognition or opening a portal. A clap
made before measurement completes is discarded. The measurement combines actual
shoulder joints with the visible silhouette to locate the neck base, neck width,
upper shoulder surface and torso width. Joints inside the deltoid are not the
garment's shoulder seam. Neck, shoulder and lower fabric are warped independently;
the previous uniform scale could not fit all three. The captured proportions
remain relative to the moving shoulders, including tilt and distance changes.
Hips and feet can be outside the image; a cropped torso retains an offscreen hem.
These are image proportions, not physical dimensions in centimeters. The bundled
MediaPipe Lite pose model runs locally. A temporary pose gap retains the last
fitted shoulder placement instead of jumping to a different silhouette estimate.
**Đo lại cơ thể** removes the current garment and measures again at a new position.
Reopening the camera, rebuilding the background or resetting the session owner
also starts a fresh measurement. **Hiện lại** retains the measured proportions.
The original mesh texture supplies the crimson fabric, lining and gold clasp.
Additional baked outer-crimson views are retained for the CPU fallback.

The controls show **Đã đo cổ, vai và thân** and the number of owned hands detected.
If no hands are found, the action hint explains that immediately; a recognized
partial circle shows its progress. Draw a visible circle around chest/shoulder
height with the whole hand inside the camera image, rather than rotating only
the wrist or drawing beyond the top edge. Circles work with eight valid samples
at about 10 FPS, including uneven sampling and brief loss of the moving hand.
Hand ownership follows recent motion and pose wrists when the torso matte lags,
while an independent person's mask still vetoes gesture ownership. Input stays
in a fixed camera coordinate system to avoid crop jumps interrupting tracking.
Motion capture is independent of asynchronous body-mask readiness. Brief mask
delays retain the same owner's gesture and visible cloak/trace; person removal
waits for a fresh, verified matte. A completed circle is retained until it can
commit to suction, and cannot be overwritten by a later flick. Explicit
**Hiện lại** cancels queued gestures. An unknown face cannot consume them.
A short owned-hand occlusion grace prevents the clap itself from invalidating
the face reference. Existing owner face confirmation retains body tracking when
raised hands change the histogram or create an overlapping detector fragment;
independent detected bodies remain protected from the composite.
In a verified single-owner scene, a current fast segmentation matte replaces
an overdue instance matte, so the wearer does not flash back into view between
inference results. Multiple faces disable this fallback; separate unresolved
bodies remain protected. A face-less detector part smaller than 40% of, and at
least 80% contained by, the same
face-owned body is deduplicated as a hand/body fragment without expanding the
owner silhouette. Separate bodies and distinct faces stay independent. A weak
face-less label on a near-camera hand can only join the wearer after fresh hand
landmarks independently establish ownership through the body matte, pose wrists
or recent owned-hand motion. Current hand silhouettes also participate in
removal and background exclusion, including after disappearance.
Flick detection evaluates the complete outward stroke relative to the torso,
so repeatedly clapping inward or separating touching hands does not pull the
cloak away by mistake. Full portal suction needs only one completed circle.

The cloak now renders the supplied GLB's actual textured triangle mesh on the GPU,
with vertex fabric movement, measured neck/shoulder placement, depth-based wearer
occlusion, and explicit face/hand protection. Its collar and shoulder panels are
continuous mesh geometry. The performance line identifies **Áo 3D GPU**; an
unavailable OpenGL context is explicitly shown as **Áo 2D dự phòng**.
The portal uses 84 spark animation textures
from the supplied portal GLB, with a locally rendered black-hole interior.
The renderer does not simulate full cloth physics. The baked 2D views remain a
compatibility fallback. During wearing/drawing, the pipeline does not calculate
a removal matte or learn the moving wearer into the clean background. Owned-hand
geometry is calculated once per observed frame in a bounded hand region. Hand
inference runs in its own latest-frame worker in the desktop app; the renderer
never waits for it. Input and results are bounded, stale results expire and reset
discards in-flight events. Single-face embeddings may be reused for at most 160 ms
only while aligned image appearance and location remain virtually unchanged;
new appearance, movement, multiple faces or expiry requires a fresh embedding.
Sound cues are cut from the supplied MP4, preloaded and played once at each visible
event through your speakers/headphones. Virtual-camera output transports video.
All source files remain unchanged; rebuild instructions and provenance are in
`assets/README.md` and `assets/mystic-sources.json`.

The two previous mode choices are merged. Saved `cloak` / `void` preferences and
old CLI aliases now select `mystic`, preserving your camera and timing settings.

To start a mode without the menu:

```powershell
local_app\AVVIA_LOCALE.bat --mode naruto
local_app\AVVIA_LOCALE.bat --mode normal
local_app\AVVIA_LOCALE.bat --mode teleport
local_app\AVVIA_LOCALE.bat --mode spider
local_app\AVVIA_LOCALE.bat --mode mystic
```

## Virtual camera and OBS

If [OBS Studio](https://obsproject.com/) is installed, the app automatically tries to open **OBS Virtual Camera**. The terminal shows the device name. Use `AVVIA_VIRTUAL.bat` to require a virtual camera. Select **OBS Virtual Camera** in the app that will receive the video. OBS's virtual camera must be stopped while this app is producing its output.

To use the effect in an OBS scene, run `AVVIA_OBS.bat`, add a **Window Capture** source, select **Webcam - Preview**, and then start the virtual camera from OBS. Alternatively, use [Unity Capture](https://github.com/schellingb/UnityCapture) as a separate virtual video source:

```powershell
local_app\AVVIA_VIRTUAL.bat --virtual-backend unitycapture
```

OBS has only one virtual camera. Do not use it as both an OBS input and output at the same time. See the [pyvirtualcam documentation](https://github.com/letmaik/pyvirtualcam#supported-virtual-cameras).

## Controls

- `SPACE`: rebuild the automatic background while you stay in frame.
- `R`: make the person reappear.
- `V`: manually start the selected mode's effect.
- `F`: toggle fullscreen.
- `Q` or `ESC`: quit and release the cameras.

The `V` and `R` keys are disabled in Teleport Vanish mode.

You can change the camera, resolution, and maximum virtual-output FPS:

```powershell
local_app\AVVIA_LOCALE.bat --camera 1 --width 1280 --height 720 --fps 30
```

To troubleshoot gesture recognition without adding text to the video, pass `--gesture-debug`. Diagnostic information appears only in the terminal.

In the desktop version the effect, camera, mirror, thresholds, durations, resolution and output preferences are saved in `%LOCALAPPDATA%\VanishCam\settings.json`. Changing the camera or effect safely reopens the worker; AI verifies the same person again automatically. Face references are never saved in preferences. For advanced video/gesture changes, click **Áp dụng và mở lại**. The background source/path can be applied with **Tạo / xác nhận lại nền**. The SPACE shortcut applies the currently selected source. Shortcuts work in the clean preview or viewfinder, leaving text-entry controls alone. **Thiết lập và kết nối → Cuộc họp** contains setup help, a camera-name copy button and diagnostics. `--gesture-debug` is retained for legacy preview; desktop diagnostics use `--diagnostics`.

## Backgrounds and tracking limits

If preview is black, read the message immediately below **Mở camera**. MediaPipe's
XNNPACK/feedback warnings alone are not a camera error. Close Windows Camera and
other webcam consumers before retrying to exclude driver sharing conflicts. The
desktop's **Chất lượng nguồn → HD tự động** requests an advertised MJPEG 1280×720
mode when available. Capture runs in a small hidden helper with bounded startup
and shutdown; failure returns to the native compatibility path. It never requests
an unsupported 960×540 camera mode. **Tương thích** keeps the previous native-mode
behavior without resolution/FPS property writes. Actual FPS depends on the camera
and lighting; HD can be slower. Detailed status shows real input/output sizes and
the active capture backend.

**Khung hình → Lấp đầy** is the new default: it fills the output without stretching,
cropping the center when input/output aspect ratios differ. A 4:3 source loses
some top/bottom content when filling 16:9. Choose **Giữ toàn bộ** to preserve the
entire source with bars. The same fitted frame drives tracking, background capture,
preview and virtual output; change framing/source quality with **Áp dụng và mở lại**.

For more detail in Meet, use an HD source, optionally set **Độ phân giải đầu ra** to
1280×720, and choose a maximum send resolution of 720p in Meet's Video settings.
Meet may still adapt quality to the call/network, and its tile layout can add its
own borders. Enlarging a 640×480 source does not recover detail. Blur/distortion
inside a hidden person's never-observed region is estimated background; an empty
room plate is the reliable source for that area. If the first frame never arrives,
an actionable timeout is shown instead of an unexplained black window.

- **Automatic:** collects observed background pixels and estimates remaining holes. The percentage in the controls is coverage, not a quality guarantee. Unseen parts of a chair, wall or person cannot be recovered exactly. A stable exposed region can improve the background over time.
- **Empty room:** choose this source and rebuild after everyone steps out. Capture waits while a person is detected and rejects substantial motion. Check the result before using it in a call.
- **Image:** choose a local image and rebuild. It is center-cropped to cover the video without stretching and mirrored consistently with the camera. Reconfirm the image after moving the camera.
- The camera should remain stationary. The motion guard compares room features with a fixed reference and excludes expanded body regions and nearby chair/hand motion. Minor jitter is tolerated; consistent movement across several room regions must persist before the plate is invalidated. Confirmed camera movement or a large lighting change still stops hiding; rebuild after the scene stabilizes. Small exposure differences receive limited color compensation. Low-texture rooms can make movement unobservable.
- Ambiguous body-mask overlap, appearance changes, old inference or missing target temporarily reveal the live scene. AI resumes the effect only after verifying the original face over several observations. Box overlap alone no longer implies two overlapping people. Duplicate masks are merged only when they share one observed face; two distinct faces are never merged. Low light, tiny/profile/covered faces may delay recovery; the app waits rather than choosing another person.
- Gesture inputs are cropped and neutralized to the selected person, with landmark support checks. This can reject hands near ambiguous boundaries rather than accepting another person's gesture.
- Hair, fast motion, shadows outside the silhouette, missed detections, reflective surfaces and the visible region immediately behind the target remain limitations. This visual effect is **not a privacy guarantee**. Fail-open tracking deliberately makes the live person visible.
- RTMDet-Ins tiny uses ONNX Runtime DirectML on Windows, selecting a working GPU at startup and falling back to CPU on failure. YuNet/SFace verify the session owner locally. Video, masks, clothing descriptors and the temporary face reference stay in RAM. Clear the reference or close the app to forget it.
- Camera capture, instance inference and rendering run independently with bounded latest-frame slots. Video does not wait for every instance inference. Low-resolution optical flow projects recent masks onto current video; unreliable projection, unassigned/ambiguous visible faces or results older than 250 ms cannot authorize hiding. This is motion compensation between inferences, not a reduction of the instance model's input resolution.
- **Camera / Video FPS** in the controls are measured rates; **AI GPU/CPU** shows the backend. 30 FPS remains an output pacing limit, not a promise. Slow physical capture cannot be repaired by inference optimization. The virtual output repeats the latest rendered frame if needed; after a stalled pipeline both sinks go black. See `VALIDATION.md` for offline measurements and the remaining physical camera/Meet checks.

## Development checks and packaging

From the project root, using the project environment:

```powershell
.\.venv-local\Scripts\python.exe -B -m unittest discover -s local_app -t . -p "test_*.py"
.\.venv-local\Scripts\python.exe -B local_app\vanish_cam.py --self-test
.\.venv-local\Scripts\python.exe -B local_app\vanish_cam.py --ui-self-test
.\.venv-local\Scripts\python.exe -B local_app\tools\benchmark_instances.py --iterations 60
.\.venv-local\Scripts\python.exe -B local_app\tools\benchmark_instances.py --image C:\path\scene.jpg --iterations 60 --output report.json
```

The synthetic benchmark measures only the instance adapter, not webcam, gestures, render or Meet latency. `--diagnostics` reports desktop stage timings, processed FPS and resource use without saving frames. See `VALIDATION.md` for the measured development baseline and remaining manual checks.

`BUILD_WINDOWS.bat` uses `.venv-local`, the pinned requirements and PyInstaller 6.16.0. The new offline development bundle is **`dist\VanishCam\VanishCam.exe`**. Copy the entire `VanishCam` directory, not just the EXE. Python, models, DirectML and CPU fallback libraries are included; the OBS virtual-camera driver remains an external prerequisite. Setup now includes the checksum-pinned YuNet/SFace models (about 39 MB extra). Source launchers migrate the old CPU-only ONNX wheel inside `.venv-local`; they do not change system Python. Source setup may need the internet once; packaged desktop execution never downloads a model.

Model origin, revision, SHA-256, conversion details and distribution notes are in `THIRD_PARTY.md`. The bundle is for local testing; redistribution needs review of the actual runtime/model notices, including pyvirtualcam's existing GPL license and Qt's applicable terms.

## Visual assets

The [wooden log](assets/substitution_log.png) is an original illustration generated with ImageGen using the supplied image as a visual reference. Smoke is drawn in real time by `naruto_effect.py` so it follows the person's position and scales with the video. We also considered a [CC0 smoke sprite sheet](https://opengameart.org/content/smoke-sprite-sheet), but the procedural animation adapts better to dynamic positioning without an additional asset. No anime frames or assets are included in the project.

Teleport Vanish is rendered in real time from the live silhouette with procedural gold streaks; it contains no anime frames or other external visual assets.

