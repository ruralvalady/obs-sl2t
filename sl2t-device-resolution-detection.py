#!/usr/bin/env python3
"""
sl2t-device-resolution-detection.py
===================================
Work out how big ASL captions must be so a viewer on a phone, tablet, laptop,
desktop monitor or TV can actually read them - and print the OBS overlay URL.

Why this exists: captions sized as a % of the 1920x1080 frame shrink to ~8-10px
when a 16:9 stream is watched on a phone. NAD's Dec 13 2026 town hall was
criticised for tiny ASL PiP + tiny captions. Text must be sized against the
VIEWER'S screen height and viewing distance, not the streamer's monitor.

Sizing rule used (conservative, accessibility-first):
    recommended letter height = viewing distance / 150   (minimum)
    comfortable  letter height = viewing distance / 100
Derived from 20/40 acuity (~10 arcmin) plus a margin; broadcast subtitles
typically sit at distance/100 to distance/150.

Inputs are estimates. Always test on the smallest/oldest device your audience
uses (a phone) sitting where they really sit.

Examples
--------
  python3 sl2t-device-resolution-detection.py
  python3 sl2t-device-resolution-detection.py --targets phone,tv50 --canvas 1920x1080
  python3 sl2t-device-resolution-detection.py --targets phone --url --session live \
        --pos top --color yellow --bg dark
  python3 sl2t-device-resolution-detection.py --device tv50 --diag 55 --distance-ft 12
  python3 sl2t-device-resolution-detection.py --vh 4.2 --diag 50        # how far can they read?
  python3 sl2t-device-resolution-detection.py --pip-height 22            # too-small ASL PiP check

stdlib only. No network, no accounts.
"""
import argparse
import math

# name, label, diagonal inches, (aspect_w, aspect_h), content mode, viewing ft
# content mode: "fill" = 16:9 video fills the screen; "width16x9" = 16:9 video
# fills the width (phone portrait, tablet 16:10).
PRESETS = [
    ("phone",   'Phone 6.7" (20:9, 16:9 video)',   6.7,  (9, 20),  "width16x9", 1.2),
    ("tablet",  'Tablet 11" (16:10, 16:9 video)', 11.0,  (16, 10), "width16x9", 1.5),
    ("laptop",  'Laptop 14" (16:9)',              14.0,  (16, 9),  "fill",      2.0),
    ("desktop", 'Monitor 24" (16:9)',             24.0,  (16, 9),  "fill",      2.5),
    ("tv50",    'TV 50" (16:9)',                  50.0,  (16, 9),  "fill",      10.0),
    ("tv65",    'TV 65" (16:9)',                  65.0,  (16, 9),  "fill",      10.0),
]
BY_NAME = {p[0]: p for p in PRESETS}

# Char width estimate for bold system-ui text (avg glyph ~0.56 em).
CHAR_EM = 0.56
# Overlay #txt uses max-width: 92% of the canvas.
TEXT_WIDTH_FRAC = 0.92


def content_height(diag, aspect, mode):
    """Return (screen_w_in, screen_h_in, video_h_in)."""
    a, b = aspect
    hyp = math.hypot(a, b)
    w = diag * a / hyp
    h = diag * b / hyp
    video_h = (w * 9.0 / 16.0) if mode == "width16x9" else h
    return w, h, video_h


def parse_canvas(s):
    try:
        w, h = s.lower().replace("×", "x").split("x")
        return int(w), int(h)
    except Exception:
        raise argparse.ArgumentTypeError("canvas must look like 1920x1080")


def round_up_half(x):
    return math.ceil(x * 2.0) / 2.0


def analyse(label, diag, aspect, mode, dist_ft, canvas_w, canvas_h,
            min_ratio=150.0, comfort_ratio=100.0):
    d_in = dist_ft * 12.0
    sw, sh, vh_in = content_height(diag, aspect, mode)
    h_min = d_in / min_ratio
    h_comf = d_in / comfort_ratio
    vh_pct_min = h_min / vh_in * 100.0
    vh_pct_comf = h_comf / vh_in * 100.0
    size = max(3.0, round_up_half(vh_pct_comf))          # OBS overlay "size" (vh)
    font_px = size / 100.0 * canvas_h
    cpl = max(12, int(TEXT_WIDTH_FRAC * canvas_w / (CHAR_EM * font_px)))
    return {
        "label": label, "diag": diag, "dist_ft": dist_ft,
        "screen_h_in": vh_in, "min_vh": vh_pct_min, "comf_vh": vh_pct_comf,
        "size": size, "font_px": round(font_px),
        "cpl": cpl, "max2": cpl * 2,
    }


def print_table(rows, canvas_w, canvas_h):
    print(f"Canvas {canvas_w}x{canvas_h}. Letter-height rule: distance/150 (min), "
          f"distance/100 (comfortable).\n")
    hdr = (f"{'Device':<34}{'Dist':>6}{'VideoH':>8}{'min vh':>8}{'comf vh':>9}"
           f"{'size':>6}{'px@'+str(canvas_h):>8}{'chars/line':>11}{'2-line max':>11}")
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{r['label']:<34}{r['dist_ft']:>5.1f}f{r['screen_h_in']:>7.2f}\""
              f"{r['min_vh']:>7.1f}%{r['comf_vh']:>8.1f}%{r['size']:>5.1f} "
              f"{r['font_px']:>7}{r['cpl']:>11}{r['max2']:>11}")
    print("\nHow to read it:")
    print("  min vh   = smallest caption height that is still legible at this distance")
    print("  comf vh  = comfortable size (recommended minimum for that device)")
    print("  size     = value to put in the OBS overlay URL:  &size=<size>")
    print("  chars/line / 2-line max = over-long text wraps; cap it with &max=<2-line max>")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--targets", help="comma list: phone,tablet,laptop,desktop,tv50,tv65")
    ap.add_argument("--device", help="single preset name (or use --diag/--aspect/--distance-ft)")
    ap.add_argument("--diag", type=float, help="custom screen diagonal in inches")
    ap.add_argument("--aspect", default="16:9", help="custom screen aspect, e.g. 20:9 or 16:9")
    ap.add_argument("--distance-ft", type=float, default=None, help="viewing distance in feet")
    ap.add_argument("--canvas", type=parse_canvas, default=(1920, 1080), help="OBS canvas WxH")
    ap.add_argument("--url", action="store_true", help="print the OBS overlay URL for the targets")
    ap.add_argument("--base-url", default="https://captions.multimediaworx.net/captions/overlay")
    ap.add_argument("--session", default="live")
    ap.add_argument("--pos", choices=["top", "bottom"], default="bottom")
    ap.add_argument("--color", default="yellow", help="yellow or 6-digit hex like ffd60a")
    ap.add_argument("--bg", choices=["dark", "normal"], default="dark")
    ap.add_argument("--vh", type=float, help="reverse check: how far can viewers read text of this vh?")
    ap.add_argument("--pip-height", type=float, help="%% of frame height given to the ASL signer box")
    a = ap.parse_args()
    cw, ch = a.canvas

    # Reverse check: given a caption size in vh, report readable distance.
    if a.vh:
        if a.device:
            p = BY_NAME[a.device]
            diag, aspect, mode = p[2], p[3], p[4]
        else:
            diag = a.diag or 50.0
            aspect = tuple(int(x) for x in a.aspect.split(":"))
            mode = "fill" if aspect[0] >= aspect[1] else "width16x9"
        _, _, vh_in = content_height(diag, aspect, mode)
        h_in = a.vh / 100.0 * vh_in
        print(f"At size={a.vh}vh on a {diag}\" screen: caption letter height = {h_in:.3f} in "
              f"({a.vh/100*ch:.0f}px at {ch}p).")
        print(f"  Legible up to  {h_in*150/12:.1f} ft (minimum rule, distance/150)")
        print(f"  Comfortable at {h_in*100/12:.1f} ft (comfortable rule, distance/100)")
        print("  Phone viewers: check the phone row instead - phone video height is tiny.")
        return

    # ASL signer PiP check.
    if a.pip_height is not None:
        good = a.pip_height >= 35.0
        print(f"ASL signer box = {a.pip_height:.1f}% of frame height "
              f"({a.pip_height/100*ch:.0f}px at {ch}p): "
              f"{'OK for a lesson/split layout' if good else 'TOO SMALL'}")
        if not good:
            print("  Recommended: signer box >= 35% of frame height (>= 378px at 1080p) for "
                  "a lesson layout, with face+hands inside it; NEVER a corner thumbnail for "
                  "an ongoing conversation.\n  For solo/podcast scenes the signer should be "
                  "full-frame (the ASL IS the content).")
        print()

    # Build target rows.
    if a.diag is not None:
        aspect = tuple(int(x) for x in a.aspect.split(":"))
        mode = "fill" if aspect[0] >= aspect[1] else "width16x9"
        dist = a.distance_ft if a.distance_ft is not None else 2.0
        rows = [analyse(f'Custom {a.diag:g}" ({a.aspect})', a.diag, aspect, mode,
                        dist, cw, ch)]
    elif a.device:
        if a.device not in BY_NAME:
            ap.error("unknown device; choose: " + ", ".join(BY_NAME))
        p = BY_NAME[a.device]
        dist = a.distance_ft if a.distance_ft is not None else p[5]
        rows = [analyse(p[1], p[2], p[3], p[4], dist, cw, ch)]
    else:
        names = [n.strip() for n in a.targets.split(",")] if a.targets else [p[0] for p in PRESETS]
        rows = []
        for n in names:
            if n not in BY_NAME:
                ap.error(f"unknown target '{n}'; choose: " + ", ".join(BY_NAME))
            p = BY_NAME[n]
            rows.append(analyse(p[1], p[2], p[3], p[4], p[5], cw, ch))

    print_table(rows, cw, ch)

    # Worst-case recommendation across the chosen targets.
    worst = max(rows, key=lambda r: r["size"])
    tightest_max = min(r["max2"] for r in rows)
    print(f"\nWorst-case target: {worst['label']} -> use size={worst['size']} "
          f"(font ~{round(worst['size']/100*ch)}px at {ch}p).")
    print(f"Keep text short: max={tightest_max} characters on screen (about 2 lines).")

    if a.url:
        url = (f"{a.base_url}?session={a.session}&pos={a.pos}&color={a.color}"
               f"&bg={a.bg}&size={worst['size']:g}&max={tightest_max}")
        print("\nOBS Browser Source URL (1920x1080):\n" + url)
        print("\nIf you stream for phones AND a 10-ft TV, make two overlay sources and choose "
              "one per scene; a TV-only audience can use a smaller size (run --targets tv50).")

    if any(r["label"].startswith("Phone") for r in rows):
        print("\nPhone note: a 16:9 stream shown on a phone has only ~1.5 in of video height; "
              "the default 4.2vh text becomes ~8px on screen - exactly the NAD town-hall "
              "failure. Use the phone-recommended size or a larger max, or publish a "
              "vertical / mobile variant with bigger type.")


if __name__ == "__main__":
    main()
