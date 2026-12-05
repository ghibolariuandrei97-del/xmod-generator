"""Hands with jointed fingers + poses, built from smooth meshes.

Hand space (the hand bone): X = finger direction, Y = left, Z = back of the hand.
Finger bones curl with positive Y rotation (fingertips move toward the palm, -Z).
"""

import math

from ..mesh import build as B

# lengths in units (1 unit ~ 1 inch) for scale 1: proximal, middle, distal; radius at base
FINGERS = {
    "index":  ([1.75, 1.05, 0.85], 0.40, 1.20),
    "middle": ([1.95, 1.15, 0.90], 0.41, 0.40),
    "ring":   ([1.80, 1.10, 0.85], 0.38, -0.40),
    "pinky":  ([1.40, 0.82, 0.72], 0.33, -1.15),
}
THUMB = ([1.45, 1.15, 0.95], 0.46)
PALM = (3.9, 3.4, 1.3)            # length, width, thickness

POSES = {
    # per finger: [proximal, middle, distal] curl degrees ; thumb: [yaw, curl1, curl2]
    "open":    {"f": [0, 0, 0], "thumb": [10, 0, 0], "spread": 1.0},
    "relaxed": {"f": [18, 25, 15], "thumb": [20, 15, 10], "spread": 0.6},
    "grip":    {"f": [70, 85, 45], "thumb": [55, 35, 30], "spread": 0.2},
    "fist":    {"f": [88, 100, 70], "thumb": [65, 50, 45], "spread": 0.0},
    "point":   {"f": [80, 95, 65], "thumb": [55, 40, 35], "spread": 0.2, "index": [0, 5, 0]},
    "trigger": {"f": [70, 85, 45], "thumb": [55, 35, 30], "spread": 0.2, "index": [25, 35, 15]},
    "pinch":   {"f": [30, 40, 25], "thumb": [50, 25, 25], "spread": 0.3, "index": [45, 45, 25]},
    "flat":    {"f": [0, 0, 0], "thumb": [0, 0, 0], "spread": 0.0},
}


def bone_names(prefix):
    names = [prefix + "hand"]
    for f in ("thumb", "index", "middle", "ring", "pinky"):
        for i in (1, 2, 3):
            names.append("%s%s%d" % (prefix, f, i))
    return names


def build_hand(side="right", scale=1.0, segments=10):
    """Returns (bones, meshes):
    bones: list of (name, parent_name or None for the hand root, pos, rot) relative to parent,
    meshes: list of (bone_name, Mesh in that bone's space, part) part in ('skin', 'nail')."""
    s = float(scale)
    mir = 1.0 if side.startswith("r") else -1.0
    p = ("r_" if mir > 0 else "l_")
    L, W, T = PALM
    bones = []
    meshes = []
    # palm: rounded block with a softer thumb mound
    palm = B.rounded_box([-0.4 * s, -W / 2 * s, -T / 2 * s], [L * s, W / 2 * s, T / 2 * s], radius=0.5 * s, segments=2)
    mound = B.sphere([1.0 * s, mir * (W / 2 - 0.35) * s, -0.15 * s], 0.95 * s, segments, max(6, segments // 2), (1.5, 0.9, 0.8))
    wrist = B.capsule([-1.6 * s, 0, 0], [0.2 * s, 0, 0], 1.05 * s, radius2=1.15 * s, segments=segments, rings=4)
    meshes.append((p + "hand", palm, "skin"))
    meshes.append((p + "hand", mound, "skin"))
    meshes.append((p + "hand", wrist.scaled([1, 1.25, 0.75]), "skin"))
    for fname, (lens, r0, y) in FINGERS.items():
        parent = p + "hand"
        base = [L * s - 0.1 * s, mir * y * s, 0.05 * s]
        for i, ln in enumerate(lens):
            bn = "%s%s%d" % (p, fname, i + 1)
            pos = base if i == 0 else [lens[i - 1] * s, 0.0, 0.0]
            bones.append((bn, parent, pos, [0.0, 0.0, 0.0]))
            r = r0 * 1.12 * s * (1.0 - 0.1 * i)
            seg = B.capsule([0, 0, 0], [ln * s, 0, 0], r, radius2=r * 0.92, segments=segments, rings=2)
            seg = seg.scaled([1.0, 1.0, 0.88])
            meshes.append((bn, seg, "skin"))
            if i == 2:
                nail = B.box([ln * s * 0.4, -r * 0.6, r * 0.5], [ln * s * 0.98, r * 0.6, r * 0.82])
                meshes.append((bn, nail, "nail"))
            parent = bn
    # thumb: starts at the side of the palm, angled forward and down
    parent = p + "hand"
    tl, tr = THUMB
    for i, ln in enumerate(tl):
        bn = "%sthumb%d" % (p, i + 1)
        if i == 0:
            pos = [0.4 * s, mir * (W / 2 - 0.2) * s, -0.35 * s]
            rot = [-mir * 25.0, 15.0, mir * 45.0]
        else:
            pos = [tl[i - 1] * s, 0.0, 0.0]
            rot = [0.0, 0.0, 0.0]
        bones.append((bn, parent, pos, rot))
        r = tr * 1.1 * s * (1.0 - 0.1 * i)
        seg = B.capsule([0, 0, 0], [ln * s, 0, 0], r, radius2=r * 0.9, segments=segments, rings=2).scaled([1, 1, 0.9])
        meshes.append((bn, seg, "skin"))
        if i == 2:
            nail = B.box([ln * s * 0.4, -r * 0.6, r * 0.5], [ln * s * 0.98, r * 0.6, r * 0.82])
            meshes.append((bn, nail, "nail"))
        parent = bn
    return bones, meshes


def pose_keys(pose, side="right", amount=1.0):
    """Returns {bone_name: rot} for a named pose (or a dict {finger: [c1, c2, c3]})."""
    mir = 1.0 if side.startswith("r") else -1.0
    p = ("r_" if mir > 0 else "l_")
    if isinstance(pose, dict):
        base = dict(POSES["relaxed"])
        base.update(pose)
        pose = base
    else:
        if pose not in POSES:
            raise ValueError("unknown hand pose '%s' (%s)" % (pose, ", ".join(sorted(POSES))))
        pose = POSES[pose]
    out = {}
    spread = pose.get("spread", 0.5)
    for fname, (lens, r0, y) in FINGERS.items():
        curls = pose.get(fname, pose["f"])
        fan = {"index": 6, "middle": 0, "ring": -5, "pinky": -11}[fname] * spread
        for i in range(3):
            rot = [0.0, curls[i] * amount, (mir * fan if i == 0 else 0.0) * amount]
            out["%s%s%d" % (p, fname, i + 1)] = rot
    t = pose.get("thumb", [20, 10, 10])
    out[p + "thumb1"] = [-mir * 25.0, 15.0 + t[1] * 0.4 * amount, mir * (45.0 - t[0] * 0.6 * amount)]
    out[p + "thumb2"] = [0.0, t[1] * amount, 0.0]
    out[p + "thumb3"] = [0.0, t[2] * amount, 0.0]
    return out
