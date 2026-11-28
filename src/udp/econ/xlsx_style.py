"""Shared openpyxl styling helpers for the Phase 3 workbooks (no macros)."""
from __future__ import annotations

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table, TableStyleInfo

NAVY = "1F3864"
F_TITLE = Font(name="Calibri", size=16, bold=True, color=NAVY)
F_SUB = Font(name="Calibri", size=11, italic=True, color="595959")
F_H = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
F_B = Font(name="Calibri", size=10)
F_BOLD = Font(name="Calibri", size=10, bold=True)
F_INPUT = Font(name="Calibri", size=10, color="0000CC")
F_WARN = Font(name="Calibri", size=10, bold=True, color="C00000")
FILL_H = PatternFill("solid", fgColor=NAVY)
FILL_INPUT = PatternFill("solid", fgColor="FFF2CC")
FILL_CALC = PatternFill("solid", fgColor="F2F2F2")
FILL_OK = PatternFill("solid", fgColor="E2EFDA")
FILL_BAD = PatternFill("solid", fgColor="FCE4D6")
FILL_BANNER = PatternFill("solid", fgColor="FFE4B5")


def cf_fill(hex_):
    """Fill for CONDITIONAL FORMATTING (differential format). Excel draws a solid DXF fill from
    bgColor; openpyxl's PatternFill(fgColor=...) alone renders in LibreOffice but NOT in Excel
    (root cause of the blank Phase 3 Gantt). Both colours are set."""
    return PatternFill(fill_type="solid", fgColor=hex_, bgColor=hex_)


CF_OK = cf_fill("C6EFCE")
CF_BAD = cf_fill("FFC7CE")
CF_BAR = cf_fill("2F5597")
CF_CRIT = cf_fill("C00000")
CF_MILE = cf_fill("FFC000")
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
CAD = '"$"#,##0;[Red]-"$"#,##0'
CAD2 = '"$"#,##0.00'
CADM = '"$"#,##0.00,,"M"'
PCT = "0.0%"
NUM1 = "#,##0.0"
NUM2 = "#,##0.00"
NUM3 = "0.000"
INT = "#,##0"

BANNER = "PRELIMINARY CONCEPTUAL ESTIMATE / ANALYSIS - HYPOTHETICAL PROJECT - EDUCATIONAL - NOT A QUOTATION - NOT FOR CONSTRUCTION OR FUNDING DECISIONS"


def title(ws, text, sub=None, width=10):
    ws["A1"] = text
    ws["A1"].font = F_TITLE
    ws["A2"] = BANNER
    ws["A2"].font = Font(size=9, bold=True, color="7F3F00")
    ws["A2"].fill = FILL_BANNER
    if sub:
        ws["A3"] = sub
        ws["A3"].font = F_SUB
    ws.sheet_view.showGridLines = False


def header(ws, row, cols, start_col=1, widths=None):
    for i, c in enumerate(cols):
        cell = ws.cell(row=row, column=start_col + i, value=c)
        cell.font, cell.fill, cell.alignment, cell.border = F_H, FILL_H, CENTER, BOX
    if widths:
        for i, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(start_col + i)].width = w
    ws.row_dimensions[row].height = 30


XLFN = ("MINIFS(", "MAXIFS(")


def _fx(value):
    """Excel 2019+ functions must be stored with the _xlfn. prefix in the file format."""
    if isinstance(value, str) and value.startswith("="):
        for f in XLFN:
            value = value.replace("_xlfn." + f, f).replace(f, "_xlfn." + f)
    return value


def put(ws, row, col, value, fmt=None, font=None, fill=None, wrap=False, border=True):
    c = ws.cell(row=row, column=col, value=_fx(value))
    if fmt:
        c.number_format = fmt
    c.font = font or F_B
    if fill:
        c.fill = fill
    if border:
        c.border = BOX
    if wrap:
        c.alignment = WRAP
    return c


def inp(ws, row, col, value, fmt=None):
    return put(ws, row, col, value, fmt, F_INPUT, FILL_INPUT)


def name(wb, nm, ws, ref):
    """Workbook-level defined name, e.g. name(wb, 'FX', ws, '$C$5')."""
    dn = DefinedName(nm, attr_text=f"'{ws.title}'!{ref}")
    wb.defined_names[nm] = dn


def table(ws, ref, name_, style="TableStyleLight9"):
    t = Table(displayName=name_, ref=ref)
    t.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
    ws.add_table(t)


def page(ws, landscape=True, fit_width=True, area=None, title_txt=""):
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    if fit_width:
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    if area:
        ws.print_area = area
    ws.oddHeader.center.text = "UtilityDesign Pro - Cedar Ridge (HYPOTHETICAL) - " + title_txt
    ws.oddHeader.center.size = 8
    ws.oddFooter.left.text = "PRELIMINARY - EDUCATIONAL - NOT FOR CONSTRUCTION"
    ws.oddFooter.left.size = 7
    ws.oddFooter.right.text = "&P of &N"
    ws.oddFooter.right.size = 7
    ws.print_options.gridLines = False


def widths(ws, ws_widths: dict):
    for k, v in ws_widths.items():
        ws.column_dimensions[k].width = v
