# Accessibility layout standard — so OBS-SL2T cannot become another NAD town hall

## What went wrong at the NAD town hall (Dec 13, 2026)

- ASL interpreter was a tiny picture-in-picture in the top-right corner.
- Captions were ~8–12px on a 26" TV; Deaf viewers had to move 6 ft closer to read.
- Slides were fine — the **language access** was not.
- Deaf members were angry enough that someone transcribed the whole stream to
  text so people could understand what was said.

The lesson is not "add captions". It is: **size caption text against the
viewer's screen and viewing distance — not against the streamer's monitor — and
never reduce the signer to a thumbnail during a conversation or lesson.**

## The two numbers that matter

1. **Caption text height** must be about `viewing distance / 100` (comfortable)
   to `viewing distance / 150` (absolute minimum legible).
   As a percent of the *video height*, that is the `size=` value in the overlay URL.
2. **ASL signer box** in a split / lesson frame must be **≥ 35% of frame height**
   (`≥ 378px` at 1080p) with face and hands visible inside it.
   Solo / podcast scenes: the signer is **full-frame** — ASL is the content.

## Measured defaults — `sl2t-device-resolution-detection.py`

Run:

```bash
python3 sl2t-device-resolution-detection.py
```

with 1920×1080 canvas, rule distance/150 minimal, distance/100 comfortable:

| Device | Distance | Video height | min vh | comfortable vh | **use size** | font px @1080 | chars/line | 2-line max |
|---|---|---|---|---|---|---|---|---|
| Phone 6.7" (20:9, 16:9 video) | 1.2 ft | 1.55" | 6.2% | 9.3% | **9.5** | 103 | 30 | **60** |
| Tablet 11" (16:10, 16:9 video) | 1.5 ft | 5.25" | 2.3% | 3.4% | **3.5** | 38 | 83 | 166 |
| Laptop 14" (16:9) | 2.0 ft | 6.86" | 2.3% | 3.5% | **3.5** | 38 | 83 | 166 |
| Monitor 24" (16:9) | 2.5 ft | 11.77" | 1.7% | 2.5% | **3.0** | 32 | 97 | 194 |
| TV 50" (16:9) | 10 ft | 24.51" | 3.3% | 4.9% | **5.0** | 54 | 58 | 116 |
| TV 65" (16:9) | 10 ft | 31.87" | 2.5% | 3.8% | **4.0** | 43 | 73 | 146 |

Why the phone row is so much bigger: a 16:9 video on a 6.7" phone has only
~1.55" of picture height. The default `size=4.2` becomes ~8px — exactly the tiny
captions Deaf viewers complained about. **If your audience includes phones, the
overlay must be much larger than the default.**

If your audience is TV-only (e.g. living-room viewing), `size=5` with `max=116`
is right. If phones matter, use the worst-case row:

```
https://captions.multimediaworx.net/captions/overlay?session=live&pos=top&color=yellow&bg=dark&size=9.5&max=60
```

…or publish two overlays and choose in the scene: a **mobile-first** (`size=9.5,
max=60`) and a **TV/desktop** (`size=5, max=116`).

## Keep lines short — the `max` parameter

Our overlay shows the **last N characters** of the session text (`MAX`, default
220 → about 5 lines at larger sizes, covering the picture). Add `max` so long
text does not swallow the video:

- `max` = 2 lines × chars/line from the table above (60 for phone sizing, 116 for
  TV sizing).
- The overlay wraps automatically inside 92% width; `max` only caps how much of
  the transcript is shown.
- `max` also keeps speech short — 2 lines, ~60–116 characters, is a comfortable
  caption reading load.

**Enable `max` in the overlay (one-time bridge patch).** On the VPS:

```bash
sudo python3 - <<'PY'
p="/opt/sl2t/app/bridge.py"; s=open(p).read()
if "_mx" not in s:
    s=s.replace("const MAX = 220;", "let MAX = 220;", 1)
    s=s.replace("const q = new URLSearchParams(location.search);",
        "const q = new URLSearchParams(location.search);\n"
        "const _mx = parseInt(q.get('max'), 10);\n"
        "if (_mx >= 20) MAX = _mx;", 1)
    open(p,"w").write(s); print("patched max")
else: print("already patched")
PY
python3 -m py_compile /opt/sl2t/app/bridge.py && sudo systemctl restart sl2t-captions
```

Verify in Chrome:

```
https://captions.multimediaworx.net/captions/overlay?session=live&pos=top&color=yellow&bg=dark&size=9.5&max=60
```

— only the last ~60 characters of text should show.

## Overlay options reference

| Parameter | Values | Meaning |
|---|---|---|
| `session` | `live`, `lesson`, `promo`, `idle` | must match the phone page's session |
| `pos` | `top` \| omit (bottom) | caption position |
| `color` | `yellow` or 6-hex e.g. `ffe04a` | text colour |
| `bg` | `dark` \| omit (normal) | dark pill behind text (82% vs 55%) |
| `size` | e.g. `5`, `7.5`, `9.5` | font size in vh (1vh = 1% of frame height) |
| `max` | e.g. `60`, `116` | max characters shown on screen (after the `max` patch) |

Contrast: `#ffe04a` on an 82% black pill over unknown video is high-contrast
yellow/near-black — keep it; don't use white-on-video without a pill, and never
place text directly over hands/face.

## Scene-by-scene commitments (repeat in your demo video)

| Scene | Signer | Captions |
|---|---|---|
| `01 LIVE Solo` | Full-frame webcam; face + hands inside central 60% of picture height | Bottom or top band; use data-driven size; `max` sized to 2 lines |
| `02 LIVE Lesson` | `Cam PiP` **≥ 35% of frame height** (≥378px @1080p), bottom-left; **not** a small corner box | Captions in the opposite band; slides take the rest |
| `03 Promo` | Same rules; session `promo` | same |
| `04 Starting Soon` | Not applicable | optional (session `idle`) |
| `05 Paused` | no camera | none |
| `06 DEMO Studio` | webcam + Chrome studio | same |

Also: **avoid putting captions over the bottom 15% where the signer's hands
work in solo scenes** — reserve that band by cropping/padding the Cam source
(or move captions to `pos=top` for yellow/dark style).

## Test protocol (5 minutes, do it before recording the demo and before any live audience)

1. `python3 sl2t-device-resolution-detection.py --targets phone,tv50 --url --session live --pos top --color yellow --bg dark`
2. Put the resulting URL in the `Captions Top` Browser Source.
3. Record 15 seconds while signing and typing a sentence.
4. Open the recording:
   - on the **phone** at arm's length (not zoomed): can you read every word without pinching?;
   - on a **TV or monitor** at the actual viewing distance (e.g. 10 ft / 2.5 ft): read from where you sit;
   - check the **signer box** occupies ≥35% height in lesson layout;
   - check captions never cover hands/face.
5. If unreadable → bump `size` up 1 step (e.g. 5 → 7 → 9.5) and cut `max` by ~30%.
6. Save the final overlay URL into the OBS scene notes so nobody "cleans up" the
   large size later.

## Layout quick check for ASL PiP

```bash
python3 sl2t-device-resolution-detection.py --pip-height 22
#  → TOO SMALL  (22% of frame height = 238px at 1080p)
#  Recommended: signer box >= 35% of frame height (>=378px at 1080p)
```

(If you use the `Cam PiP` named source from the scene map, set its scene-item
height to ≥ 378px at 1920×1080; the NAD town hall's corner box was far smaller.)

## The line for the hackathon pitch (free/open-source angle)

Add this to your one-liner or spoken demo:

> "OBS Studio is free and open-source, so a Deaf creator, teacher or coach can
> caption any stream without paying for Zoom, Teams, StreamYard or Restream —
> and the captions are sized for phones and TVs, not just the streamer's monitor."

This is a **30% "Impact on the Deaf community"** point: cost + legibility.
