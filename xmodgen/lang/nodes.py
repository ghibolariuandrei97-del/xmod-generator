"""AST nodes for XGS. Every node evaluates itself against a Scope."""

import math
from .errors import XGSRuntimeError, XGSError


class BreakSignal(Exception):
    pass


class ContinueSignal(Exception):
    pass


class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


# ----------------------------------------------------------------------------
# runtime values
# ----------------------------------------------------------------------------

class Scope:
    __slots__ = ("vars", "consts", "parent", "interp", "filename")

    def __init__(self, parent=None, interp=None, filename=None):
        self.vars = {}
        self.consts = None
        self.parent = parent
        self.interp = interp if interp is not None else (parent.interp if parent else None)
        self.filename = filename if filename is not None else (parent.filename if parent else None)

    def lookup(self, name):
        s = self
        while s is not None:
            if name in s.vars:
                return s
            s = s.parent
        return None

    def get(self, name, node):
        s = self.lookup(name)
        if s is None:
            b = self.interp.builtins.get(name)
            if b is not None:
                return b
            near = self.interp.suggest(name, self)
            raise XGSRuntimeError("unknown name '%s'" % name, node.file, node.line, node.col,
                                  hint=("did you mean '%s'?" % near) if near else None)
        return s.vars[name]

    def declare(self, name, value, const=False):
        self.vars[name] = value
        if const:
            if self.consts is None:
                self.consts = set()
            self.consts.add(name)

    def assign(self, name, value, node):
        s = self.lookup(name)
        if s is None:
            self.vars[name] = value
            return
        if s.consts and name in s.consts:
            raise XGSRuntimeError("cannot change constant '%s'" % name, node.file, node.line, node.col)
        s.vars[name] = value


class XFunction:
    """A function written in XGS."""

    def __init__(self, name, params, body, closure, node):
        self.name = name
        self.params = params
        self.body = body
        self.closure = closure
        self.node = node

    def __repr__(self):
        return "<fn %s>" % self.name


class Builtin:
    """A function implemented in Python.

    fn(call) where call is a CallInfo with .args .kwargs .block .node .interp .scope
    """

    def __init__(self, name, fn, doc=""):
        self.name = name
        self.fn = fn
        self.doc = doc

    def __repr__(self):
        return "<builtin %s>" % self.name


class BlockThunk:
    """A trailing { block } passed to a function. Calling it runs the block."""

    def __init__(self, block, scope):
        self.block = block
        self.scope = scope
        self.name = "body"

    def run(self):
        self.block.eval_in(Scope(self.scope))

    def __repr__(self):
        return "<block>"


class CallInfo:
    __slots__ = ("args", "kwargs", "block", "node", "interp", "scope", "name", "used")

    def __init__(self, name, args, kwargs, block, node, interp, scope):
        self.used = set()
        self.name = name
        self.args = args
        self.kwargs = kwargs
        self.block = block
        self.node = node
        self.interp = interp
        self.scope = scope

    def error(self, msg, hint=None):
        return XGSRuntimeError("%s(): %s" % (self.name, msg), self.node.file, self.node.line, self.node.col, hint)

    def arg(self, i, name=None, default=Ellipsis, kind=None):
        """Fetch positional arg i or keyword `name`."""
        if name is not None and name in self.kwargs:
            self.used.add(name)
            v = self.kwargs[name]
        elif i is not None and i < len(self.args):
            v = self.args[i]
        elif default is not Ellipsis:
            return default
        else:
            raise self.error("missing argument '%s'" % (name or i))
        if kind is not None:
            v = coerce(v, kind, self, name or str(i))
        return v

    def opt(self, name, default=None, kind=None):
        self.used.add(name)
        if name in self.kwargs:
            v = self.kwargs[name]
            if kind is not None and v is not None:
                v = coerce(v, kind, self, name)
            return v
        return default

    def run_block(self):
        if self.block is not None:
            self.block.run()


def coerce(v, kind, call, what):
    if kind == "num":
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise call.error("'%s' must be a number, got %s" % (what, type_name(v)))
        return v
    if kind == "int":
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise call.error("'%s' must be a whole number, got %s" % (what, type_name(v)))
        return int(round(v))
    if kind == "str":
        if not isinstance(v, str):
            raise call.error("'%s' must be a string, got %s" % (what, type_name(v)))
        return v
    if kind == "vec3":
        return to_vec(v, 3, call, what)
    if kind == "vec2":
        return to_vec(v, 2, call, what)
    if kind == "list":
        if not isinstance(v, list):
            raise call.error("'%s' must be a list, got %s" % (what, type_name(v)))
        return v
    if kind == "bool":
        return truthy(v)
    if kind == "fn":
        if not callable_value(v):
            raise call.error("'%s' must be a function, got %s" % (what, type_name(v)))
        return v
    return v


def to_vec(v, n, call, what):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return [float(v)] * n
    if not isinstance(v, list) or len(v) != n:
        raise call.error("'%s' must be a %d-number vector like %s, got %s" % (
            what, n, "[x, y, z]" if n == 3 else "[x, y]", repr_value(v)))
    out = []
    for x in v:
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise call.error("'%s' must contain only numbers, got %s" % (what, repr_value(v)))
        out.append(float(x))
    return out


def callable_value(v):
    return isinstance(v, (XFunction, Builtin, BlockThunk))


def truthy(v):
    if v is None or v is False:
        return False
    if v is True:
        return True
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, (str, list, dict)):
        return len(v) > 0
    return True


def type_name(v):
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "dict"
    if callable_value(v):
        return "function"
    return getattr(v, "xgs_type", type(v).__name__)


def fmt_num(v):
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        r = ("%.6f" % v).rstrip("0").rstrip(".")
        return r if r not in ("-0", "") else "0"
    return str(v)


def repr_value(v, top=True):
    if v is None:
        return "nil"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return fmt_num(v)
    if isinstance(v, str):
        return v if top else '"%s"' % v
    if isinstance(v, list):
        return "[" + ", ".join(repr_value(x, False) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join("%s: %s" % (k, repr_value(x, False)) for k, x in v.items()) + "}"
    if hasattr(v, "xgs_repr"):
        return v.xgs_repr()
    return repr(v)


# ----------------------------------------------------------------------------
# operators
# ----------------------------------------------------------------------------

def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _vec(v):
    return isinstance(v, list) and all(_num(x) for x in v)


def arith(op, a, b, node):
    if hasattr(a, "xgs_binop"):
        return a.xgs_binop(op, b, node)
    try:
        if _num(a) and _num(b):
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                if b == 0:
                    raise XGSRuntimeError("division by zero", node.file, node.line, node.col)
                r = a / b
                return r
            if op == "%":
                if b == 0:
                    raise XGSRuntimeError("modulo by zero", node.file, node.line, node.col)
                return a % b
            if op == "**":
                return a ** b
        if op == "+" and isinstance(a, str):
            return a + repr_value(b)
        if op == "+" and isinstance(b, str):
            return repr_value(a) + b
        if op == "..":
            if isinstance(a, list) and isinstance(b, list):
                return a + b
            return repr_value(a) + repr_value(b)
        if isinstance(a, list) and isinstance(b, list) and op in "+-*/":
            if len(a) != len(b):
                raise XGSRuntimeError("vector size mismatch (%d vs %d) in '%s'" % (len(a), len(b), op),
                                      node.file, node.line, node.col)
            return [arith(op, x, y, node) for x, y in zip(a, b)]
        if isinstance(a, list) and _num(b) and op in ("*", "/", "+", "-", "%", "**"):
            return [arith(op, x, b, node) for x in a]
        if _num(a) and isinstance(b, list) and op in ("*", "+"):
            return [arith(op, a, y, node) for y in b]
        if isinstance(a, str) and _num(b) and op == "*":
            return a * int(b)
    except OverflowError:
        raise XGSRuntimeError("number too large", node.file, node.line, node.col)
    raise XGSRuntimeError("cannot use '%s' between %s and %s" % (op, type_name(a), type_name(b)),
                          node.file, node.line, node.col)


def compare(op, a, b, node):
    if op == "==":
        return values_equal(a, b)
    if op == "!=":
        return not values_equal(a, b)
    if op in ("in", "not in"):
        if isinstance(b, (list, str)):
            r = a in b if not isinstance(b, list) else any(values_equal(a, x) for x in b)
        elif isinstance(b, dict):
            r = a in b
        else:
            raise XGSRuntimeError("'in' needs a list, string or dict on the right", node.file, node.line, node.col)
        return r if op == "in" else not r
    if (_num(a) and _num(b)) or (isinstance(a, str) and isinstance(b, str)):
        if op == "<":
            return a < b
        if op == ">":
            return a > b
        if op == "<=":
            return a <= b
        if op == ">=":
            return a >= b
    raise XGSRuntimeError("cannot compare %s and %s with '%s'" % (type_name(a), type_name(b), op),
                          node.file, node.line, node.col)


def values_equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if _num(a) and _num(b):
        return abs(a - b) < 1e-9 if (isinstance(a, float) or isinstance(b, float)) else a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(values_equal(x, y) for x, y in zip(a, b))
    return a == b


# ----------------------------------------------------------------------------
# nodes
# ----------------------------------------------------------------------------

class Node:
    __slots__ = ("file", "line", "col")

    def err(self, msg, hint=None):
        return XGSRuntimeError(msg, self.file, self.line, self.col, hint)


class Program:
    def __init__(self, stmts, filename):
        self.stmts = stmts
        self.filename = filename

    def run(self, scope):
        for s in self.stmts:
            s.exec(scope)


class Const(Node):
    __slots__ = ("value",)

    def __init__(self, value, f, l, c):
        self.value, self.file, self.line, self.col = value, f, l, c

    def eval(self, scope):
        return self.value


class InterpStr(Node):
    __slots__ = ("parts",)

    def __init__(self, parts, f, l, c):
        self.parts, self.file, self.line, self.col = parts, f, l, c

    def eval(self, scope):
        out = []
        for p in self.parts:
            if isinstance(p, str):
                out.append(p)
            else:
                out.append(repr_value(p.eval(scope)))
        return "".join(out)


class Spread(Node):
    __slots__ = ("expr",)

    def __init__(self, expr, f, l, c):
        self.expr, self.file, self.line, self.col = expr, f, l, c


class ListLit(Node):
    __slots__ = ("items",)

    def __init__(self, items, f, l, c):
        self.items, self.file, self.line, self.col = items, f, l, c

    def eval(self, scope):
        out = []
        for it in self.items:
            if isinstance(it, Spread):
                v = it.expr.eval(scope)
                if not isinstance(v, list):
                    raise it.err("can only spread a list with '...'")
                out.extend(v)
            else:
                out.append(it.eval(scope))
        return out


class DictLit(Node):
    __slots__ = ("pairs",)

    def __init__(self, pairs, f, l, c):
        self.pairs, self.file, self.line, self.col = pairs, f, l, c

    def eval(self, scope):
        d = {}
        for k, v in self.pairs:
            key = k.eval(scope)
            if not isinstance(key, (str, int, float)):
                raise k.err("dictionary keys must be strings or numbers")
            d[key] = v.eval(scope)
        return d


class Name(Node):
    __slots__ = ("name",)

    def __init__(self, name, f, l, c):
        self.name, self.file, self.line, self.col = name, f, l, c

    def eval(self, scope):
        return scope.get(self.name, self)


class PropGet(Node):
    __slots__ = ("name",)

    def __init__(self, name, f, l, c):
        self.name, self.file, self.line, self.col = name, f, l, c

    def eval(self, scope):
        return scope.interp.domain_get_prop(self.name, self)


class Unary(Node):
    __slots__ = ("op", "expr")

    def __init__(self, op, expr, f, l, c):
        self.op, self.expr, self.file, self.line, self.col = op, expr, f, l, c

    def eval(self, scope):
        v = self.expr.eval(scope)
        if self.op == "not":
            return not truthy(v)
        if _num(v):
            return -v
        if _vec(v):
            return [-x for x in v]
        raise self.err("cannot negate %s" % type_name(v))


class Binary(Node):
    __slots__ = ("op", "left", "right")

    def __init__(self, op, left, right, f, l, c):
        self.op, self.left, self.right, self.file, self.line, self.col = op, left, right, f, l, c

    def eval(self, scope):
        a = self.left.eval(scope)
        b = self.right.eval(scope)
        op = self.op
        if op in ("==", "!=", "<", ">", "<=", ">=", "in", "not in"):
            return compare(op, a, b, self)
        return arith(op, a, b, self)


class Logical(Node):
    __slots__ = ("op", "left", "right")

    def __init__(self, op, left, right, f, l, c):
        self.op, self.left, self.right, self.file, self.line, self.col = op, left, right, f, l, c

    def eval(self, scope):
        a = self.left.eval(scope)
        if self.op == "and":
            return self.right.eval(scope) if truthy(a) else a
        return a if truthy(a) else self.right.eval(scope)


class Ternary(Node):
    __slots__ = ("cond", "a", "b")

    def __init__(self, cond, a, b, f, l, c):
        self.cond, self.a, self.b, self.file, self.line, self.col = cond, a, b, f, l, c

    def eval(self, scope):
        return self.a.eval(scope) if truthy(self.cond.eval(scope)) else self.b.eval(scope)


class Index(Node):
    __slots__ = ("obj", "idx")

    def __init__(self, obj, idx, f, l, c):
        self.obj, self.idx, self.file, self.line, self.col = obj, idx, f, l, c

    def eval(self, scope):
        o = self.obj.eval(scope)
        i = self.idx.eval(scope)
        return index_get(o, i, self)


def index_get(o, i, node):
    if isinstance(o, (list, str)):
        if not _num(i):
            raise node.err("list/string index must be a number, got %s" % type_name(i))
        ii = int(i)
        if ii < 0:
            ii += len(o)
        if ii < 0 or ii >= len(o):
            raise node.err("index %s out of range (length %d)" % (fmt_num(i), len(o)))
        return o[ii]
    if isinstance(o, dict):
        if i not in o:
            raise node.err("key %s not found in dict" % repr_value(i, False),
                           hint="use d.get(key, default) or 'key in d' to check first")
        return o[i]
    raise node.err("cannot index %s" % type_name(o))


class Slice(Node):
    __slots__ = ("obj", "start", "end")

    def __init__(self, obj, start, end, f, l, c):
        self.obj, self.start, self.end, self.file, self.line, self.col = obj, start, end, f, l, c

    def eval(self, scope):
        o = self.obj.eval(scope)
        s = self.start.eval(scope)
        e = self.end.eval(scope) if self.end is not None else None
        if not isinstance(o, (list, str)):
            raise self.err("can only slice lists and strings")
        return o[int(s): (int(e) if e is not None else None)]


class Member(Node):
    __slots__ = ("obj", "name")

    def __init__(self, obj, name, f, l, c):
        self.obj, self.name, self.file, self.line, self.col = obj, name, f, l, c

    def eval(self, scope):
        o = self.obj.eval(scope)
        return scope.interp.member(o, self.name, self)


class FnExpr(Node):
    __slots__ = ("params", "body")

    def __init__(self, params, body, f, l, c):
        self.params, self.body, self.file, self.line, self.col = params, body, f, l, c

    def eval(self, scope):
        return XFunction("<lambda>", self.params, self.body, scope, self)


class Call(Node):
    __slots__ = ("callee", "args", "kwargs", "block")

    def __init__(self, callee, args, kwargs, block, f, l, c):
        self.callee, self.args, self.kwargs, self.block = callee, args, kwargs, block
        self.file, self.line, self.col = f, l, c

    def eval(self, scope):
        fn = self.callee.eval(scope)
        args = []
        for a in self.args:
            if isinstance(a, Spread):
                v = a.expr.eval(scope)
                if not isinstance(v, list):
                    raise a.err("can only spread a list with '...'")
                args.extend(v)
            else:
                args.append(a.eval(scope))
        kwargs = {k: v.eval(scope) for k, v in self.kwargs}
        block = BlockThunk(self.block, scope) if self.block is not None else None
        return scope.interp.call(fn, args, kwargs, block, self, scope)


# ---- statements -------------------------------------------------------------

class ExprStmt(Node):
    __slots__ = ("expr",)

    def __init__(self, expr, f, l, c):
        self.expr, self.file, self.line, self.col = expr, f, l, c

    def exec(self, scope):
        self.expr.eval(scope)


class Let(Node):
    __slots__ = ("names", "value", "const")

    def __init__(self, names, value, const, f, l, c):
        self.names, self.value, self.const, self.file, self.line, self.col = names, value, const, f, l, c

    def exec(self, scope):
        v = self.value.eval(scope) if self.value is not None else None
        if len(self.names) == 1:
            scope.declare(self.names[0], v, self.const)
            return
        if not isinstance(v, list) or len(v) < len(self.names):
            raise self.err("cannot unpack %s into %d names" % (type_name(v), len(self.names)))
        for n, x in zip(self.names, v):
            scope.declare(n, x, self.const)


class Assign(Node):
    __slots__ = ("target", "op", "value")

    def __init__(self, target, op, value, f, l, c):
        self.target, self.op, self.value, self.file, self.line, self.col = target, op, value, f, l, c

    def exec(self, scope):
        v = self.value.eval(scope)
        t = self.target
        if self.op != "=":
            cur = t.eval(scope)
            v = arith(self.op[:-1], cur, v, self)
        if isinstance(t, Name):
            scope.assign(t.name, v, self)
        elif isinstance(t, Index):
            o = t.obj.eval(scope)
            i = t.idx.eval(scope)
            if isinstance(o, list):
                if not _num(i):
                    raise self.err("list index must be a number")
                ii = int(i)
                if ii < 0:
                    ii += len(o)
                if ii < 0 or ii >= len(o):
                    raise self.err("index %s out of range (length %d)" % (fmt_num(i), len(o)))
                o[ii] = v
            elif isinstance(o, dict):
                o[i] = v
            else:
                raise self.err("cannot assign into %s" % type_name(o))
        elif isinstance(t, Member):
            o = t.obj.eval(scope)
            if isinstance(o, dict):
                o[t.name] = v
            elif isinstance(o, list) and t.name in ("x", "y", "z", "w"):
                idx = "xyzw".index(t.name)
                if idx >= len(o):
                    raise self.err("vector has no .%s component" % t.name)
                o[idx] = v
            elif hasattr(o, "xgs_setattr"):
                o.xgs_setattr(t.name, v, self)
            else:
                raise self.err("cannot set .%s on %s" % (t.name, type_name(o)))


class PropSet(Node):
    __slots__ = ("name", "op", "value")

    def __init__(self, name, op, value, f, l, c):
        self.name, self.op, self.value, self.file, self.line, self.col = name, op, value, f, l, c

    def exec(self, scope):
        v = self.value.eval(scope)
        if self.op != "=":
            cur = scope.interp.domain_get_prop(self.name, self)
            v = arith(self.op[:-1], cur, v, self)
        scope.interp.domain_set_prop(self.name, v, self)


class Block(Node):
    __slots__ = ("stmts",)

    def __init__(self, stmts, f, l, c):
        self.stmts, self.file, self.line, self.col = stmts, f, l, c

    def exec(self, scope):
        self.eval_in(Scope(scope))

    def eval_in(self, scope):
        for s in self.stmts:
            s.exec(scope)


class If(Node):
    __slots__ = ("branches", "else_body")

    def __init__(self, branches, else_body, f, l, c):
        self.branches, self.else_body, self.file, self.line, self.col = branches, else_body, f, l, c

    def exec(self, scope):
        for cond, body in self.branches:
            if truthy(cond.eval(scope)):
                body.exec(scope)
                return
        if self.else_body is not None:
            self.else_body.exec(scope)


class While(Node):
    __slots__ = ("cond", "body")

    def __init__(self, cond, body, f, l, c):
        self.cond, self.body, self.file, self.line, self.col = cond, body, f, l, c

    def exec(self, scope):
        interp = scope.interp
        while truthy(self.cond.eval(scope)):
            interp.tick(self)
            try:
                self.body.exec(scope)
            except BreakSignal:
                break
            except ContinueSignal:
                continue


class Repeat(Node):
    __slots__ = ("count", "var", "body")

    def __init__(self, count, var, body, f, l, c):
        self.count, self.var, self.body, self.file, self.line, self.col = count, var, body, f, l, c

    def exec(self, scope):
        n = self.count.eval(scope)
        if not _num(n):
            raise self.err("repeat needs a number")
        for i in range(int(n)):
            s = Scope(scope)
            if self.var:
                s.vars[self.var] = i
            try:
                self.body.eval_in(s)
            except BreakSignal:
                break
            except ContinueSignal:
                continue


class For(Node):
    __slots__ = ("v1", "v2", "iter", "body")

    def __init__(self, v1, v2, it, body, f, l, c):
        self.v1, self.v2, self.iter, self.body, self.file, self.line, self.col = v1, v2, it, body, f, l, c

    def exec(self, scope):
        it = self.iter.eval(scope)
        if isinstance(it, dict):
            seq = list(it.items()) if self.v2 else list(it.keys())
            pairs = self.v2 is not None
        elif isinstance(it, (list, str)):
            seq = list(enumerate(it)) if self.v2 else list(it)
            pairs = self.v2 is not None
        elif _num(it):
            seq = list(range(int(it)))
            pairs = False
            if self.v2:
                seq = list(enumerate(seq))
                pairs = True
        else:
            raise self.err("cannot loop over %s" % type_name(it))
        for item in seq:
            s = Scope(scope)
            if pairs:
                s.vars[self.v1] = item[0]
                s.vars[self.v2] = item[1]
            else:
                s.vars[self.v1] = item
            try:
                self.body.eval_in(s)
            except BreakSignal:
                break
            except ContinueSignal:
                continue


class FnDef(Node):
    __slots__ = ("name", "params", "body")

    def __init__(self, name, params, body, f, l, c):
        self.name, self.params, self.body, self.file, self.line, self.col = name, params, body, f, l, c

    def exec(self, scope):
        scope.declare(self.name, XFunction(self.name, self.params, self.body, scope, self))


class Return(Node):
    __slots__ = ("value",)

    def __init__(self, value, f, l, c):
        self.value, self.file, self.line, self.col = value, f, l, c

    def exec(self, scope):
        raise ReturnSignal(self.value.eval(scope) if self.value is not None else None)


class Break(Node):
    __slots__ = ()

    def __init__(self, f, l, c):
        self.file, self.line, self.col = f, l, c

    def exec(self, scope):
        raise BreakSignal()


class Continue(Node):
    __slots__ = ()

    def __init__(self, f, l, c):
        self.file, self.line, self.col = f, l, c

    def exec(self, scope):
        raise ContinueSignal()


class Import(Node):
    __slots__ = ("path", "alias")

    def __init__(self, path, alias, f, l, c):
        self.path, self.alias, self.file, self.line, self.col = path, alias, f, l, c

    def exec(self, scope):
        scope.interp.do_import(self.path, self.alias, scope, self)
