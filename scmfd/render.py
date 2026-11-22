"""All drawing (Pillow). The same images go to the window surfaces and the Stream Deck."""
import math
import os

from PIL import Image, ImageDraw, ImageFont, ImageSequence

from . import catalog as cat

FONT_CANDIDATES = ("DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "LiberationSans-Bold.ttf",
                   "OpenSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "segoeuib.ttf")
GLYPHS = ("none", "gear_up", "gear_moving", "gear_down", "power", "bolt", "vtol", "link", "unlink",
          "heart", "shield", "hull", "ship", "person", "seat", "turret", "missile", "flare",
          "dot", "ring", "arrow_up", "arrow_down", "warn", "page")
DEFAULT_STYLE = {"text": "", "glyph": "none", "fg": "#d8f0ff", "bg": "#101820", "image": "", "images": None,
                 "image_mode": "loop", "frame_ms": 100, "image_fit": "symbol", "show_text": None,
                 "flash": False, "flash_color": "#ffb000", "flash_ms": 400}
BUTTON_WIDE = ("glyph", "fg", "bg", "image", "images", "image_mode", "frame_ms", "image_fit", "show_text", "vmin", "vmax")
PICTURE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".apng")
MAX_FRAMES = 240
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 16_000_000                     # per picture; bigger ones are refused (decompression bombs)
MAX_DECODED_PIXELS = 256_000_000            # decoding work per file (all frames); later frames are dropped
# Pillow recognises a file by its content, not its name: without this list a file named .png that is really
# EPS / PostScript would make Pillow run Ghostscript (bug fix N6 in 0.4.8). APNG files are PNG.
PICTURE_FORMATS = ("PNG", "JPEG", "GIF", "BMP", "WEBP")
Image.MAX_IMAGE_PIXELS = MAX_PIXELS * 2      # Pillow's own last line of defence
NODATA_STYLE = {"text": "---", "fg": "#506070", "bg": "#0b0f14"}

_font_path = None
_font_cache = {}
_image_cache = {}
_button_cache = {}


def set_font(path):
    global _font_path
    _font_path = path if isinstance(path, str) and path else None     # N3 in 0.4.8
    _font_cache.clear()
    _button_cache.clear()


def font(size):
    size = max(6, int(size))
    if size in _font_cache:
        return _font_cache[size]
    fnt = None
    for name in ((_font_path,) if _font_path else ()) + FONT_CANDIDATES:
        try:
            fnt = ImageFont.truetype(name, size)
            break
        except (OSError, TypeError, ValueError):
            continue
    if fnt is None:
        try:
            fnt = ImageFont.load_default(size)
        except TypeError:
            fnt = ImageFont.load_default()
    _font_cache[size] = fnt
    return fnt


def text_size(draw, text, fnt):
    box = draw.textbbox((0, 0), text, font=fnt)
    return box[2] - box[0], box[3] - box[1], box[0], box[1]


def fit_font(draw, text, max_w, max_h, start=None):
    size = int(start or max_h)
    while size > 6:
        fnt = font(size)
        w, h, _x, _y = text_size(draw, text, fnt)
        if w <= max_w and h <= max_h:
            return fnt
        size = int(size * 0.9) if size > 12 else size - 1
    return font(6)


def draw_text(draw, box, text, color, max_size=None, align="center"):
    """Text fitted into box (x0, y0, x1, y1)."""
    if not text:
        return
    x0, y0, x1, y1 = box
    fnt = fit_font(draw, text, x1 - x0, y1 - y0, max_size or (y1 - y0))
    w, h, ox, oy = text_size(draw, text, fnt)
    if align == "left":
        x = x0
    elif align == "right":
        x = x1 - w
    else:
        x = x0 + (x1 - x0 - w) / 2
    draw.text((x - ox, y0 + (y1 - y0 - h) / 2 - oy), text, font=fnt, fill=color)


def color(value, fallback="#ffffff"):
    from PIL import ImageColor
    try:
        return ImageColor.getrgb(value)
    except (ValueError, TypeError, AttributeError):
        return ImageColor.getrgb(fallback)


def mix(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


# ---------------------------------------------------------------- glyphs

def draw_glyph(draw, name, box, fg):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    s = min(w, h)
    cx, cy = x0 + w / 2, y0 + h / 2
    lw = max(2, int(s * 0.09))
    r = s * 0.42

    def P(px, py):  # point in a -1..1 square around the centre
        return (cx + px * r, cy + py * r)

    def wheel(px, py, rad=0.24):
        ex, ey = P(px, py)
        draw.ellipse((ex - rad * r, ey - rad * r, ex + rad * r, ey + rad * r), outline=fg, width=lw)

    if name in ("none", "", None):
        return
    if name == "gear_down":
        draw.line([P(-0.9, -0.75), P(0.9, -0.75)], fill=fg, width=lw)
        draw.line([P(-0.5, -0.75), P(-0.5, 0.3)], fill=fg, width=lw)
        draw.line([P(0.5, -0.75), P(0.5, 0.3)], fill=fg, width=lw)
        wheel(-0.5, 0.55)
        wheel(0.5, 0.55)
    elif name == "gear_up":
        draw.line([P(-0.9, -0.1), P(0.9, -0.1)], fill=fg, width=lw)
        draw.line([P(-0.6, 0.25), P(0.6, 0.25)], fill=fg, width=max(1, lw // 2))
        draw.polygon([P(0, -0.85), P(-0.3, -0.4), P(0.3, -0.4)], fill=fg)
    elif name == "gear_moving":
        draw.line([P(-0.9, -0.75), P(0.9, -0.75)], fill=fg, width=lw)
        draw.line([P(-0.5, -0.75), P(-0.05, 0.05)], fill=fg, width=lw)
        draw.line([P(0.5, -0.75), P(0.95, 0.05)], fill=fg, width=lw)
        wheel(0.08, 0.3)
        wheel(1.0 - 0.02, 0.3, 0.0)
        draw.polygon([P(-0.85, 0.2), P(-0.55, 0.2), P(-0.7, 0.75)], fill=fg)
        draw.polygon([P(-0.85, 0.05), P(-0.55, 0.05), P(-0.7, -0.5)], fill=fg)
    elif name == "power":
        draw.arc((cx - r * 0.8, cy - r * 0.7, cx + r * 0.8, cy + r * 0.9), -60, 240, fill=fg, width=lw)
        draw.line([P(0, -0.95), P(0, 0.05)], fill=fg, width=lw)
    elif name == "bolt":
        draw.polygon([P(0.25, -1), P(-0.55, 0.15), P(-0.05, 0.15), P(-0.3, 1), P(0.55, -0.2), P(0.05, -0.2)], fill=fg)
    elif name == "vtol":
        draw.line([P(-0.9, -0.5), P(0.9, -0.5)], fill=fg, width=lw)
        for px in (-0.55, 0.55):
            draw.line([P(px, -0.4), P(px, 0.35)], fill=fg, width=lw)
            draw.polygon([P(px - 0.28, 0.3), P(px + 0.28, 0.3), P(px, 0.9)], fill=fg)
    elif name in ("link", "unlink"):
        gap = 0.0 if name == "link" else 0.35
        for sx in (-1, 1):
            ex = cx + sx * (0.38 + gap) * r
            draw.ellipse((ex - 0.55 * r, cy - 0.38 * r, ex + 0.55 * r, cy + 0.38 * r), outline=fg, width=lw)
        if name == "unlink":
            draw.line([P(-0.15, -0.9), P(0.15, 0.9)], fill=fg, width=lw)
    elif name == "heart":
        draw.ellipse((cx - r * 0.9, cy - r * 0.8, cx, cy + r * 0.05), fill=fg)
        draw.ellipse((cx, cy - r * 0.8, cx + r * 0.9, cy + r * 0.05), fill=fg)
        draw.polygon([P(-0.86, -0.15), P(0.86, -0.15), P(0, 0.9)], fill=fg)
    elif name in ("shield", "hull"):
        pts = [P(0, -0.95), P(0.8, -0.6), P(0.7, 0.3), P(0, 0.95), P(-0.7, 0.3), P(-0.8, -0.6)]
        if name == "shield":
            draw.line(pts + [pts[0]], fill=fg, width=lw, joint="curve")
        else:
            draw.polygon(pts, fill=fg)
    elif name == "ship":
        draw.polygon([P(0, -0.95), P(0.3, 0.1), P(0.95, 0.6), P(0.25, 0.55), P(0, 0.9),
                      P(-0.25, 0.55), P(-0.95, 0.6), P(-0.3, 0.1)], fill=fg)
    elif name == "person":
        draw.ellipse((cx - 0.28 * r, cy - 0.95 * r, cx + 0.28 * r, cy - 0.39 * r), fill=fg)
        draw.polygon([P(-0.55, -0.25), P(0.55, -0.25), P(0.35, 0.95), P(-0.35, 0.95)], fill=fg)
    elif name == "seat":
        draw.line([P(-0.45, -0.9), P(-0.45, 0.3), P(0.6, 0.3)], fill=fg, width=lw * 2, joint="curve")
        draw.line([P(-0.3, 0.3), P(-0.3, 0.9)], fill=fg, width=lw)
        draw.line([P(0.45, 0.3), P(0.45, 0.9)], fill=fg, width=lw)
    elif name == "turret":
        draw.pieslice((cx - 0.7 * r, cy - 0.2 * r, cx + 0.7 * r, cy + 1.2 * r), 180, 360, fill=fg)
        draw.line([P(0.1, 0.2), P(0.9, -0.8)], fill=fg, width=lw * 2)
    elif name == "missile":
        draw.polygon([P(0, -1), P(0.25, -0.5), P(0.25, 0.5), P(0.6, 0.95), P(-0.6, 0.95), P(-0.25, 0.5), P(-0.25, -0.5)], fill=fg)
    elif name == "flare":
        for i in range(8):
            a = i * math.pi / 4
            draw.line([P(0.3 * math.cos(a), 0.3 * math.sin(a)), P(0.95 * math.cos(a), 0.95 * math.sin(a))], fill=fg, width=lw)
        draw.ellipse((cx - 0.22 * r, cy - 0.22 * r, cx + 0.22 * r, cy + 0.22 * r), fill=fg)
    elif name == "dot":
        draw.ellipse((cx - 0.6 * r, cy - 0.6 * r, cx + 0.6 * r, cy + 0.6 * r), fill=fg)
    elif name == "ring":
        draw.ellipse((cx - 0.75 * r, cy - 0.75 * r, cx + 0.75 * r, cy + 0.75 * r), outline=fg, width=lw)
    elif name == "arrow_up":
        draw.polygon([P(0, -0.95), P(0.8, 0.1), P(0.3, 0.1), P(0.3, 0.95), P(-0.3, 0.95), P(-0.3, 0.1), P(-0.8, 0.1)], fill=fg)
    elif name == "arrow_down":
        draw.polygon([P(0, 0.95), P(0.8, -0.1), P(0.3, -0.1), P(0.3, -0.95), P(-0.3, -0.95), P(-0.3, -0.1), P(-0.8, -0.1)], fill=fg)
    elif name == "warn":
        draw.line([P(0, -0.9), P(0.95, 0.8), P(-0.95, 0.8), P(0, -0.9)], fill=fg, width=lw, joint="curve")
        draw.line([P(0, -0.35), P(0, 0.3)], fill=fg, width=lw)
        draw.ellipse((cx - lw * 0.7, cy + 0.5 * r - lw * 0.7, cx + lw * 0.7, cy + 0.5 * r + lw * 0.7), fill=fg)
    elif name == "page":
        for i, py in enumerate((-0.6, 0.0, 0.6)):
            draw.line([P(-0.8, py), P(0.8, py)], fill=fg, width=lw)


# ---------------------------------------------------------------- buttons

def resolve_style(item, button, state):
    """Defaults <- catalog state <- the button's own per-state settings."""
    style = dict(DEFAULT_STYLE)
    if state == cat.NODATA and item is not None:
        style.update(NODATA_STYLE)
    if item is not None and item["kind"] == "state":
        for st in item["states"]:
            if st["name"] == state:
                for k in DEFAULT_STYLE:
                    if k in st:
                        style[k] = st[k]
                if "text" not in st:
                    style["text"] = str(st["name"]).upper()
    elif item is not None and item["kind"] == "pulse" and state == "on":
        style.update({"bg": "#7a1500", "fg": "#ffffff"})
    if item is not None and item.get("glyph") and style["glyph"] == "none":
        style["glyph"] = item["glyph"]
    for k in BUTTON_WIDE:  # button-wide defaults (every state)
        if (button or {}).get(k) not in (None, "", []):
            style[k] = button[k]
    style.update(((button or {}).get("states") or {}).get(state) or {})
    return style


def _open_frames(path, size=None):
    """All frames of one picture file (an animated GIF / WebP / APNG gives several), each shrunk to fit
    size x size as soon as it is decoded (bug fix B3: full-size RGBA frames were all kept first, ~400 MB
    for one 60-frame 2000 px GIF). Frames past MAX_DECODED_PIXELS of decoding work are not read."""
    path = os.path.expanduser(path)
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ValueError("picture larger than 32 MB")
    frames = []
    with Image.open(path, formats=PICTURE_FORMATS) as img:
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("picture larger than %d pixels" % MAX_PIXELS)
        if size and img.format == "JPEG":
            img.draft("RGB", (size, size))
        budget = MAX_DECODED_PIXELS
        for _i, fr in zip(range(MAX_FRAMES), ImageSequence.Iterator(img)):
            budget -= fr.width * fr.height
            if budget < 0 and frames:
                break
            out = fr.convert("RGBA")
            if size:
                out.thumbnail((size, size), Image.LANCZOS)
            frames.append(out)
    return frames


def picture_files(spec):
    """image (file, folder or animated file) or images (list) -> list of file names, in order."""
    if isinstance(spec, (list, tuple)):
        return [os.path.expanduser(p) for p in spec if isinstance(p, str) and p][:MAX_FRAMES]
    if not spec:
        return []
    path = os.path.expanduser(spec)
    if os.path.isdir(path):
        try:
            names = sorted(n for n in os.listdir(path) if n.lower().endswith(PICTURE_EXT))
        except OSError:
            return []
        return [os.path.join(path, n) for n in names][:MAX_FRAMES]
    return [path]


RECHECK_S = 2.0          # pictures on disk are checked for changes this often (bug fix L6)


def _picture_stamp(spec):
    """What decides whether the cached frames are still current: file names, sizes and change times."""
    out = []
    for path in picture_files(spec):
        try:
            st = os.stat(path)
            out.append((path, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((path, None, None))
    return tuple(out)


def load_frames(spec, size, clock=None):
    """-> tuple of RGBA frames that fit in size x size (empty when nothing usable). Cached; a picture
    file (or folder) that changes is read again within RECHECK_S seconds."""
    return load_frames_stamped(spec, size, clock)[0]


def load_frames_stamped(spec, size, clock=None):
    """-> (frames, stamp). stamp changes when the picture files change: callers that cache what they drew
    from the frames put it in their own cache key (bug fix L6 in 0.4.8: buttons kept the old picture)."""
    import time
    now = (clock or time.monotonic)()
    key = (tuple(spec) if isinstance(spec, (list, tuple)) else spec, size)
    hit = _image_cache.get(key)
    if hit is not None and now - hit[2] < RECHECK_S:
        return hit[0], hit[1]
    stamp = _picture_stamp(spec)
    if hit is not None and hit[1] == stamp:
        _image_cache[key] = (hit[0], stamp, now)
        return hit[0], stamp
    frames = []
    for path in picture_files(spec):
        try:
            frames.extend(_open_frames(path, size))
        except Exception:  # noqa: BLE001  missing, broken, too big: skipped, never an error per frame
            continue
        if len(frames) >= MAX_FRAMES:
            break
    if len(_image_cache) > 400:
        _image_cache.clear()
    _image_cache[key] = (tuple(frames[:MAX_FRAMES]), stamp, now)
    return _image_cache[key][0], stamp


def load_image(path, size):
    """First frame of a picture (kept for callers that want one picture)."""
    frames = load_frames(path, size)
    return frames[0] if frames else None


def frame_index(count, style, value=None, now=0.0, since=0.0, vmin=0.0, vmax=1.0):
    """Which frame to show. loop: by time; once: by time since the state began, then the last;
    value: the value between vmin and vmax picks the frame (a gauge made of pictures)."""
    if count <= 1:
        return 0
    mode = style.get("image_mode") or "loop"
    if mode == "value":
        v = cat.scalar(value)
        if v is None or vmax == vmin:
            return 0
        frac = max(0.0, min(1.0, (v - vmin) / float(vmax - vmin)))
        return min(count - 1, int(round(frac * (count - 1))))
    try:
        step = max(20.0, float(style.get("frame_ms") or 100)) / 1000.0
    except (TypeError, ValueError):                          # frame_ms given as text (N3 in 0.4.8)
        step = 0.1
    if mode == "once":
        return min(count - 1, int(max(0.0, now - since) / step))
    return int(now / step) % count


def style_pictures(style):
    return style.get("images") or style.get("image") or ""


def value_range(item, style):
    lo = style.get("vmin", (item or {}).get("min", 0.0))
    hi = style.get("vmax", (item or {}).get("max", 1.0))
    try:
        return float(lo), float(hi)
    except (TypeError, ValueError):
        return 0.0, 1.0


def button_label(item, button):
    if button and button.get("label") not in (None, ""):
        return str(button["label"])                          # a number as a label (N3 in 0.4.8)
    if item is not None:
        return item.get("short") or item.get("label") or item["key"]
    return ""


def render_button(size, button, item, value, state, flash_on=False, pressed=False, now=0.0, since=0.0):
    """One square button image (RGB) for the current state."""
    style = resolve_style(item, button, state)
    text = style.get("text", "")
    text = "" if text is None else str(text)                 # a number as a state text (N3 in 0.4.8)
    if item is not None and state == "value":
        text = cat.format_value(item, value)
        if item.get("unit") and size >= 90:
            text += " " + item["unit"]
    label = button_label(item, button)
    flashing = bool(style.get("flash")) and flash_on
    pics = style_pictures(style)
    full = style.get("image_fit") == "full"
    show_text = style.get("show_text")
    show_text = (not full) if show_text is None else bool(show_text)
    ss = 2 if size <= 256 else 1
    S = size * ss
    top = int(S * 0.08)
    lab_h = int(S * 0.2) if label and show_text else 0
    txt_h = int(S * 0.24) if text and show_text else 0
    mid = (int(S * 0.14), top + lab_h + int(S * 0.03), int(S * 0.86), S - top - txt_h - int(S * 0.03))
    frames, pic_stamp = load_frames_stamped(pics, S if full else max(8, min(mid[2] - mid[0], mid[3] - mid[1]))) if pics else ((), ())
    vmin, vmax = value_range(item, style)
    frame = frame_index(len(frames), style, value, now, since, vmin, vmax) if frames else -1
    sig = (size, label, text, style["glyph"], style["fg"], style["bg"], repr(pics), pic_stamp, frame, full, show_text,
           flashing, style.get("flash_color"), pressed)
    img = _button_cache.get(sig)
    if img is not None:
        return img
    bg = color(style["flash_color"] if flashing else style["bg"], "#101820")
    fg = color(style["fg"], "#d8f0ff")
    if flashing and sum(bg) > 380:
        fg = (0, 0, 0)
    canvas = Image.new("RGB", (S, S), (0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    pad = max(1, S // 36)
    draw.rounded_rectangle((pad, pad, S - pad - 1, S - pad - 1), radius=S // 8, fill=bg,
                           outline=mix(bg, fg, 0.9 if pressed else 0.45), width=max(2, S // (20 if pressed else 40)))
    pic = frames[frame] if frames else None
    if pic is not None and full:
        canvas.paste(pic, ((S - pic.width) // 2, (S - pic.height) // 2), pic)
        if pressed or flashing:   # keep the pressed / flash cue visible over a full picture
            draw.rounded_rectangle((pad, pad, S - pad - 1, S - pad - 1), radius=S // 8,
                                   outline=color(style["flash_color"]) if flashing else mix(bg, fg, 0.9), width=max(3, S // 16))
    if label and show_text:
        draw_text(draw, (int(S * 0.1), top, int(S * 0.9), top + lab_h), label, mix(bg, fg, 0.75))
    if pic is not None and not full:
        canvas.paste(pic, (mid[0] + (mid[2] - mid[0] - pic.width) // 2, mid[1] + (mid[3] - mid[1] - pic.height) // 2), pic)
    elif pic is None and style["glyph"] not in ("none", "", None):
        draw_glyph(draw, style["glyph"], mid, fg)
    elif pic is None and text and show_text:  # no picture: the state text takes the room
        txt_h = S - 2 * top - lab_h - int(S * 0.06)
    if text and show_text:
        draw_text(draw, (int(S * 0.08), S - top - txt_h, int(S * 0.92), S - top), text, fg, max_size=int(S * 0.42))
    if ss > 1:
        canvas = canvas.resize((size, size), Image.LANCZOS)
    if len(_button_cache) > 600:
        _button_cache.clear()
    _button_cache[sig] = canvas
    return canvas


def render_error(w, h):
    """Shown where a button or the display could not be drawn (details in the crash and error log)."""
    sig = ("error", w, h)
    if sig not in _button_cache:
        img = Image.new("RGB", (max(1, w), max(1, h)), (40, 8, 8))
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, max(1, w) - 1, max(1, h) - 1), outline=(255, 120, 0), width=max(1, min(w, h) // 30))
        draw_text(d, (w // 10, h // 3, w - w // 10, 2 * h // 3), "ERROR", (255, 170, 0))
        if len(_button_cache) > 600:
            _button_cache.clear()
        _button_cache[sig] = img
    return _button_cache[sig]


def render_empty(size):
    sig = ("empty", size)
    if sig not in _button_cache:
        img = Image.new("RGB", (size, size), (0, 0, 0))
        d = ImageDraw.Draw(img)
        pad = max(1, size // 36)
        d.rounded_rectangle((pad, pad, size - pad - 1, size - pad - 1), radius=size // 8, outline=(26, 34, 42), width=1)
        _button_cache[sig] = img
    return _button_cache[sig]


# ---------------------------------------------------------------- central display

BG = (4, 10, 14)
GRID = (24, 60, 70)
DIM = (90, 140, 150)
BRIGHT = (150, 255, 220)


def _state_colors(item, state):
    style = resolve_style(item, None, state)
    return color(style["fg"]), color(style["bg"]), str(style.get("text") or str(state).upper())


def render_widget(draw, box, widget, item, value, state, img=None, now=0.0):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    pad = max(2, min(w, h) // 14)
    draw.rectangle((x0, y0, x1 - 1, y1 - 1), outline=GRID)
    label = widget.get("label") or (item.get("label") if item else widget.get("field", "?"))
    label = str(label if label is not None else "?")         # a number as a widget label (N3 in 0.4.8)
    lab_h = max(8, int(h * 0.22))
    draw_text(draw, (x0 + pad, y0 + pad, x1 - pad, y0 + pad + lab_h), label.upper(), DIM, align="left")
    body = (x0 + pad, y0 + pad + lab_h + pad // 2, x1 - pad, y1 - pad)
    if item is None:
        draw_text(draw, body, "?", DIM)
        return
    kind = widget.get("type", "readout")
    if kind == "picture" and img is not None:
        style = resolve_style(item, widget, state)
        side = max(8, min(body[2] - body[0], body[3] - body[1]))
        frames = load_frames(style_pictures(style), side)
        if frames:
            vmin, vmax = value_range(item, style)
            pic = frames[frame_index(len(frames), style, value, now, 0.0, vmin, vmax)]
            img.paste(pic, (body[0] + (body[2] - body[0] - pic.width) // 2, body[1] + (body[3] - body[1] - pic.height) // 2), pic)
            return
        kind = "lamp" if item["kind"] in ("state", "pulse") else "readout"
    if kind == "lamp" or item["kind"] in ("state", "pulse"):
        fg, bg, text = _state_colors(item, state)
        draw.rounded_rectangle(body, radius=max(2, h // 12), fill=bg, outline=mix(bg, fg, 0.5))
        draw_text(draw, (body[0] + pad, body[1] + pad // 2, body[2] - pad, body[3] - pad // 2), text, fg)
        return
    text = cat.format_value(item, value)
    unit = item.get("unit", "")
    if kind == "bar" and item["kind"] in ("number", "counter"):
        bar_h = max(4, int((body[3] - body[1]) * 0.3))
        lo, hi = float(item.get("min", 0)), float(item.get("max", 100))
        frac = 0.0 if value is None or hi <= lo else max(0.0, min(1.0, (value - lo) / (hi - lo)))
        bx0, by0, bx1, by1 = body[0], body[3] - bar_h, body[2], body[3]
        draw.rectangle((bx0, by0, bx1, by1), outline=DIM)
        if frac > 0:
            draw.rectangle((bx0 + 1, by0 + 1, bx0 + 1 + int((bx1 - bx0 - 2) * frac), by1 - 1),
                           fill=mix(BRIGHT, (255, 90, 40), frac if widget.get("warn_high") else 0))
        body = (body[0], body[1], body[2], by0 - pad // 2)
    uw = int((body[2] - body[0]) * 0.25) if unit else 0
    draw_text(draw, (body[0], body[1], body[2] - uw, body[3]), text, BRIGHT if value is not None else DIM)
    if unit:
        draw_text(draw, (body[2] - uw + pad // 2, body[1] + (body[3] - body[1]) // 2, body[2], body[3]), unit, DIM, align="left")


def _safe_int(value, default, lo, hi):
    """B7: a bad span / cols in mfd.json must not stop every frame."""
    try:
        return max(lo, min(hi, int(float(value))))
    except (TypeError, ValueError, OverflowError):
        return default


def render_display(w, h, view, store, title="", link=True, now=0.0):
    """The central display for one view: widgets flow in a grid of view['cols'] columns."""
    img = Image.new("RGB", (max(1, w), max(1, h)), BG)
    draw = ImageDraw.Draw(img)
    top = 0
    if h >= 160 and title:
        top = max(14, h // 14)
        draw_text(draw, (6, 2, w // 2, top - 2), title, BRIGHT, align="left")
        draw_text(draw, (w // 2, 2, w - 6, top - 2), "LINK" if link else "NO DATA",
                  (90, 230, 120) if link else (255, 170, 0), align="right")
        draw.line((0, top, w, top), fill=GRID)
        top += 1
    widgets = (view or {}).get("widgets") or []
    if not widgets:
        draw_text(draw, (w // 8, top + (h - top) // 3, w - w // 8, top + 2 * (h - top) // 3),
                  "NO DATA" if not link else (title or "MFD"), DIM)
        return img
    cols = _safe_int((view or {}).get("cols", 2), 2, 1, 12)
    rows, used = 1, 0
    for wd in widgets:
        span = _safe_int(wd.get("span", 1), 1, 1, cols)
        if used + span > cols:
            rows, used = rows + 1, 0
        used += span
    cw, ch = w / cols, (h - top) / rows
    col = row = 0
    for wd in widgets:
        span = _safe_int(wd.get("span", 1), 1, 1, cols)
        if col + span > cols:
            col, row = 0, row + 1
        box = (int(col * cw), int(top + row * ch), int((col + span) * cw), int(top + (row + 1) * ch))
        item = store.items.get(wd.get("field"))
        value, state = store.read(wd.get("field")) if item else (None, cat.NODATA)
        render_widget(draw, box, wd, item, value, state, img=img, now=now)
        col += span
        if col >= cols:
            col, row = 0, row + 1
    return img
