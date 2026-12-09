"""Export All - settings window (wxPython, runs inside KiCad's PCB editor)."""
import datetime
import os
import threading

import wx

from . import exporter as ex


class ExportAllDialog(wx.Dialog):
    def __init__(self, parent, pcb_path, before_run=None):
        super().__init__(parent, title="Export All", size=(900, 760),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.pcb_path = pcb_path
        self.info = ex.project_info(pcb_path)
        self.settings = ex.load_settings(self.info["dir"])
        self.before_run = before_run  # called on the GUI thread before exporting (save board, set date)
        self._stop = False
        self._running = False

        root = wx.BoxSizer(wx.VERTICAL)

        # --- header
        head = wx.FlexGridSizer(0, 2, 6, 10)
        for label, value in (("Board:", self.info["name"]), ("REV:", self.info["rev"])):
            head.Add(wx.StaticText(self, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            head.Add(wx.StaticText(self, label=value), 0, wx.ALIGN_CENTER_VERTICAL)
        head.Add(wx.StaticText(self, label="Issue date:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.date = wx.TextCtrl(self, value=datetime.date.today().isoformat(), size=(110, -1))
        head.Add(self.date)

        opts = wx.BoxSizer(wx.VERTICAL)
        self.upd_date = wx.CheckBox(self, label="Update issue date in schematic + PCB title blocks")
        self.upd_date.SetValue(self.settings["update_date"])
        opts.Add(self.upd_date, 0, wx.BOTTOM, 6)
        self.save_first = wx.CheckBox(self, label="Save the board before exporting")
        self.save_first.SetValue(self.settings["save_board_first"])
        opts.Add(self.save_first)

        top = wx.BoxSizer(wx.HORIZONTAL)
        top.Add(head, 0, wx.ALIGN_CENTER_VERTICAL)
        top.Add(opts, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 30)
        top.AddStretchSpacer()
        logo = self._logo_file()
        if logo:
            bmp = wx.StaticBitmap(self, bitmap=wx.Bitmap(logo, wx.BITMAP_TYPE_PNG))
            bmp.SetToolTip("BPS-Corp")
            top.Add(bmp, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 20)
        root.Add(top, 0, wx.EXPAND | wx.ALL, 10)

        nb = wx.Notebook(self)
        nb.AddPage(self._exports_page(nb), "Exports")
        nb.AddPage(self._options_page(nb), "Options")
        nb.AddPage(self._tools_page(nb), "Tools")
        root.Add(nb, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        # --- log
        self.log_box = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL)
        self.log_box.SetFont(wx.Font(9, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL))
        root.Add(self.log_box, 1, wx.EXPAND | wx.ALL, 10)

        # --- buttons
        btns = wx.BoxSizer(wx.HORIZONTAL)
        b_proj = wx.Button(self, label="Save settings (this project)")
        b_def = wx.Button(self, label="Save as default")
        self.b_stop = wx.Button(self, label="Stop")
        self.b_gen = wx.Button(self, label="Generate")
        b_close = wx.Button(self, wx.ID_CLOSE, "Close")
        self.b_stop.Disable()
        self.b_gen.SetDefault()
        for b in (b_proj, b_def):
            btns.Add(b, 0, wx.RIGHT, 6)
        btns.AddStretchSpacer()
        for b in (self.b_stop, self.b_gen, b_close):
            btns.Add(b, 0, wx.LEFT, 6)
        root.Add(btns, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        b_proj.Bind(wx.EVT_BUTTON, lambda e: self._save(project=True))
        b_def.Bind(wx.EVT_BUTTON, lambda e: self._save(project=False))
        self.b_gen.Bind(wx.EVT_BUTTON, self._on_generate)
        self.b_stop.Bind(wx.EVT_BUTTON, self._on_stop)
        b_close.Bind(wx.EVT_BUTTON, self._on_close)
        self.Bind(wx.EVT_CLOSE, self._on_close)

        self.SetSizer(root)
        # never narrower than the content (bigger fonts / DPI would cut it off)
        need = root.GetMinSize()
        cur = self.GetClientSize()
        self.SetClientSize(max(cur.width, need.width), max(cur.height, need.height))
        self.SetMinClientSize(need)
        self.CentreOnParent()
        self._log("Settings: %s" % (os.path.join(self.info["dir"], ex.PROJECT_SETTINGS_NAME)
                                     if os.path.isfile(os.path.join(self.info["dir"], ex.PROJECT_SETTINGS_NAME))
                                     else "defaults"))

    def _is_dark(self):
        """True when the window background is dark (KiCad / system dark mode)."""
        try:
            app = wx.SystemSettings.GetAppearance()
            if hasattr(app, "IsUsingDarkBackground") and app.IsUsingDarkBackground():
                return True
        except Exception:
            pass
        for c in (self.GetBackgroundColour(), wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)):
            if c.IsOk() and (0.299 * c.Red() + 0.587 * c.Green() + 0.114 * c.Blue()) < 128:
                return True
        return False

    def _logo_file(self):
        here = os.path.dirname(os.path.abspath(__file__))
        f = os.path.join(here, "logo_white.png" if self._is_dark() else "logo_black.png")
        return f if os.path.isfile(f) else None

    # ------------------------------------------------------------ pages
    def _exports_page(self, nb):
        p = wx.Panel(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        g = wx.FlexGridSizer(0, 2, 6, 10)
        g.AddGrowableCol(1)
        self.chk, self.path = {}, {}
        for oid, label, _ in ex.OUTPUTS:
            c = wx.CheckBox(p, label=label)
            c.SetValue(bool(self.settings["enabled"].get(oid)))
            t = wx.TextCtrl(p, value=self.settings["paths"].get(oid, ""))
            self.chk[oid], self.path[oid] = c, t
            g.Add(c, 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(t, 1, wx.EXPAND)
        s.Add(wx.StaticText(p, label="Output paths are relative to the project folder. Use / for sub-folders. "
                                     + ex.TOKENS_HELP), 0, wx.ALL, 6)
        s.Add(g, 0, wx.EXPAND | wx.ALL, 6)
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, fn in (("Tick all", lambda e: self._tick(True)),
                          ("Untick all", lambda e: self._tick(False)),
                          ("All in one folder...", self._one_folder),
                          ("Reset paths", self._reset_paths),
                          ("Preview paths", self._preview)):
            b = wx.Button(p, label=label)
            b.Bind(wx.EVT_BUTTON, fn)
            row.Add(b, 0, wx.RIGHT, 6)
        s.Add(row, 0, wx.ALL, 6)
        p.SetSizer(s)
        return p

    def _options_page(self, nb):
        p = wx.Panel(nb)
        g = wx.FlexGridSizer(0, 2, 6, 10)
        g.AddGrowableCol(1)
        st = self.settings

        def add(label, ctrl):
            g.Add(wx.StaticText(p, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(ctrl, 1, wx.EXPAND)
            return ctrl
        self.r_w = add("Render width (px)", wx.SpinCtrl(p, min=100, max=10000, initial=int(st["render_width"])))
        self.r_h = add("Render height (px)", wx.SpinCtrl(p, min=100, max=10000, initial=int(st["render_height"])))
        self.r_zoom = add("Render zoom (auto = fit the board, or a number)",
                          wx.TextCtrl(p, value=str(st["render_zoom"])))
        self.r_q = add("Render quality (basic = fast, high = ray-traced)", wx.Choice(p, choices=["basic", "high", "user", "job_settings"]))
        self.r_q.SetStringSelection(st["render_quality"])
        self.ibom_fields = add("iBOM fields override (empty = use iBOM settings)", wx.TextCtrl(p, value=st["ibom_fields"]))
        self.kikit_args = add("KiKit fab jlcpcb options", wx.TextCtrl(p, value=st["kikit_args"]))
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(g, 0, wx.EXPAND | wx.ALL, 10)
        p.SetSizer(box)
        return p

    def _tools_page(self, nb):
        p = wx.Panel(nb)
        g = wx.FlexGridSizer(0, 3, 6, 10)
        g.AddGrowableCol(1)
        st = self.settings
        found = {
            "kicad_cli": ex.find_kicad_cli(dict(st, kicad_cli="")),
            "python": ex.find_python(dict(st, python="")),
            "board2pdf_dir": os.path.dirname(ex.find_board2pdf(dict(st, board2pdf_dir="")) or "") or None,
            "ibom_dir": os.path.dirname(ex.find_ibom(dict(st, ibom_dir="")) or "") or None,
        }
        self.tool = {}
        for key, label in (("kicad_cli", "kicad-cli"), ("python", "Python"),
                           ("board2pdf_dir", "Board2Pdf folder"), ("ibom_dir", "iBOM folder")):
            t = wx.TextCtrl(p, value=st.get(key, ""))
            t.SetHint("auto: " + (found[key] or "NOT FOUND"))
            self.tool[key] = t
            g.Add(wx.StaticText(p, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(t, 1, wx.EXPAND)
            g.Add(wx.StaticText(p, label="found" if found[key] else "missing"), 0, wx.ALIGN_CENTER_VERTICAL)
        kk = "found" if ex.kikit_available(found["python"]) else "missing"
        g.Add(wx.StaticText(p, label="KiKit"), 0)
        g.Add(wx.StaticText(p, label="runs as: <Python> -m kikit.ui"), 0)
        g.Add(wx.StaticText(p, label=kk), 0)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(wx.StaticText(p, label="Leave a field empty to find the tool automatically."), 0, wx.ALL, 10)
        box.Add(g, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        p.SetSizer(box)
        return p

    # ------------------------------------------------------------ helpers
    def _collect(self):
        s = dict(self.settings)
        s["update_date"] = self.upd_date.GetValue()
        s["save_board_first"] = self.save_first.GetValue()
        s["enabled"] = {k: c.GetValue() for k, c in self.chk.items()}
        s["paths"] = {k: t.GetValue().strip() for k, t in self.path.items()}
        s["render_width"] = self.r_w.GetValue()
        s["render_height"] = self.r_h.GetValue()
        try:
            s["render_zoom"] = float(self.r_zoom.GetValue())
        except ValueError:
            s["render_zoom"] = "auto"
        s["render_quality"] = self.r_q.GetStringSelection() or "basic"
        s["ibom_fields"] = self.ibom_fields.GetValue().strip()
        s["kikit_args"] = self.kikit_args.GetValue().strip()
        for k, t in self.tool.items():
            s[k] = t.GetValue().strip()
        self.settings = s
        return s

    def _save(self, project):
        path = ex.save_settings(self._collect(), self.info["dir"] if project else None)
        self._log("Settings saved: " + path)

    def _tick(self, on):
        for c in self.chk.values():
            c.SetValue(on)

    def _one_folder(self, _):
        d = wx.TextEntryDialog(self, "Folder name (relative to the project, / for sub-folders):",
                               "All in one folder", "Output_Files")
        if d.ShowModal() == wx.ID_OK:
            folder = d.GetValue().strip().strip("/\\")
            for t in self.path.values():
                base = t.GetValue().replace("\\", "/").split("/")[-1]
                t.SetValue((folder + "/" if folder else "") + base)
        d.Destroy()

    def _reset_paths(self, _):
        for oid, _l, default in ex.OUTPUTS:
            self.path[oid].SetValue(default)

    def _preview(self, _):
        s = self._collect()
        self._log("Preview (%s):" % self.date.GetValue())
        for oid, label, out in ex.plan(s, self.info, self.date.GetValue()):
            self._log("  %-32s %s" % (label, os.path.relpath(out, self.info["dir"])))

    def _log(self, text):
        self.log_box.AppendText(text + "\n")

    def _log_threadsafe(self, text):
        wx.CallAfter(self._log, text)

    # ------------------------------------------------------------ run
    def _on_generate(self, _):
        if self._running:
            return
        s = self._collect()
        date = self.date.GetValue().strip()
        self.log_box.Clear()
        if self.before_run:
            try:
                for line in self.before_run(s, date):
                    self._log(line)
            except Exception as e:
                self._log("ERROR before export: %s" % e)
                return
        self._running, self._stop = True, False
        self.b_gen.Disable()
        self.b_stop.Enable()
        threading.Thread(target=self._worker, args=(s, date), daemon=True).start()

    def _worker(self, s, date):
        try:
            ex.export_all(s, self.pcb_path, log=self._log_threadsafe, date=date, stop=lambda: self._stop)
        except Exception as e:
            self._log_threadsafe("ERROR: %s" % e)
        wx.CallAfter(self._done)

    def _done(self):
        self._running = False
        self.b_gen.Enable()
        self.b_stop.Disable()

    def _on_stop(self, _):
        self._stop = True
        self._log("Stopping after the current export...")

    def _on_close(self, _):
        if self._running:
            wx.MessageBox("An export is still running. Press Stop and wait for it to finish.", "Export All")
            return
        self.EndModal(wx.ID_CLOSE) if self.IsModal() else self.Destroy()
