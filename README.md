# Export All — KiCad plugin

One click in the KiCad PCB editor makes every documentation and manufacturing file for your board.

| Export | Made with |
|---|---|
| Schematic PDF | `kicad-cli` |
| Boardview PDF | [Board2Pdf](https://gitlab.com/dennevi/Board2Pdf) plugin |
| Interactive HTML BOM | [InteractiveHtmlBom](https://github.com/openscopeproject/InteractiveHtmlBom) plugin |
| STEP 3D model | `kicad-cli` |
| 3D renders, top + bottom | `kicad-cli` |
| JLCPCB gerbers, BOM, placement | [KiKit](https://github.com/yaqwsx/KiKit) |

It also writes today's date into the schematic and PCB title blocks.

## Requirements

- **KiCad 10.0 or newer.**
- **Optional plugins** (install from the Plugin and Content Manager):
    - **Board2Pdf** — for the boardview PDF
    - **Interactive Html Bom** — for the iBOM
    - **KiKit** — for the JLCPCB production files
- Anything that is missing is skipped, and the log says so.

## Install

- **Plugin and Content Manager:** search for **Export All** (once it is accepted into the KiCad repository).
- **From a file:**
    1. Download the `.zip` from the [Releases](https://github.com/BPS-Corp/kicad-export-all/releases) page.
    2. In KiCad: **Plugin and Content Manager → Install from File…** and pick the zip.
- Then in the PCB editor: **Tools → External Plugins → Refresh Plugins** (or restart KiCad).

## Use

1. Open your board in the PCB editor and click the **Export All** toolbar button.
2. Tick the exports you want.
3. Click **Generate**. The log shows each step and whether it worked.

- **Save the schematic first.** The issue date is written into the schematic files directly. If the schematic editor still has unsaved changes and you save it later, the old date comes back.
- The board is saved automatically before exporting (you can turn this off).

## Settings

### Exports tab
- One output path per export, **relative to the project folder**. Use `/` for sub-folders.
- Tokens:
    - `{name}` — board file name
    - `{rev}` — the `REV` text variable of the project (or the title block revision)
    - `{date}` — the issue date
- **All in one folder…** puts every file into one folder (for example `Output_Files`).
- **Preview paths** lists where each file will go.

Default paths:

| Export | Default path |
|---|---|
| Schematic PDF | `PDFs/{name}_Schematic_REV_{rev}.pdf` |
| Boardview PDF | `PDFs/{name}_Boardview_REV_{rev}.pdf` |
| iBOM | `iBOM/{name}_iBOM_REV_{rev}.html` |
| STEP | `3D_Model/{name}_3D_Model_REV_{rev}.step` |
| Render, top | `Images/{name}_Front_View_REV_{rev}.png` |
| Render, bottom | `Images/{name}_Rear_View_REV_{rev}.png` |
| Production files | `Production_Files/{name}_Production_Files_REV_{rev}` (folder) |

### Options tab
- **3D renders:** size, zoom and quality. Zoom `auto` (default) fits each board to the image from its Edge.Cuts outline; type a number to set it by hand. `basic` is fast (about 5x faster than `high`, which is fully ray-traced).
- **iBOM fields override:** leave empty to use the fields from your iBOM settings.
- **KiKit options:** default `--no-drc --assembly`.

### Tools tab
- kicad-cli, Python, Board2Pdf and iBOM are found automatically. Type a path to override one.

### Saving settings
- **Save settings (this project)** → `export_all.json` in the project folder.
- **Save as default** → used for every project without its own file.

## Set up Board2Pdf and iBOM first

Export All uses **your own settings** for these two plugins. Set them up once:

### Board2Pdf
1. Run **Board2Pdf** from its own toolbar button.
2. Set the layers, colours and templates you want.
3. Save the settings:
    - **local** → `board2pdf.config.ini` next to the board (this board only), or
    - **global** → used for all boards.
- Export All uses the local file if there is one, else the global one.
- Only the **output folder and file name** are changed — they come from the Exports tab.

### Interactive HTML BOM
1. Run **Interactive Html Bom** from its own toolbar button.
2. Set the view, checkboxes, sort order, and the **fields** to show (for example add `LCSC` or `MPN`).
3. Save the settings:
    - **locally** → `ibom.config.ini` next to the board, or
    - **globally** → iBOM's own `config.ini`.
- Export All reads the same file iBOM would use and passes every setting on.
- Only the **output folder and file name** are changed — they come from the Exports tab.

## Command line

The exporter also runs without KiCad's window:

```
python plugins/exporter.py MyBoard.kicad_pcb
python plugins/exporter.py MyBoard.kicad_pcb --only sch_pdf,step --no-date
```

Use KiCad's own Python (on Windows: `C:\Program Files\KiCad\10.0\bin\python.exe`).
Export names: `sch_pdf, board_pdf, ibom, step, render_top, render_bottom, fab`.

## Notes

- Tested on **Windows** with KiCad 10.0. macOS and Linux should work but are not tested yet — reports welcome.
- Built on KiCad's Python action-plugin (SWIG) API, so it can show a settings window. A later KiCad version may remove this API; the plugin will then move to the IPC API.

## Build the package

```
python build.py
```

Makes `dist/<id>_v<version>.zip` (for the GitHub release) and `dist/metadata_for_kicad_repo.json` (for the KiCad add-ons repository).

## Licence

GPL-3.0 — see [LICENSE](LICENSE).

## Authors

BP_Schutte and Claude (Anthropic), for [BPS-Corp](https://github.com/BPS-Corp).
