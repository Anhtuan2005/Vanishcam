# Gesture instruction design review

User clarification, 2026-11-05: natural, smooth **movement**, with very simple face and hand **icons**, similar to face-scanning onboarding and touch-gesture instruction pictograms. No realistic skin, hair, clothing, torso, detailed character or 3D mannequin. This supersedes the earlier bitmap style proposals.

The three variants share the same movement: dark outline, face-scanning outline with corner guides, and flat filled hands. Only the face, hands and short wrist ends are drawn. Naruto uses two index/middle finger pairs crossing at a right angle, not interlaced fingers or prayer hands. Teleport brings two fingertips to the forehead. **Selection: user chose variant 02 with the four corner guides removed; the selected design is implemented across all five guides in `src/gesture-motion.js` for version 0.2.4.** This directory preserves the original comparison for reference.

Movement includes different timings for the two hands, continuous wrist rotation, curved wrist trajectories, finger flexion and a gentle arrival/hold/release. Geometry is evaluated from elapsed time. The browser demo follows display refresh; the review video contains 60 distinct sampled poses per second. This remains a stylized motion study, not captured real human motion or a claim that 60 FPS alone makes a movement lifelike.

Open `index.html` locally to replay either gesture and pause it. Reduced-motion preference disables autoplay; explicit playback remains available. The comparison demo does not request camera access, use network resources or change the installed extension.

Render review assets from the extension directory:

```powershell
node scripts/render-minimal-gesture-concepts.mjs
```

Requires the existing Playwright installation and FFmpeg on PATH. Outputs go to `artifacts/gesture-minimal-2026-11-05`. Design files and exported media are excluded from the production package by the existing build allowlist.
