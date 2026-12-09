"""Export All - the export logic (no GUI).

Runs kicad-cli, KiKit, Board2Pdf and InteractiveHtmlBom as separate
processes, so it works the same from the KiCad plugin and from the
command line.  KiCad 10+ only.
"""
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(PLUGIN_DIR, "export_all_defaults.json")
PROJECT_SETTINGS_NAME = "export_all.json"

# id, label, default path pattern (relative to the project folder)
OUTPUTS = [
    ("sch_pdf", "Schematic PDF", "PDFs/{name}_Schematic_REV_{rev}.pdf"),
    ("board_pdf", "Boardview PDF (Board2Pdf)", "PDFs/{name}_Boardview_REV_{rev}.pdf"),
    ("ibom", "Interactive BOM (iBOM)", "iBOM/{name}_iBOM_REV_{rev}.html"),
    ("step", "3D model (STEP)", "3D_Model/{name}_3D_Model_REV_{rev}.step"),
    ("render_top", "3D render - top side", "Images/{name}_Front_View_REV_{rev}.png"),
    ("render_bottom", "3D render - bottom side", "Images/{name}_Rear_View_REV_{rev}.png"),
    ("fab", "Production files (KiKit JLCPCB)", "Production_Files/{name}_Production_Files_REV_{rev}"),
]

DEFAULT_SETTINGS = {
    "update_date": True,
    "save_board_first": True,
    "enabled": {o[0]: True for o in OUTPUTS},
    "paths": {o[0]: o[2] for o in OUTPUTS},
    "render_width": 1450,
    "render_height": 643,
    "render_zoom": "auto",       # "auto" = fit each board to the image, or a number
    "render_quality": "basic",   # basic = no ray-tracing effects (about 5x faster)
    "ibom_fields": "",    # empty = use the fields from the iBOM settings (config.ini)
    "kikit_args": "--no-drc --assembly",
    "kicad_cli": "",      # empty = find it automatically
    "python": "",         # empty = KiCad's own Python
    "board2pdf_dir": "",  # empty = search the KiCad plugin folders
    "ibom_dir": "",
}

TOKENS_HELP = "{name} = board name, {rev} = REV variable or title block rev, {date} = issue date"


# ---------------------------------------------------------------- settings
def _merge(base, extra):
    out = json.loads(json.dumps(base))
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def load_settings(project_dir):
    s = DEFAULT_SETTINGS
    for f in (DEFAULTS_FILE, os.path.join(project_dir, PROJECT_SETTINGS_NAME)):
        if os.path.isfile(f):
            try:
                with open(f, encoding="utf-8") as fh:
                    s = _merge(s, json.load(fh))
            except (OSError, ValueError):
                pass
    return s


def save_settings(settings, project_dir=None):
    path = os.path.join(project_dir, PROJECT_SETTINGS_NAME) if project_dir else DEFAULTS_FILE
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(settings, fh, indent=2)
    return path


# ---------------------------------------------------------------- finding tools
def _exe(name):
    return name + ".exe" if sys.platform == "win32" else name


def kicad_bin_dir():
    d = os.path.dirname(sys.executable)
    return d


def find_kicad_cli(settings):
    if settings.get("kicad_cli"):
        return settings["kicad_cli"]
    d = kicad_bin_dir()
    for c in (os.path.join(d, _exe("kicad-cli")),
              os.path.join(d, "..", "MacOS", "kicad-cli"),                 # macOS bundle
              "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
              shutil.which("kicad-cli") or ""):
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return None


def find_python(settings):
    if settings.get("python"):
        return settings["python"]
    d = kicad_bin_dir()
    names = ["python.exe"] if sys.platform == "win32" else ["python3", "python"]
    for n in names:
        c = os.path.join(d, n)
        if os.path.isfile(c):
            return c
    # inside KiCad on Linux sys.executable may be kicad itself; use system python3
    base = os.path.basename(sys.executable).lower()
    if base.startswith("python"):
        return sys.executable
    return shutil.which("python3") or shutil.which("python")


def plugin_search_dirs():
    dirs = []
    for k, v in os.environ.items():
        if re.match(r"KICAD\d+_3RD_PARTY$", k):
            dirs.append(os.path.join(v, "plugins"))
    home = os.path.expanduser("~")
    for root in (os.path.join(home, "Documents", "KiCad"),
                 os.path.join(home, ".local", "share", "kicad"),
                 os.path.join(home, "Library", "Application Support", "kicad")):
        for ver in sorted(glob.glob(os.path.join(root, "[0-9]*")), reverse=True):
            dirs += [os.path.join(ver, "3rdparty", "plugins"), os.path.join(ver, "scripting", "plugins")]
    dirs.append(os.path.dirname(PLUGIN_DIR))
    seen, out = set(), []
    for d in dirs:
        d = os.path.normpath(d)
        if d not in seen and os.path.isdir(d):
            seen.add(d)
            out.append(d)
    return out


def _find_plugin_file(settings, key, filename):
    if settings.get(key):
        f = os.path.join(settings[key], filename)
        return f if os.path.isfile(f) else None
    for d in plugin_search_dirs():
        for f in [os.path.join(d, filename)] + glob.glob(os.path.join(d, "*", filename)):
            if os.path.isfile(f):
                return f
    return None


def find_board2pdf(settings):
    return _find_plugin_file(settings, "board2pdf_dir", "board2pdf-cli.py")


def find_ibom(settings):
    return _find_plugin_file(settings, "ibom_dir", "generate_interactive_bom.py")


def kikit_available(python):
    if not python:
        return False
    try:
        r = _run([python, "-c", "import kikit"], None, quiet=True)
        return r == 0
    except OSError:
        return False


# ---------------------------------------------------------------- project info
def project_info(pcb_path):
    pcb_path = os.path.abspath(pcb_path)
    project_dir = os.path.dirname(pcb_path)
    name = os.path.splitext(os.path.basename(pcb_path))[0]
    sch = os.path.join(project_dir, name + ".kicad_sch")
    pro = os.path.join(project_dir, name + ".kicad_pro")
    rev = ""
    try:
        with open(pro, encoding="utf-8") as fh:
            rev = (json.load(fh).get("text_variables") or {}).get("REV", "")
    except (OSError, ValueError):
        pass
    if not rev:
        m = re.search(r'\(title_block.*?\(rev "([^"]*)"\)', _read(pcb_path), re.S)
        rev = m.group(1) if m and "${" not in m.group(1) else ""
    return {"pcb": pcb_path, "sch": sch if os.path.isfile(sch) else None,
            "dir": project_dir, "name": name, "rev": rev or "XX"}


def _read(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def resolve(pattern, info, date):
    p = pattern.format(name=info["name"], rev=info["rev"], date=date)
    p = p.replace("\\", "/")
    return os.path.normpath(os.path.join(info["dir"], p))


# ---------------------------------------------------------------- issue date
def _block_end(t, start):
    """Index just after the ')' that closes the '(' at start (strings skipped)."""
    depth, i, n = 0, start, len(t)
    while i < n:
        c = t[i]
        if c == '"':
            i += 1
            while i < n and t[i] != '"':
                i += 2 if t[i] == "\\" else 1
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def set_date_in_file(path, date):
    """Set the title block date in a .kicad_sch / .kicad_pcb file. Returns True if changed."""
    t = _read(path)
    m = re.search(r"\(title_block\b", t)
    if not m:
        return False
    a, b = m.start(), _block_end(t, m.start())
    block = t[a:b]
    if re.search(r'\(date "[^"]*"\)', block):
        nb = re.sub(r'\(date "[^"]*"\)', lambda _: '(date "%s")' % date, block, count=1)
    else:   # no date yet: add it after the title (or after "(title_block")
        nb = re.sub(r'(\(title "(?:\\.|[^"\\])*"\)|\(title_block)',
                    lambda x: x.group(1) + ' (date "%s")' % date, block, count=1)
    new = t[:a] + nb + t[b:]
    if new != t:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
        return True
    return False


def schematic_files(info):
    """Root schematic plus every sub-sheet file it uses (recursively)."""
    out, todo = [], [info["sch"]] if info["sch"] else []
    while todo:
        f = todo.pop()
        if f in out or not os.path.isfile(f):
            continue
        out.append(f)
        for sub in re.findall(r'\(property "Sheetfile" "([^"]+)"', _read(f)):
            todo.append(os.path.normpath(os.path.join(os.path.dirname(f), sub)))
    return out


# ---------------------------------------------------------------- running
def _run(cmd, log, cwd=None, quiet=False):
    if log and not quiet:
        log("    $ " + " ".join('"%s"' % c if " " in c else c for c in cmd))
    kw = {}
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, **kw)
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        if log and not quiet and line and "duplicate image handler" not in line:
            log("      " + line)
    return p.wait()


def plan(settings, info, date):
    """List of (id, label, output path) that will run."""
    return [(oid, label, resolve(settings["paths"][oid], info, date))
            for oid, label, _ in OUTPUTS if settings["enabled"].get(oid)]


def export_all(settings, pcb_path, log=print, date=None, stop=lambda: False):
    """Run every ticked export. Returns (ok_count, fail list)."""
    date = date or datetime.date.today().isoformat()
    info = project_info(pcb_path)
    cli = find_kicad_cli(settings)
    py = find_python(settings)
    log("Board: %s   REV: %s   date: %s" % (info["name"], info["rev"], date))
    if not cli:
        log("ERROR: kicad-cli not found. Set its path in Settings.")
        return 0, ["kicad-cli"]

    if settings.get("update_date"):
        files = schematic_files(info) + [info["pcb"]]
        changed = [os.path.basename(f) for f in files if set_date_in_file(f, date)]
        log("Issue date set to %s in: %s" % (date, ", ".join(changed) or "(already up to date)"))

    ok, failed = 0, []
    for oid, label, out in plan(settings, info, date):
        if stop():
            log("Stopped.")
            break
        log("")
        log("== " + label)
        try:
            r = _export_one(oid, settings, info, out, cli, py, log)
        except Exception as e:  # keep going with the other exports
            log("    ERROR: %s" % e)
            r = 1
        if r == 0:
            ok += 1
            log("    OK -> " + out)
        else:
            failed.append(label)
            log("    FAILED (%s)" % r)
    log("")
    log("Done: %d OK, %d failed%s" % (ok, len(failed), (": " + ", ".join(failed)) if failed else ""))
    return ok, failed


def _export_one(oid, s, info, out, cli, py, log):
    pcb, d = info["pcb"], info["dir"]
    folder = out if oid == "fab" else os.path.dirname(out)
    os.makedirs(folder, exist_ok=True)

    if oid == "sch_pdf":
        if not info["sch"]:
            log("    no schematic found")
            return "no schematic"
        return _run([cli, "sch", "export", "pdf", "-o", out, info["sch"]], log, d)

    if oid == "step":
        return _run([cli, "pcb", "export", "step", "--subst-models", "-f", "-o", out, pcb], log, d)

    if oid in ("render_top", "render_bottom"):
        side = "top" if oid == "render_top" else "bottom"
        return _run([cli, "pcb", "render", "--side", side, "--quality", str(s["render_quality"]),
                     "--background", "opaque", "-w", str(s["render_width"]), "-h", str(s["render_height"]),
                     "--zoom", render_zoom(s, pcb, log), "-o", out, pcb], log, d)

    if oid == "ibom":
        script = find_ibom(s)
        if not script:
            log("    InteractiveHtmlBom plugin not found (install it from the Plugin and Content Manager)")
            return "not installed"
        name = os.path.splitext(os.path.basename(out))[0]
        ini = ibom_config_file(script, d)
        log("    iBOM settings: " + (ini or "iBOM built-in defaults"))
        args = ibom_args_from_ini(ini) if ini else []
        fields = (s.get("ibom_fields") or "").strip()
        if fields:  # override from the Options tab
            args = _drop_opt(_drop_opt(args, "--show-fields"), "--group-fields")
            args += ["--show-fields", fields, "--group-fields", fields]
        return _run([py, script, "--no-browser", "--dest-dir", os.path.dirname(out),
                     "--name-format", name] + args + [pcb], log, d)

    if oid == "board_pdf":
        script = find_board2pdf(s)
        if not script:
            log("    Board2Pdf plugin not found (install it from the Plugin and Content Manager)")
            return "not installed"
        return _board2pdf(script, py, info, out, log)

    if oid == "fab":
        if not kikit_available(py):
            log("    KiKit not found (install it from the Plugin and Content Manager)")
            return "not installed"
        args = (s.get("kikit_args") or "").split()
        cmd = [py, "-m", "kikit.ui", "fab", "jlcpcb"] + args
        if info["sch"] and "--schematic" not in args:
            cmd += ["--schematic", info["sch"]]
        return _run(cmd + [pcb, out], log, d)

    return "unknown export"


RENDER_FILL = 0.85   # auto zoom: the board fills 85 % of the image width or height
RENDER_FIT_1 = 0.965  # kicad-cli at zoom 1: the board's longest side = 96.5 % of the image's shortest side


def board_size(pcb_path):
    """(width, height) in mm of the Edge.Cuts outline, or None."""
    t = _read(pcb_path)
    xs, ys = [], []
    for m in re.finditer(r"\((gr_line|gr_rect|gr_arc|gr_circle|gr_poly|gr_curve)\b", t):
        blk = t[m.start():_block_end(t, m.start())]
        if '"Edge.Cuts"' not in blk:
            continue
        if m.group(1) == "gr_circle":
            c = re.search(r"\(center ([-\d.]+) ([-\d.]+)", blk)
            e = re.search(r"\(end ([-\d.]+) ([-\d.]+)", blk)
            if not (c and e):
                continue
            cx, cy = float(c.group(1)), float(c.group(2))
            r = ((float(e.group(1)) - cx) ** 2 + (float(e.group(2)) - cy) ** 2) ** 0.5
            pts = [(cx - r, cy - r), (cx + r, cy + r)]
        else:
            pts = [(float(a), float(b)) for a, b in
                   re.findall(r"\((?:start|end|mid|xy) ([-\d.]+) ([-\d.]+)", blk)]
        for x, y in pts:
            xs.append(x)
            ys.append(y)
    if not xs:
        return None
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    return (w, h) if w > 0 and h > 0 else None


def render_zoom(s, pcb_path, log=None):
    """Zoom for kicad-cli pcb render: a number from Settings, or worked out from the board shape."""
    z = str(s.get("render_zoom", "auto")).strip().lower()
    if z != "auto":
        try:
            return str(float(z))
        except ValueError:
            pass
    W, H = float(s["render_width"]), float(s["render_height"])
    size = board_size(pcb_path)
    if not size:
        if log:
            log("    auto zoom: no board outline found, using zoom 1")
        return "1"
    bw, bh = size
    px_per_mm_at_1 = RENDER_FIT_1 * min(W, H) / max(bw, bh)
    want = RENDER_FILL * min(W / bw, H / bh)
    zoom = round(max(0.1, want / px_per_mm_at_1), 2)
    if log:
        log("    auto zoom: board %.1f x %.1f mm -> zoom %s" % (bw, bh, zoom))
    return str(zoom)


def ibom_config_file(script, project_dir):
    """Same order as the iBOM plugin: ibom.config.ini next to the board, else iBOM's global config.ini."""
    for f in (os.path.join(project_dir, "ibom.config.ini"),
              os.path.join(os.path.dirname(script), "config.ini")):
        if os.path.isfile(f):
            return f
    return None


def _drop_opt(args, opt):
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a == opt:
            skip = True
            continue
        out.append(a)
    return out


def ibom_args_from_ini(path):
    """Turn an iBOM config.ini into iBOM command-line options (the CLI does not read the ini)."""
    import configparser
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
    except (configparser.Error, OSError):
        return []

    def get(sec, key):
        return cp.get(sec, key, fallback=None)

    def on(sec, key):
        v = get(sec, key)
        return None if v is None else v.strip().lower() in ("1", "true", "yes")

    a = []
    h, g, f = "html_defaults", "general", "fields"
    for key, flag, when in (("dark_mode", "--dark-mode", True), ("show_pads", "--hide-pads", False),
                            ("show_fabrication", "--show-fabrication", True),
                            ("show_silkscreen", "--hide-silkscreen", False),
                            ("redraw_on_drag", "--no-redraw-on-drag", False),
                            ("offset_back_rotation", "--offset-back-rotation", True),
                            ("compression", "--no-compression", False)):
        if on(h, key) is when:
            a.append(flag)
    pin1 = get(h, "highlight_pin1")
    if pin1:
        a += ["--highlight-pin1", {"0": "none", "1": "all"}.get(pin1, pin1)]
    rot = get(h, "board_rotation")
    if rot and rot.strip().lstrip("-").isdigit():
        a += ["--board-rotation", str(int(rot) * 5)]   # ini stores steps of 5 degrees
    for key, opt in (("checkboxes", "--checkboxes"), ("mark_when_checked", "--mark-when-checked"),
                     ("bom_view", "--bom-view"), ("layer_view", "--layer-view")):
        v = get(h, key)
        if v is not None:
            a += [opt, v]
    for key, opt in (("component_sort_order", "--sort-order"), ("component_blacklist", "--blacklist")):
        v = get(g, key)
        if v is not None:
            a += [opt, v]
    if on(g, "blacklist_virtual") is False:
        a.append("--no-blacklist-virtual")
    for key, flag in (("blacklist_empty_val", "--blacklist-empty-val"), ("include_tracks", "--include-tracks"),
                      ("include_nets", "--include-nets")):
        if on(g, key):
            a.append(flag)
    for key, opt in (("show_fields", "--show-fields"), ("group_fields", "--group-fields"),
                     ("board_variant_field", "--variant-field"),
                     ("board_variant_whitelist", "--variants-whitelist"),
                     ("board_variant_blacklist", "--variants-blacklist"), ("dnp_field", "--dnp-field")):
        v = get(f, key)
        if v:
            a += [opt, v]
    if on(f, "normalize_field_case"):
        a.append("--normalize-field-case")
    return a


def _board2pdf(script, py, info, out, log):
    """Board2Pdf takes its output folder from its .ini, so run it with a temporary copy."""
    b2p_dir = os.path.dirname(script)
    for ini in (os.path.join(info["dir"], "board2pdf.config.ini"),
                os.path.join(b2p_dir, "board2pdf.config.ini"),
                os.path.join(b2p_dir, "default_config.ini")):
        if os.path.isfile(ini):
            break
    text = _read(ini)
    line = "output_dest_dir = " + os.path.dirname(out)
    if re.search(r"(?m)^output_dest_dir\s*=.*$", text):
        text = re.sub(r"(?m)^output_dest_dir\s*=.*$", lambda m: line, text, count=1)
    else:
        text = text.replace("[main]", "[main]\n" + line, 1)
    fd, tmp = tempfile.mkstemp(suffix=".ini", prefix="export_all_b2p_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        return _run([py, script, "--ini", tmp, "--output", os.path.basename(out), info["pcb"]], log, info["dir"])
    finally:
        os.remove(tmp)


# ---------------------------------------------------------------- command line
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Export All for KiCad 10+ (command line)")
    ap.add_argument("pcb", help=".kicad_pcb file")
    ap.add_argument("--no-date", action="store_true", help="do not update the issue date")
    ap.add_argument("--only", help="comma list of exports: " + ",".join(o[0] for o in OUTPUTS))
    a = ap.parse_args()
    st = load_settings(os.path.dirname(os.path.abspath(a.pcb)))
    if a.no_date:
        st["update_date"] = False
    if a.only:
        want = a.only.split(",")
        st["enabled"] = {o[0]: o[0] in want for o in OUTPUTS}
    sys.exit(1 if export_all(st, a.pcb)[1] else 0)
