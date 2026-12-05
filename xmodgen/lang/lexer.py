"""Lexer for XGS.

Newlines are significant only as statement terminators and only when not inside
(), [] or a dict literal. The parser skips them where an expression continues.
"""

from .errors import XGSSyntaxError

KEYWORDS = {
    "let", "const", "fn", "return", "if", "elif", "else", "while", "for", "in",
    "break", "continue", "import", "as", "true", "false", "nil", "and", "or", "not",
    "repeat",
}

# longest first
OPERATORS = [
    "**=", "...", "**",
    "==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "%=", "..", "=>", "&&", "||",
    "+", "-", "*", "/", "%", "<", ">", "=", "(", ")", "[", "]", "{", "}",
    ",", ":", ";", ".", "?", "!", "@",
]


class Token:
    __slots__ = ("type", "value", "line", "col", "parts")

    def __init__(self, type_, value, line, col, parts=None):
        self.type = type_    # NUM STR IDENT KW OP NEWLINE EOF
        self.value = value
        self.line = line
        self.col = col
        self.parts = parts   # for interpolated strings: list of str | (src, line, col)

    def __repr__(self):
        return "Token(%s,%r,%d:%d)" % (self.type, self.value, self.line, self.col)


ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "'": "'", "$": "$", "{": "{", "}": "}"}


def tokenize(text, filename="<script>"):
    toks = []
    i = 0
    n = len(text)
    line = 1
    col = 1
    depth = []  # stack of '(' '[' '{'

    def err(msg, l=None, c=None):
        raise XGSSyntaxError(msg, filename, l or line, c or col)

    def emit_newline(l, c):
        if depth and depth[-1] in "([":
            return
        if toks and toks[-1].type == "NEWLINE":
            return
        if not toks:
            return
        toks.append(Token("NEWLINE", "\n", l, c))

    while i < n:
        ch = text[i]
        # whitespace
        if ch == "\n":
            emit_newline(line, col)
            i += 1
            line += 1
            col = 1
            continue
        if ch in " \t\r\f\v\ufeff":
            i += 1
            col += 1
            continue
        # comments
        if ch == "#" or (ch == "/" and i + 1 < n and text[i + 1] == "/"):
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            sl, sc = line, col
            i += 2
            col += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                if text[i] == "\n":
                    line += 1
                    col = 1
                else:
                    col += 1
                i += 1
            if i >= n:
                err("unterminated block comment", sl, sc)
            i += 2
            col += 2
            continue
        # numbers
        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit() and not (toks and toks[-1].type == "OP" and toks[-1].value == ".")):
            sl, sc = line, col
            j = i
            if ch == "0" and i + 1 < n and text[i + 1] in "xX":
                j = i + 2
                while j < n and (text[j] in "0123456789abcdefABCDEF_"):
                    j += 1
                lit = text[i:j].replace("_", "")
                try:
                    val = int(lit, 16)
                except ValueError:
                    err("bad hex number '%s'" % lit)
            else:
                while j < n and (text[j].isdigit() or text[j] == "_"):
                    j += 1
                is_float = False
                if j < n and text[j] == "." and not (j + 1 < n and text[j + 1] == "."):
                    is_float = True
                    j += 1
                    while j < n and (text[j].isdigit() or text[j] == "_"):
                        j += 1
                if j < n and text[j] in "eE":
                    k = j + 1
                    if k < n and text[k] in "+-":
                        k += 1
                    if k < n and text[k].isdigit():
                        is_float = True
                        j = k
                        while j < n and text[j].isdigit():
                            j += 1
                lit = text[i:j].replace("_", "")
                try:
                    val = float(lit) if is_float else int(lit)
                except ValueError:
                    err("bad number '%s'" % lit)
            toks.append(Token("NUM", val, sl, sc))
            col += j - i
            i = j
            continue
        # identifiers / keywords
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            word = text[i:j]
            # raw string r"..."
            if word == "r" and j < n and text[j] in "\"'":
                q = text[j]
                k = j + 1
                while k < n and text[k] != q:
                    if text[k] == "\n":
                        err("unterminated raw string")
                    k += 1
                if k >= n:
                    err("unterminated raw string")
                toks.append(Token("STR", text[j + 1:k], line, col, None))
                col += k + 1 - i
                i = k + 1
                continue
            toks.append(Token("KW" if word in KEYWORDS else "IDENT", word, line, col))
            col += j - i
            i = j
            continue
        # strings
        if ch in "\"'":
            q = ch
            sl, sc = line, col
            triple = text[i:i + 3] == q * 3
            j = i + (3 if triple else 1)
            col += 3 if triple else 1
            parts = []
            buf = []
            interpolated = False
            while True:
                if j >= n:
                    err("unterminated string", sl, sc)
                c = text[j]
                if triple and text[j:j + 3] == q * 3:
                    j += 3
                    col += 3
                    break
                if not triple and c == q:
                    j += 1
                    col += 1
                    break
                if c == "\n":
                    if not triple:
                        err("unterminated string (use \\n or a \"\"\"triple-quoted\"\"\" string)", sl, sc)
                    buf.append(c)
                    line += 1
                    col = 1
                    j += 1
                    continue
                if c == "\\" and j + 1 < n:
                    e = text[j + 1]
                    if e in ESCAPES:
                        buf.append(ESCAPES[e])
                    else:
                        # keep unknown escapes literally (Windows paths like C:\maps)
                        buf.append("\\" + e)
                    j += 2
                    col += 2
                    continue
                if c == "$" and j + 1 < n and text[j + 1] == "{":
                    interpolated = True
                    if buf:
                        parts.append("".join(buf))
                        buf = []
                    k = j + 2
                    d = 1
                    el, ec = line, col + 2
                    while k < n and d > 0:
                        if text[k] == "{":
                            d += 1
                        elif text[k] == "}":
                            d -= 1
                            if d == 0:
                                break
                        elif text[k] == "\n":
                            err("newline inside ${...}")
                        k += 1
                    if k >= n:
                        err("unterminated ${...} in string", sl, sc)
                    parts.append((text[j + 2:k], el, ec))
                    col += k + 1 - j
                    j = k + 1
                    continue
                buf.append(c)
                j += 1
                col += 1
            if buf or not parts:
                parts.append("".join(buf))
            if interpolated:
                toks.append(Token("STR", None, sl, sc, parts))
            else:
                toks.append(Token("STR", "".join(p for p in parts if isinstance(p, str)), sl, sc))
            i = j
            continue
        # operators
        for op in OPERATORS:
            if text.startswith(op, i):
                if op in "([{":
                    depth.append(op)
                elif op in ")]}":
                    if depth:
                        depth.pop()
                toks.append(Token("OP", op, line, col))
                i += len(op)
                col += len(op)
                break
        else:
            err("unexpected character %r" % ch)
    emit_newline(line, col)
    toks.append(Token("EOF", None, line, col))
    return toks
