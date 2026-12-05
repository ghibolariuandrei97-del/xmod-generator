"""The XGS interpreter: function calls, members, imports, and hooks for the
model/map domain layer."""

import difflib
import os
import sys

from .errors import XGSError, XGSRuntimeError, register_source
from .parser import parse
from . import nodes as N
from .nodes import (Scope, XFunction, Builtin, BlockThunk, CallInfo, ReturnSignal,
                    BreakSignal, ContinueSignal, type_name, repr_value, truthy)

MAX_DEPTH = 400


class Interpreter:
    def __init__(self, domain=None, search_paths=None, out=None, max_steps=50_000_000):
        self.builtins = {}
        self.domain = domain
        self.depth = 0
        self.steps = 0
        self.max_steps = max_steps
        self.out = out or (lambda s: print(s))
        self.search_paths = list(search_paths or [])
        self.modules = {}       # abs path -> module dict
        self.included = set()   # abs paths imported without alias
        self.importing = []
        self.globals = Scope(interp=self, filename="<global>")
        self.file_stack = []
        self._warned = set()
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))

    # ---- registration ------------------------------------------------------
    def register(self, name, fn, doc=""):
        self.builtins[name] = Builtin(name, fn, doc)

    def register_module(self, module_dict):
        for name, (fn, doc) in module_dict.items():
            self.register(name, fn, doc)

    # ---- running -------------------------------------------------------------
    def run_source(self, text, filename="<script>", scope=None):
        register_source(filename, text)
        prog = parse(text, filename)
        scope = scope or self.globals
        old = scope.filename
        scope.filename = filename
        self.file_stack.append(filename)
        try:
            prog.run(scope)
        except ReturnSignal:
            pass
        except (BreakSignal, ContinueSignal):
            raise XGSRuntimeError("'break'/'continue' used outside of a loop", filename, 0, 0)
        finally:
            self.file_stack.pop()
            scope.filename = old
        return scope

    def run_file(self, path):
        path = os.path.abspath(path)
        with open(path, "r", encoding="utf-8-sig") as f:
            text = f.read()
        self.search_paths.insert(0, os.path.dirname(path))
        return self.run_source(text, path)

    @property
    def current_file(self):
        return self.file_stack[-1] if self.file_stack else None

    def tick(self, node):
        self.steps += 1
        if self.steps > self.max_steps:
            raise node.err("script ran too long (possible infinite loop)",
                           hint="increase with --max-steps if this is intended")

    # ---- calls -----------------------------------------------------------------
    def call(self, fn, args, kwargs, block, node, scope):
        if isinstance(fn, Builtin):
            info = CallInfo(fn.name, args, kwargs, block, node, self, scope)
            try:
                result = fn.fn(info)
                if kwargs:
                    unknown = [k for k in kwargs if k not in info.used]
                    if unknown:
                        self.warn_unknown_options(fn.name, unknown, node)
                return result
            except XGSError as e:
                if not e.filename:
                    e.filename, e.line, e.col = node.file, node.line, node.col
                raise
            except (BreakSignal, ContinueSignal, ReturnSignal):
                raise
            except RecursionError:
                raise XGSRuntimeError("recursion too deep", node.file, node.line, node.col)
            except (ValueError, TypeError, ZeroDivisionError, IndexError, KeyError, OverflowError) as e:
                if os.environ.get("XMODGEN_DEBUG"):
                    raise
                raise XGSRuntimeError("%s(): %s" % (fn.name, e), node.file, node.line, node.col)
        if isinstance(fn, XFunction):
            return self.call_user(fn, args, kwargs, block, node)
        if isinstance(fn, BlockThunk):
            if args or kwargs:
                raise node.err("a block does not take arguments")
            fn.run()
            return None
        raise node.err("cannot call %s (it is a %s)" % (repr_value(fn), type_name(fn)))

    def call_value(self, fn, args, node, kwargs=None):
        """Call any XGS callable from Python (used by builtins like map/filter)."""
        return self.call(fn, list(args), kwargs or {}, None, node, self.globals)

    def call_user(self, fn, args, kwargs, block, node):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            self.depth = 0
            raise node.err("too much recursion (more than %d nested calls)" % MAX_DEPTH)
        try:
            scope = Scope(fn.closure)
            params = fn.params
            ai = 0
            used_kw = set()
            for name, default, rest in params:
                if rest:
                    scope.vars[name] = list(args[ai:])
                    ai = len(args)
                    continue
                if name == "body" and block is not None and name not in kwargs and ai >= len(args):
                    scope.vars[name] = block
                    continue
                if ai < len(args):
                    scope.vars[name] = args[ai]
                    ai += 1
                elif name in kwargs:
                    scope.vars[name] = kwargs[name]
                    used_kw.add(name)
                elif default is not None:
                    scope.vars[name] = default.eval(scope)
                else:
                    scope.vars[name] = None
            if ai < len(args):
                raise node.err("%s() takes %d arguments but %d were given" % (fn.name, len(params), len(args)))
            extra = set(kwargs) - used_kw - {p[0] for p in params}
            if extra:
                raise node.err("%s() got unknown named argument(s): %s" % (fn.name, ", ".join(sorted(extra))))
            if block is not None and "body" not in scope.vars:
                raise node.err("%s() was given a { block } but has no 'body' parameter" % fn.name,
                               hint="declare it like: fn %s(..., body) { ... body() ... }" % fn.name)
            try:
                fn.body.eval_in(scope)
            except ReturnSignal as r:
                return r.value
            except (BreakSignal, ContinueSignal):
                raise node.err("'break'/'continue' used outside of a loop in %s()" % fn.name)
            return None
        except XGSError as e:
            if len(e.trace) < 12:
                e.trace.append((fn.name, node.file, node.line))
            raise
        finally:
            self.depth -= 1

    def warn_unknown_options(self, name, unknown, node):
        key = (node.file, node.line, name)
        if key in self._warned:
            return
        self._warned.add(key)
        msg = "%s(): unknown option%s %s (ignored - check the spelling)" % (
            name, "s" if len(unknown) > 1 else "", ", ".join("'%s'" % u for u in unknown))
        where = "%s:%d" % (os.path.basename(node.file or "?"), node.line)
        self.out("warning: %s [%s]" % (msg, where))
        if self.domain is not None and hasattr(self.domain, "diag"):
            self.domain.diag.warn(msg, where)

    # ---- members -----------------------------------------------------------------
    def member(self, o, name, node):
        if isinstance(o, dict):
            if name in o:
                return o[name]
            m = DICT_METHODS.get(name)
            if m:
                return Builtin("dict." + name, lambda c, o=o, m=m: m(o, c))
            raise node.err("dict has no key '%s'" % name, hint="use d.get(\"%s\", default)" % name)
        if isinstance(o, list):
            if name in ("x", "y", "z", "w"):
                i = "xyzw".index(name)
                if i >= len(o):
                    raise node.err("vector has no .%s component" % name)
                return o[i]
            m = LIST_METHODS.get(name)
            if m:
                return Builtin("list." + name, lambda c, o=o, m=m: m(o, c))
            raise node.err("list has no method '%s'" % name)
        if isinstance(o, str):
            m = STR_METHODS.get(name)
            if m:
                return Builtin("string." + name, lambda c, o=o, m=m: m(o, c))
            raise node.err("string has no method '%s'" % name)
        if hasattr(o, "xgs_getattr"):
            return o.xgs_getattr(name, node)
        raise node.err("%s has no member '%s'" % (type_name(o), name))

    # ---- domain hooks ------------------------------------------------------------
    def domain_set_prop(self, name, value, node):
        if self.domain is None:
            raise node.err("'.%s = ...' can only be used inside a model(), map() or other object block" % name)
        self.domain.set_prop(name, value, node)

    def domain_get_prop(self, name, node):
        if self.domain is None:
            raise node.err("'.%s' can only be used inside a model(), map() or other object block" % name)
        return self.domain.get_prop(name, node)

    # ---- imports -------------------------------------------------------------
    def resolve_import(self, path, node):
        cands = []
        p = path if path.endswith(".xgs") else path + ".xgs"
        base = os.path.dirname(node.file) if node.file and os.path.isabs(node.file) else os.getcwd()
        for d in [base] + self.search_paths:
            cands.append(os.path.join(d, p))
        for c in cands:
            if os.path.isfile(c):
                return os.path.abspath(c)
        raise node.err("cannot find import '%s'" % path,
                       hint="searched: " + "; ".join(os.path.dirname(c) or "." for c in cands[:5]))

    def do_import(self, path, alias, scope, node):
        full = self.resolve_import(path, node)
        if full in self.importing:
            raise node.err("circular import of '%s'" % path)
        if alias is None:
            if full in self.included:
                return
            self.included.add(full)
            self.importing.append(full)
            try:
                with open(full, "r", encoding="utf-8-sig") as f:
                    self.run_source(f.read(), full, self.globals)
            finally:
                self.importing.pop()
            return
        if full not in self.modules:
            self.importing.append(full)
            try:
                mscope = Scope(self.globals)
                with open(full, "r", encoding="utf-8-sig") as f:
                    self.run_source(f.read(), full, mscope)
                self.modules[full] = dict(mscope.vars)
            finally:
                self.importing.pop()
        scope.declare(alias, self.modules[full])

    def suggest(self, name, scope):
        names = set(self.builtins)
        s = scope
        while s is not None:
            names.update(s.vars)
            s = s.parent
        m = difflib.get_close_matches(name, list(names), n=1, cutoff=0.6)
        return m[0] if m else None


# ---- methods on builtin types ---------------------------------------------------

def _fn_arg(c, i=0):
    f = c.arg(i, "fn")
    if not N.callable_value(f):
        raise c.error("expects a function")
    return f


def _list_map(o, c):
    f = _fn_arg(c)
    return [c.interp.call_value(f, [x], c.node) for x in o]


def _list_filter(o, c):
    f = _fn_arg(c)
    return [x for x in o if truthy(c.interp.call_value(f, [x], c.node))]


def _list_each(o, c):
    f = _fn_arg(c)
    for i, x in enumerate(o):
        c.interp.call_value(f, [x, i], c.node) if _arity(f) >= 2 else c.interp.call_value(f, [x], c.node)
    return None


def _arity(f):
    if isinstance(f, XFunction):
        return len(f.params)
    return 1


def _list_reduce(o, c):
    f = _fn_arg(c)
    acc = c.arg(1, "init", None)
    items = list(o)
    if acc is None:
        if not items:
            return None
        acc = items.pop(0)
    for x in items:
        acc = c.interp.call_value(f, [acc, x], c.node)
    return acc


def _list_sort(o, c):
    key = c.arg(0, "key", None)
    rev = truthy(c.opt("reverse", False))
    try:
        if key is None:
            o.sort(reverse=rev)
        else:
            o.sort(key=lambda x: c.interp.call_value(key, [x], c.node), reverse=rev)
    except TypeError:
        raise c.error("cannot sort mixed types")
    return o


def _list_pop(o, c):
    if not o:
        raise c.error("pop from empty list")
    i = c.arg(0, "index", -1)
    return o.pop(int(i))


def _list_remove(o, c):
    v = c.arg(0)
    for i, x in enumerate(o):
        if N.values_equal(x, v):
            del o[i]
            return True
    return False


def _list_index(o, c):
    v = c.arg(0)
    for i, x in enumerate(o):
        if N.values_equal(x, v):
            return i
    return -1


LIST_METHODS = {
    "push": lambda o, c: (o.extend(c.args), o)[1],
    "append": lambda o, c: (o.extend(c.args), o)[1],
    "pop": _list_pop,
    "insert": lambda o, c: (o.insert(int(c.arg(0)), c.arg(1)), o)[1],
    "remove": _list_remove,
    "index": _list_index,
    "contains": lambda o, c: _list_index(o, c) >= 0,
    "len": lambda o, c: len(o),
    "join": lambda o, c: c.arg(0, "sep", "").join(repr_value(x) for x in o),
    "map": _list_map,
    "filter": _list_filter,
    "each": _list_each,
    "reduce": _list_reduce,
    "sort": _list_sort,
    "reverse": lambda o, c: (o.reverse(), o)[1],
    "copy": lambda o, c: list(o),
    "slice": lambda o, c: o[int(c.arg(0, "start", 0)): (int(c.arg(1, "end")) if c.arg(1, "end", None) is not None else None)],
    "extend": lambda o, c: (o.extend(c.arg(0, kind="list")), o)[1],
    "clear": lambda o, c: (o.clear(), o)[1],
    "first": lambda o, c: o[0] if o else None,
    "last": lambda o, c: o[-1] if o else None,
    "sum": lambda o, c: sum(o) if all(N._num(x) for x in o) else (_ for _ in ()).throw(c.error("sum needs numbers")),
}

STR_METHODS = {
    "upper": lambda o, c: o.upper(),
    "lower": lambda o, c: o.lower(),
    "len": lambda o, c: len(o),
    "trim": lambda o, c: o.strip(),
    "split": lambda o, c: o.split(c.arg(0, "sep", None)) if c.arg(0, "sep", None) is not None else o.split(),
    "contains": lambda o, c: c.arg(0, kind="str") in o,
    "startswith": lambda o, c: o.startswith(c.arg(0, kind="str")),
    "endswith": lambda o, c: o.endswith(c.arg(0, kind="str")),
    "replace": lambda o, c: o.replace(c.arg(0, kind="str"), c.arg(1, kind="str")),
    "find": lambda o, c: o.find(c.arg(0, kind="str")),
    "slice": lambda o, c: o[int(c.arg(0, "start", 0)): (int(c.arg(1, "end")) if c.arg(1, "end", None) is not None else None)],
    "repeat": lambda o, c: o * int(c.arg(0, kind="num")),
    "pad": lambda o, c: o.ljust(int(c.arg(0, kind="num"))),
    "lpad": lambda o, c: o.rjust(int(c.arg(0, kind="num")), c.arg(1, "char", " ")),
}

DICT_METHODS = {
    "keys": lambda o, c: list(o.keys()),
    "values": lambda o, c: list(o.values()),
    "items": lambda o, c: [[k, v] for k, v in o.items()],
    "has": lambda o, c: c.arg(0) in o,
    "get": lambda o, c: o.get(c.arg(0), c.arg(1, "default", None)),
    "remove": lambda o, c: o.pop(c.arg(0), None),
    "len": lambda o, c: len(o),
    "copy": lambda o, c: dict(o),
    "merge": lambda o, c: (o.update(c.arg(0)), o)[1],
}
