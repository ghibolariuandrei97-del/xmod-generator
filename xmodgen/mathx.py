"""Small vector / matrix helpers (3x4 matrices, GoldSrc angle conventions)."""

import math


def v_add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def v_sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def v_scale(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def v_mul(a, b):
    return [a[0] * b[0], a[1] * b[1], a[2] * b[2]]


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def v_len(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def v_norm(a):
    l = v_len(a)
    if l < 1e-12:
        return [0.0, 0.0, 0.0]
    return [a[0] / l, a[1] / l, a[2] / l]


def angle_matrix(angles_deg):
    """HL AngleMatrix: angles = [x(roll), y(pitch), z(yaw)] degrees. R = Rz * Ry * Rx.
    Returns 3x4 matrix (list of 3 rows of 4)."""
    ax, ay, az = [math.radians(a) for a in angles_deg]
    sy, cy = math.sin(az), math.cos(az)
    sp, cp = math.sin(ay), math.cos(ay)
    sr, cr = math.sin(ax), math.cos(ax)
    return [
        [cp * cy, sr * sp * cy + cr * -sy, cr * sp * cy + -sr * -sy, 0.0],
        [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy + -sr * cy, 0.0],
        [-sp, sr * cp, cr * cp, 0.0],
    ]


def m_identity():
    return [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]]


def m_concat(a, b):
    """a * b for 3x4 affine matrices."""
    out = [[0.0] * 4 for _ in range(3)]
    for i in range(3):
        for j in range(3):
            out[i][j] = a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j]
        out[i][3] = a[i][0] * b[0][3] + a[i][1] * b[1][3] + a[i][2] * b[2][3] + a[i][3]
    return out


def m_transform(m, v):
    return [
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2] + m[0][3],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2] + m[1][3],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2] + m[2][3],
    ]


def m_rotate(m, v):
    return [
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    ]


def m_invert(m):
    """Inverse of a rigid (rotation+translation) 3x4 matrix."""
    out = [[0.0] * 4 for _ in range(3)]
    for i in range(3):
        for j in range(3):
            out[i][j] = m[j][i]
    t = [m[0][3], m[1][3], m[2][3]]
    for i in range(3):
        out[i][3] = -(out[i][0] * t[0] + out[i][1] * t[1] + out[i][2] * t[2])
    return out


def m_general_inverse(m):
    """Inverse of a general affine 3x4 matrix (handles scale)."""
    a = [row[:3] for row in m]
    det = (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
           - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
           + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    if abs(det) < 1e-12:
        raise ValueError("matrix is not invertible (zero scale?)")
    inv = [[0.0] * 3 for _ in range(3)]
    inv[0][0] = (a[1][1] * a[2][2] - a[1][2] * a[2][1]) / det
    inv[0][1] = (a[0][2] * a[2][1] - a[0][1] * a[2][2]) / det
    inv[0][2] = (a[0][1] * a[1][2] - a[0][2] * a[1][1]) / det
    inv[1][0] = (a[1][2] * a[2][0] - a[1][0] * a[2][2]) / det
    inv[1][1] = (a[0][0] * a[2][2] - a[0][2] * a[2][0]) / det
    inv[1][2] = (a[0][2] * a[1][0] - a[0][0] * a[1][2]) / det
    inv[2][0] = (a[1][0] * a[2][1] - a[1][1] * a[2][0]) / det
    inv[2][1] = (a[0][1] * a[2][0] - a[0][0] * a[2][1]) / det
    inv[2][2] = (a[0][0] * a[1][1] - a[0][1] * a[1][0]) / det
    t = [m[0][3], m[1][3], m[2][3]]
    out = []
    for i in range(3):
        out.append(inv[i] + [-(inv[i][0] * t[0] + inv[i][1] * t[1] + inv[i][2] * t[2])])
    return out


def m_from_trs(translate=None, rotate=None, scale=None):
    m = angle_matrix(rotate) if rotate else m_identity()
    if scale is not None:
        for i in range(3):
            for j in range(3):
                m[i][j] *= scale[j]
    if translate is not None:
        m[0][3], m[1][3], m[2][3] = translate
    return m


def m_det3(m):
    a = m
    return (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
            - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
            + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))


def m_normal_matrix(m):
    """Matrix that transforms normals correctly under m (inverse transpose)."""
    inv = m_general_inverse(m)
    return [[inv[0][0], inv[1][0], inv[2][0], 0.0],
            [inv[0][1], inv[1][1], inv[2][1], 0.0],
            [inv[0][2], inv[1][2], inv[2][2], 0.0]]


def angle_quaternion(angles_rad):
    """HL AngleQuaternion (angles in radians, [x, y, z])."""
    angle = angles_rad[2] * 0.5
    sy, cy = math.sin(angle), math.cos(angle)
    angle = angles_rad[1] * 0.5
    sp, cp = math.sin(angle), math.cos(angle)
    angle = angles_rad[0] * 0.5
    sr, cr = math.sin(angle), math.cos(angle)
    return [sr * cp * cy - cr * sp * sy,
            cr * sp * cy + sr * cp * sy,
            cr * cp * sy - sr * sp * cy,
            cr * cp * cy + sr * sp * sy]


def quaternion_matrix(q, pos):
    x, y, z, w = q
    return [
        [1.0 - 2.0 * y * y - 2.0 * z * z, 2.0 * x * y - 2.0 * w * z, 2.0 * x * z + 2.0 * w * y, pos[0]],
        [2.0 * x * y + 2.0 * w * z, 1.0 - 2.0 * x * x - 2.0 * z * z, 2.0 * y * z - 2.0 * w * x, pos[1]],
        [2.0 * x * z - 2.0 * w * y, 2.0 * y * z + 2.0 * w * x, 1.0 - 2.0 * x * x - 2.0 * y * y, pos[2]],
    ]
