"""Drives the VHLT compilers (hlcsg -> hlbsp -> hlvis -> hlrad) and parses their output."""

import os
import re
import subprocess
import time

from ..core.config import PROFILES

ERROR_PATTERNS = [
    (re.compile(r"Error:\s*(.*)", re.I), "error"),
    (re.compile(r"\*\*\*\s*ERROR\s*\*\*\*\s*(.*)", re.I), "error"),
    (re.compile(r"(Exceeded MAX_\S+.*)", re.I), "error"),
    (re.compile(r"(LEAK[^\n]*)", re.I), "error"),
    (re.compile(r"Warning:\s*(.*)", re.I), "warning"),
]

HINTS = {
    "leak": "the map is not sealed from the void. Open the .pts/.lin file next to the map in J.A.C.K./Hammer "
            "(Map > Load pointfile) or look at the LEAK error from xmodgen check to find the hole.",
    "could not find wad": "a WAD listed in .wad was not found - set [paths] cstrike/valve/wad_dirs in xmodgen.cfg",
    "texture": "missing textures - check the names (max 15 chars) and that their WAD is listed",
    "max_map": "you hit an engine limit - simplify the map (fewer brushes/entities/textures)",
    "mixed face contents": "a brush has faces with different special textures (e.g. water + normal) - use one texture type per brush",
}


class CompileResult:
    def __init__(self):
        self.ok = True
        self.steps = []   # (tool, returncode, seconds, log_path)
        self.messages = []  # (level, tool, text)
        self.bsp_path = None
        self.leak = False


def _hint_for(text):
    t = text.lower()
    for k, v in HINTS.items():
        if k in t:
            return v
    return None


def run_compilers(cfg, map_path, profile="normal", log=print, threads=0, extra=None):
    """map_path: path to .map file. Returns CompileResult."""
    res = CompileResult()
    prof = PROFILES.get(profile)
    if prof is None:
        raise ValueError("unknown profile '%s' (fast, normal, final, nolight)" % profile)
    base = os.path.splitext(map_path)[0]
    work = os.path.dirname(os.path.abspath(map_path))
    for tool in ("hlcsg", "hlbsp", "hlvis", "hlrad"):
        args = prof.get(tool)
        if args is None:
            continue
        exe = cfg.tool(tool)
        if exe is None:
            res.ok = False
            res.messages.append(("error", tool, "%s not found in tools folder '%s'" % (tool, cfg.tools_dir or "(not set)")))
            return res
        cmd = [exe] + list(args)
        if threads:
            cmd += ["-threads", str(threads)]
        if tool == "hlcsg":
            gen_wad = base + ".wad"
            if os.path.isfile(gen_wad):
                cmd += ["-wadinclude", os.path.basename(gen_wad)]
        cmd += cfg.extra_args(tool)
        if extra and extra.get(tool[2:]):
            cmd += str(extra[tool[2:]]).split()
        cmd.append(base)
        log("  > %s" % " ".join(os.path.basename(x) if i == 0 else x for i, x in enumerate(cmd)))
        t0 = time.time()
        logp = base + "." + tool + ".log"
        try:
            proc = subprocess.run(cmd, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, timeout=60 * 60 * 6)
            out = proc.stdout.decode("latin-1", "replace")
            code = proc.returncode
        except subprocess.TimeoutExpired:
            out = "timed out"
            code = -1
        except OSError as e:
            out = str(e)
            code = -1
        with open(logp, "w", encoding="utf-8") as f:
            f.write(out)
        dt = time.time() - t0
        res.steps.append((tool, code, dt, logp))
        seen = set()
        for line in out.splitlines():
            for pat, level in ERROR_PATTERNS:
                m = pat.search(line)
                if m:
                    txt = m.group(1).strip() or line.strip()
                    key = (level, txt[:120])
                    if key in seen:
                        break
                    seen.add(key)
                    res.messages.append((level, tool, txt))
                    if "leak" in line.lower():
                        res.leak = True
                    break
        failed = code != 0 or any(l == "error" and t == tool for l, t, _ in res.messages)
        log("    %s in %.1fs%s" % ("FAILED" if failed else "ok", dt, "" if not failed else "  (log: %s)" % os.path.basename(logp)))
        if failed and tool in ("hlcsg", "hlbsp"):
            res.ok = False
            break
        if failed:
            res.messages.append(("warning", tool, "%s reported problems - the map was still produced" % tool))
    bsp = base + ".bsp"
    if os.path.isfile(bsp):
        res.bsp_path = bsp
    else:
        res.ok = False
    if res.leak and os.path.isfile(base + ".pts"):
        res.messages.append(("info", "hlbsp", "leak pointfile written: %s" % os.path.basename(base + ".pts")))
    return res


def hint(text):
    return _hint_for(text)
