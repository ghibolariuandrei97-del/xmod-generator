"""xmodgen.cfg - where the map compilers and game folders are."""

import configparser
import os
import sys

DEFAULT_CFG = """; xmod Generator configuration
; Lines starting with ; are comments. Paths may use / or \\.

[paths]
; Folder that contains the VHLT map compilers (hlcsg, hlbsp, hlvis, hlrad).
; Download VHLT v34 (or newer), unzip it and point this at the folder with the .exe files.
; Example: tools = C:\\VHLT\\bin
tools =

; Your Counter-Strike folder (for install and for finding WADs like cstrike.wad)
; Example: cstrike = C:\\Program Files (x86)\\Steam\\steamapps\\common\\Half-Life\\cstrike
cstrike =

; Your Half-Life valve folder (halflife.wad, decals.wad ...)
; Example: valve = C:\\Program Files (x86)\\Steam\\steamapps\\common\\Half-Life\\valve
valve =

; Extra folders to search for .wad files, separated by ;
wad_dirs =

[build]
; fast | normal | final
profile = normal
; copy compiled .bsp/.mdl into the cstrike folder after building (true/false)
install = false
; output folder (relative to the script) - default "build"
output = build
; number of compiler threads (0 = auto)
threads = 0

[compilers]
; extra command line arguments for each tool, added after the profile defaults
hlcsg =
hlbsp =
hlvis =
hlrad =
"""

PROFILES = {
    "fast": {"hlcsg": [], "hlbsp": [], "hlvis": ["-fast"], "hlrad": ["-fast", "-bounce", "1"]},
    "normal": {"hlcsg": [], "hlbsp": [], "hlvis": [], "hlrad": ["-bounce", "4", "-extra"]},
    "final": {"hlcsg": [], "hlbsp": [], "hlvis": ["-full"], "hlrad": ["-bounce", "8", "-extra", "-smooth", "60"]},
    "nolight": {"hlcsg": [], "hlbsp": [], "hlvis": ["-fast"], "hlrad": None},
}


class Config:
    def __init__(self, path=None):
        self.path = path
        self.cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
        self.cp.read_string(DEFAULT_CFG)
        if path and os.path.isfile(path):
            with open(path, "r", encoding="utf-8-sig") as f:
                self.cp.read_string(f.read())

    def get(self, section, key, default=""):
        try:
            v = self.cp.get(section, key)
        except (configparser.NoSectionError, configparser.NoOptionError):
            return default
        v = v.strip().strip('"')
        return v if v else default

    @property
    def tools_dir(self):
        return self.get("paths", "tools", os.environ.get("XMODGEN_TOOLS", ""))

    @property
    def cstrike_dir(self):
        return self.get("paths", "cstrike", os.environ.get("XMODGEN_CSTRIKE", ""))

    @property
    def valve_dir(self):
        v = self.get("paths", "valve", "")
        if not v and self.cstrike_dir:
            cand = os.path.join(os.path.dirname(os.path.normpath(self.cstrike_dir)), "valve")
            if os.path.isdir(cand):
                return cand
        return v

    def wad_dirs(self):
        dirs = []
        for d in (self.cstrike_dir, self.valve_dir):
            if d:
                dirs.append(d)
        extra = self.get("paths", "wad_dirs", "")
        dirs += [x.strip() for x in extra.split(";") if x.strip()]
        return dirs

    def tool(self, name):
        d = self.tools_dir
        if not d:
            return None
        exe = name + (".exe" if sys.platform.startswith("win") else "")
        cands = [os.path.join(d, exe), os.path.join(d, name), os.path.join(d, name + ".exe"),
                 os.path.join(d, "bin", exe), os.path.join(d, "x86", exe), os.path.join(d, "x64", exe),
                 os.path.join(d, "tools", exe)]
        for c in cands:
            if os.path.isfile(c):
                return c
        return None

    def extra_args(self, tool):
        return self.get("compilers", tool, "").split()


def find_config(start_dirs):
    for d in start_dirs:
        if not d:
            continue
        p = os.path.join(d, "xmodgen.cfg")
        if os.path.isfile(p):
            return p
    return None
