# Product

## Register

product

## Users

Vietnamese-speaking Windows users operating a webcam from a desk, often with other people in the room. They need immediate, readable feedback while watching their camera preview.

## Product Purpose

VanishCam applies local camera effects to one verified person and publishes the result to a virtual camera. The current priority is stable tracking and complete disappearance using the real room, with an in-frame background scan instead of asking the user to leave.

The Chrome/Edge extension preview targets Google Meet directly. It supports manual Normal Vanish, measured in-frame room scanning, and selection of one target among multiple people. The browser tracker uses session-local geometry and colour features, with explicit reselection after ambiguous or prolonged loss; this is not desktop face identity verification. Bystanders stay visible when their masks are separate. Overlap or uncertain tracking can temporarily freeze the processed frame. Gesture effects remain desktop-only. Clearly distinguish local WebRTC validation from a verified real Meet call.

## Brand Personality

Direct, calm, practical. Use familiar Vietnamese instructions and describe what the user should do next.

## Anti-references

Avoid repeated verification prompts without a useful next step, fabricated progress, technical diagnostics in the meeting video, and decorative onboarding that delays camera use.

## Design Principles

- Keep guidance in the controls and the outgoing video clean.
- Distinguish measured background from estimated fill.
- Show the next physical action and actual progress during scanning.
- Distinguish waiting for the person to expose the room from collecting already exposed pixels. Show the movement direction in the mirrored preview; waiting longer while the body stays in place cannot reveal hidden room.
- Preserve the existing native desktop controls and visual language.
- Keep camera footage and session background in local memory.
- Gesture instructions use simple face and hand pictograms, like face-scanning onboarding. Natural movement means coordinated wrist/finger motion, not realistic skin or detailed characters. Avoid bodies, clothing and hair. Naruto's reference pose uses two index/middle finger pairs crossing at a right angle.
- Selected gesture style: concept 02, thin green face/hand outlines, with the four face-scanning corner brackets removed. Keep this style consistent across all effect instructions.
- Tutorial playback should resemble a quiet video player: click/tap the illustration to pause or resume, small hover/focus/pause icon, no large CTA row. Spider Web uses the opposite hand from the initial guide with an open thumb and a forward palm extension. Remove Doctor Strange from the extension's guide library.
- Keep a single expandable “Hướng dẫn cử chỉ” entry without a second “Xem animation” label for the same action.

## Accessibility & Inclusion

Keep text readable at Windows scaling, preserve keyboard actions, and use words as well as color for progress and recovery states. No new accessibility certification is claimed.
