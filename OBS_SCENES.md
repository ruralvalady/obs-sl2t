# OBS scene / source map — OBS-SL2T

Scenes for **01 LIVE Solo** recording with OBS Studio 30+. Only `01 LIVE Solo` is
needed for the hackathon demo/video; the rest are optional.

## 1. The six scenes

| # | Scene | Sources (top → bottom) | Purpose |
|---|---|---|---|
| 01 | `01 LIVE Solo` | `Captions` (Browser) → `Cam` (Video Capture Device) | Solo signing/stream. Captions overlay over the webcam. |
| 02 | `02 LIVE Lesson` | `Captions` → `Slides` (Window Capture / Image Slide Show) → `Cam PiP` | Lesson/split layout. |
| 03 | `03 Promo` | `Captions` (session=promo) → `Ad` (Media Source) | Promo playback. |
| 04 | `04 Starting Soon` | `Countdown` → `Captions` (session=idle, optional) | Pre-show. |
| 05 | `05 Paused` | `Held` (single image) — **no Cam, no Captions** | Kill switch. |
| 06 | `06 DEMO Studio` | `Studio Window` (Window Capture of Chrome studio page) → optional `Cam PiP` | Cutaway for the demo video showing the live Sign-Speak session UI. |

## 2. Captions Browser Source (the overlay)

One Browser Source per style (reused in scenes that need it); never enable two
styles in the same scene.

**Bottom, white, default** (TV/desktop friendly):

```
https://captions.multimediaworx.net/captions/overlay?session=live
```

**Top, yellow, dark pill — TV/desktop (size 5 = 54 px at 1080p):**

```
https://captions.multimediaworx.net/captions/overlay?session=live&pos=top&color=yellow&bg=dark&size=5&max=116
```

**Top, yellow, dark pill — phone-first (size 9.5 = 103 px at 1080p):**

```
https://captions.multimediaworx.net/captions/overlay?session=live&pos=top&color=yellow&bg=dark&size=9.5&max=60
```

Source properties: **Width 1920, Height 1080**; untick *Shutdown source when not
visible*; untick *Refresh browser when scene becomes active*; leave *Control audio
via OBS* off. Right-click → **Refresh** after changing the URL or restarting the
caption bridge.

`size` and `max` are tuned for the viewer's screen, not the streamer's monitor:
see `ACCESSIBILITY_LAYOUT.md` and `sl2t-device-resolution-detection.py`.
Captions roll up at most two rendered lines: newest words appear at the bottom,
oldest drop from the top; `max` is the character cap per view.

The session name in the overlay URL must match the studio page URL
(`studio.html?session=live` → `…overlay?session=live`). Other sessions: `lesson`,
`promo`, `idle`.

## 3. Cam (webcam)

- `Cam` = **Video Capture Device** — your USB/integrated webcam. It is **not** the
  phone and not `studio.html`.
- 16:9, 1280×720 or 1920×1080. Frame the shot with **headroom + both hands** in
  view while sitting in the recording position.
- Caption band reservation when using the top style at full 1920 width:
  crop top ~20% (TV style, `size=5`: 144 px at 720p / 216 px at 1080p) then
  Transform Size 1920×864, Position X 0, Y 216; or phone style ~35% → 1920×702,
  Y 378. Alternatively keep the full camera frame with **Bounding Box Type: Fit
  to bounds** and box 1920×860 at Y=220 (TV) — no cropping, thin side bars.
- Make sure the top 20–35% is ceiling/wall/headroom, not your forehead.

## 4. Audio and verification

- `Settings → Audio → Global Audio Devices`: Mic/Aux, Mic 2, Mic 3, Desktop Audio
  → **Disabled**.
- `Edit → Advanced Audio Properties`: untick every audio Track for every source.
- Record (output format **mkv**) for 30 s, then on the recording machine:

```bash
ffprobe -v error -show_entries stream=codec_type -of csv=p=0 recording.mkv
# must print only: video
```

## 5. 06 DEMO Studio — how to capture the studio page

Use a **Window Capture**, not a Browser Source (OBS's embedded browser cannot run
the Sign-Speak WebRTC session with your camera the way Chrome does):

1. Open `https://captions.multimediaworx.net/studio.html?session=live` in Chrome.
2. In OBS: Sources → **+ → Window Capture** → pick the Chrome window
   `OBS-SL2T Studio — Sign-Speak IRIS 5 live captions` (Windows 10 1903+ Graphics
   Capture; if black, try Automatic/BitBlt).
3. Right-click the source → Transform → **Fit to screen**. Leave Capture Audio off.
4. Do not add a second Captions overlay to that scene: the studio page shows its
   own preview caption and transcript.
5. Keep Chrome visible (not minimized) while this scene is on air.

## 6. Single monitor workflow (no second screen needed)

1. OBS: select `01 LIVE Solo` (Cam + old `Captions`/`Captions Top`), click **Start
   Recording**.
2. Switch to Chrome via the Windows taskbar and open
   `https://captions.multimediaworx.net/studio.html?session=live`:
   **Start session** → allow camera → wait for `ready/admitted` → click the page,
   press **Space** (or *Begin signing*), sign, press **Space** again (*Finish
   phrase*). The page and OBS receive the English text.
3. Switch back to OBS; stop recording; trim the start/end if needed.

The space bar controls signing only while Chrome has focus; if OBS is focused,
click Chrome again or use the on-page buttons.
