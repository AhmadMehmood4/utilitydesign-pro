"""CAD drafting framework (ezdxf) shared by every UDP drawing.

Conventions
* One drawing per DXF file (AutoCAD 2018 format, opens in AutoCAD / AutoCAD LT,
  LibreCAD, DraftSight). Everything is in MODEL SPACE.
* Plan / profile drawings: 1 model unit = 1 metre ($INSUNITS = 6). Geometry is at
  true site-grid coordinates, so pole T015 has the same X,Y as in GIS.
* Typical details: 1 model unit = 1 millimetre ($INSUNITS = 4), true size.
* Schematic SLDs: 1 model unit = 1 mm, not to scale (NTS).
* The border, title block, notes and revision table are drawn in model space
  at the drawing scale: plotting the drawing extents at 1:N on the stated
  sheet size gives the intended paper layout (text 2.5 mm minimum on paper).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment

SHEETS = {"A1": (841.0, 594.0), "A3": (420.0, 297.0)}

# name: (ACI colour, linetype, lineweight in 1/100 mm, description)
LAYERS = {
    "E-EXST-OH": (8, "DASHED2", 50, "Existing overhead conductors (F-12)"),
    "E-PROP-OH": (5, "CONTINUOUS", 50, "Proposed overhead conductors"),
    "E-PROP-UG": (3, "DASHED", 35, "Proposed underground cables"),
    "E-ALT": (6, "DASHDOT", 50, "Alternative infrastructure (ALT-C, F-14)"),
    "E-POLE": (7, "CONTINUOUS", 35, "Utility poles"),
    "E-GUY": (30, "DASHED", 25, "Guy wires and anchors"),
    "E-XFMR": (4, "CONTINUOUS", 35, "Transformers"),
    "E-SWGR": (1, "CONTINUOUS", 35, "Switchgear, switches, breakers, cutouts"),
    "E-EQPT": (7, "CONTINUOUS", 35, "Other electrical equipment / SLD symbols"),
    "E-BUS": (7, "CONTINUOUS", 70, "SLD buses"),
    "E-DER": (40, "CONTINUOUS", 35, "Renewable energy (PV, BESS)"),
    "E-EV": (200, "CONTINUOUS", 35, "EV charging infrastructure"),
    "C-ROAD": (8, "CENTER", 18, "Road centrelines and allowances"),
    "C-BNDY": (9, "PHANTOM", 25, "Development / subdivision boundaries, lots"),
    "C-TOPO": (32, "CONTINUOUS", 35, "Ground line / terrain"),
    "M-SAG-HOT": (1, "CONTINUOUS", 35, "Conductor profile - max operating 75 C"),
    "M-SAG-COLD": (5, "DASHED", 25, "Conductor profile - cold -40 C"),
    "M-SAG-HEAVY": (3, "DASHDOT", 25, "Conductor profile - heavy ice + wind (proxy)"),
    "M-SAG-NEUT": (8, "CONTINUOUS", 25, "Neutral profile - 75 C"),
    "M-CLR": (1, "DASHED", 25, "Clearance screening envelope (placeholder)"),
    "G-GRID": (9, "CONTINUOUS", 13, "Profile grid"),
    "G-DIMS": (7, "CONTINUOUS", 18, "Dimensions"),
    "G-ANNO": (7, "CONTINUOUS", 18, "Text annotations and labels"),
    "G-SYMB": (7, "CONTINUOUS", 25, "Engineering symbols, legend"),
    "G-TTLB": (7, "CONTINUOUS", 50, "Border and title block"),
    "G-NOTE": (7, "CONTINUOUS", 18, "Construction / design notes"),
    "G-TABL": (7, "CONTINUOUS", 18, "Schedules and tables"),
}


@dataclass
class Sheet:
    number: str
    title: str
    sheet: str = "A3"
    scale: float = 1.0           # model units per paper mm (1:2500 in metres -> 2.5)
    scale_text: str = "NTS"
    units: str = "mm"            # "m" or "mm"
    origin: tuple = (0.0, 0.0)   # model coords of the sheet's lower-left corner
    sheet_no: str = "1 OF 1"
    notes: list = field(default_factory=list)
    calc_refs: list = field(default_factory=list)
    connectivity: list = field(default_factory=list)   # SLD edges for verification
    text_scale: float = 1.0      # multiplier for drawing-content text (title block/legend unaffected)

    def __post_init__(self):
        self.doc = ezdxf.new("R2018", setup=True)
        self.doc.units = units.M if self.units == "m" else units.MM
        self.doc.header["$MEASUREMENT"] = 1
        self.doc.header["$LUNITS"] = 2
        self.doc.header["$LUPREC"] = 2 if self.units == "m" else 0
        for name, (col, lt, lw, desc) in LAYERS.items():
            if lt not in self.doc.linetypes:
                lt = "CONTINUOUS"
            lay = self.doc.layers.add(name, color=col, linetype=lt, lineweight=lw)
            lay.description = desc
        if "UDP" not in self.doc.styles:
            # Text font is configurable (env UDP_CAD_FONT, e.g. "romans.shx").  TrueType
            # (arial.ttf) is the default because the PDF renderer can draw it; AutoCAD
            # may display very small TrueType text as boxes when zoomed out (display
            # optimisation) - see docs/cad_text_display.md.
            self.doc.styles.add("UDP", font=os.environ.get("UDP_CAD_FONT", "arial.ttf"))
        self.doc.header["$QTEXTMODE"] = 0          # quick-text OFF (TEXTFILL is a registry setting, not a DXF header var)
        self.msp = self.doc.modelspace()
        self.doc.header["$LTSCALE"] = self.scale * 5 if self.units == "m" else self.scale * 5
        ds = self.doc.dimstyles.duplicate_entry("EZDXF", "UDP")
        s = self.scale
        ds.dxf.dimtxt = 2.2 * s
        ds.dxf.dimasz = 1.8 * s
        ds.dxf.dimexe = 1.0 * s
        ds.dxf.dimexo = 0.8 * s
        ds.dxf.dimgap = 0.6 * s
        ds.dxf.dimdec = 1 if self.units == "m" else 0
        ds.dxf.dimlfac = 1.0          # ezdxf's EZDXF style uses 100 (m->cm); measure in drawing units
        ds.dxf.dimpost = "<>"
        ds.dxf.dimtxsty = "UDP"
        ds.dxf.dimclrd = 7
        ds.dxf.dimclre = 7
        ds.dxf.dimclrt = 7

    # ---------------------------------------------------------- helpers
    @property
    def W(self):
        return SHEETS[self.sheet][0] * self.scale

    @property
    def H(self):
        return SHEETS[self.sheet][1] * self.scale

    def P(self, x_mm, y_mm):
        """Paper mm (from sheet lower-left) -> model coordinates."""
        return (self.origin[0] + x_mm * self.scale, self.origin[1] + y_mm * self.scale)

    def text(self, s, xy, h_mm=2.5, layer="G-ANNO", align="LEFT", rot=0.0, paper=False, color=None):
        if paper:
            xy = self.P(*xy)
        else:
            h_mm = h_mm * self.text_scale
        t = self.msp.add_text(str(s), height=h_mm * self.scale,
                              dxfattribs={"layer": layer, "style": "UDP", "rotation": rot,
                                          **({"color": color} if color else {})})
        t.set_placement(xy, align=getattr(TextEntityAlignment, align))
        return t

    def line(self, a, b, layer, paper=False, **kw):
        if paper:
            a, b = self.P(*a), self.P(*b)
        if "const_width" in kw:          # wide lines -> LWPOLYLINE
            return self.msp.add_lwpolyline([a, b], dxfattribs={"layer": layer, **kw})
        return self.msp.add_line(a, b, dxfattribs={"layer": layer, **kw})

    def pline(self, pts, layer, closed=False, paper=False, **kw):
        if paper:
            pts = [self.P(*p) for p in pts]
        return self.msp.add_lwpolyline(pts, close=closed, dxfattribs={"layer": layer, **kw})

    def rect(self, x, y, w, h, layer="G-TTLB", paper=True, **kw):
        return self.pline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], layer, closed=True, paper=paper, **kw)

    def circle(self, c, r, layer, paper=False, **kw):
        if paper:
            c, r = self.P(*c), r * self.scale
        return self.msp.add_circle(c, r, dxfattribs={"layer": layer, **kw})

    def dim(self, p1, p2, distance_mm=6.0, layer="G-DIMS", text="<>"):
        d = self.msp.add_aligned_dim(p1=p1, p2=p2, distance=distance_mm * self.scale, dimstyle="UDP",
                                     text=text, dxfattribs={"layer": layer})
        d.render()
        return d

    # ---------------------------------------------------------- frame
    def frame(self, meta: dict, revisions: list[tuple]):
        Wp, Hp = SHEETS[self.sheet]
        self.rect(0, 0, Wp, Hp, "G-TTLB")
        self.rect(10, 10, Wp - 20, Hp - 20, "G-TTLB", const_width=0.5 * self.scale)
        tw, x0, y0 = 180.0, Wp - 10 - 180.0, 10.0
        rows = [  # (height, [(label, value, width)])
            (6, [("", "EDUCATIONAL PROJECT - HYPOTHETICAL SITE - NO PROFESSIONAL ENGINEER SEAL OR APPROVAL", 180)]),
            (9, [("", "PRELIMINARY ENGINEERING DESIGN — NOT FOR CONSTRUCTION", 180)]),
            (8, [("DRAWING No.", self.number, 80), ("REV", meta["revision"], 30), ("SHEET", self.sheet_no, 70)]),
            (8, [("SCALE", f"{self.scale_text} ({self.sheet})", 80), ("UNITS", "model m / paper mm" if self.units == "m" else "mm", 50), ("DATE", meta["date"], 50)]),
            (13, [("TITLE", self.title, 180)]),
            (8, [("PROJECT", f"{meta['project_no']} {meta['project_name']}", 180)]),
            (8, [("CLIENT", meta["client"], 180)]),
            (8, [("PREPARED", meta["prepared_by"], 70), ("CHECKED", "NOT CHECKED", 50), ("APPROVED", "NOT APPROVED", 60)]),
        ]
        y = y0
        for h, cells in rows:
            x = x0
            self.rect(x0, y, tw, h, "G-TTLB")
            for lab, val, w in cells:
                self.rect(x, y, w, h, "G-TTLB")
                if lab:
                    self.text(lab, (x + 1.2, y + h - 2.4), 1.6, "G-TTLB", paper=True)
                    vh = 3.0 if lab in ("DRAWING No.", "TITLE") else 2.2
                    self._wrap(val, x + 1.2, y + 1.6, w - 2.4, vh, lab == "TITLE")
                else:
                    self.text(val, (x + w / 2, y + h / 2), 3.2 if h > 8 else 2.0, "G-TTLB", "MIDDLE_CENTER", paper=True)
                x += w
            y += h
        # revision history
        self.text("REVISION HISTORY", (x0 + 1, y + 1.5 + 5 * (len(revisions) + 1)), 2.0, "G-TTLB", paper=True)
        for i, row in enumerate([("REV", "DATE", "DESCRIPTION", "BY")] + revisions):
            yy = y + 5 * (len(revisions) - i)
            self.rect(x0, yy, tw, 5, "G-TTLB")
            for (xo, w), v in zip(((0, 12), (12, 25), (37, 118), (155, 25)), row):
                self.rect(x0 + xo, yy, w, 5, "G-TTLB")
                self.text(v, (x0 + xo + 1, yy + 1.4), 1.8, "G-TTLB", paper=True)
        top = y + 5 * (len(revisions) + 1) + 6
        # calc references + notes (above revision table)
        lines = []
        if self.calc_refs:
            lines += ["CALCULATION REFERENCES:"] + [f"- {r}" for r in self.calc_refs] + [""]
        if self.notes:
            lines += ["NOTES:"] + [f"{i + 1}. {n}" for i, n in enumerate(self.notes)]
        yy = top
        wrapped = []
        for ln in lines:
            wrapped += self._wrap_lines(ln, 98)
        for ln in reversed(wrapped):
            self.text(ln, (x0 + 1, yy), 1.9, "G-NOTE", paper=True)
            yy += 3.1
        self.notes_top = yy
        self.tb_region = (x0, 10.0, x0 + tw, yy + 2.0)   # title block + revisions + notes column (paper mm)
        for k, v in (("DRAWING_NO", self.number), ("REVISION", meta["revision"]), ("PROJECT_NO", meta["project_no"]),
                     ("TITLE", self.title), ("SCALE", self.scale_text), ("STATUS", "PRELIMINARY - NOT FOR CONSTRUCTION")):
            self.doc.header.custom_vars.append(k, str(v))

    @staticmethod
    def _wrap_lines(s, n):
        words, out, cur = str(s).split(" "), [], ""
        for w in words:
            if len(cur) + len(w) + 1 > n:
                out.append(cur)
                cur = "   " + w if out else w
            else:
                cur = (cur + " " + w).strip() if cur else w
        out.append(cur)
        return out

    def _wrap(self, s, x, y, w_mm, h, bold=False):
        n = max(8, int(w_mm / (h * 0.62)))
        lines = self._wrap_lines(s, n)
        for i, ln in enumerate(reversed(lines[:3])):
            self.text(ln, (x, y + i * (h + 1.0)), h, "G-TTLB", paper=True)

    def legend(self, items, x_mm, y_mm, title="LEGEND"):
        """items: (layer, kind, label) kind in line|box|circle|text"""
        self.text(title, (x_mm, y_mm), 2.5, "G-SYMB", paper=True)
        for i, (layer, kind, lab) in enumerate(items):
            yy = y_mm - 5 - i * 4.5
            if kind == "line":
                self.line((x_mm, yy + 1), (x_mm + 12, yy + 1), layer, paper=True)
            elif kind == "box":
                self.rect(x_mm + 4, yy - 0.5, 3, 3, layer)
            elif kind == "circle":
                self.circle((x_mm + 5.5, yy + 1), 1.2, layer, paper=True)
            elif kind == "tri":
                self.pline([(x_mm + 4, yy - 0.5), (x_mm + 7, yy - 0.5), (x_mm + 5.5, yy + 2.3)], layer, True, paper=True)
            self.text(lab, (x_mm + 15, yy), 2.0, "G-SYMB", paper=True)

    def save(self, outdir: Path, pdfdir: Path | None = None) -> dict:
        outdir.mkdir(parents=True, exist_ok=True)
        f = outdir / f"{self.number}.dxf"
        self.doc.saveas(f)
        if self.connectivity:
            (outdir / f"{self.number}_connectivity.json").write_text(json.dumps(self.connectivity, indent=1))
        pdf = None
        if pdfdir is not None:
            pdf = export_pdf(self, pdfdir / f"{self.number}.pdf")
        return {"drawing_no": self.number, "title": self.title, "sheet": self.sheet, "scale": self.scale_text,
                "units": self.units, "dxf": f.name, "pdf": pdf.name if pdf else None}


def export_pdf(sh: Sheet, path: Path) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import Configuration, LineweightPolicy, BackgroundPolicy, ColorPolicy
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    path.parent.mkdir(parents=True, exist_ok=True)
    Wp, Hp = SHEETS[sh.sheet]
    fig = plt.figure(figsize=(Wp / 25.4, Hp / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ctx = RenderContext(sh.doc)
    cfg = Configuration(lineweight_policy=LineweightPolicy.ABSOLUTE, background_policy=BackgroundPolicy.WHITE,
                        color_policy=ColorPolicy.COLOR, lineweight_scaling=1.0)
    Frontend(ctx, MatplotlibBackend(ax), config=cfg).draw_layout(sh.msp, finalize=False)
    ax.set_xlim(sh.origin[0], sh.origin[0] + sh.W)
    ax.set_ylim(sh.origin[1], sh.origin[1] + sh.H)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.savefig(path, format="pdf")
    plt.close(fig)
    return path


# ---------------------------------------------------------------- composition QA
FRAME_LAYERS = {"G-TTLB", "G-NOTE"}


def composition_check(sh: "Sheet", tol_mm: float = 0.5) -> dict:
    """Paper-space composition check (Phase 3 correction C).

    * every entity's extents lie inside the inner border (10 mm margin);
    * no drawing-content entity (any layer except title block / notes) intersects
      the title-block + revision + notes column at the lower right.
    Extents come from ezdxf.bbox (text extents use ezdxf's font metrics, which are
    approximate for TrueType text - a tolerance of `tol_mm` paper mm is applied)."""
    from ezdxf import bbox
    Wp, Hp = SHEETS[sh.sheet]
    s = sh.scale
    ox, oy = sh.origin
    tb = getattr(sh, "tb_region", None)       # (x0, y0, x1, y1) paper mm
    outside, in_tb = [], []
    cache = bbox.Cache()
    for e in sh.msp:
        try:
            ext = bbox.extents([e], cache=cache, fast=False)
        except Exception:
            continue
        if not ext.has_data:
            continue
        x0, y0 = (ext.extmin.x - ox) / s, (ext.extmin.y - oy) / s
        x1, y1 = (ext.extmax.x - ox) / s, (ext.extmax.y - oy) / s
        lay = e.dxf.layer
        tag = f"{e.dxftype()}:{lay}:{getattr(e.dxf, 'text', '')[:30] if e.dxftype() == 'TEXT' else ''}"
        if lay == "G-TTLB" and x0 < tol_mm:     # the trimmed sheet edge rectangle itself
            continue
        if x0 < 10 - tol_mm or y0 < 10 - tol_mm or x1 > Wp - 10 + tol_mm or y1 > Hp - 10 + tol_mm:
            outside.append((tag, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)))
        if tb and lay not in FRAME_LAYERS and x1 > tb[0] + tol_mm and x0 < tb[2] - tol_mm and y1 > tb[1] + tol_mm and y0 < tb[3] - tol_mm:
            in_tb.append((tag, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)))
    return {"drawing_no": sh.number, "sheet": sh.sheet, "outside_border": outside, "in_titleblock_notes": in_tb,
            "pass": not outside and not in_tb}
