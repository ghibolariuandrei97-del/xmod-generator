"""The build session: the object stack scripts write into (model / map /
texture / mesh / entity ...), the transform stack, and collected outputs."""

import os

from ..lang.errors import XGSRuntimeError, Diagnostics
from ..mathx import m_identity, m_concat, m_det3, m_normal_matrix, m_transform, m_rotate, v_norm


class Ctx:
    """One entry on the session stack."""

    kind = "ctx"
    transparent = False          # transform contexts let .props pass through

    def __init__(self, obj=None, **attrs):
        self.obj = obj
        self.attrs = attrs       # inheritable state: tex, bone, texscale ...

    def set_prop(self, session, name, value, node):
        raise node.err("'%s' blocks have no property '.%s'" % (self.kind, name))

    def get_prop(self, session, name, node):
        raise node.err("'%s' blocks have no property '.%s'" % (self.kind, name))


class TransformCtx(Ctx):
    kind = "transform"
    transparent = True

    def __init__(self, matrix, **attrs):
        super().__init__(None, **attrs)
        self.matrix = matrix


class Session:
    def __init__(self, script_path=None, out_dir=None, config=None, log=print):
        self.script_path = os.path.abspath(script_path) if script_path else None
        self.base_dir = os.path.dirname(self.script_path) if script_path else os.getcwd()
        self.out_dir = out_dir
        self.config = config
        self.log = log
        self.stack = []
        self.models = []
        self.maps = []
        self.global_textures = {}     # name -> Image (top-level texture() declarations)
        self.diag = Diagnostics()
        self.interp = None

    # ---- stack ------------------------------------------------------------------
    def push(self, ctx):
        self.stack.append(ctx)

    def pop(self):
        self.stack.pop()

    def run_in(self, ctx, call):
        """Push ctx, run the call's trailing block, pop."""
        self.push(ctx)
        try:
            call.run_block()
        finally:
            self.pop()

    def find(self, *kinds):
        for c in reversed(self.stack):
            if c.kind in kinds:
                return c
        return None

    def top_object(self):
        for c in reversed(self.stack):
            if not c.transparent:
                return c
        return None

    def attr(self, name, default=None):
        for c in reversed(self.stack):
            if name in c.attrs and c.attrs[name] is not None:
                return c.attrs[name]
        return default

    def domain(self):
        """'model', 'map' or None depending on what we're inside."""
        for c in reversed(self.stack):
            if c.kind in ("model",):
                return "model"
            if c.kind in ("map",):
                return "map"
            if c.kind == "texture":
                return "texture"
        return None

    def resolve_path(self, p):
        if os.path.isabs(p):
            return p
        cands = [os.path.join(self.base_dir, p)]
        if self.interp is not None and self.interp.current_file and os.path.isabs(self.interp.current_file):
            cands.insert(0, os.path.join(os.path.dirname(self.interp.current_file), p))
        cands.append(os.path.join(os.getcwd(), p))
        for c in cands:
            if os.path.exists(c):
                return c
        return cands[0]

    # ---- props (.name = value) -------------------------------------------------
    def set_prop(self, name, value, node):
        ctx = self.top_object()
        if ctx is None:
            raise node.err("'.%s = ...' must be inside a model(), map(), texture() or other block" % name)
        ctx.set_prop(self, name, value, node)

    def get_prop(self, name, node):
        ctx = self.top_object()
        if ctx is None:
            raise node.err("'.%s' must be inside a model(), map(), texture() or other block" % name)
        return ctx.get_prop(self, name, node)

    # ---- transforms ---------------------------------------------------------------
    def matrix(self):
        m = m_identity()
        for c in self.stack:
            if isinstance(c, TransformCtx) or getattr(c, "matrix", None) is not None:
                m = m_concat(m, c.matrix)
        return m

    def transform_points(self, pts):
        m = self.matrix()
        return [m_transform(m, p) for p in pts], m

    def transform_tris(self, tris):
        """tris: list of ((p,n,uv),(p,n,uv),(p,n,uv)) -> transformed, winding fixed for mirrors."""
        m = self.matrix()
        if m == m_identity():
            return tris
        nm = m_normal_matrix(m)
        flip = m_det3(m) < 0
        out = []
        for t in tris:
            c = [(m_transform(m, p), v_norm(m_rotate(nm, n)), uv) for (p, n, uv) in t]
            out.append((c[0], c[2], c[1]) if flip else (c[0], c[1], c[2]))
        return out

    def error(self, call, msg, hint=None):
        return call.error(msg, hint)


def need(session, call, *kinds, what=None):
    c = session.find(*kinds)
    if c is None:
        raise call.error("must be used inside %s" % (what or " or ".join("%s()" % k for k in kinds)))
    return c


def vec3(call, v, what):
    from ..lang.nodes import to_vec
    return to_vec(v, 3, call, what)


def runtime_error(call, msg, hint=None):
    return XGSRuntimeError("%s(): %s" % (call.name, msg), call.node.file, call.node.line, call.node.col, hint)
