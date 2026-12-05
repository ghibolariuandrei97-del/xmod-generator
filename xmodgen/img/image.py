"""Pure-Python image support: RGBA canvas, PNG/BMP/TGA loading, PNG/BMP saving,
256-color quantization (for GoldSrc 8-bit textures)."""

import os
import struct
import zlib


class ImageError(Exception):
    pass


class Image:
    """RGBA image stored as a flat bytearray (row 0 = top)."""

    __slots__ = ("w", "h", "px")

    def __init__(self, w, h, color=(0, 0, 0, 255)):
        if w <= 0 or h <= 0:
            raise ImageError("image size must be positive (got %dx%d)" % (w, h))
        if w * h > 4096 * 4096:
            raise ImageError("image too large (%dx%d)" % (w, h))
        self.w = int(w)
        self.h = int(h)
        c = bytes(_rgba(color))
        self.px = bytearray(c * (self.w * self.h))

    def copy(self):
        im = Image.__new__(Image)
        im.w, im.h, im.px = self.w, self.h, bytearray(self.px)
        return im

    def get(self, x, y):
        x %= self.w
        y %= self.h
        i = (y * self.w + x) * 4
        p = self.px
        return (p[i], p[i + 1], p[i + 2], p[i + 3])

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 4
            self.px[i:i + 4] = bytes(c)

    def blend(self, x, y, c, a=1.0):
        """Alpha-blend color c (rgb or rgba) onto pixel."""
        if not (0 <= x < self.w and 0 <= y < self.h):
            return
        i = (y * self.w + x) * 4
        p = self.px
        ca = (c[3] / 255.0 if len(c) > 3 else 1.0) * a
        if ca >= 0.999:
            p[i], p[i + 1], p[i + 2] = c[0], c[1], c[2]
            if len(c) > 3:
                p[i + 3] = 255
            return
        if ca <= 0.001:
            return
        p[i] = int(p[i] + (c[0] - p[i]) * ca + 0.5)
        p[i + 1] = int(p[i + 1] + (c[1] - p[i + 1]) * ca + 0.5)
        p[i + 2] = int(p[i + 2] + (c[2] - p[i + 2]) * ca + 0.5)

    def blue_to_alpha(self):
        """Copy where pure blue (0,0,255) pixels become transparent (GoldSrc convention)."""
        im = self.copy()
        p = im.px
        for i in range(0, len(p), 4):
            if p[i] == 0 and p[i + 1] == 0 and p[i + 2] == 255:
                p[i + 3] = 0
        return im

    def has_alpha(self):
        return any(self.px[i] < 255 for i in range(3, len(self.px), 4))

    def resized(self, w, h, smooth=True):
        out = Image(w, h)
        sp, dp = self.px, out.px
        sw, sh = self.w, self.h
        for y in range(h):
            if smooth and (sw != w or sh != h):
                fy = (y + 0.5) * sh / h - 0.5
                y0 = max(0, min(sh - 1, int(fy)))
                y1 = min(sh - 1, y0 + 1)
                ty = max(0.0, min(1.0, fy - y0))
            else:
                y0 = y1 = min(sh - 1, y * sh // h)
                ty = 0.0
            for x in range(w):
                if smooth and (sw != w or sh != h):
                    fx = (x + 0.5) * sw / w - 0.5
                    x0 = max(0, min(sw - 1, int(fx)))
                    x1 = min(sw - 1, x0 + 1)
                    tx = max(0.0, min(1.0, fx - x0))
                    i00 = (y0 * sw + x0) * 4
                    i01 = (y0 * sw + x1) * 4
                    i10 = (y1 * sw + x0) * 4
                    i11 = (y1 * sw + x1) * 4
                    o = (y * w + x) * 4
                    for k in range(4):
                        a = sp[i00 + k] + (sp[i01 + k] - sp[i00 + k]) * tx
                        b = sp[i10 + k] + (sp[i11 + k] - sp[i10 + k]) * tx
                        dp[o + k] = int(a + (b - a) * ty + 0.5)
                else:
                    x0 = min(sw - 1, x * sw // w)
                    i = (y0 * sw + x0) * 4
                    o = (y * w + x) * 4
                    dp[o:o + 4] = sp[i:i + 4]
        return out

    def average_color(self):
        n = self.w * self.h
        p = self.px
        return (sum(p[0::4]) // n, sum(p[1::4]) // n, sum(p[2::4]) // n)

    # ---- io --------------------------------------------------------------------
    @staticmethod
    def load(path):
        with open(path, "rb") as f:
            data = f.read()
        ext = os.path.splitext(path)[1].lower()
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return _load_png(data, path)
        if data[:2] == b"BM":
            return _load_bmp(data, path)
        if ext == ".tga":
            return _load_tga(data, path)
        raise ImageError("%s: unsupported image format (use PNG, BMP or TGA)" % path)

    def save_png(self, path):
        raw = bytearray()
        stride = self.w * 4
        for y in range(self.h):
            raw.append(0)
            raw += self.px[y * stride:(y + 1) * stride]

        def chunk(t, d):
            c = struct.pack(">I", len(d)) + t + d
            return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 6, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        png += chunk(b"IEND", b"")
        with open(path, "wb") as f:
            f.write(png)


def _rgba(c):
    if len(c) == 3:
        return (int(c[0]), int(c[1]), int(c[2]), 255)
    return (int(c[0]), int(c[1]), int(c[2]), int(c[3]))


# ---- PNG ---------------------------------------------------------------------------

def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _load_png(data, path):
    pos = 8
    w = h = depth = ctype = interlace = None
    palette = None
    trns = None
    idat = bytearray()
    while pos < len(data):
        ln, = struct.unpack(">I", data[pos:pos + 4])
        t = data[pos + 4:pos + 8]
        d = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if t == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", d)
        elif t == b"PLTE":
            palette = [tuple(d[i:i + 3]) for i in range(0, len(d), 3)]
        elif t == b"tRNS":
            trns = d
        elif t == b"IDAT":
            idat += d
        elif t == b"IEND":
            break
    if w is None:
        raise ImageError("%s: bad PNG (no header)" % path)
    if interlace:
        raise ImageError("%s: interlaced PNGs are not supported - re-save without interlacing" % path)
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if channels is None:
        raise ImageError("%s: unsupported PNG color type %d" % (path, ctype))
    raw = zlib.decompress(bytes(idat))
    bits = depth * channels
    bpp = max(1, bits // 8)
    stride = (w * bits + 7) // 8
    out = bytearray()
    prev = bytearray(stride)
    p = 0
    rows = []
    for y in range(h):
        ft = raw[p]
        line = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                c = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(a, prev[i], c)) & 255
        rows.append(line)
        prev = line
    img = Image(w, h)
    px = img.px
    o = 0
    for line in rows:
        if depth < 8:
            vals = []
            mask = (1 << depth) - 1
            for byte in line:
                for s in range(8 - depth, -1, -depth):
                    vals.append((byte >> s) & mask)
            vals = vals[:w]
        elif depth == 16:
            vals = line[0::2]
        else:
            vals = line
        for x in range(w):
            if ctype == 3:
                idx = vals[x]
                r, g, b = palette[idx] if palette and idx < len(palette) else (0, 0, 0)
                a = trns[idx] if trns and idx < len(trns) else 255
            elif ctype == 0:
                v = vals[x]
                if depth < 8:
                    v = v * 255 // ((1 << depth) - 1)
                r = g = b = v
                a = 255
            elif ctype == 2:
                r, g, b = vals[x * 3], vals[x * 3 + 1], vals[x * 3 + 2]
                a = 255
            elif ctype == 4:
                r = g = b = vals[x * 2]
                a = vals[x * 2 + 1]
            else:
                r, g, b, a = vals[x * 4], vals[x * 4 + 1], vals[x * 4 + 2], vals[x * 4 + 3]
            px[o] = r
            px[o + 1] = g
            px[o + 2] = b
            px[o + 3] = a
            o += 4
    return img


# ---- BMP ----------------------------------------------------------------------------

def _load_bmp(data, path):
    off, = struct.unpack("<I", data[10:14])
    hsize, = struct.unpack("<I", data[14:18])
    w, h, planes, bpp, comp = struct.unpack("<iiHHI", data[18:34])
    if comp not in (0, 3):
        raise ImageError("%s: compressed BMPs are not supported" % path)
    flip = h > 0
    h = abs(h)
    pal = []
    if bpp <= 8:
        ncol, = struct.unpack("<I", data[46:50])
        ncol = ncol or (1 << bpp)
        ps = 14 + hsize
        for i in range(ncol):
            b, g, r, _ = data[ps + i * 4: ps + i * 4 + 4]
            pal.append((r, g, b))
    stride = ((w * bpp + 31) // 32) * 4
    img = Image(w, h)
    px = img.px
    for row in range(h):
        y = h - 1 - row if flip else row
        rs = off + row * stride
        for x in range(w):
            o = (y * w + x) * 4
            if bpp == 8:
                r, g, b = pal[data[rs + x]]
                a = 255
            elif bpp == 4:
                byte = data[rs + x // 2]
                idx = (byte >> 4) if x % 2 == 0 else (byte & 15)
                r, g, b = pal[idx]
                a = 255
            elif bpp == 1:
                byte = data[rs + x // 8]
                idx = (byte >> (7 - x % 8)) & 1
                r, g, b = pal[idx]
                a = 255
            elif bpp == 24:
                b, g, r = data[rs + x * 3: rs + x * 3 + 3]
                a = 255
            elif bpp == 32:
                b, g, r, a = data[rs + x * 4: rs + x * 4 + 4]
                if hsize < 56:
                    a = 255
            else:
                raise ImageError("%s: %d-bit BMP not supported" % (path, bpp))
            px[o], px[o + 1], px[o + 2], px[o + 3] = r, g, b, a
    return img


def save_bmp8(path, w, h, indices, palette):
    """Write an 8-bit indexed BMP (what studiomdl and wad tools expect)."""
    stride = (w + 3) & ~3
    pal = bytearray()
    for i in range(256):
        r, g, b = palette[i] if i < len(palette) else (0, 0, 0)
        pal += bytes((b, g, r, 0))
    pix = bytearray()
    for row in range(h):
        y = h - 1 - row
        line = bytes(indices[y * w:(y + 1) * w])
        pix += line + b"\0" * (stride - w)
    off = 14 + 40 + 1024
    hdr = b"BM" + struct.pack("<IHHI", off + len(pix), 0, 0, off)
    info = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 8, 0, len(pix), 2835, 2835, 256, 256)
    with open(path, "wb") as f:
        f.write(hdr + info + pal + pix)


# ---- TGA -----------------------------------------------------------------------------

def _load_tga(data, path):
    idlen, cmtype, itype = data[0], data[1], data[2]
    w, h, bpp, desc = struct.unpack("<HHBB", data[12:18])
    if itype not in (2, 10) or bpp not in (24, 32):
        raise ImageError("%s: only 24/32-bit truecolor TGA is supported" % path)
    pos = 18 + idlen
    n = w * h
    bpx = bpp // 8
    pixels = []
    if itype == 2:
        for i in range(n):
            pixels.append(data[pos:pos + bpx])
            pos += bpx
    else:
        while len(pixels) < n:
            hdr = data[pos]
            pos += 1
            cnt = (hdr & 0x7F) + 1
            if hdr & 0x80:
                p = data[pos:pos + bpx]
                pos += bpx
                pixels.extend([p] * cnt)
            else:
                for _ in range(cnt):
                    pixels.append(data[pos:pos + bpx])
                    pos += bpx
    img = Image(w, h)
    top = bool(desc & 0x20)
    for i in range(n):
        x = i % w
        y = i // w
        if not top:
            y = h - 1 - y
        p = pixels[i]
        a = p[3] if bpx == 4 else 255
        img.set(x, y, (p[2], p[1], p[0], a))
    return img


# ---- quantization -------------------------------------------------------------------

def quantize(img, max_colors=256, transparent_index=None, alpha_cutoff=128):
    """Convert an RGBA image to (indices bytearray, palette list[(r,g,b)]).

    If transparent_index is given (usually 255), pixels with alpha < cutoff are
    mapped to that index, and it is colored pure blue (0,0,255) as GoldSrc expects.
    """
    px = img.px
    n = img.w * img.h
    if transparent_index not in (None, 255):
        raise ImageError("transparent index must be 255")
    ncol = min(max_colors, 255 if transparent_index is not None else 256)
    counts = {}
    for i in range(n):
        o = i * 4
        if transparent_index is not None and px[o + 3] < alpha_cutoff:
            continue
        key = (px[o] << 16) | (px[o + 1] << 8) | px[o + 2]
        counts[key] = counts.get(key, 0) + 1
    if len(counts) <= ncol:
        palette = [((k >> 16) & 255, (k >> 8) & 255, k & 255) for k in counts]
    else:
        palette = _median_cut(counts, ncol)
    if not palette:
        palette = [(0, 0, 0)]
    usable = list(range(len(palette)))
    palette = list(palette)
    while len(palette) < 256:
        palette.append((0, 0, 0))
    if transparent_index is not None:
        palette[transparent_index] = (0, 0, 255)
    lut = {}
    out = bytearray(n)
    for i in range(n):
        o = i * 4
        if transparent_index is not None and px[o + 3] < alpha_cutoff:
            out[i] = transparent_index
            continue
        key = (px[o] << 16) | (px[o + 1] << 8) | px[o + 2]
        idx = lut.get(key)
        if idx is None:
            r, g, b = px[o], px[o + 1], px[o + 2]
            best = 0
            bd = 1 << 30
            for j in usable:
                pr, pg, pb = palette[j]
                d = (pr - r) * (pr - r) * 3 + (pg - g) * (pg - g) * 4 + (pb - b) * (pb - b) * 2
                if d < bd:
                    bd = d
                    best = j
                    if d == 0:
                        break
            lut[key] = idx = best
        out[i] = idx
    return out, palette


def nearest_index(palette, rgb, limit=256):
    r, g, b = rgb
    best, bd = 0, 1 << 30
    for j in range(min(limit, len(palette))):
        pr, pg, pb = palette[j]
        d = (pr - r) * (pr - r) * 3 + (pg - g) * (pg - g) * 4 + (pb - b) * (pb - b) * 2
        if d < bd:
            bd, best = d, j
    return best


def _median_cut(counts, ncol):
    boxes = [list(counts.items())]
    while len(boxes) < ncol:
        # pick box with largest range * population
        best_i, best_score, best_axis = -1, -1, 0
        for i, box in enumerate(boxes):
            if len(box) < 2:
                continue
            for axis, shift in enumerate((16, 8, 0)):
                vals = [(k >> shift) & 255 for k, _ in box]
                rng = max(vals) - min(vals)
                pop = sum(c for _, c in box)
                score = rng * rng * (pop ** 0.5)
                if score > best_score:
                    best_score, best_i, best_axis = score, i, axis
        if best_i < 0:
            break
        box = boxes.pop(best_i)
        shift = (16, 8, 0)[best_axis]
        box.sort(key=lambda kc: (kc[0] >> shift) & 255)
        total = sum(c for _, c in box)
        acc = 0
        cut = 1
        for j, (_, c) in enumerate(box):
            acc += c
            if acc >= total / 2:
                cut = max(1, min(len(box) - 1, j + 1))
                break
        boxes.append(box[:cut])
        boxes.append(box[cut:])
    pal = []
    for box in boxes:
        tot = sum(c for _, c in box) or 1
        r = sum(((k >> 16) & 255) * c for k, c in box) // tot
        g = sum(((k >> 8) & 255) * c for k, c in box) // tot
        b = sum((k & 255) * c for k, c in box) // tot
        pal.append((r, g, b))
    return pal
