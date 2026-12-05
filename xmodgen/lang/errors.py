"""Error types for the XGS language (xmod Generator Script)."""

import os

_source_cache = {}


def register_source(filename, text):
    _source_cache[filename] = text.splitlines()


def source_line(filename, line):
    lines = _source_cache.get(filename)
    if lines is None or line < 1 or line > len(lines):
        return None
    return lines[line - 1]


class XGSError(Exception):
    """Any error raised while lexing, parsing, running or compiling a script."""

    kind = "error"

    def __init__(self, message, filename=None, line=0, col=0, hint=None):
        super().__init__(message)
        self.message = message
        self.filename = filename
        self.line = line
        self.col = col
        self.hint = hint
        self.trace = []  # list of (funcname, filename, line)

    def where(self):
        if not self.filename:
            return ""
        return "%s:%d:%d" % (os.path.basename(self.filename), self.line, self.col)

    def format(self):
        out = []
        loc = self.where()
        out.append("%s%s: %s" % ((loc + ": ") if loc else "", self.kind, self.message))
        src = source_line(self.filename, self.line) if self.filename else None
        if src is not None:
            out.append("    %s" % src.rstrip())
            caret_col = max(1, self.col)
            prefix = "".join(c if c == "\t" else " " for c in src[: caret_col - 1])
            out.append("    %s^" % prefix)
        if self.hint:
            out.append("  hint: %s" % self.hint)
        for fname, ffile, fline in self.trace:
            out.append("  in %s (called at %s:%d)" % (fname, os.path.basename(ffile or "?"), fline))
        return "\n".join(out)

    def __str__(self):
        return self.format()


class XGSSyntaxError(XGSError):
    kind = "syntax error"


class XGSRuntimeError(XGSError):
    kind = "runtime error"


class XGSCompileError(XGSError):
    kind = "compile error"


class Diagnostics:
    """Collects warnings / errors from validators without stopping at the first one."""

    def __init__(self):
        self.items = []  # (level, message, where)

    def warn(self, msg, where=""):
        self.items.append(("warning", msg, where))

    def error(self, msg, where=""):
        self.items.append(("error", msg, where))

    def info(self, msg, where=""):
        self.items.append(("info", msg, where))

    @property
    def errors(self):
        return [i for i in self.items if i[0] == "error"]

    @property
    def warnings(self):
        return [i for i in self.items if i[0] == "warning"]

    def extend(self, other):
        self.items.extend(other.items)

    def report(self, printer=print, show_info=True):
        for level, msg, where in self.items:
            if level == "info" and not show_info:
                continue
            w = (" [%s]" % where) if where else ""
            printer("  %-7s %s%s" % (level + ":", msg, w))
