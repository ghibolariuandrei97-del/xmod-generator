"""In-memory description of a GoldSrc studio model, filled in by scripts."""

# HL activities (from activity.h) - names usable in sequence(activity: "ACT_...")
ACTIVITIES = {
    "ACT_RESET": 0, "ACT_IDLE": 1, "ACT_GUARD": 2, "ACT_WALK": 3, "ACT_RUN": 4, "ACT_FLY": 5,
    "ACT_SWIM": 6, "ACT_HOP": 7, "ACT_LEAP": 8, "ACT_FALL": 9, "ACT_LAND": 10, "ACT_STRAFE_LEFT": 11,
    "ACT_STRAFE_RIGHT": 12, "ACT_ROLL_LEFT": 13, "ACT_ROLL_RIGHT": 14, "ACT_TURN_LEFT": 15,
    "ACT_TURN_RIGHT": 16, "ACT_CROUCH": 17, "ACT_CROUCHIDLE": 18, "ACT_STAND": 19, "ACT_USE": 20,
    "ACT_SIGNAL1": 21, "ACT_SIGNAL2": 22, "ACT_SIGNAL3": 23, "ACT_TWITCH": 24, "ACT_COWER": 25,
    "ACT_SMALL_FLINCH": 26, "ACT_BIG_FLINCH": 27, "ACT_RANGE_ATTACK1": 28, "ACT_RANGE_ATTACK2": 29,
    "ACT_MELEE_ATTACK1": 30, "ACT_MELEE_ATTACK2": 31, "ACT_RELOAD": 32, "ACT_ARM": 33, "ACT_DISARM": 34,
    "ACT_EAT": 35, "ACT_DIESIMPLE": 36, "ACT_DIEBACKWARD": 37, "ACT_DIEFORWARD": 38, "ACT_DIEVIOLENT": 39,
    "ACT_BARNACLE_HIT": 40, "ACT_BARNACLE_PULL": 41, "ACT_BARNACLE_CHOMP": 42, "ACT_BARNACLE_CHEW": 43,
    "ACT_SLEEP": 44, "ACT_INSPECT_FLOOR": 45, "ACT_INSPECT_WALL": 46, "ACT_IDLE_ANGRY": 47,
    "ACT_WALK_HURT": 48, "ACT_RUN_HURT": 49, "ACT_HOVER": 50, "ACT_GLIDE": 51, "ACT_FLY_LEFT": 52,
    "ACT_FLY_RIGHT": 53, "ACT_DETECT_SCENT": 54, "ACT_SNIFF": 55, "ACT_BITE": 56, "ACT_THREAT_DISPLAY": 57,
    "ACT_FEAR_DISPLAY": 58, "ACT_EXCITED": 59, "ACT_SPECIAL_ATTACK1": 60, "ACT_SPECIAL_ATTACK2": 61,
    "ACT_COMBAT_IDLE": 62, "ACT_WALK_SCARED": 63, "ACT_RUN_SCARED": 64, "ACT_VICTORY_DANCE": 65,
    "ACT_DIE_HEADSHOT": 66, "ACT_DIE_CHESTSHOT": 67, "ACT_DIE_GUTSHOT": 68, "ACT_DIE_BACKSHOT": 69,
    "ACT_FLINCH_HEAD": 70, "ACT_FLINCH_CHEST": 71, "ACT_FLINCH_STOMACH": 72, "ACT_FLINCH_LEFTARM": 73,
    "ACT_FLINCH_RIGHTARM": 74, "ACT_FLINCH_LEFTLEG": 75, "ACT_FLINCH_RIGHTLEG": 76,
}

# motion / controller / blend type flags
MOTION_FLAGS = {
    "X": 0x0001, "Y": 0x0002, "Z": 0x0004, "XR": 0x0008, "YR": 0x0010, "ZR": 0x0020,
    "LX": 0x0040, "LY": 0x0080, "LZ": 0x0100, "AX": 0x0200, "AY": 0x0400, "AZ": 0x0800,
    "AXR": 0x1000, "AYR": 0x2000, "AZR": 0x4000, "LOOP": 0x8000,
}

TEXTURE_FLAGS = {
    "flatshade": 0x0001, "chrome": 0x0002, "fullbright": 0x0004, "nomips": 0x0008,
    "alpha": 0x0010, "additive": 0x0020, "masked": 0x0040,
}

HITGROUPS = {"generic": 0, "head": 1, "chest": 2, "stomach": 3, "leftarm": 4, "rightarm": 5,
             "leftleg": 6, "rightleg": 7}

# CS 1.6 / HL limits
MAXSTUDIOVERTS = 2048
MAXSTUDIOTRIANGLES = 20000
MAXSTUDIOBONES = 128
MAXSTUDIOSKINS = 100
MAXSTUDIOSEQUENCES = 2048
MAXSTUDIOMODELS = 32
MAXSTUDIOBODYPARTS = 32
MAXSTUDIOMESHES = 256
MAXSTUDIOCONTROLLERS = 8
MAXSTUDIOEVENTS = 1024


class Bone:
    def __init__(self, name, parent=-1, pos=None, rot=None):
        self.name = name
        self.parent = parent
        self.pos = list(pos or [0.0, 0.0, 0.0])
        self.rot = list(rot or [0.0, 0.0, 0.0])   # degrees [x, y, z]
        self.controllers = [-1] * 6


class Texture:
    def __init__(self, name, image, flags=0):
        self.name = name
        self.image = image
        self.flags = flags


class Vertex:
    __slots__ = ("pos", "normal", "uv", "bone")

    def __init__(self, pos, normal, uv, bone):
        self.pos = pos
        self.normal = normal
        self.uv = uv
        self.bone = bone


class Mesh:
    def __init__(self, texture):
        self.texture = texture
        self.tris = []  # list of (Vertex, Vertex, Vertex), counter-clockwise seen from outside


class SubModel:
    def __init__(self, name):
        self.name = name
        self.meshes = {}  # texture name -> Mesh (insertion ordered)

    def mesh_for(self, texture):
        m = self.meshes.get(texture)
        if m is None:
            m = self.meshes[texture] = Mesh(texture)
        return m

    def tri_count(self):
        return sum(len(m.tris) for m in self.meshes.values())


class BodyPart:
    def __init__(self, name):
        self.name = name
        self.submodels = []


class Key:
    __slots__ = ("frame", "pos", "rot", "ease")

    def __init__(self, frame, pos=None, rot=None, ease="linear"):
        self.frame = frame
        self.pos = pos
        self.rot = rot
        self.ease = ease


class Sequence:
    def __init__(self, name):
        self.name = name
        self.fps = 30.0
        self.frames = None       # None = derived from keys
        self.loop = False
        self.activity = 0
        self.actweight = 0
        self.events = []         # (frame, event, options)
        self.motiontype = 0
        self.linear = [0.0, 0.0, 0.0]
        self.blends = [{}]       # list of {bone_index: [Key]}
        self.frame_data = [None]  # optional raw data per blend: list[frame][bone] = (pos, rot)
        self.blendtype = [0, 0]
        self.blendstart = [0.0, 0.0]
        self.blendend = [0.0, 0.0]
        self.nextseq = 0
        self.entrynode = 0
        self.exitnode = 0
        self.nodeflags = 0
        self.pivots = []


class Attachment:
    def __init__(self, name, bone, pos):
        self.name = name
        self.bone = bone
        self.pos = pos


class Hitbox:
    def __init__(self, bone, group, bbmin, bbmax):
        self.bone = bone
        self.group = group
        self.bbmin = bbmin
        self.bbmax = bbmax


class Controller:
    def __init__(self, bone, type_, start, end, index, rest=0):
        self.bone = bone
        self.type = type_
        self.start = start
        self.end = end
        self.index = index
        self.rest = rest


class ModelData:
    def __init__(self, name):
        self.name = name
        self.eye = [0.0, 0.0, 0.0]
        self.flags = 0
        self.hull_min = [0.0, 0.0, 0.0]
        self.hull_max = [0.0, 0.0, 0.0]
        self.bbox = None                 # optional (min, max) override
        self.bones = []
        self.textures = {}               # name -> Texture (ordered)
        self.bodyparts = []
        self.sequences = []
        self.attachments = []
        self.hitboxes = []
        self.auto_hitboxes = True
        self.controllers = []
        self.skin_families = []          # list of {base_texture: replacement}
        self.scale = 1.0
        self.origin = [0.0, 0.0, 0.0]
        self.output = None               # file name override
        self.source = None               # (file, line) where declared
        self.warnings = []

    def bone_index(self, name):
        for i, b in enumerate(self.bones):
            if b.name.lower() == name.lower():
                return i
        return -1

    def ensure_root_bone(self):
        if not self.bones:
            self.bones.append(Bone("root"))

    def total_tris(self):
        return sum(sm.tri_count() for bp in self.bodyparts for sm in bp.submodels)
