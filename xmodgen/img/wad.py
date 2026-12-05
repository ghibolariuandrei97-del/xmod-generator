"""WAD3 (Half-Life texture archive) writer and reader."""

import struct

from .image import Image, ImageError, quantize, nearest_index

MIPTEX_TYPE = 0x43


class WadTexture:
    def __init__(self, name, width, height, mips, palette):
        self.name = name
        self.width = width
        self.height = height
        self.mips = mips          # 4 bytearrays of indices
        self.palette = palette    # 256 (r,g,b)

    def to_image(self):
        img = Image(self.width, self.height)
        p = img.px
        pal = self.palette
        transparent = self.name.startswith("{")
        for i, idx in enumerate(self.mips[0]):
            r, g, b = pal[idx]
            o = i * 4
            p[o], p[o + 1], p[o + 2] = r, g, b
            p[o + 3] = 0 if (transparent and idx == 255) else 255
        return img


def check_texture_name(name):
    if not name:
        return "texture name is empty"
    if len(name) > 15:
        return "texture name '%s' is longer than 15 characters" % name
    for ch in name:
        if ord(ch) < 33 or ord(ch) > 126 or ch in "\"; ":
            return "texture name '%s' contains an invalid character %r" % (name, ch)
    return None


def image_to_wadtexture(name, img, dither=False):
    """Quantize an RGBA image and build the 4 mip levels."""
    err = check_texture_name(name)
    if err:
        raise ImageError(err)
    if img.w % 16 or img.h % 16:
        raise ImageError("map texture '%s' is %dx%d - width and height must be multiples of 16" % (name, img.w, img.h))
    transparent = name.startswith("{")
    if transparent:
        img = img.blue_to_alpha()
    idx, pal = quantize(img, 256, 255 if transparent else None)
    mips = [idx]
    w, h = img.w, img.h
    lut = {}
    src = img
    for level in range(1, 4):
        mw, mh = w >> level, h >> level
        step = 1 << level
        m = bytearray(mw * mh)
        for y in range(mh):
            for x in range(mw):
                r = g = b = a_cnt = n = 0
                for yy in range(y * step, y * step + step):
                    for xx in range(x * step, x * step + step):
                        o = (yy * w + xx) * 4
                        if transparent and src.px[o + 3] < 128:
                            a_cnt += 1
                            continue
                        r += src.px[o]
                        g += src.px[o + 1]
                        b += src.px[o + 2]
                        n += 1
                if transparent and a_cnt * 2 >= step * step:
                    m[y * mw + x] = 255
                    continue
                n = max(1, n)
                key = (r // n, g // n, b // n)
                v = lut.get(key)
                if v is None:
                    v = nearest_index(pal, key, 255 if transparent else 256)
                    lut[key] = v
                m[y * mw + x] = v
        mips.append(m)
    return WadTexture(name, w, h, mips, pal)


def miptex_bytes(tex, embed=True):
    name = tex.name.encode("ascii")[:15].ljust(16, b"\0")
    w, h = tex.width, tex.height
    if not embed:
        return name + struct.pack("<II4I", w, h, 0, 0, 0, 0)
    o0 = 40
    o1 = o0 + w * h
    o2 = o1 + (w * h) // 4
    o3 = o2 + (w * h) // 16
    data = name + struct.pack("<II4I", w, h, o0, o1, o2, o3)
    for m in tex.mips:
        data += bytes(m)
    data += struct.pack("<H", 256)
    for r, g, b in tex.palette[:256]:
        data += bytes((r, g, b))
    data += b"\0\0"
    return data


def write_wad(path, textures):
    blobs = []
    pos = 12
    for t in textures:
        b = miptex_bytes(t)
        pad = (4 - len(b) % 4) % 4
        blobs.append((t.name, pos, b + b"\0" * pad, len(b)))
        pos += len(b) + pad
    dir_ofs = pos
    out = bytearray(b"WAD3" + struct.pack("<ii", len(textures), dir_ofs))
    for _, _, b, _ in blobs:
        out += b
    for name, p, b, size in blobs:
        out += struct.pack("<iiibbh", p, size, size, MIPTEX_TYPE, 0, 0)
        out += name.encode("ascii")[:15].ljust(16, b"\0")
    with open(path, "wb") as f:
        f.write(out)


def parse_miptex(data, ofs=0):
    name = data[ofs:ofs + 16].split(b"\0")[0].decode("ascii", "replace")
    w, h, o0, o1, o2, o3 = struct.unpack("<II4I", data[ofs + 16:ofs + 40])
    if o0 == 0:
        return name, w, h, None
    if w == 0 or h == 0 or w > 4096 or h > 4096:
        raise ImageError("bad miptex size %dx%d for '%s'" % (w, h, name))
    mips = []
    for i, o in enumerate((o0, o1, o2, o3)):
        n = (w >> i) * (h >> i)
        mips.append(bytearray(data[ofs + o: ofs + o + n]))
    pal_ofs = ofs + o3 + (w >> 3) * (h >> 3) + 2
    raw = data[pal_ofs:pal_ofs + 768]
    if len(raw) < 768:
        raise ImageError("truncated palette in '%s'" % name)
    pal = [tuple(raw[i:i + 3]) for i in range(0, 768, 3)]
    return name, w, h, WadTexture(name, w, h, mips, pal)


class WadFile:
    """Reads a WAD3 file. Texture lookup is case-insensitive."""

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            self.data = f.read()
        if self.data[:4] not in (b"WAD3", b"WAD2"):
            raise ImageError("%s is not a WAD3 file" % path)
        n, dofs = struct.unpack("<ii", self.data[4:12])
        self.entries = {}
        for i in range(n):
            o = dofs + i * 32
            fp, dsize, size, typ, comp, _ = struct.unpack("<iiibbh", self.data[o:o + 16])
            name = self.data[o + 16:o + 32].split(b"\0")[0].decode("ascii", "replace")
            self.entries[name.upper()] = (fp, dsize, size, typ, comp, name)

    def names(self):
        return [e[5] for e in self.entries.values() if e[3] == MIPTEX_TYPE]

    def has(self, name):
        return name.upper() in self.entries

    def size_of(self, name):
        e = self.entries.get(name.upper())
        if not e:
            return None
        w, h = struct.unpack("<II", self.data[e[0] + 16:e[0] + 24])
        return w, h

    def get(self, name):
        e = self.entries.get(name.upper())
        if not e:
            return None
        if e[4] != 0:
            raise ImageError("compressed WAD lumps are not supported")
        return parse_miptex(self.data, e[0])[3]
