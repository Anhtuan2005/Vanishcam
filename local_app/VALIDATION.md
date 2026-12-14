# Development validation, updated 2026-10-30

This is an implemented Windows desktop MVP, not a completed live-call release
qualification. Initial automated checks did not open a webcam. Subsequent camera
startup diagnostics are described below; no Google Meet/Discord call was started.

## Current: source quality and full-frame output, 2026-10-30

- Confirmed `fit_frame` always used contain/letterbox. A 640×480 source became a
  720×540 picture centered in 960×540, with 120 black pixels per side. The supplied
  Meet screenshot has the same 4:3-in-16:9 geometry. Fill now center-crops without
  stretching; contain remains selectable. Both video sinks and all CV processing
  receive the same transformed image. Input and output sizes are shown separately.
- Read-only DirectShow capabilities for this USB camera advertise MJPEG 1280×720
  and 1920×1080 near 30 FPS; 720p YUY2 advertises only 10 FPS. The former native
  Media Foundation path actually returns 640×480. Higher output dimensions alone
  merely enlarged that SD source. Blur in the unseen reconstructed body region is
  also background estimation; this change does not claim to reconstruct it exactly.
- Added an isolated Windows capture host with a raw-BGR framed pipe and one latest
  frame per slot. HD selects exactly an advertised 720p MJPEG media type before
  connection. No unsupported width/height setter pairs are used. A failed HD open
  times out in five seconds, stops the helper, and tries native capture. Native
  operations remain in the helper too, so a blocked driver cannot strand the main
  UI thread. Stop requests allow 1.5 s for clean exit then kill only that helper.
  Pending-open cancellation avoids starting a fallback after the user stopped.
- A separate tiny host bootstrap runs before MediaPipe/Qt/model imports. Packaged
  self-test uses a synthetic IPC probe without touching a physical camera. Pipe
  reads validate lengths/shapes and handle partial reads; callback timestamps stay
  bound to the specific returned frame, not a newer callback. Pixel data is raw,
  with no extra JPEG encode between child and processing.
- New ordinary preferences: `camera_quality=auto|native`, `framing=cover|contain`.
  Missing fields in existing v3 preferences use auto-HD and fill. Advanced controls
  explain the crop and FPS tradeoff. Source quality/framing changes reopen capture
  and rebuild the plate. Legacy preview retains its existing native capture path.
- Physical camera tests in RAM only, no camera images or recordings saved: actual
  1280×720 BGR delivery and clean child shutdown passed. Over 45 frames, HD source
  measured ~19.9 FPS and ~1.9 ms IPC delay; native source was 640×480 at ~32 delivered
  frames/s. The connected HD media type still reported MJPEG/333333 (nominal 30 FPS),
  so do not advertise that nominal rate as measured performance. HD prioritizes
  detail; native compatibility may be smoother on this device.
- Actual worker/model pipeline, private preview only (virtual camera disabled):
  confirmed 1280×720 MJPEG input → 960×540 fill output, processed around 13–16 FPS
  during a short seven-second live sample, and stopped cleanly. This sample includes
  different scene/gesture workloads from the earlier still replays; it is not a
  controlled speedup comparison. Scalars only: `.diagnostics/video-quality/live-hd-report.json`.
- New tests cover crop geometry, explicit contain behavior, HD downsampling, BGR
  pipe framing/partial reads, malformed/oversized data, advertised-only mode choice,
  HD failure fallback, cancelled open, synthetic host start/stop, forced cleanup of
  a stalled child, source timestamp association, and UI option collection. Existing
  no-driver-property-write startup tests remain unchanged and passing.
- Meet's maximum send resolution and adaptive quality still affect the remote
  picture. User should select 720p send quality if appropriate. A Meet tile can
  independently fit/crop video; app-side fill removes baked-in bars, not every
  possible Meet layout border. No live Meet call or remote endpoint was controlled.
- **165 automated tests pass.** The advanced settings view was rendered/inspected
  with no horizontal overflow. Rebuilt EXE passed packaged model/audio/IPC and UI
  self-tests. Physical HD capture through the frozen EXE itself returned 1280×720,
  zero all-black image columns, and a clean child/reader shutdown. No physical
  camera frames were saved; only scalar metadata was retained. Initial packaged
  self-test exposed WinError 50 in hidden-child startup; explicitly redirecting
  child stderr instead of inheriting the parent console handle fixed it, and both
  packaged tests were rerun successfully. Final EXE SHA-256:
  `f122983208d2e7986c421480a4e1d665f1efef1f27c103d08a5282239086f63b`.

## Previous: fast Goku teleport and synchronized cue, 2026-10-30

- Confirmed the bundled Goku clip's audible onset was ~819 ms into the file, while
  the previous image transition lasted 800 ms. Consequently its cue could arrive
  after disappearance. The source MP3 is preserved; preloading now trims 807.69 ms
  in RAM, retaining 10 ms before the attack. The decoded audible onset is ~11.68 ms.
- Reduced the default Teleport transition to 0.25 s in desktop and legacy paths.
  Preferences v1/v2 migrate to v3 once: only the old 0.8-second default is replaced,
  while custom durations, gesture hold and other values remain. Spider's prior
  migration is preserved. The existing one-second pose hold and gesture latch stay.
- A deterministic reproduction delayed native gesture inference by 120 ms and
  demonstrated that the old effect clock was backdated by 120 ms relative to cue
  activation. Gesture-triggered Teleport now samples its start time after inference;
  rendering also samples current time instead of an earlier processing timestamp.
- Full app replay then exposed ~77 ms from the old immediate play call to first
  effected output. Teleport now queues its sound and releases it only after a valid
  changed video frame is rendered, immediately before shared-output publication.
  Reveal, stale masks, tracking interruption and background reset cancel pending
  playback. Held poses and automatic recovery do not replay an already issued cue.
  The same deferred-cue rule is used by legacy rendering. Naruto/Spider keep their
  existing cue behavior. Missing/unavailable audio remains nonfatal in desktop mode.
- Final actual-model/worker/offscreen-UI replay, one desktop disappearance command:
  exactly one cue, first effected output **0.02 ms after the play call**, fully
  vanished output **219.45 ms after that call**, and decoded onset ~11.68 ms into
  playback. Report: `.diagnostics/teleport-timing/app-report.json`. Sound used SDL
  dummy output; these measurements exclude physical audio devices, Qt display
  presentation, camera buffering and Meet. They are not a glass-to-glass sync claim.
- **155 automated tests pass** after the change. New regressions cover delayed native
  inference, fresh render clocks, cue release after rendering, stale-mask cue
  cancellation, real Goku PCM onset and preference migration. The initial new
  timing/default tests failed on the old implementation and passed after the fix.
  The missing-model traceback remains an expected injected test failure.
- Rebuilt Windows onedir EXE passed packaged model/audio and UI self-tests. The
  bundled Goku MP3 still matches the original SHA-256. Final EXE SHA-256:
  `cac7852516bcf775ffd50072d9812b6deb7386b7fa9a196e28b5b71a5d111979`.

## Previous: faster orb web and supplied thwip audio, 2026-10-30

- Replaced three intersecting web sheets with one coherent orb web: 20 radial
  tension lines and 25 rings of curved, inward-sagging links. The supplied images
  guided the geometry; no reference pixels, checkerboard or watermark are assets.
  Pale silk cores and a thin dark rim remain visible on both light and dark rooms.
  Rendered the contact sheet, light/dark backgrounds and actual app output and
  visually inspected them. Near-zero-alpha holes now cover ~47% of 960x540 output;
  the open structure follows the new references rather than the former dense mesh.
- Default complete animation is 0.65 s (previously 2 s), with cubic spreading and
  a roughly 70 ms outbound strand. Recognized-pose hold is 0.09 s, still requiring
  separate observations. Owner isolation, tracking recovery, bystander protection,
  clean shared video and explicit reveal behavior are retained.
- Preferences v1 migrate to v2 once. The previous default Spider duration of 2 s
  becomes 0.65 s; different custom durations and other values are preserved.
  Current-format preferences can still explicitly choose 2 s without remigration.
- Added the supplied MP3 to desktop and legacy gesture/manual triggers and the
  offline bundle. `assets/spider-web-thwip.mp3`, 12,890 bytes, SHA-256:
  `a6514f5a0dfb59e39c31d632183f39eebb772207e749c91de5900261d3baa3dc`.
  It is a byte-for-byte copy of the user's file. Startup decoding trims 168.91 ms
  of quiet lead-in in RAM, retaining 10 ms before the attack. Playback lasts ~0.641 s.
  No file is rewritten and the track is preloaded before camera startup. The sound
  plays once per accepted shot; held poses or tracking recovery do not replay it.
  Audio failure is nonfatal in the desktop worker, as with the other sound modes.
- **151 automated tests pass**, including the actual MP3's RAM trim/dummy playback,
  one-shot gesture/manual audio behavior, worker sound choice/cleanup, legacy clean
  transport, updated open-mesh holes/live video, faster trigger and v1/v2 migration.
  Two old assertions (2-second default, >65% dense-mesh coverage) were updated to
  the intentionally changed behavior. No failing tests remain; the missing-model
  traceback continues to be an expected injected test case.
- Real offscreen UI/worker/models on the supplied pose: auto-verified at 8.424 s,
  sound start at 8.703 s, vanishing reported at 8.768 s, complete at 9.416 s (~0.648 s
  between reported effect states). Exactly one sound played and no user commands
  were injected. Sound used SDL's dummy device; physical speaker listening was not
  performed. Report: `.diagnostics/spider-revision/app-report.json`.
- Ten-second replay with actual models, 960x540, source paced at 30 FPS, DirectML 1:
  27.03 fresh rendered FPS; pipeline p50/p95 22.87/54.96 ms, post-read → output
  41.98/69.93 ms; sampled RSS 832.1 MiB. These are local still replay measurements,
  not physical webcam or Google Meet measurements.
- Rebuilt the Windows onedir bundle. Packaged model/audio self-test and offscreen
  UI self-test both passed; the bundled thwip MP3 checksum matches the supplied
  original. EXE SHA-256:
  `36b6afb02ffa9274b1135e30c2213ae926234e1d42831faac2a5422d92143238`.

## Previous Spider Web implementation, 2026-10-30

- Added `spider` mode to desktop, CLI and legacy menu; preserves the three existing
  modes, sounds, shortcuts and shared preview/virtual output. A default two-second
  duration is adjustable and ordinary settings migrate without resetting old values.
- The web-shoot pose is index/little fingers extended with middle/ring curled;
  thumb is optional. Geometry is checked in image/world coordinates, including
  mirrored/rotated hands. Recognition requires a short stable hold; fallback IMAGE
  attempts are bounded to one per call. The VIDEO stream keeps its timestamps.
- In the desktop flow, only the verified owner's neutralized crop reaches the hand
  model. The detected palm is mapped back through crop/rotation to output coordinates.
  Manual `V` / Biến mất uses the target torso as its fallback origin.
- A silk shot expands into a full-frame web of intersecting curved strands with
  highlights and true small holes. It remains until R / Hiện lại. During the wipe
  the target blends into the clean plate; afterwards holes show the live composite,
  including room motion outside that mask. Bystander pixels are restored after the
  entire overlay. Ambiguity reveals raw video; original-owner recovery restores the
  same web/progress. Explicit reveal clears the mesh and any pending recovery.
- Mesh geometry is generated once during model loading and cached by resolution;
  a subsequent trigger reuses it (about 0.02 ms for constructing the shot wrapper
  in one probe), avoiding the initial ~96 ms generation on the trigger frame.
  Rendering a fully spread mesh measured roughly 5 ms in an isolated 960x540 probe.
  Near-zero alpha holes occupied about 6% of the default-resolution mesh; much of
  the remaining thread edge is also partly transparent. The mesh is not a solid wipe.
- Real-model test on the supplied web-pose photo succeeded after owner masking;
  separate supplied hands-down and thumbs-up photos did not fire. Full offscreen Qt
  + actual worker/models auto-verified the person at 8.55 s, began web disappearance
  at 8.91 s and reached the persistent web at 10.98 s, with zero selection/vanish
  commands injected. It remained locked through the measurement interval. Images
  of the intermediate and final UI were rendered and visually inspected.
- Ten-second replay measurement at 960x540, source paced at 30 FPS, DirectML device 1:
  average fresh output **25.73 FPS**; pipeline p50/p95 24.54/57.93 ms; post-read →
  output p50/p95 43.46/72.82 ms; sampled process RSS 834.8 MiB, CPU 191% using
  one logical core =100%. This is a still-image replay with actual models/render,
  not a physical-camera/Meet FPS or sensor-to-display latency claim. Report and
  inspected images: `.diagnostics/spider-web/app-report.json`, `app-complete.png`.
- **149 automated tests pass**: pose/false-positive cases, mirrored/rotated geometry,
  bounded retries, owner-only pixels, holes/live video, bystander protection, reveal,
  interrupted-web state, old/new preferences, UI/shortcuts, all previous modes and
  clean preview/virtual transport including the legacy web path. The missing-model
  traceback remains an injected, expected test case.
- Rebuilt Windows onedir bundle passed both packaged model/audio self-test
  (including the fourth mode and procedural web render) and offscreen UI self-test.
  EXE SHA-256:
  `a2c773d6d168da09905df2066c76d93fefcb30c2ea3fc14637dc05e0c47b1f5f`.
- No additional model, cloud service, sound track or recording feature was added.
  The prior unseen-background/inpainting limits remain. Physical hand variation,
  fast motion, crossings, sustained use and Google Meet still need live checks.

## Current: FPS, automatic face verification and false overlap, 2026-10-30

### Follow-up: user-supplied Goku teleport audio

- Copied `E:/goku-teleport-sound.mp3` unchanged to
  `local_app/assets/goku-teleport-sound.mp3` (74,742 bytes, 3.109 seconds).
  SHA-256: `016f80fef8bfae56faee13285594b64bff916816a70348ceff10ff3630a351a9`.
- Reused the preloaded asynchronous audio player for Teleport in desktop and
  legacy modes. It plays once on accepted disappearance; desktop gesture/button
  triggers share that path. Reappearance, held poses and tracking recovery do not
  replay the clip. Naruto retains its original track; Normal has no sound.
- Audio is local speaker/headphone output, not a virtual-camera audio stream.
  The clip and existing MP3 decoder are included in the offline Windows spec.
- 139 tests pass. Coverage includes held-pose/no-repeat/return/manual triggering,
  Teleport asset choice and audio cleanup in the worker. Actual MP3 preload and
  playback succeeded with SDL's dummy audio driver; physical speaker listening and
  a live meeting were not performed. Model self-test now decodes both tracks using
  dummy audio without opening a physical audio device.
- Rebuilt Windows EXE passed both packaged model/audio and UI self-tests. Bundled
  MP3 checksum matches the original. EXE SHA-256:
  `03b0a5e12a438e832b989fb708f7d8a0b081504f0be1c34f31aab3384bd71fc1`.

The FPS/identity measurements below precede this small audio change.

This section supersedes the historical click-selection and body-only acquisition
behavior below. No physical-camera, driver, antivirus or Windows-permission changes
were made during this follow-up. Source, project venv and development bundle changed.

Confirmed findings and fixes:

- The previous tracker treated bounding-box IoU >0.12 as overlapping people. A
  deterministic repro with disjoint body masks and overlapping boxes rejected the
  target. The guard now measures actual mask intersection; boxes alone do not
  imply overlap. The latest supplied screenshot returns one RTMDet person and one
  face, and can be locked with the new guard. That still image does not establish
  whether the old warning was caused by a duplicate or an earlier frame.
- Duplicate instance masks sharing one observed face are merged conservatively;
  distinct observed faces are never merged. Two faces in one mask, or a face not
  assigned to any recent mask, prevent hiding until masks separate/update. A true
  ambiguous crossing temporarily reveals everyone. A deterministic pipeline test
  confirms automatic recovery of the same owner and preservation of the bystander.
- The original serial CPU pipeline blocked video on every model call. Capture,
  instance inference and render now have independent latest-value slots. The
  inference thread has one in-flight call and one replaceable input, never a growing
  queue. A test blocks inference while 11 camera frames arrive and verifies that
  video continues. Another verifies that obsolete inference inputs are discarded.
- DirectML is enabled for Windows with CPU fallback. Startup probes two adapter IDs;
  the actual measured backend here was DirectML device 1. This does not identify
  the GPU brand. Preprocessing stays float32; compositing blends only feather pixels,
  and background/color work no longer allocates full-frame float64 temporaries.
- Between instance results, low-resolution flow projects masks onto current video.
  Results older than 250 ms, failed flow consistency or ambiguous faces cannot
  authorize hiding. Invalid projection stays invalid until a new instance result.
  Stale masks also cannot update the background. Current video is still displayed.
- YuNet/SFace establish a reference from one clear person automatically, then verify
  the same person after loss. The fixed reference survives worker/effect restarts
  in RAM only, never changes to the remaining bystander, and is erased on app exit
  or the advanced reset action. There is no name, identity database, training,
  image persistence or upload. UI click callbacks and selection buttons are gone.
- Interrupted vanishing/vanished states resume only after the original reference is
  verified over several observations. A different face leaves everyone visible.
  Teleport recovery keeps the gesture latched until the hand is lowered, so a
  continuously held pose cannot immediately toggle the effect back off.
  Explicit **Hiện lại** cancels pending recovery. Confirmed scene changes still
  require rebuilding the plate; identity verification cannot repair a moved camera.

Verification:

- **138 automated tests pass**, including all previous effect/output checks and
  new mask-overlap, identity, async, stale-mask, motion-projection and Qt cases.
  The missing-model traceback printed by one test is an injected expected failure,
  not an installed-model failure. No new failing tests remain in this suite.
- Real-model local test on the supplied images: initial owner acquired, absent
  owner not replaced, a different face rejected, original owner recovered without
  clicks, fixed reference unchanged. SFace cosine on the returning photo was 0.898;
  the negative diagnostic face was 0.129. Two photos and one negative sample are
  functional checks, not an accuracy/FAR/FRR evaluation. Report:
  `.diagnostics/session_identity_report.json`.
- Full offscreen Qt + actual worker/models: automatic owner verification, real
  thumbs-up gesture, 6-pixel output jitter during the effect, complete Normal
  disappearance, then 15 seconds continuously hidden. No worker selection/vanish
  commands were injected. No overlap/scene warning or target loss occurred in this
  run. Report: `.diagnostics/auto-follow/report.json`.
- The UI screenshot from that run was inspected: controls and FPS stay in the
  panel, embedded output agrees with the vanished state, no manual selection action.
  Estimated background still visibly distorts the never-seen chair/body region.
  This follow-up does not claim exact background reconstruction.
- Rebuilt the offline Windows onedir bundle and passed both packaged
  `--self-test` (including YuNet/SFace graph initialization) and `--ui-self-test`.
  Verified the bundled face models/licenses, `DirectML.dll`, ORT license and
  third-party notices. CPU-only adapter smoke check also passed on black input;
  physical GPU-device-removal recovery remains a manual check. Bundle: 510.1 MiB.
  EXE SHA-256 before the audio follow-up:
  `e1d8bdc3f47701c6649135e9a0372df8cfd7e8efe6d295b2dd4e726a594971a0`.

Measured on the same Ryzen 7 6800H workstation at 960x540:

| Scenario | Measurement |
| --- | --- |
| Old serial CPU, hidden, provided still, 35 iterations | 6.62 iterations/s; total p50 150.44 ms, instance p50 93.99 ms |
| Optimized serial DirectML + face verification, 120 iterations | 16.96 iterations/s; total p50 57.19 ms |
| Async actual app, replay source paced at 30 FPS, hidden for 15.04 s | 416 fresh rendered frames, average **27.66 FPS** |
| Async instance adapter | p50 30.40 ms, p95 32.60 ms |
| Async pipeline render | p50 19.23 ms, p95 57.63 ms |
| Capture read timestamp → shared output | p50 35.89 ms, p95 70.20 ms, p99 79.99 ms |
| Sampled resource use | 809.3 MiB process RSS; 206.1% CPU with one logical core =100% |

These are local still-image/replay measurements with actual inference/render, not
physical webcam FPS, fast-body-motion throughput, VRAM, glass-to-glass latency or
Google Meet performance. The CPU baseline and final async app differ in more than
one optimization; do not present their ratio as a GPU-only speedup. The first
replay harness used relative waits and itself supplied only ~21 FPS; it was corrected
to absolute-deadline 30-FPS pacing before the reported final run. Virtual-frame
repetition is not counted as fresh rendering. Main controls now show measured
camera/video FPS and GPU/CPU; detailed diagnostics retain p50/p95/p99 and RAM.

Remaining real-world checks: two people crossing/occluding repeatedly, covered and
profile faces, similar faces/clothing, bad lighting, new camera viewpoint, fast
motion, unplug/replug, driver failure/CPU fallback, sustained use and Meet from a
second endpoint. Face thresholds are provisional; covered/small faces may delay
recovery and similar faces remain a risk. The app does not promise verified legal
identity, spoof resistance, perfect bystander separation or privacy protection.

## Historical investigations and earlier baselines

## Black preview startup investigation

The user reports that Windows Camera continues showing video before, during and
after VanishCam. Do not interpret the MediaPipe XNNPACK / feedback warnings as
evidence that the webcam or Windows permissions are broken.

Reproductions on this workstation:

- DirectShow blocked in camera open (bounded diagnostic subprocess timed out).
- A native Media Foundation probe initially read a 640x480 frame successfully.
- Setting width 960 followed by height 540 blocked inside the driver's height
  setter. Qt's device-format enumeration does not list 960x540 as a native mode.
- Subsequent native probes sometimes returned Windows error `0x8007001F` at
  frame read. Alternate OpenCV 4.12, Qt capture and experimental MediaCapture
  probes did not establish a reliable live stream in the diagnostic context.
- Windows desktop-camera consent registry values inspected were Allow. No camera
  permissions or driver settings were changed. No diagnostic video was saved.

Implemented regression fixes:

- Prefer Media Foundation, then Automatic, with DirectShow last.
- Keep native camera format; remove width/height/buffer/FPS property writes that
  could block before the first frame. Fit output to the requested dimensions in
  memory, with aspect-preserving letterbox, shared by preview and virtual camera.
- Put the error/progress message directly below the camera button, visible without
  scrolling, and print worker exceptions to the terminal.
- Add a first-frame watchdog rather than waiting indefinitely without a message.
- Explain an empty image-background path while still displaying the live camera.

93 automated tests pass after these changes. This is a startup compatibility fix
with live verification still pending, not a claim that every webcam driver now
works. Retest the rebuilt EXE in the interactive desktop with Windows Camera
closed so camera sharing/exclusive ownership does not confound the result.

### Follow-up: dropdown contrast and continuing first-frame failure

- Combo popup lists inherited the Windows dark palette while QWidget text was
  forced dark. Fixed the popup stylesheet and application palette. Qt's default
  combo menu delegate also forced dark selected text; a styled item delegate now
  respects the light selected text. Regression injects a dark system palette and
  checks actual rendered text pixels, not just palette values. All 94 automated
  tests pass; the rebuilt EXE must still be checked separately from live capture.
- Native Windows MediaCapture initialized and started a frame reader but raised
  its asynchronous Failed event with code 2147942431 (`0x8007001F`), "A device
  attached to the system is not functioning." This reproduction does not load the
  VanishCam models or processing pipeline. It is not a successful live-camera test.
- 360 Total Security appeared in Security Center registration, but its registered
  executables were absent and no corresponding processes/services were running.
  There is no evidence to attribute this failure to 360; no AV settings changed.
- Independent FFmpeg/DirectShow probes also failed to connect the capture pin.
  Diagnostic-only packages/artifacts remain outside the distributable.
- At this stage the dropdown fix was complete and camera capture remained
  unresolved. The subsequent user recording below shows video working in the
  app; this must not be inferred from the model self-test or UI self-test.

### Follow-up: video works but disappearance is blocked

- The user's 4.37-second screen recording shows live camera video, Naruto mode,
  a disabled disappearance button, white (unselected) detection boxes and a
  camera-movement warning. Saved preferences confirm `background_source=image`
  with an empty image path. No valid background exists in that setup.
- Reproduced: after the missing-image message, `Pipeline.process` still ran the
  scene guard without a plate. A later scene warning could hide the actual setup
  error. Now the guard runs only while a valid plate exists; it still invalidates
  real camera/light changes for an existing plate. The recording starts after the
  warning, so it cannot prove what triggered the original motion estimate.
- Selecting without a background now explains the missing setup step. The panel
  offers an explicit **Dùng nền tự tạo** recovery button above the selector and
  step-specific guidance: prepare a plate, explicitly select, then trigger.
- A new interaction test confirms that clicking the clean preview already worked.
  No missing preview-click connection was found; an earlier conversational
  inference to that effect was incorrect.
- Offline replay: crop the clean preview from the user-provided screen recording,
  sample 33 frames at four recorded frames per step, run the real instance model,
  MediaPipe tasks and pipeline with replay timestamps. With automatic background
  and one explicit selection, the existing gesture activates Naruto at about
  1.33 s and reaches `vanished` at 2.8 s, with tracking locked through 4.27 s.
  No manual disappearance trigger or gesture mock was used. This verifies the
  supplied gesture/functional path, not live-camera timing or Meet transport.
- Automatic hole filling still visibly estimates the hidden wall/chair. That
  quality limit is separate from the blocked trigger; no exact reconstruction
  is claimed. Diagnostic replay images/reports stay local in `.diagnostics` and
  are not bundled. The original recording and preferences were not modified.
- All 99 automated tests pass after the setup/recovery changes, including the
  missing-image warning, explicit selection, recovery and clean-preview click.

## Selection and desktop UX follow-up, 2026-10-30

- The later screenshot has a valid automatic plate but no locked target. The
  screenshot alone cannot prove whether a click occurred. A deterministic worker
  regression nevertheless reproduced a real race: a recent frame-1 click was
  discarded after frame 2 replaced the single preview slot.
- Selection now hit-tests a bounded four-frame history of the exact displayed
  frame, accepting anchors only within 400 ms of capture. An expired/unknown/future click
  never falls back to the latest person. The anchor retains its actual capture
  timestamp; association, overlap, appearance and stale-result checks still apply.
- **Chọn người này** is an explicit selection action, available only for exactly
  one detected person and a fresh input. It is not automatic selection or identity
  reacquisition. Multi-person scenes require clicking the intended person.
- A real UI/worker trial also exposed the old capture published at completion of
  a slow background build. Selection eligibility now uses capture age, not just
  completion age. State changes publish each output; resource sampling remains
  throttled to once per second.
- The three-stage journey and copy live in `ui_state.py`. Loading and effect
  progress, selected-person badges, error/recovery states, one primary action,
  folded settings, meeting setup, and an explicit camera-name copy action are in
  the native Qt panel. A saved empty image choice falls back to automatic on start.
- Changing the physical camera or effect stops/releases the old worker, then
  starts the new choice without retaining a target. Advanced settings expose
  **Áp dụng và mở lại**. The restart regression verifies Stop remains available.
- The embedded view shows the actual processed output while vanishing/vanished,
  rather than confusing raw-person video under an invisibility message. Raw
  selection resumes after reveal/clear. Separate clean preview and virtual video
  still share the same output array; controls and badges never enter that array.
- The clean window is positioned beside the panel when space permits. The main
  action fits at 440x700 with settings folded. Native renders at 125% and 150%
  cover idle, loading, selection, ready, vanished, error and expanded preferences;
  main views have no scroll at 460x760 and no horizontal overflow. Expanded
  preferences intentionally scroll.
- All 109 automated tests pass. The forced missing-model traceback in test output
  is an expected error-handling case, not a failed test.
- A separate offline end-to-end trial uses the latest user screenshot as a
  repeated input source, the real models, actual Qt button click and DesktopWorker.
  One explicit **Chọn người này** click allows the real thumbs-up gesture to reach
  `LOCKED` / `vanishing` / `vanished` in real wall-clock processing. No direct
  pipeline selection or manual disappearance command is injected. Camera and
  preferences are untouched; virtual output is disabled for this trial. Reports
  and screenshots are under `.diagnostics/selection-button` and `.diagnostics/ux`.
  This does not validate physical-camera latency, camera switching, two moving
  people, or Meet/Discord; those manual release gates below remain open.

### Button flicker and cancelled press/release, 2026-10-30

- New regression found after the UX change: `poll()` compared capture age with
  250 ms on every 33-ms timer tick. The same displayed output could switch the
  button from enabled to disabled during mouse-down, cancelling its release and
  losing the click. Prior instantaneous-click checks did not cover this pattern.
- A deterministic native Qt test reproduced the cancellation before the fix. It
  now holds the mouse through several poll ticks and a frame replacement, releases
  once, and verifies one request for the frame at press time. Button visibility,
  text and availability are preserved during a press; output eligibility is a
  fixed property of that result instead of a wall-clock threshold between frames.
- A pending request is shown as **Đang chọn…** and cleared only by its matching
  request acknowledgement (or a stopped/stale/error stream). An acknowledgement
  for another selection cannot finish it. The button chooses a target; it does
  not itself trigger disappearance. The panel copy and tooltip explain this.
- Selection history is now bounded to eight snapshots / one second of eligible
  anchor age. A delayed request must pass every intermediate observation through
  the unchanged conservative tracker, up to the current detection. Each gap must
  stay within 400 ms. Missing detections, overlap, unsafe detector saturation,
  missing anchors or expired continuity reject selection; the worker never jumps
  directly from an old click to the latest lone person. Current-frame 250-ms
  compositing/gesture checks remain unchanged.
- All 113 automated tests pass, including the press/release, correlated request
  acknowledgement and intermediate tracking-loss/overlap/saturation cases.
- The real-model offline UI/worker trial now presses, holds for 220 ms while Qt
  timers and processing continue, and releases once. The displayed frame advanced
  from 14 to 16 during the held press; the original frame stayed pinned, exactly
  one selection was acknowledged, the UI left pending, and the real thumbs-up
  reached `LOCKED` / `vanishing` / `vanished`. The input is still the supplied
  screenshot, not a physical-camera / Meet test. See the local report in
  `.diagnostics/selection-button/report.json`.

## Automatic tracking and interrupted-effect follow-up, 2026-10-30

This supersedes the explicit-button interaction described in the historical checks
above, following the user's request to remove that step.

- The two latest screenshots show a valid camera stream with a camera-movement
  invalidation message. They prove why the effect was cancelled, but do not reveal
  the preceding motion sequence. Alternating these two images with their real
  instance masks did not reproduce the old warning; do not assert that the physical
  camera certainly stayed still from those still images.
- New deterministic repros exposed two weaknesses in the old guard: a one-frame
  two-pixel shake at 320x180 invalidated immediately, and a controlled 0.06-pixel
  affine-fit bias accumulated into a false movement warning on an unchanged room.
- SceneGuard now compares against a fixed plate reference, checks forward/backward
  flow, masks expanded foreground bounding regions / letterbox edges, requires
  distributed room inliers, and confirms coherent motion across multiple frames.
  At the analysis resolution, small translations below roughly three pixels are
  tolerated; persistent motion, scale over 2.5% or rotation over 0.02 radians can
  invalidate. Large, well-supported movement confirms faster. Tests cover sustained
  translation, zoom, rotation, local body/chair-region motion and small jitter.
- A single-person acquirer uses the existing instance detector and conservative
  tracker, requiring confidence >=0.55, at least three observations and 450 ms of
  stability. It is armed only for initial acquisition / a newly prepared scene.
  Once a target is lost, ambiguous or interrupted, it never automatically switches
  to a remaining person. Clicking the intended person still works as an override.
  This is temporary visual tracking, not face identity recognition or enrollment.
- The selection button and its pending/request/ack UI path were removed. The main
  flow is now camera/background -> automatic tracking -> gesture/manual effect.
  Existing effects, gesture models and shared clean output remain in use.
- All 122 automated tests pass. Obsolete button-specific tests were replaced by
  automatic-flow tests; the missing-model traceback is still an expected test case.
- Real-model offline UI/worker scenario using the two latest supplied screenshots:
  auto-acquired the person at about 7.0 s from startup, remained locked with hands
  down, recognized the subsequent thumbs-up and began disappearing at about 8.8 s.
  A six-pixel output translation (two pixels at analysis resolution) was injected
  during the effect and actually processed. The full Normal effect finished at
  about 12.5 s without losing tracking or invalidating the plate. No selection,
  vanish or other worker command was injected. The local report is
  `.diagnostics/auto-follow/report.json`. This is not live webcam / Meet validation.
- Insufficient room texture means motion is unknown, not proven stable. Real camera
  movement, illumination changes, stale inference, occlusion and ambiguous people
  can still interrupt hiding. New background holes remain estimates; no new model,
  cloud service, video recording feature or exact reconstruction promise was added.

## Baseline and preservation

- Workspace was not a Git checkout. Existing source/assets were inspected in place;
  unrelated `run3.py`, face/hand assets, audio and sprite were preserved.
- Original suite: 49 tests, 47 passed; two existing MultiView tests expected a
  complete fallback scan in one frame. Tests now verify bounded attempts and
  eventual discovery across successive frames, matching the existing implementation.
- Video transport tests now explicitly provide a known plate when mocking a
  full-frame person mask. Background tests separately verify that such input is
  rejected rather than silently retained as a clean background.

## Automated results

- Initial MVP: 88 unit / synthetic pipeline / offscreen Qt tests passed, including desktop
  worker cleanup and identical output publication to both sinks.
- Source model/resources self-test passed for all three gesture/effect modes.
- Desktop UI self-test passed, including exact default settings round-trip.
- Instance inference on a public two-person sample returned two separate masks.
- Full real-model + pipeline integration passed in all three modes on a separated
  two-person image composite, checking the bystander's pixels and live room.
- Specialized top-20 ONNX outputs match the source's first 20 detections, labels
  and masks (tolerance 1e-5) on black input, the two-person sample and an OpenMMLab
  scene image. This small sample check is not a COCO accuracy evaluation.
- Native UI was rendered and inspected at 500x900, plus minimum-width overflow
  and video click-coordinate tests. The selector may show boxes; clean preview
  pixels are tested to contain video only. Scroll exposes advanced/status controls.
- Final onedir Windows build and both packaged model/UI self-tests passed on the
  development workstation. Bundle size: approximately 443 MiB unpacked. Re-run both
  packaged checks after any source or model change before shipping:

```powershell
local_app\dist\VanishCam\VanishCam.exe --self-test
local_app\dist\VanishCam\VanishCam.exe --ui-self-test
```

## Measured CPU adapter baseline

Host: Windows 11 (10.0.26200), AMD Ryzen 7 6800H (8 cores/16 threads), approximately
15.3 GiB visible memory, Python 3.10.11, ONNX Runtime 1.23.2, four inference threads.
One local two-person image resized to 960x540, three warm-up iterations, 30 timed
iterations, RTMDet-Ins tiny top-20 CPU specialization:

| Measurement | Result |
| --- | ---: |
| Adapter p50 | 118.31 ms |
| Adapter p95 | 136.19 ms |
| Adapter p99 | 145.53 ms |
| Adapter iteration rate | 8.4 / second |
| Process RSS sampled after model release | 93.1 MiB |
| CPU, 100% per logical core convention | about 402% |

These are instance-adapter measurements, not complete-app FPS, peak RAM, virtual
camera rate, webcam glass-to-glass latency or Meet latency. Gesture fallback,
semantic background exclusion, render, capture and UI add work. Original top-100
development runs ranged around 160-266 ms with other build activity, so those
runs must not be used as a controlled speedup ratio.

Reports from this workstation are in the project's `.diagnostics` directory.
The public image samples there are diagnostic inputs, not bundled product assets.

## Historical runtime safety decisions (initial MVP)

- Initial stable single-person acquisition is automatic; multi-person scenes and
  recovery from tracking loss require an explicit click. No enrollment or face
  identity matching is used.
- Bounding-box overlap over 0.12, weak association, appearance mismatch, tracking
  gaps over 400 ms, or a detection result older than 250 ms clear selection.
- High-confidence saturation of the top-20 output also clears selection.
- These provisional conservative thresholds prioritize not switching identities.
  They may reveal the target early. Clothing similarity and detector errors remain
  limits; this is not a privacy product or a proof of identity.
- Background is invalidated for detected global camera motion or persistent
  large lighting changes. Small exposure compensation is limited to observed
  background pixels. Low-texture scenes can prevent motion detection.
- Automatic backgrounds track observed vs estimated pixels. TELEA remains the
  hole-fill fallback; large never-seen regions can still be visibly wrong.
- Shadows outside the target mask and masked-out/occluded body details are not
  guaranteed to be removed. No generative background model was added.
- No camera-frame persistence, uploader, cloud inference or recording feature.

## Manual release gate (not yet completed)

Repeat each risky two-person scenario at least ten times for Normal, Naruto and
Teleport. Mark each result explicitly rather than inferring it from unit tests.

- [ ] Physical camera at requested 960x540: record actual resolution/backend/FPS.
- [ ] A selected, B enters/exits: only A disappears; B cannot trigger gestures.
- [ ] One hand from A plus one from B never triggers Naruto.
- [ ] A/B cross, overlap, separate, or wear similar clothing: no identity switch;
      ambiguity reveals the scene; only the verified original owner can be
      reacquired automatically after separation, with no click.
- [ ] A leaves / is fully occluded, B occupies the old location: B stays visible;
      returning A must be face-verified automatically before the effect resumes.
- [ ] Fast arm/torso movement, sitting/standing, hair and chair edges: compare
      automatic vs empty-room plate; note leaked body and lost furniture.
- [ ] People/fan moving outside target continue during every effect phase.
- [ ] Light on/off and gradual exposure changes; camera translation/rotation/zoom;
      low-texture rooms and moving backgrounds: verify invalidation/recovery.
- [ ] Camera unplug/busy, missing model, OBS driver absent/busy/send failure:
      useful action shown, both sinks cleared, resources released on stop.
- [ ] Start/stop and mode/camera changes at least 20 times; 30-minute stability run.
- [ ] OBS Virtual Camera in Meet, observed from a second endpoint; disable Meet
      background effects, check colors, mirroring, lag and absence of panel/text.
- [ ] Discord and optional OBS Window Capture of only `Webcam - Preview`.
- [ ] Clean Windows account without Python, offline, non-admin, Unicode paths,
      DPI 125%/150%, model DLLs/plugins and audio decoding.
- [ ] Whole-app stage p50/p95/p99, capture/processed/sent/repeated frames, CPU,
      peak working set and memory growth. Do not advertise FPS before these pass.
- [ ] Distribution notices / license obligations reviewed for the actual bundle.

For end-to-end latency use an external stopwatch/LED and a second recording or
observer; post-`read()` timestamps omit sensor/driver buffering. No recorder needs
to be added to VanishCam for this measurement.

## Doctor Strange combined effect, 2026-10-31

- Unified desktop choice: `mystic`; old saved `cloak` / `void` modes migrate to it.
  `DOCTOR_STRANGE.bat` launches the built executable directly in this mode.
- Local GLB preparation produces three UV-textured cloak mesh views and 84 portal
  spark frames, plus three WAV excerpts from the user's MP4. Source SHA-256 hashes
  and embedded author/license metadata are preserved in `assets/mystic-sources.json`.
- `python -m unittest discover -s local_app -t . -q`: 185 tests passed, including
  temporal claps, circles in both directions, portrait/landscape coordinates,
  fast flicks versus slow waves, portal branch priority, interrupted drawings,
  manual actions, bystander protection, one-shot audio, tracking interruption,
  preferences migration and the unified Qt mode/action states.
- Source `--self-test`: passed local model initialization, audio decoding and
  renderer checks without opening the physical camera.
- Rebuilt `dist/VanishCam/VanishCam.exe`; packaged `--self-test` and
  `--ui-self-test` both passed. The executable includes the new model archive,
  all three sound cues and source attribution, with no extra runtime install.
- Camera-free renderer preview: `.diagnostics/mystic/doctor-strange-preview.mp4`,
  H.264/AAC stereo, 960x540, 16.5 seconds, showing portal / left / right branches.
  Visual QA used a generated mannequin and room, not a recorded webcam subject.
- Renderer-only sample of 396 synthetic 960x540 frames, OpenCV with two threads:
  median 8.5 ms, p95 27.9 ms. This excludes camera, inference, matte refinement,
  identity matching and meeting transport, so it is not an end-to-end FPS claim.
- Cloak is CPU-composited 2.5D with live cloth deformation and silhouette-based
  shoulder fitting. No full 3D skeletal/cloth physics simulation is claimed.
- Physical clap recognition, live shoulder alignment, different clothing/light,
  and real OBS/meeting behavior remain unverified on a live user in this revision.

## Cropped shoulder fit and real gesture replay, 2026-10-31

The earlier 2.5D revision's synthetic full-body tests did not cover seated users
or real low-FPS hand detection. A screen-recording replay reproduced both faults:
the old collar changed 7,474 pixels inside the measured face rectangle, and the
old detector recorded zero clap events. Matte-only isolation reduced two-hand
detections from 37/173 raw frames to 14/173 frames.

Fixes: use actual shoulder joints for model scale/position/tilt, clip the front
collar below the neck line, retain a stable camera view for native VIDEO tracking,
preserve hand context while suppressing bystanders, and allow time-bounded wrist /
recent-hand ownership while the person matte catches up. Clap contact can merge
two detections into one. Circle recognition supports eight uneven low-FPS samples
and retains a briefly missing drawing hand while the other hand remains visible.

- Full suite: 202 tests passed, including new cropped-body, ownership, low-FPS,
  irregular-circle and intermittent-hand cases. Explicit owner reset still clears
  gesture history; a detected bystander remains an unconditional ownership veto.
- Native 10 FPS replay of the user's 17.23-second screen recording detects a
  clap at 7.6 s and a complete circle at 12.7 s.
- Replay through the actual Pipeline, including RTMDet, session face identity,
  target tracking, background/matte and native hand/pose inference: cloak summons
  at 7.6 s, wears at 8.6 s, and portal opens at 14.4 s. Tracking pauses at 10.6 s
  and 14.6 s safely reveal the owner; the same owner is reacquired and the effect
  resumes at 11.1 s and 15.2 s. The clip ends before the resumed suction completes.
- Local diagnostic video/images and observations are under `.diagnostics/mystic-fix`.
  User footage is excluded from the app distribution. The physical camera was
  not opened during these tests; lighting/clothing differences still need live use.
- Runtime controls now expose owned-hand count, shoulder acquisition and partial
  circle progress instead of leaving the user without recognition feedback.
- Rebuilt Windows executable: packaged model/audio `--self-test` and Qt
  `--ui-self-test` passed. The bundled pose model matches the pinned SHA-256.

## Repeated live failures: state gating and garment calibration

The second user recording (38.63 seconds) reproduced the remaining failure at
the actual orchestration boundary, beyond the pure landmark recognizer. The
previous synchronous fresh-mask replay did not represent asynchronous mask lag.
Claps occluded the face, and delayed or fragmented person masks reset gesture
history. Partial portal traces expired after 0.65 seconds. Whole-person histogram
changes were treated as identity loss even when a fresh owner face was present.
The original front-layer mask also reduced the garment to narrow strips.

Changes:

- Observe current camera hands before body-mask and face-occlusion gates, and
  queue clap/circle evidence through brief mask delays. Commit removal only after
  fresh identity and matte checks; clear queued input on explicit reveal or a
  rejected unknown face. Retaining a logical selection during mask lag never
  authorizes removing pixels with that old mask.
- A fresh unique session-owner face confirms an existing body lock; other masks
  remain protected. An owned hand covering the face has a bounded 3-second
  grace, and never updates the stored identity reference.
- Preserve decorative cloak/portal preview while a safe removal matte is pending.
  An unfinished trace lasts 2.2 seconds; a completed circle keeps priority over
  subsequent flick input.
- Judge the complete outward flick relative to the torso, and suppress the
  separation of touching hands. Testing every motion suffix incorrectly labeled
  the end of a repeated clap as an escape.
- Bake the GLB outer surface, calibrate anchors inside the sprite's transparent
  margins, broaden shoulder drapes and taper the open front. Extend torso
  occlusion to a cropped bottom edge to prevent a red strip across the shirt.

New tests exercise the Pipeline/SessionIdentity boundary, simultaneous face
occlusion and a delayed mask, deferred gesture consumption, unknown-face rejection,
protected overlapping fragments, broad shoulder coverage, partial-trace persistence
and repeated-clap versus outward-flick intent. User video and native observation
caches remain local under `.diagnostics/mystic-fix2`, excluded from distribution.

The first end-to-end replay used the new 38.63-second recording at 15 sampled FPS,
with every third/fourth frame in each eight-frame window assigned a 340 ms-old
body mask. No effect button is invoked. The fixed pipeline retains LOCKED owner
tracking after enrollment, summons at 2.60 s, wears the cape at 3.87 s, commits
portal suction at 24.13 s and finishes at 27.73 s. Captured recognition evidence
and state transitions are in `verified/pipeline-observations.json`. Actual measured
processing median/p95 is 64.8/116.1 ms for that local replay, excluding instance
inference; 15 FPS is the replay sample rate, not a live throughput claim.
The recording already contains the user's older manually activated overlays later
in the clip, so live visual alignment on a fresh camera still needs user use.

Pixel inspection subsequently found a separate issue the phase log could miss:
late-mask frames could reveal a face even after phase `vanished`. The pipeline
now obtains a fresh synchronous semantic matte for a verified owner component,
while preserving independent bodies and disabling this fallback with multiple
faces. Face association uses a small
probability core instead of relying on one center pixel; almost wholly contained
face-less detector fragments are deduplicated without expanding the parent mask.
Replay QA now checks output-face detections after disappearance as well as state
transitions. State-only success above was insufficient for release acceptance.

Further native-frame inspection found that RTMDet can label a near-camera hand
as a low-confidence independent person. Masking that label before hand/pose
inference prevented ownership recovery, and protecting it during composition
left a floating hand after disappearance. Weak face-less labels no longer blank
observation pixels. Render protection is lifted only with independently owned
fresh hand landmarks or an owner-associated pose wrist from the last 250 ms,
with size and confidence limits for the latter. High-confidence or face-owned
bystanders remain protected. Hand silhouette padding scales with hand size, and
hand ownership continues to update while hidden. Current owned hands are also
excluded from learning the clean background plate.

The regression suite now passes 229 tests, including hand-only masks missed by
both body models, weak versus strong instance labels, expired hand/wrist data,
and a queued clap starting through a fresh semantic fallback when body results
remain late. Blurred hand edges can extend from an owned hand/wrist into a
changed connected region of the previously observed room. Inpainted room
guesses and unrelated changed regions cannot seed this recovery. The clean
background is estimated from this recording; missing
room content and effects already baked into the input cannot be reconstructed
perfectly. This remains a 2.5D composite, not full 3D cloth simulation.

Release acceptance (`.diagnostics/mystic-fix2/release-acceptance`) replays all
580 sampled frames with the delayed-mask schedule above and no effect controls:
automatic summon at 2.20 s, attached cape at 3.40 s, portal at 24.13 s and completed
disappearance at 26.80 s. Owner tracking remains LOCKED after enrollment; no
output-face detection occurs on any subsequent frame through 38.60 s. Visual
inspection includes 4.00, 24.80, 26.90, 28.53 and 34.40 s, covering the former
near-camera hand remnants. The local demo export is
`.diagnostics/mystic-fix2/doctor-strange-auto-replay.mp4`; its two audio cues are
aligned to the recorded automatic stage events. Input already contains older
manual overlays after 15 s, so this is a regression replay rather than clean
camera footage. Windows build, packaged `--self-test` and `--ui-self-test` pass.
No physical webcam was opened for this validation; live latency and new lighting
conditions remain unmeasured. Replay sample rate is not a real-time FPS claim.

## Measure the body before summoning the cloak, 2026-10-31

The next screenshot showed that joint spacing alone still left the garment
misaligned. Two pipeline regressions first reproduced the missing preparation
step: both a clap and the manual summon dressed an unmeasured body. Single-frame
joint detection was never a body measurement. In the recorded seated pose,
shoulder joints were around y=418 while the visible shoulder surface began near
y=350; a uniform sprite transform could not align that surface and the neck.

- A session-local BodyCalibrator measures neck width/base, visible shoulder
  surface above the joints and torso width. It requires at least seven distinct
  fresh pose observations spanning 1.1 seconds, with hands lowered and stable
  geometry. Cached poses, missing anatomy and raised hands cannot finish it.
- Clap and manual summon wait for the measured fit. Pre-measurement clap events
  are discarded. The UI exposes percentage and guidance; **Đo lại cơ thể**
  removes the old garment and starts a new measurement. Reveal retains the fit;
  camera/background/owner reset starts a fresh measurement.
- The GLB-derived surface is warped separately through the neck, shoulder seam
  and lower fabric. Captured ratios follow current shoulder translation, tilt
  and scale; they do not freeze a screen rectangle. A cropped torso keeps its
  hem below the frame, and brief pose loss retains the last measured placement.
- 238 regression tests pass, including before-measurement gating, fresh sample
  count/duration, lowered hands, movement resets, independent neck/seam anchors,
  remeasurement and the actual Qt button/progress states. An offscreen 576x980
  layout render was inspected without opening a webcam or writing preferences.
- Full native replay of all 580 frames in the 38.63-second recording, including
  delayed masks: measurement completes at 1.80 s, automatic clap summons at
  2.20 s, cloak attaches at 3.40 s, portal at 24.13 s, disappearance at 26.80 s.
  No effect control is invoked and no face reappears through the end of the
  recording. Evidence is local in `.diagnostics/cloak-calibration/replay`.
- Before/after fit images and an example measurement UI render are under
  `.diagnostics/cloak-calibration`. The shipped Windows build passes model/audio
  and Qt self-tests. The previously running old version was closed gracefully
  before replacement. This validation did not open the physical camera.

Measurements are proportions of the visible image, not physical centimeters;
full-body dimensions cannot be observed when hips/feet are outside the image.
The renderer remains 2.5D and the existing automatic background has inpainted
regions. Live cloth depth and full 3D wrapping are outside this calibration.

## Replacing the split sprite and measuring the desktop pipeline, 2026-10-31

Another user screenshot disproved the earlier visual conclusion: measuring body
proportions did not fix the flat sprite's disconnected collar, and the live UI
reported 19.4 camera FPS with only 8.5 output FPS. The previous state/gesture tests
were not sufficient evidence for garment fit or desktop throughput.

The collar regression now measures connected red fabric in the actual renderer;
the old sprite produced multiple detached collar components and failed. The
runtime now renders the supplied GLB's 3,481 vertices, 6,043 triangles, normals
and UV texture through ModernGL, with body-relative deformation and depth-based
occlusion. Face protection is independent of segmentation probability: a second
failing test found fabric could otherwise show through holes in the face matte.
Both tests pass with the new mesh. Fresh owned hands also occlude the garment.
The original asymmetric front panels, lining and gold clasp are preserved.

Performance investigation used native models with a local recording, cProfile
and the actual DesktopWorker. The initial synchronous pipeline median/p95 was
97.8/184.0 ms; native hand/pose calls, duplicate full-frame hand dilation, removal
work during ordinary wearing and background learning all contributed. Cropped
hand work, one cached hand mask per frame, freezing background learning during
the effect and omitting removal refinement for decorative stages brought the
same pipeline median to 64.5 ms. Desktop testing then revealed the remaining
blocking native inference. Hand/pose inference now has a latest-input worker;
events are bounded, age checked, consumed once and invalidated across reset.
Single-face embeddings can be reused for at most 160 ms only with very small
aligned-pixel change and strong geometric continuity. Changed/multiple faces
require fresh inference. The GPU also evaluates the portal body-bend field;
comparison against the CPU deformation passes the pixel error checks.

Paced real-time replay feeds the actual desktop worker from the supplied 30 FPS
screen recording, with model inference, asynchronous mask projection, tracking,
identity, native hands/pose, compositing and publication all enabled. Background
is prepared before playback so setup does not consume the recorded gestures.
The virtual camera/audio devices are disabled for this benchmark. Output counts
refer to distinct newly completed frames, not repeated virtual-camera sends.

- Several wearing runs measured roughly 22–26 fresh output FPS. The complete
  37.5-second replay measured 16.2–17.2 FPS overall. Drawing, suction and removal
  remain slower; this is not a promise of constant 30 FPS.
- Automatic measurement, a detected clap, complete circle, portal suction and
  persistent disappearance completed through the desktop worker without effect
  controls. The first fast clap is not consistently detected; later repeated
  claps in the recording summon the cloak. Some hand/face occlusions still cause
  conservative verification pauses and resumption before disappearance. No
  output-face detections occur after completed disappearance. Timing/state
  evidence is under `.diagnostics/mystic-3d-performance/final`.
- The separate GPU mesh render measured about 1.6–2.4 ms on the AMD adapter;
  that figure excludes tracking, models, capture and transport.
- 248 tests pass, including disconnected collars, face-matte holes, hand
  occlusion, CPU/GPU bend agreement, asynchronous inference/reset, bounded face
  cache and removal-work suppression while wearing. The Windows package passes
  GPU mesh/suction/model/audio and Qt self-tests with bundled WGL dependencies.
- The camera advertises MJPEG 1280x720 at 30 FPS; YUY2 at that resolution advertises
  10 FPS. Direct physical-camera probes in this session returned no image (HD
  graph connection failure and native-read timeout). Probe children were stopped.
  Physical capture FPS therefore remains unverified; recorded-input FPS must
  not be reported as a live camera measurement. Exposure/driver settings were
  not changed blindly.

Local before/after images are `cloak-3d-comparison.jpg` and `cloak-3d-after.jpg` in
that diagnostic directory. Original reference files remain unchanged and user
recordings are excluded from the distribution. The mesh renderer models cloth
movement with vertex deformation, not a full cloth-physics solver. CPU sprite
fallback is retained and identified in the UI if GPU context creation fails.

## Portal is independent of the cloak, 2026-10-31

The user clarified that drawing a portal must work before summoning any cloak.
The prior sequence incorrectly blocked this in three places: ready-state motion
only evaluated claps, garment measurement gated all effect input, and the portal
renderer always dressed the wearer. Four failing regressions reproduced those
dependencies before the change.

- Ready-state hands now track circles as well as claps. Circle history survives
  the ready-to-drawing transition; a flick remains exclusive to a worn cloak.
- Portal readiness depends on verified owner tracking, valid background and a
  current matte. Garment measurement only gates summoning the cloak. Manual
  **Mở portal** is independent of **Gọi áo choàng**, including while measuring.
- A bare effect explicitly carries `wear_cloak=False`. Its trace, preview and
  suction never call the cloak renderer or play cloak/pull cues. Abandoning an
  incomplete bare trace returns to the camera. A worn cloak is preserved and
  sucked into the portal when the user chooses to wear one first.
- 254 tests pass, including both circle directions from ready, circle continuity,
  portal before garment measurement, manual portal, renderer exclusion, trace
  cancellation, owner gating and the two independent Qt actions. Existing clap,
  cloak fit and portal-priority checks still pass.
- Actual desktop-worker replay uses the circle portion (20–29 s) of the supplied
  recording with native hand/pose inference, tracking and identity. No effect
  commands are issued. It reaches drawing, portal and persistent disappearance,
  with no summoning stage, no worn-cloak flag and no cloak/pull audio. Output-face
  checks remain clear after disappearance. Evidence is under
  `.diagnostics/portal-independent/native`. The input already contains historical
  manually baked overlays, so visible source clothing is not proof of a new
  runtime garment; the renderer exclusion tests and state/audio checks verify it.
- Windows build passes packaged GPU/model/audio and Qt self-tests. No cloud AI
  provider, key storage or camera upload was added. The current local MediaPipe
  pose model remains the body-measurement source.

## Initial owner acquisition with background people, 2026-11-04

The reported screenshot shows a foreground user and two back-turned people.
Replaying the preview through native RTMDet/YuNet and SessionIdentity found three
separate body instances and one face, without unsafe face associations. The old
`len(people) == 1` enrollment gate rejected every observation, including at 60 s,
without computing any face features. This was an enrollment-policy stall.

- Enrollment now permits a clearly dominant foreground person after the existing
  three consistent face samples over at least 350 ms. The face must occupy at
  least 2% of the frame and have at least 2.25 times the area of any other face;
  the visible body must have at least twice each bystander's area, with no
  conflicting body masks. Single-person enrollment keeps its existing criteria.
- Similar-size groups and unsafe associations still wait. An unsafe observation
  also clears partial enrollment samples. Once established, the session owner
  remains fixed; the foreground policy cannot replace them.
- Six added regressions cover initial enrollment with back-turned bystanders
  through Pipeline and compositing, smaller visible faces, similarly sized
  groups, distant faces, interrupted enrollment, and a different dominant face
  after the owner is established. All 260 tests pass.
- Native screenshot replay through Pipeline reaches LOCKED and can_hide at the
  third observation, 0.4 s into the replay. The ready background is preinstalled
  to isolate enrollment, and the same static input frame is repeated. This is
  not a live-camera acquisition-time or end-to-end startup measurement.
  Reproduction script and results: `.diagnostics/multi-person-enrollment/`.
- Windows executable rebuilt at `local_app/dist/VanishCam/VanishCam.exe`.
  Packaged model/asset/audio/GPU and desktop UI self-tests both pass; these
  checks do not open a live camera.

## Crowded-scene tracking and brief inference gaps, 2026-11-04

The follow-up screenshot reproduced a second failure. Native RTMDet found the
owner, a separate bystander, and two small regions near the owner's shoulder.
One 1,834-pixel region overlapped the 128,335-pixel owner by 1,403 pixels.
The old conflict ratio used the smaller region as its denominator, so it vetoed
the entire owner despite a uniquely associated, verified face. Initial enrollment
stalled; after enrollment, alternating detections reset tracking and effects.
Separately, one instance result older than 250 ms erased the non-mystic lock and
forced another acquisition delay while raw frames were displayed.

- Face-backed selection now tolerates overlapping face-less regions only up to
  5% of the owner's visible area. Those regions remain separate and protected
  by compositing. Larger conflicts and ambiguous faces still block selection.
- A fresh unique owner face can preserve continuous tracking after a minor
  overlap or appearance change in Normal, Naruto, Teleport and Spider modes.
  This fallback requires a recent lock and body-location continuity. A verified
  reacquisition selects its actual instance directly instead of hit-testing an
  arbitrary body-center pixel against all masks.
- Brief stale-mask intervals preserve identity and suppress gestures/removal.
  Active effects repeat the last processed output for at most 180 ms from its
  original timestamp; held frames cannot renew that deadline. On fresh results,
  output resumes immediately. Expiry, unknown/ambiguous faces, explicit reveal,
  or background reset clears the held output. A short pause is the tradeoff;
  stale masks never modify new camera pixels.
- Eight temporal regressions cover alternating overlaps across four effects,
  crowded enrollment, appearance changes, late-frame recovery, bounded hold
  expiry, unknown/unassigned faces, explicit reveal, and substantial overlap.
  All 268 tests pass.
- `.diagnostics/multi-person-stability/replay.py` re-runs native RTMDet, YuNet and
  SFace over 63 screenshot-derived frames with up to two pixels of simulated
  motion and three injected late-mask results. Enrollment finishes after 0.4 s;
  all 54 active frames keep the owner face hidden, and fresh-frame bystander
  pixels equal their input. The saved report records every observation. This
  uses a preinstalled background and bypasses gestures, so it is not evidence
  of live-camera FPS, arbitrary crowd motion, or end-to-end gesture latency.
- Rebuilt `local_app/dist/VanishCam/VanishCam.exe`; packaged model, audio, GPU
  and desktop UI self-tests pass. No live camera was opened for validation.

## Supplied crowd recording: repeated tracking loss, 2026-11-04

The 12.8-second screen recording reproduced the remaining failure with moving
people. The native-detector replay, sampled every third source frame, first
locked at 4.8 s and lost lock four times. Only 34/128 observations were LOCKED.
Owner face similarities were still around 0.90–0.99 during the failures. One
background region covered 7,005 of the owner's 98,775 pixels, but that was over
60% of the smaller region. The smaller-mask conflict denominator, plus the
previous exception based on the entire bystander size, vetoed a clear owner.

Face-confirmed tracking now measures the union of disputed pixels against the
owner area, with a 12% limit. Bystander masks still protect every one of their
pixels, including the overlap. Face-association ambiguity and larger aggregate
overlaps still pause tracking. This eliminates repeated enrollment resets in
the recording without raising face-match thresholds or merging bystanders.

- The same 128 observations now acquire at 0.4 s and keep all subsequent 124
  observations LOCKED, including a manually activated disappearance replay.
  Bystander output pixels are asserted equal to their source on hidden frames.
- A paced 30 FPS replay through the actual DesktopWorker, DirectML instance
  inference, optical-flow projection, native face/hand models and background
  updates acquired at about 0.7–0.8 s and had zero lock losses over 12.4 s.
- Profiling exposed synchronous Naruto hand inference taking about 40 ms
  median per processing call, with a 67 ms p95. Moving it to a bounded worker
  raised measured processed output from 13.2 to 21.7 FPS on this recording;
  pipeline p50 fell from 56 to 27 ms. Input and results are bounded; pending
  inputs are replaced, positives expire at 250 ms, and reset rejects in-flight
  events. A fresh face check gates the eventual disappearance trigger.
- New tests cover background-body overlap during enrollment and tracking,
  combined overlap from multiple people, nonblocking hand processing, dropped
  superseded input, expired results, reset races, native errors, and actual
  Pipeline consumption/cancellation of buffered gestures.
- Replay scripts, local detector cache and JSON measurements are under
  `.diagnostics/crowd-video/`. The ready background is preinstalled; virtual
  output and speaker audio are disabled during worker playback. These results
  measure recorded-input behavior, not physical camera startup or meeting FPS.
- Final validation: all 277 tests pass. The rebuilt Windows executable passes
  packaged model/asset/audio/GPU and desktop UI self-tests. The controlled
  disappearance replay has 123 hidden-face observations, all matching the
  installed background at the sampled face core.

## Doctor Strange recording and in-frame room scan, 2026-11-04

Reviewed the supplied 148.7-second screen recording across all five effects.
The first 19 seconds reproduce a portal that draws but never opens. Replaying
190 samples through native instance, face and hand inference and the real
Pipeline produces only drawing events. The strongest coherent stroke covers
80.6% of a circle, has nine samples over 1.5 seconds, and closes to 1.06 radii.
The old 86% / 0.90-radius condition rejects it before hand occlusion resets
tracking. Completion now accepts an 80% turn within 1.20 radii, still requiring
eight samples, at least 0.5 seconds, radial consistency and directional travel.
Half-circles and reversing waves remain rejected. The same replay now emits a
circle at 7.4 seconds and reaches both portal and vanished stages.

This recording contains the previous app's rendered effects. They cannot be
removed from the replay input, and occasional identity pauses remain during
hand/face occlusion. The replay establishes gesture-to-portal completion, not
uninterrupted tracking or the quality of a newly scanned room. Diagnostic
frames, scripts and traces remain local under `.diagnostics/doctor-strange-video/`.

The visible body-shaped patch in the other effects is the large unobserved hole
filled by Telea inpainting, not a semitransparent body-core alpha. Added an
explicit **Quét nền sạch** flow, chosen by the user: hold the initial position,
shift left and right while staying in frame, then return. A control-only amber
overlay marks missing room pixels and measured coverage drives progress.
Collection excludes all people, requires four consecutive stable observations,
rejects long sampling gaps, and never marks estimated pixels as observed.
The scan completes only when the initial removal region and returned owner
mask (including the feather margin) are fully observed. Unknown regions stay
unknown; scanned-mode removal is gated on actual coverage, including extra
owned-hand masks. The plate stays in RAM across same-camera effect restarts
within 30 seconds and is invalidated by a detected room/camera change.

Tests exercise the scan with the owner present in every frame, moving left/right
over a known textured room; measured pixels exactly match the original room.
Additional checks cover a bystander, a missed detection, sampling gaps,
premature finish, live outgoing video during scanning, opaque body replacement
and untouched bystanders in all five modes, unknown-pixel rejection, cache
reuse/invalidation, and Qt progress/cancel controls. All 287 tests pass. The
offscreen control panel was rendered and inspected. A physical webcam room
scan is still a user-side verification; it cannot be reconstructed from this
screen recording's already hidden room pixels.

Rebuilt `local_app/dist/VanishCam/VanishCam.exe`. Packaged model/asset/audio/GPU
and desktop UI self-tests pass. No live camera was opened for these checks.

## Teleport forehead-contact recording, 2026-11-04

Reviewed the supplied 25.1-second recording and replayed its camera region
through native RTMDet, YuNet/SFace, MediaPipe face/hand models and Pipeline.
The replay seeds the fixed session owner from the clear-face frame at 24 seconds
and preinstalls an automatic background; it does not measure initial enrollment
or recreate the recording's original session reference. The baseline recognizes
the pose in some intervals but repeatedly loses identity and can toggle back
while the hand remains on the forehead. Of 88 gesture calls, 46 match; 39 reject
the middle finger's foreshortened straightness (about 0.57–0.61 versus 0.62).
A 30 FPS paced replay through DesktopWorker reproduces the unintended appearing
transition at 6.16 seconds while the user is still holding the gesture.

Changes:
- Strict geometry still starts a pose. Recent confirmation can maintain tightly
  paired fingertips touching the forehead with mild foreshortening; it cannot
  initiate a pose from an arbitrary curled hand.
- A positive hold tolerates short gaps up to 450 ms. Longer gaps restart it.
  Rejected geometry with a hand still at the forehead cannot release the latch.
  Release requires a hand observed away for 300 ms or missing hands for 650 ms
  while the forehead is known. Missing face geometry is unknown, not release.
- Owned hand observations run before same-frame identity resolution, applying
  the existing bounded three-second occlusion grace to Teleport. Observation
  time is distinct from inference-completion time so real native latency does
  not invalidate fresh occlusion evidence. Animation/audio still start after
  inference. Ambiguous identities and expired grace continue to pause hiding.
- Controls show measured hold progress and explicitly ask the user to lower
  the hand before repeating. Guidance recommends fingertips at the side of
  the forehead while keeping the eyes visible. Meeting output stays clean.

After correction, the sampled replay matches 104/107 gesture calls and has no
unintended appearing transition. The paced worker reaches vanished around
2.1 seconds and maintains it until a prolonged-occlusion identity pause around
18.7 seconds; there is no gesture-triggered appearing transition. Three tracking
pauses remain over the whole clip, including later stale-mask/body transitions.
These results do not claim fully stable tracking under prolonged face coverage
or faster first acquisition than the baseline. Diagnostics and raw replay traces
stay local under `.diagnostics/teleport-video/`.

All 296 tests pass, including short/long observation gaps, false release,
unknown forehead, partial-finger continuation, bounded identity grace, native
completion-time ordering, explicit reveal and hold progress. The Qt hold-progress
screen was rendered offscreen and visually inspected.

Rebuilt `local_app/dist/VanishCam/VanishCam.exe`; packaged model/assets/audio/GPU
and desktop UI self-tests pass. No physical webcam was opened during validation.
