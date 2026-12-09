"""Export All - one-click export of every manufacturing / documentation file (KiCad 10+)."""
import os

import pcbnew
import wx

__version__ = "0.1.2"


class ExportAllPlugin(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "Export All"
        self.category = "Fabrication"
        self.description = ("Schematic + board PDFs, iBOM, STEP, 3D renders and KiKit production "
                            "files in one go, with the issue date updated")
        self.show_toolbar_button = True
        self.icon_file_name = os.path.join(os.path.dirname(__file__), "icon.png")

    def Run(self):
        from . import dialog
        board = pcbnew.GetBoard()
        path = board.GetFileName()
        if not path:
            wx.MessageBox("Save the board first.", "Export All")
            return

        def before_run(settings, date):
            """Runs on the GUI thread: set the PCB date in the open board and save it."""
            out = []
            if settings.get("update_date"):
                board.GetTitleBlock().SetDate(date)
                out.append("PCB title block date set to " + date)
            if settings.get("save_board_first") or settings.get("update_date"):
                pcbnew.SaveBoard(path, board)
                out.append("Board saved")
            pcbnew.Refresh()
            return out

        parent = wx.FindWindowByName("PcbFrame") or None
        dlg = dialog.ExportAllDialog(parent, path, before_run)
        dlg.ShowModal()
        dlg.Destroy()


ExportAllPlugin().register()
