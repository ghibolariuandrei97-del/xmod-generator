"""Recursive-descent / Pratt parser for XGS. Produces node objects from nodes.py."""

from .errors import XGSSyntaxError
from .lexer import tokenize
from . import nodes as N

BINARY_PREC = {
    "or": 1, "||": 1,
    "and": 2, "&&": 2,
    # 3 = not (unary)
    "==": 4, "!=": 4, "<": 4, ">": 4, "<=": 4, ">=": 4, "in": 4,
    "..": 5,
    "+": 6, "-": 6,
    "*": 7, "/": 7, "%": 7,
    # 8 = unary minus
    "**": 9,
}

ASSIGN_OPS = {"=", "+=", "-=", "*=", "/=", "%=", "**="}


class Parser:
    def __init__(self, tokens, filename):
        self.toks = tokens
        self.pos = 0
        self.filename = filename
        self.no_block = 0

    def header_expr(self):
        # expressions in if/while/for/repeat headers never take a trailing block
        self.no_block += 1
        try:
            return self.expression()
        finally:
            self.no_block -= 1

    # ---- token helpers -------------------------------------------------
    @property
    def tok(self):
        return self.toks[self.pos]

    def peek(self, k=1):
        p = min(self.pos + k, len(self.toks) - 1)
        return self.toks[p]

    def advance(self):
        t = self.toks[self.pos]
        if self.pos < len(self.toks) - 1:
            self.pos += 1
        return t

    def error(self, msg, tok=None, hint=None):
        t = tok or self.tok
        raise XGSSyntaxError(msg, self.filename, t.line, t.col, hint)

    def is_op(self, v, tok=None):
        t = tok or self.tok
        return t.type == "OP" and t.value == v

    def is_kw(self, v, tok=None):
        t = tok or self.tok
        return t.type == "KW" and t.value == v

    def expect_op(self, v, hint=None):
        if not self.is_op(v):
            self.error("expected '%s' but found %s" % (v, self.describe(self.tok)), hint=hint)
        return self.advance()

    def expect_ident(self, what="name"):
        if self.tok.type != "IDENT":
            self.error("expected %s but found %s" % (what, self.describe(self.tok)))
        return self.advance()

    def skip_nl(self):
        while self.tok.type == "NEWLINE" or self.is_op(";"):
            self.advance()

    def skip_newlines_only(self):
        while self.tok.type == "NEWLINE":
            self.advance()

    @staticmethod
    def describe(t):
        if t.type == "EOF":
            return "end of file"
        if t.type == "NEWLINE":
            return "end of line"
        if t.type == "STR":
            return "a string"
        if t.type == "NUM":
            return "number %r" % t.value
        return "'%s'" % t.value

    def pos_of(self, t):
        return (self.filename, t.line, t.col)

    # ---- program / statements -----------------------------------------
    def parse_program(self):
        stmts = []
        self.skip_nl()
        while self.tok.type != "EOF":
            stmts.append(self.statement())
            self.end_statement()
        return N.Program(stmts, self.filename)

    def end_statement(self):
        if self.tok.type in ("NEWLINE", "EOF") or self.is_op(";") or self.is_op("}"):
            self.skip_nl()
            return
        prev = self.toks[self.pos - 1] if self.pos > 0 else None
        if prev is not None and prev.type == "OP" and prev.value == "}":
            return  # a statement that ended with a { block } may be followed by another on the same line
        self.error("unexpected %s after statement" % self.describe(self.tok),
                   hint="put each statement on its own line or separate them with ';'")

    def block(self):
        start = self.expect_op("{")
        stmts = []
        self.skip_nl()
        while not self.is_op("}"):
            if self.tok.type == "EOF":
                self.error("missing '}' to close block opened at line %d" % start.line, start)
            stmts.append(self.statement())
            self.end_statement()
        self.expect_op("}")
        return N.Block(stmts, *self.pos_of(start))

    def statement(self):
        t = self.tok
        if t.type == "KW":
            v = t.value
            if v in ("let", "const"):
                return self.let_stmt()
            if v == "fn" and self.peek().type == "IDENT":
                return self.fn_def()
            if v == "if":
                return self.if_stmt()
            if v == "while":
                self.advance()
                cond = self.header_expr()
                body = self.block()
                return N.While(cond, body, *self.pos_of(t))
            if v == "for":
                return self.for_stmt()
            if v == "repeat":
                self.advance()
                count = self.header_expr()
                var = None
                if self.is_kw("as"):
                    self.advance()
                    var = self.expect_ident("loop variable").value
                body = self.block()
                return N.Repeat(count, var, body, *self.pos_of(t))
            if v == "return":
                self.advance()
                val = None
                if not (self.tok.type in ("NEWLINE", "EOF") or self.is_op("}") or self.is_op(";")):
                    val = self.expression()
                return N.Return(val, *self.pos_of(t))
            if v == "break":
                self.advance()
                return N.Break(*self.pos_of(t))
            if v == "continue":
                self.advance()
                return N.Continue(*self.pos_of(t))
            if v == "import":
                self.advance()
                if self.tok.type != "STR" or self.tok.value is None:
                    self.error("import expects a plain string path, e.g. import \"lib/prefabs\"")
                path = self.advance().value
                alias = None
                if self.is_kw("as"):
                    self.advance()
                    alias = self.expect_ident("module alias").value
                return N.Import(path, alias, *self.pos_of(t))
        if self.is_op("{"):
            return self.block()
        if self.is_op(".") and self.peek().type in ("IDENT", "KW"):
            # property assignment on current context: .name = value
            self.advance()
            name = self.advance().value
            if self.tok.type == "OP" and self.tok.value in ASSIGN_OPS:
                op = self.advance().value
                self.skip_newlines_only()
                val = self.expression()
                return N.PropSet(name, op, val, *self.pos_of(t))
            self.error("expected '=' after .%s" % name, hint="use '.%s = value' to set a property of the current object" % name)
        expr = self.expression()
        if self.tok.type == "OP" and self.tok.value in ASSIGN_OPS:
            op_tok = self.advance()
            if not isinstance(expr, (N.Name, N.Index, N.Member)):
                self.error("cannot assign to this expression", op_tok)
            self.skip_newlines_only()
            val = self.expression()
            return N.Assign(expr, op_tok.value, val, *self.pos_of(op_tok))
        return N.ExprStmt(expr, *self.pos_of(t))

    def let_stmt(self):
        t = self.advance()
        is_const = t.value == "const"
        names = [self.expect_ident("variable name").value]
        # destructuring: let a, b, c = list
        while self.is_op(","):
            self.advance()
            names.append(self.expect_ident("variable name").value)
        val = None
        if self.is_op("="):
            self.advance()
            self.skip_newlines_only()
            val = self.expression()
        elif is_const:
            self.error("const needs a value")
        return N.Let(names, val, is_const, *self.pos_of(t))

    def params(self):
        self.expect_op("(")
        params = []
        self.skip_newlines_only()
        while not self.is_op(")"):
            rest = False
            if self.is_op("..."):
                self.advance()
                rest = True
            name = self.expect_ident("parameter name").value
            default = None
            if self.is_op("="):
                self.advance()
                default = self.expression()
            params.append((name, default, rest))
            self.skip_newlines_only()
            if self.is_op(","):
                self.advance()
                self.skip_newlines_only()
            elif not self.is_op(")"):
                self.error("expected ',' or ')' in parameter list")
        self.expect_op(")")
        return params

    def fn_def(self):
        t = self.advance()
        name = self.expect_ident("function name").value
        params = self.params()
        body = self.block()
        return N.FnDef(name, params, body, *self.pos_of(t))

    def if_stmt(self):
        t = self.advance()
        branches = []
        cond = self.header_expr()
        body = self.block()
        branches.append((cond, body))
        else_body = None
        while True:
            save = self.pos
            self.skip_newlines_only()
            if self.is_kw("elif"):
                self.advance()
                c = self.header_expr()
                b = self.block()
                branches.append((c, b))
                continue
            if self.is_kw("else"):
                self.advance()
                if self.is_kw("if"):
                    else_body = N.Block([self.if_stmt()], *self.pos_of(self.tok))
                else:
                    else_body = self.block()
                break
            self.pos = save
            break
        return N.If(branches, else_body, *self.pos_of(t))

    def for_stmt(self):
        t = self.advance()
        v1 = self.expect_ident("loop variable").value
        v2 = None
        if self.is_op(","):
            self.advance()
            v2 = self.expect_ident("second loop variable").value
        if not self.is_kw("in"):
            self.error("expected 'in' in for loop", hint="for i in range(10) { ... }")
        self.advance()
        it = self.header_expr()
        body = self.block()
        return N.For(v1, v2, it, body, *self.pos_of(t))

    # ---- expressions ---------------------------------------------------
    def expression(self):
        return self.ternary()

    def ternary(self):
        cond = self.binary(1)
        if self.is_op("?"):
            t = self.advance()
            self.skip_newlines_only()
            a = self.ternary()
            self.skip_newlines_only()
            self.expect_op(":", hint="ternary is: cond ? a : b")
            self.skip_newlines_only()
            b = self.ternary()
            return N.Ternary(cond, a, b, *self.pos_of(t))
        return cond

    def binop_token(self):
        t = self.tok
        if t.type == "OP" and t.value in BINARY_PREC:
            return t.value
        if t.type == "KW" and t.value in ("and", "or", "in"):
            return t.value
        if t.type == "KW" and t.value == "not" and self.is_kw("in", self.peek()):
            return "not in"
        return None

    def binary(self, min_prec):
        left = self.unary()
        while True:
            op = self.binop_token()
            if op is None:
                break
            prec = BINARY_PREC["in" if op == "not in" else op]
            if prec < min_prec:
                break
            t = self.advance()
            if op == "not in":
                self.advance()
            self.skip_newlines_only()
            right = self.binary(prec + 1 if op != "**" else prec)
            if op in ("and", "&&"):
                left = N.Logical("and", left, right, *self.pos_of(t))
            elif op in ("or", "||"):
                left = N.Logical("or", left, right, *self.pos_of(t))
            else:
                left = N.Binary(op, left, right, *self.pos_of(t))
        return left

    def unary(self):
        t = self.tok
        if self.is_kw("not") or self.is_op("!"):
            self.advance()
            return N.Unary("not", self.binary(3), *self.pos_of(t))
        if self.is_op("-"):
            self.advance()
            operand = self.binary(8)
            if isinstance(operand, N.Const) and isinstance(operand.value, (int, float)) and not isinstance(operand.value, bool):
                return N.Const(-operand.value, *self.pos_of(t))
            return N.Unary("-", operand, *self.pos_of(t))
        if self.is_op("+"):
            self.advance()
            return self.binary(8)
        return self.postfix(self.primary())

    def call_args(self):
        args, kwargs = [], []
        self.expect_op("(")
        self.skip_newlines_only()
        while not self.is_op(")"):
            if self.tok.type in ("IDENT", "KW") and self.is_op(":", self.peek()) and not self.is_op("?", self.peek(2)):
                name = self.advance().value
                self.advance()
                self.skip_newlines_only()
                kwargs.append((name, self.expression()))
            else:
                if kwargs:
                    self.error("positional argument after named argument")
                if self.is_op("..."):
                    st = self.advance()
                    args.append(N.Spread(self.expression(), *self.pos_of(st)))
                else:
                    args.append(self.expression())
            self.skip_newlines_only()
            if self.is_op(","):
                self.advance()
                self.skip_newlines_only()
            elif not self.is_op(")"):
                self.error("expected ',' or ')' in argument list, found %s" % self.describe(self.tok))
        self.expect_op(")")
        return args, kwargs

    def postfix(self, expr):
        while True:
            t = self.tok
            if self.is_op("("):
                args, kwargs = self.call_args()
                block = None
                if self.is_op("{") and not self.no_block:
                    block = self.block()
                expr = N.Call(expr, args, kwargs, block, *self.pos_of(t))
            elif self.is_op("["):
                self.advance()
                self.skip_newlines_only()
                idx = self.expression()
                end = None
                is_slice = False
                if self.is_op(":"):
                    self.advance()
                    is_slice = True
                    if not self.is_op("]"):
                        end = self.expression()
                self.skip_newlines_only()
                self.expect_op("]")
                expr = N.Slice(expr, idx, end, *self.pos_of(t)) if is_slice else N.Index(expr, idx, *self.pos_of(t))
            elif self.is_op("."):
                self.advance()
                if self.tok.type not in ("IDENT", "KW"):
                    self.error("expected a name after '.'")
                name = self.advance().value
                expr = N.Member(expr, name, *self.pos_of(t))
            else:
                break
        return expr

    def primary(self):
        t = self.tok
        if t.type == "NUM":
            self.advance()
            return N.Const(t.value, *self.pos_of(t))
        if t.type == "STR":
            self.advance()
            if t.parts is not None:
                parts = []
                for p in t.parts:
                    if isinstance(p, str):
                        parts.append(p)
                    else:
                        src, l, c = p
                        sub = tokenize(src, self.filename)
                        for st in sub:
                            st.line = l
                            st.col += c - 1
                        sp = Parser(sub, self.filename)
                        e = sp.expression()
                        if sp.tok.type not in ("EOF", "NEWLINE"):
                            sp.error("bad expression inside ${...}")
                        parts.append(e)
                return N.InterpStr(parts, *self.pos_of(t))
            return N.Const(t.value, *self.pos_of(t))
        if t.type == "IDENT":
            self.advance()
            return N.Name(t.value, *self.pos_of(t))
        if t.type == "KW":
            if t.value == "true":
                self.advance()
                return N.Const(True, *self.pos_of(t))
            if t.value == "false":
                self.advance()
                return N.Const(False, *self.pos_of(t))
            if t.value == "nil":
                self.advance()
                return N.Const(None, *self.pos_of(t))
            if t.value == "fn":
                self.advance()
                params = self.params()
                if self.is_op("=>"):
                    self.advance()
                    e = self.expression()
                    body = N.Block([N.Return(e, *self.pos_of(t))], *self.pos_of(t))
                else:
                    body = self.block()
                return N.FnExpr(params, body, *self.pos_of(t))
        if self.is_op("("):
            self.advance()
            self.skip_newlines_only()
            e = self.expression()
            self.skip_newlines_only()
            self.expect_op(")")
            return e
        if self.is_op("["):
            self.advance()
            items = []
            self.skip_newlines_only()
            while not self.is_op("]"):
                if self.is_op("..."):
                    st = self.advance()
                    items.append(N.Spread(self.expression(), *self.pos_of(st)))
                else:
                    items.append(self.expression())
                self.skip_newlines_only()
                if self.is_op(","):
                    self.advance()
                    self.skip_newlines_only()
                elif not self.is_op("]"):
                    self.error("expected ',' or ']' in list, found %s" % self.describe(self.tok))
            self.expect_op("]")
            return N.ListLit(items, *self.pos_of(t))
        if self.is_op("{"):
            self.advance()
            pairs = []
            self.skip_nl()
            while not self.is_op("}"):
                kt = self.tok
                if kt.type in ("IDENT", "KW"):
                    key = N.Const(kt.value, *self.pos_of(kt))
                    self.advance()
                elif kt.type == "STR" and kt.value is not None:
                    key = N.Const(kt.value, *self.pos_of(kt))
                    self.advance()
                elif self.is_op("["):
                    self.advance()
                    key = self.expression()
                    self.expect_op("]")
                else:
                    self.error("expected a key in dictionary literal")
                self.expect_op(":", hint="dictionary entries look like  key: value")
                self.skip_nl()
                pairs.append((key, self.expression()))
                self.skip_nl()
                if self.is_op(","):
                    self.advance()
                    self.skip_nl()
                elif not self.is_op("}"):
                    self.error("expected ',' or '}' in dictionary")
            self.expect_op("}")
            return N.DictLit(pairs, *self.pos_of(t))
        if self.is_op("."):
            # .prop read of the current context object
            self.advance()
            if self.tok.type not in ("IDENT", "KW"):
                self.error("expected a property name after '.'")
            name = self.advance().value
            return N.PropGet(name, *self.pos_of(t))
        self.error("unexpected %s" % self.describe(t))


def parse(text, filename="<script>"):
    toks = tokenize(text, filename)
    return Parser(toks, filename).parse_program()
