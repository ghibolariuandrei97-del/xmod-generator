"""General-purpose built-in functions of XGS (math, vectors, lists, strings...).

Angles are in DEGREES everywhere in XGS.
"""

import math
import random as _random

from .nodes import (repr_value, type_name, truthy, to_vec, callable_value, fmt_num, _num)
from .errors import XGSRuntimeError

LIB = {}


def builtin(name, doc=""):
    def deco(fn):
        LIB[name] = (fn, doc)
        return fn
    return deco


_rng = _random.Random(1337)


def _nums(c, minimum=1):
    vals = c.args
    if len(vals) == 1 and isinstance(vals[0], list):
        vals = vals[0]
    if len(vals) < minimum:
        raise c.error("needs at least %d number(s)" % minimum)
    for v in vals:
        if not _num(v):
            raise c.error("expects numbers, got %s" % type_name(v))
    return vals


def _vecarg(c, i, name, n=3):
    return to_vec(c.arg(i, name), n, c, name)


# ---- output / debug --------------------------------------------------------------

@builtin("print", "print(values...) - print to the console")
def _print(c):
    c.interp.out(" ".join(repr_value(a) for a in c.args))


@builtin("warn", "warn(message) - print a warning (the build continues)")
def _warn(c):
    msg = " ".join(repr_value(a) for a in c.args)
    c.interp.out("warning: %s (%s:%d)" % (msg, (c.node.file or "?").replace("\\", "/").split("/")[-1], c.node.line))
    if c.interp.domain is not None:
        c.interp.domain.diag.warn(msg, "%s:%d" % ((c.node.file or "?").replace("\\", "/").split("/")[-1], c.node.line))


@builtin("error", "error(message) - stop the script with an error")
def _error(c):
    raise XGSRuntimeError(" ".join(repr_value(a) for a in c.args), c.node.file, c.node.line, c.node.col)


@builtin("assert", "assert(condition, message?) - stop with an error if condition is false")
def _assert(c):
    if not truthy(c.arg(0, "cond")):
        raise XGSRuntimeError("assertion failed: %s" % repr_value(c.arg(1, "msg", "")), c.node.file, c.node.line, c.node.col)


# ---- types -----------------------------------------------------------------------

@builtin("type", "type(v) - 'number', 'string', 'list', 'dict', 'bool', 'nil', 'function'")
def _type(c):
    return type_name(c.arg(0))


@builtin("str", "str(v) - convert to string")
def _str(c):
    return repr_value(c.arg(0))


@builtin("num", "num(v) - convert string/bool to number")
def _num_fn(c):
    v = c.arg(0)
    if _num(v):
        return v
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, str):
        try:
            return int(v) if v.strip().lstrip("-").isdigit() else float(v)
        except ValueError:
            raise c.error("cannot convert %r to a number" % v)
    raise c.error("cannot convert %s to a number" % type_name(v))


@builtin("int", "int(v) - truncate to whole number")
def _int(c):
    v = c.arg(0)
    if isinstance(v, str):
        try:
            return int(float(v))
        except ValueError:
            raise c.error("cannot convert %r to int" % v)
    if not _num(v):
        raise c.error("expects a number")
    return int(v)


@builtin("bool", "bool(v) - truthiness")
def _bool(c):
    return truthy(c.arg(0))


@builtin("len", "len(list|string|dict)")
def _len(c):
    v = c.arg(0)
    if isinstance(v, (list, str, dict)):
        return len(v)
    raise c.error("len() needs a list, string or dict, got %s" % type_name(v))


@builtin("format", "format(number, decimals) - number to string with fixed decimals")
def _format(c):
    v = c.arg(0, kind="num")
    d = int(c.arg(1, "decimals", 2))
    return ("%." + str(d) + "f") % v


# ---- math (degrees) --------------------------------------------------------------

LIB["pi"] = None  # placeholder, constants are injected as globals


def _m1(fn):
    def f(c):
        v = c.arg(0)
        if isinstance(v, list):
            return [fn(float(x)) for x in v]
        if not _num(v):
            raise c.error("expects a number")
        return fn(v)
    return f


for _name, _fn, _doc in [
    ("sin", lambda x: math.sin(math.radians(x)), "sin(deg)"),
    ("cos", lambda x: math.cos(math.radians(x)), "cos(deg)"),
    ("tan", lambda x: math.tan(math.radians(x)), "tan(deg)"),
    ("asin", lambda x: math.degrees(math.asin(max(-1, min(1, x)))), "asin(v) -> deg"),
    ("acos", lambda x: math.degrees(math.acos(max(-1, min(1, x)))), "acos(v) -> deg"),
    ("atan", lambda x: math.degrees(math.atan(x)), "atan(v) -> deg"),
    ("sqrt", lambda x: math.sqrt(x) if x >= 0 else float("nan"), "sqrt(v)"),
    ("abs", abs, "abs(v)"),
    ("floor", lambda x: int(math.floor(x)), "floor(v)"),
    ("ceil", lambda x: int(math.ceil(x)), "ceil(v)"),
    ("exp", math.exp, "exp(v)"),
    ("log", lambda x: math.log(x) if x > 0 else float("-inf"), "log(v) natural log"),
    ("sign", lambda x: (x > 0) - (x < 0), "sign(v) -> -1, 0, 1"),
    ("rad", math.radians, "rad(deg) -> radians"),
    ("deg", math.degrees, "deg(rad) -> degrees"),
    ("frac", lambda x: x - math.floor(x), "frac(v) - fractional part"),
]:
    LIB[_name] = (_m1(_fn), _doc)
del LIB["pi"]


@builtin("atan2", "atan2(y, x) -> degrees")
def _atan2(c):
    return math.degrees(math.atan2(c.arg(0, kind="num"), c.arg(1, kind="num")))


@builtin("round", "round(v, step=1) - round to nearest step (works on vectors)")
def _round(c):
    v = c.arg(0)
    step = c.arg(1, "step", 1)
    if not _num(step) or step == 0:
        raise c.error("step must be a non-zero number")

    def r(x):
        y = round(x / step) * step
        return int(y) if float(y).is_integer() else y
    if isinstance(v, list):
        return [r(x) for x in v]
    if not _num(v):
        raise c.error("expects a number")
    return r(v)


@builtin("snap", "snap(v, grid) - snap number or vector to a grid")
def _snap(c):
    return _round(c)


@builtin("pow", "pow(a, b)")
def _pow(c):
    return c.arg(0, kind="num") ** c.arg(1, kind="num")


@builtin("min", "min(a, b, ...) or min(list)")
def _min(c):
    return min(_nums(c))


@builtin("max", "max(a, b, ...) or max(list)")
def _max(c):
    return max(_nums(c))


@builtin("sum", "sum(list)")
def _sum(c):
    return sum(_nums(c, 0))


@builtin("clamp", "clamp(v, lo, hi)")
def _clamp(c):
    v, lo, hi = c.arg(0), c.arg(1, kind="num"), c.arg(2, kind="num")
    if isinstance(v, list):
        return [max(lo, min(hi, x)) for x in v]
    return max(lo, min(hi, v))


@builtin("lerp", "lerp(a, b, t) - works on numbers and vectors")
def _lerp(c):
    a, b, t = c.arg(0), c.arg(1), c.arg(2, kind="num")
    if isinstance(a, list) and isinstance(b, list):
        return [x + (y - x) * t for x, y in zip(a, b)]
    return a + (b - a) * t


@builtin("smoothstep", "smoothstep(t) - eased 0..1;  smoothstep(edge0, edge1, x) - like GLSL")
def _smooth(c):
    if len(c.args) >= 3:
        e0, e1, x = c.arg(0, kind="num"), c.arg(1, kind="num"), c.arg(2, kind="num")
        t = 0.0 if e1 == e0 else (x - e0) / float(e1 - e0)
    else:
        t = c.arg(0, kind="num")
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


@builtin("map_range", "map_range(v, a0, a1, b0, b1)")
def _map_range(c):
    v, a0, a1, b0, b1 = [c.arg(i, kind="num") for i in range(5)]
    if a1 == a0:
        return b0
    return b0 + (v - a0) * (b1 - b0) / (a1 - a0)


# ---- random -----------------------------------------------------------------------

@builtin("seed", "seed(n) - make random() repeatable")
def _seed(c):
    _rng.seed(c.arg(0))


@builtin("random", "random() -> 0..1")
def _random_fn(c):
    return _rng.random()


@builtin("randf", "randf(a, b) -> float in [a, b]")
def _randf(c):
    return _rng.uniform(c.arg(0, kind="num"), c.arg(1, kind="num"))


@builtin("randint", "randint(a, b) -> int in [a, b]")
def _randint(c):
    return _rng.randint(int(c.arg(0, kind="num")), int(c.arg(1, kind="num")))


@builtin("choice", "choice(list) - random element")
def _choice(c):
    l = c.arg(0, kind="list")
    if not l:
        raise c.error("empty list")
    return _rng.choice(l)


@builtin("shuffle", "shuffle(list) - shuffles in place, returns list")
def _shuffle(c):
    l = c.arg(0, kind="list")
    _rng.shuffle(l)
    return l


# ---- vectors ------------------------------------------------------------------------

@builtin("vec", "vec(x, y, z) - make a vector (same as [x, y, z])")
def _vec(c):
    if len(c.args) == 1 and _num(c.args[0]):
        return [c.args[0]] * 3
    return [float(x) if not isinstance(x, int) else x for x in _nums(c)]


@builtin("dot", "dot(a, b)")
def _dot(c):
    a, b = c.arg(0, kind="list"), c.arg(1, kind="list")
    return sum(x * y for x, y in zip(a, b))


@builtin("cross", "cross(a, b)")
def _cross(c):
    a, b = _vecarg(c, 0, "a"), _vecarg(c, 1, "b")
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


@builtin("length", "length(v)")
def _length(c):
    v = c.arg(0, kind="list")
    return math.sqrt(sum(x * x for x in v))


@builtin("distance", "distance(a, b)")
def _distance(c):
    a, b = c.arg(0, kind="list"), c.arg(1, kind="list")
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


@builtin("normalize", "normalize(v)")
def _normalize(c):
    v = c.arg(0, kind="list")
    l = math.sqrt(sum(x * x for x in v))
    if l < 1e-12:
        return [0.0] * len(v)
    return [x / l for x in v]


def rotate_vec(v, ang):
    """Rotate v by euler angles [x, y, z] degrees (applied X, then Y, then Z)."""
    x, y, z = v
    ax, ay, az = [math.radians(a) for a in ang]
    if ax:
        ca, sa = math.cos(ax), math.sin(ax)
        y, z = y * ca - z * sa, y * sa + z * ca
    if ay:
        ca, sa = math.cos(ay), math.sin(ay)
        x, z = x * ca + z * sa, -x * sa + z * ca
    if az:
        ca, sa = math.cos(az), math.sin(az)
        x, y = x * ca - y * sa, x * sa + y * ca
    return [x, y, z]


@builtin("rotate_point", "rotate_point(v, [rx, ry, rz], pivot=[0,0,0]) - rotate a point (degrees)")
def _rotate_point(c):
    v = _vecarg(c, 0, "v")
    a = _vecarg(c, 1, "angles")
    p = to_vec(c.arg(2, "pivot", [0, 0, 0]), 3, c, "pivot")
    r = rotate_vec([v[0] - p[0], v[1] - p[1], v[2] - p[2]], a)
    return [r[0] + p[0], r[1] + p[1], r[2] + p[2]]


@builtin("polar", "polar(radius, angle_deg, z=0) -> [x, y, z] on a circle")
def _polar(c):
    r = c.arg(0, kind="num")
    a = math.radians(c.arg(1, kind="num"))
    z = c.arg(2, "z", 0)
    return [r * math.cos(a), r * math.sin(a), z]


# ---- lists ---------------------------------------------------------------------------

@builtin("range", "range(end) | range(start, end, step=1) - list of numbers (end excluded)")
def _range(c):
    a = c.args
    for v in a:
        if not _num(v):
            raise c.error("expects numbers")
    if len(a) == 1:
        start, end, step = 0, a[0], 1
    elif len(a) == 2:
        start, end, step = a[0], a[1], 1
    elif len(a) == 3:
        start, end, step = a
    else:
        raise c.error("range(end) or range(start, end, step)")
    if step == 0:
        raise c.error("step cannot be 0")
    if all(isinstance(x, int) for x in (start, end, step)):
        r = list(range(start, end, step))
    else:
        r = []
        x = start
        while (step > 0 and x < end - 1e-9) or (step < 0 and x > end + 1e-9):
            r.append(x)
            x += step
    if len(r) > 5_000_000:
        raise c.error("range too large")
    return r


@builtin("linspace", "linspace(a, b, n) - n evenly spaced values from a to b (inclusive)")
def _linspace(c):
    a, b, n = c.arg(0, kind="num"), c.arg(1, kind="num"), int(c.arg(2, kind="num"))
    if n < 2:
        return [a]
    return [a + (b - a) * i / (n - 1) for i in range(n)]


@builtin("list", "list(n, value) - list of n copies")
def _list(c):
    n = int(c.arg(0, kind="num"))
    v = c.arg(1, "value", None)
    import copy
    return [copy.deepcopy(v) for _ in range(n)]


@builtin("push", "push(list, value) - append")
def _push(c):
    l = c.arg(0, kind="list")
    l.extend(c.args[1:])
    return l


@builtin("pop", "pop(list)")
def _pop(c):
    l = c.arg(0, kind="list")
    if not l:
        raise c.error("pop from empty list")
    return l.pop()


@builtin("concat", "concat(a, b, ...) - join lists")
def _concat(c):
    out = []
    for a in c.args:
        if not isinstance(a, list):
            raise c.error("concat needs lists")
        out.extend(a)
    return out


@builtin("keys", "keys(dict)")
def _keys(c):
    d = c.arg(0)
    if not isinstance(d, dict):
        raise c.error("keys() needs a dict")
    return list(d.keys())


@builtin("values", "values(dict)")
def _values(c):
    d = c.arg(0)
    if not isinstance(d, dict):
        raise c.error("values() needs a dict")
    return list(d.values())


@builtin("has", "has(dict, key)")
def _has(c):
    d = c.arg(0)
    return isinstance(d, dict) and c.arg(1) in d


@builtin("get", "get(dict, key, default=nil)")
def _get(c):
    d = c.arg(0)
    if not isinstance(d, dict):
        raise c.error("get() needs a dict")
    return d.get(c.arg(1), c.arg(2, "default", None))


@builtin("map", "map(list, fn) - new list with fn applied")
def _map_fn(c):
    l, f = c.arg(0, kind="list"), c.arg(1, "fn", kind="fn")
    return [c.interp.call_value(f, [x], c.node) for x in l]


@builtin("filter", "filter(list, fn) - items where fn(x) is true")
def _filter(c):
    l, f = c.arg(0, kind="list"), c.arg(1, "fn", kind="fn")
    return [x for x in l if truthy(c.interp.call_value(f, [x], c.node))]


@builtin("reverse", "reverse(list) - new reversed list")
def _reverse(c):
    return list(reversed(c.arg(0, kind="list")))


@builtin("sorted", "sorted(list) - new sorted list")
def _sorted(c):
    try:
        return sorted(c.arg(0, kind="list"))
    except TypeError:
        raise c.error("cannot sort mixed types")


@builtin("join", "join(list, sep='')")
def _join(c):
    return c.arg(1, "sep", "").join(repr_value(x) for x in c.arg(0, kind="list"))


@builtin("split", "split(string, sep)")
def _split(c):
    s = c.arg(0, kind="str")
    sep = c.arg(1, "sep", None)
    return s.split(sep) if sep is not None else s.split()


@builtin("upper", "upper(s)")
def _upper(c):
    return c.arg(0, kind="str").upper()


@builtin("lower", "lower(s)")
def _lower(c):
    return c.arg(0, kind="str").lower()


@builtin("zip", "zip(a, b) - list of pairs")
def _zip(c):
    return [list(p) for p in zip(*[c.arg(i, kind="list") for i in range(len(c.args))])]


@builtin("copy", "copy(v) - deep copy of a list/dict")
def _copy(c):
    import copy
    return copy.deepcopy(c.arg(0))


@builtin("call", "call(fn, args...) - call a function value")
def _call(c):
    f = c.arg(0, kind="fn")
    return c.interp.call(f, c.args[1:], {}, c.block, c.node, c.scope)


@builtin("defined", "defined(\"name\") - is a variable defined?")
def _defined(c):
    n = c.arg(0, kind="str")
    return c.scope.lookup(n) is not None or n in c.interp.builtins


CONSTANTS = {
    "pi": math.pi,
    "PI": math.pi,
    "inf": float("inf"),
}
