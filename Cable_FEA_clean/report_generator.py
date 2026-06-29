"""
report_generator.py  -  FEA Cable Rating PDF Report
=====================================================
All issues fixed:
  - Title/subtitle spaced with spaceBefore/spaceAfter
  - Meta table header cells use Paragraph objects (no bold() markup)
  - pass_fail returns a Paragraph, never an HTML string injected into a cell
  - All table cells use Paragraph() so text wraps inside the cell boundary
  - Tables wrapped in KeepTogether so they don't split across pages
  - Physics notes Topic column uses PB() (bold Paragraph), not bold() markup
  - Temperature plot goes on its own landscape-rotated page via canvas rotation
  - Every page footer: Page X of Y  /  date (Month DD YYYY)  /  filename
"""

import os, re, tempfile
from datetime import datetime
from typing import Optional, List

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.colors import HexColor, white
    from reportlab.platypus import (
        BaseDocTemplate, Frame, PageTemplate,
        Paragraph, Spacer, Table, TableStyle,
        HRFlowable, PageBreak, Image, KeepTogether,
        NextPageTemplate,
    )
    from reportlab.platypus.flowables import Flowable
    from reportlab.lib.enums import TA_CENTER
    from reportlab.pdfgen import canvas as rl_canvas
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False


# ── Colours ───────────────────────────────────────────────────────────────────
def _c(h): return HexColor(h) if HAS_REPORTLAB else None
C_DARK  = _c("#2E4057"); C_BLUE  = _c("#1F618D"); C_ACCENT = _c("#2874A6")
C_LGRAY = _c("#F2F3F4"); C_GREEN = _c("#1E8449"); C_RED    = _c("#C0392B")
C_MID   = _c("#808080")


def _next_filename(folder, base, ext):
    pattern = re.compile(rf"^{re.escape(base)}_(\d+){re.escape(ext)}$")
    highest = -1
    try:
        for f in os.listdir(folder):
            m = pattern.match(f)
            if m and int(m.group(1)) > highest:
                highest = int(m.group(1))
    except FileNotFoundError:
        os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, f"{base}_{highest+1:02d}{ext}")


# ── Landscape-page flowable ───────────────────────────────────────────────────
class RotatedImagePage(Flowable):
    """
    Draws one image rotated 90 deg to fill a landscape A4 page.
    Uses raw canvas operations so the page orientation change is invisible
    to the rest of the document flow.
    """
    def __init__(self, img_path, caption=""):
        super().__init__()
        self.img_path = img_path
        self.caption  = caption

    def wrap(self, aw, ah):
        # Return the full available frame size so reportlab accepts this flowable.
        # The actual drawing uses raw canvas coordinates (the full A4 page).
        return aw, ah

    def draw(self):
        from PIL import Image as PILImg
        c   = self.canv
        pw, ph = A4          # portrait: 210 x 297 mm

        # We rotate the canvas so we draw in landscape orientation
        c.saveState()
        c.translate(0, ph)
        c.rotate(-90)
        # Now x runs 0..ph (297mm), y runs 0..pw (210mm)
        lw, lh = ph, pw      # landscape width=297, height=210

        margin  = 15 * mm
        cap_h   = 10 * mm
        usable_w = (lw - 2 * margin) * 0.90   # 10% reduction to stay clear of edges
        usable_h = lh - 2 * margin - cap_h - 6 * mm

        with PILImg.open(self.img_path) as im:
            iw, ih = im.size
        aspect = ih / iw

        draw_w = usable_w
        draw_h = draw_w * aspect
        if draw_h > usable_h:
            draw_h = usable_h
            draw_w = draw_h / aspect

        # Centre horizontally and vertically on the landscape page
        x_img = (lw - draw_w) / 2
        y_img = (lh - draw_h) / 2 + cap_h / 2   # slight upward shift to clear caption

        c.drawImage(self.img_path, x_img, y_img, draw_w, draw_h,
                    preserveAspectRatio=True)

        if self.caption:
            c.setFont("Helvetica", 8)
            c.setFillColor(C_MID)
            c.drawCentredString(lw / 2, margin, self.caption)

        c.restoreState()


# ── Footer canvas ─────────────────────────────────────────────────────────────
class _FooterCanvas(rl_canvas.Canvas):
    """Draws Page X of Y | date | filename on every page."""

    def __init__(self, *args, **kwargs):
        self._meta = kwargs.pop("report_meta", {})
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._saved)
        for i, state in enumerate(self._saved):
            self.__dict__.update(state)
            self._draw_footer(i + 1, n)
            super().showPage()
        super().save()

    def _draw_footer(self, pg, total):
        pw, ph = self._pagesize
        self.saveState()
        self.setStrokeColor(C_ACCENT)
        self.setLineWidth(0.4)
        y = 13 * mm
        self.line(15*mm, y, pw - 15*mm, y)
        self.setFont("Helvetica", 7)
        self.setFillColor(C_MID)
        self.drawString(15*mm, 8*mm, self._meta.get("filename", ""))
        self.drawCentredString(pw/2, 8*mm, self._meta.get("date", ""))
        self.drawRightString(pw - 15*mm, 8*mm, f"Page {pg} of {total}")
        self.restoreState()


# ── Main ──────────────────────────────────────────────────────────────────────
def generate_report(results,
                    cable_params,
                    inst_params,
                    duct_params,
                    data_file=None,
                    plot_path=None,
                    output_folder=None,
                    base_name="cable_rating_report",
                    cable_specs=None,
                    soil_info=None,
                    plot_zoom_path=None,
                    trench_depth_m=None):
    if not HAS_REPORTLAB:
        raise ImportError("pip install reportlab")

    if output_folder is None:
        output_folder = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(output_folder, exist_ok=True)
    pdf_path = _next_filename(output_folder, base_name, ".pdf")

    now_dt      = datetime.now()
    now_str     = now_dt.strftime("%B %d %Y  %H:%M")   # "January 15 2026  14:32"
    date_footer = now_dt.strftime("%B %d %Y")

    PW, PH  = A4
    LM = RM = 20 * mm
    TM = 20 * mm
    BM = 22 * mm   # extra bottom margin for footer
    W  = PW - LM - RM

    doc = BaseDocTemplate(
        pdf_path, pagesize=A4,
        leftMargin=LM, rightMargin=RM,
        topMargin=TM,  bottomMargin=BM,
        title="Cable Rating FEA Report",
        author="FEA Cable Rating Software",
    )
    frame = Frame(LM, BM, W, PH - TM - BM, id="main")
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame])])

    # ── Paragraph styles ──────────────────────────────────────────────────────
    BASE = getSampleStyleSheet()
    def S(name, **kw):
        return ParagraphStyle(name, parent=BASE["Normal"], **kw)

    sTitle  = S("sT",  fontSize=22, textColor=C_DARK,  fontName="Helvetica-Bold",
                spaceBefore=0, spaceAfter=5*mm)
    sSub    = S("sSb", fontSize=12, textColor=C_ACCENT, fontName="Helvetica",
                spaceBefore=0, spaceAfter=6*mm)
    sH1     = S("sH1", fontSize=14, textColor=C_DARK,  fontName="Helvetica-Bold",
                spaceBefore=6*mm, spaceAfter=2*mm, keepWithNext=1)
    sH2     = S("sH2", fontSize=11, textColor=C_BLUE,  fontName="Helvetica-Bold",
                spaceBefore=4*mm, spaceAfter=1*mm, keepWithNext=1)
    sBody   = S("sBo", fontSize=9,  fontName="Helvetica", leading=14, spaceAfter=2*mm)
    sCap    = S("sCp", fontSize=8,  fontName="Helvetica-Oblique",
                textColor=HexColor("#606060"), alignment=TA_CENTER, spaceAfter=3*mm)

    # Cell paragraph styles
    sTc   = S("sTc",  fontSize=8, fontName="Helvetica",      leading=11,
               wordWrap="LTR", spaceAfter=0, spaceBefore=0)
    sTh   = S("sTh",  fontSize=8, fontName="Helvetica-Bold", leading=11,
               textColor=white, wordWrap="LTR", spaceAfter=0, spaceBefore=0)
    sTb   = S("sTb",  fontSize=8, fontName="Helvetica-Bold", leading=11,
               wordWrap="LTR", spaceAfter=0, spaceBefore=0)
    sTpas = S("sTps", fontSize=8, fontName="Helvetica-Bold", leading=11,
               textColor=C_GREEN, wordWrap="LTR", spaceAfter=0, spaceBefore=0)
    sTfai = S("sTfl", fontSize=8, fontName="Helvetica-Bold", leading=11,
               textColor=C_RED,   wordWrap="LTR", spaceAfter=0, spaceBefore=0)

    # Helper shortcuts
    def P(t):  return Paragraph(str(t), sTc)
    def PH(t): return Paragraph(str(t), sTh)
    def PB(t): return Paragraph(str(t), sTb)

    def pf(val, limit, fmt=".1f", low_good=True):
        ok = val <= limit if low_good else val >= limit
        label = "PASS" if ok else "FAIL"
        return Paragraph(f"{val:{fmt}}  {label}", sTpas if ok else sTfai)

    def hr():
        return HRFlowable(width="100%", thickness=1, color=C_ACCENT, spaceAfter=2*mm)

    def tbl(rows, widths, hbg=C_DARK, alt=C_LGRAY):
        t = Table(rows, colWidths=widths, repeatRows=1, splitByRow=0)
        t.setStyle(TableStyle([
            ("BACKGROUND",    (0,0), (-1,0),  hbg),
            ("FONTNAME",      (0,0), (-1,0),  "Helvetica-Bold"),
            ("FONTNAME",      (0,1), (-1,-1), "Helvetica"),
            ("FONTSIZE",      (0,0), (-1,-1), 8),
            ("ROWBACKGROUNDS",(0,1), (-1,-1), [white, alt]),
            ("GRID",          (0,0), (-1,-1), 0.3, HexColor("#BBBBBB")),
            ("VALIGN",        (0,0), (-1,-1), "TOP"),
            ("TOPPADDING",    (0,0), (-1,-1), 4),
            ("BOTTOMPADDING", (0,0), (-1,-1), 4),
            ("LEFTPADDING",   (0,0), (-1,-1), 5),
            ("RIGHTPADDING",  (0,0), (-1,-1), 5),
        ]))
        return t

    def KT(*items):
        """KeepTogether wrapper with trailing spacer."""
        return KeepTogether(list(items) + [Spacer(1, 3*mm)])

    # ── Extracted values ──────────────────────────────────────────────────────
    T_max  = results.get("fea_peak_temp_C", 0.0)
    I_amp  = results.get("fea_ampacity_A",  0.0)
    I_iec  = results.get("iec_ampacity_A",  0.0)
    diff   = results.get("diff_pct", 0) or 0
    T_lim  = inst_params.max_conductor_temp_C
    T_cond = results.get("T_cond", [])
    labels = results.get("cable_labels",
                          [f"Cable {i+1}" for i in range(len(T_cond))])

    # ═════════════════════════════════════════════════════════════════════════
    story = []

    # ── Title ─────────────────────────────────────────────────────────────────
    story.append(Paragraph("FEA Cable Rating Report", sTitle))
    story.append(Paragraph(
        "Hybrid Finite Element Analysis  /  CIGRE TB 963 (May 2025)", sSub))
    story.append(hr())

    # Meta table — headers are PH() Paragraph objects, not bold() strings
    story.append(KT(tbl([
        [PH("Field"),      PH("Value")],
        [P("Date / time"), P(now_str)],
        [P("Data file"),   P(os.path.basename(data_file) if data_file else "—")],
        [P("Output file"), P(os.path.basename(pdf_path))],
        [P("Software"),    P("FEA Cable Rating  (cable_rating_fea.py)")],
        [P("Method"),      P("Hybrid FEA: 2D soil PDE + IEC 60287 internal resistance (TB 963 §3.3)")],
    ], [40*mm, W-40*mm], hbg=C_BLUE)))

    # ── Layout diagram + key issues (before Section 1) ─────────────────────────
    if cable_specs:
        try:
            from layout_image import draw_layout_image
            layout_png = os.path.join(
                output_folder,
                os.path.basename(pdf_path).replace(".pdf", "_layout.png")
            )
            _soil = soil_info or {"layers": [
                {"name": "Native soil",      "res": inst_params.soil_thermal_res,    "depth": 20},
                {"name": "Backfill",         "res": inst_params.backfill_thermal_res,"depth": 5},
                {"name": "Asphalt / surface","res": inst_params.asphalt_thermal_res, "depth": inst_params.asphalt_depth_m},
            ]}
            _clr = (trench_depth_m - max(
                       s.depth_m + s.duct.outer_diam_m/2 for s in cable_specs)
                   ) if trench_depth_m else 0.050
            draw_layout_image(cable_specs, inst_params, _soil, layout_png,
                              dpi=120, trench_clearance_m=max(0.020, _clr))
            if os.path.exists(layout_png):
                from PIL import Image as PILImage
                with PILImage.open(layout_png) as _im:
                    _iw, _ih = _im.size
                _aspect = _ih / _iw
                _img_w  = W
                _img_h  = _img_w * _aspect
                if _img_h > 130*mm:
                    _img_h = 130*mm
                    _img_w = _img_h / _aspect
                story.append(Paragraph("Cable Installation Layout", sH1))
                story.append(hr())
                story.append(Paragraph(
                    "The diagram below shows the cable trench cross-section as entered. "
                    "Trench walls and base are shown in grey. Soil layer thermal resistivity "
                    "(TR) values are labelled on the left. Depth dimension lines on the right "
                    "reference the bottom of each duct. Yellow lines show spacing between "
                    "cables; teal lines show offsets from the leftmost cable.",
                    sBody))
                story.append(Spacer(1, 3*mm))
                story.append(Image(layout_png, width=_img_w, height=_img_h))
                story.append(Paragraph(
                    f"Cross-section  /  {len(cable_specs)} cables  /  "
                    f"Burial depth (to top of duct) {inst_params.depth_m:.2f} m  /  "
                    f"Backfill TR = {inst_params.backfill_thermal_res:.2f} K·m/W  /  "
                    f"Native soil TR = {inst_params.soil_thermal_res:.2f} K·m/W",
                    sCap))
                story.append(Spacer(1, 5*mm))
        except Exception as _le:
            story.append(Paragraph(f"Layout diagram not available: {_le}", sBody))

    # ── Key issues summary ────────────────────────────────────────────────────
    T_max_val   = results.get("fea_peak_temp_C", 0.0)
    I_amp_val   = results.get("fea_ampacity_A",  0.0)
    I_iec_val   = results.get("iec_ampacity_A",  0.0)
    diff_val    = results.get("diff_pct", 0) or 0
    T_lim_val   = inst_params.max_conductor_temp_C
    eb_val      = results.get("energy_balance", {})
    eb_err      = eb_val.get("error_pct", 0) if eb_val else 0
    T_cond_list = results.get("T_cond", [])
    hottest_idx = max(range(len(T_cond_list)), key=lambda i: T_cond_list[i]) if T_cond_list else 0

    def _flag(ok): return "PASS" if ok else "REVIEW"
    def _fcol(ok): return C_GREEN if ok else C_RED

    key_rows = [
        [PH("Item"), PH("Value"), PH("Limit / Reference"), PH("Flag")],
    ]
    # Ampacity
    ok_amp = I_amp_val > 0
    key_rows.append([
        P("FEA ampacity (all cables, mutual heating)"),
        P(f"{I_amp_val:.0f} A"),
        P(f"IEC single-cable benchmark: {I_iec_val:.0f} A"),
        Paragraph(_flag(ok_amp), sTpas if ok_amp else sTfai),
    ])
    # Mutual heating penalty
    ok_mh = diff_val > -30
    key_rows.append([
        P("Mutual heating penalty vs IEC"),
        P(f"{diff_val:+.1f} %"),
        P("Greater than -30% is acceptable"),
        Paragraph(_flag(ok_mh), sTpas if ok_mh else sTfai),
    ])
    # Peak temperature
    ok_tmp = T_max_val <= T_lim_val
    key_rows.append([
        P("Peak conductor temperature"),
        P(f"{T_max_val:.1f} °C"),
        P(f"Limit: {T_lim_val:.0f} °C"),
        pf(T_max_val, T_lim_val, ".1f"),
    ])
    # Hottest cable
    if T_cond_list:
        lbl_list = results.get("cable_labels", [f"Cable {i+1}" for i in range(len(T_cond_list))])
        key_rows.append([
            P("Hottest cable"),
            P(f"{lbl_list[hottest_idx]}  ({T_cond_list[hottest_idx]:.1f} °C)"),
            P("Inner cables typically hottest due to mutual heating"),
            P("Note"),
        ])
    # Energy balance
    ok_eb = eb_err < 5.0
    key_rows.append([
        P("Energy balance error"),
        P(f"{eb_err:.2f} %"),
        P("< 5 % required per TB 963 §6.3.6"),
        pf(eb_err, 5.0, ".2f"),
    ])
    # Soil thermal resistivity
    soil_res = inst_params.soil_thermal_res
    ok_soil = soil_res <= 1.5
    key_rows.append([
        P("Native soil thermal resistivity"),
        P(f"{soil_res:.2f} K·m/W"),
        P("Site survey value. > 1.5 may significantly reduce ampacity."),
        Paragraph(_flag(ok_soil), sTpas if ok_soil else sTfai),
    ])
    # Burial depth
    key_rows.append([
        P("Burial depth (to top of duct)"),
        P(f"{inst_params.depth_m:.2f} m"),
        P("Greater depth increases soil thermal resistance"),
        P("Info"),
    ])

    story.append(PageBreak())
    story.append(Paragraph("Key Issues Summary", sH1))
    story.append(hr())
    story.append(Paragraph(
        "The table below highlights the key engineering parameters and flags items "
        "that require attention before finalising the cable installation design.",
        sBody))
    story.append(Spacer(1, 2*mm))
    story.append(KT(tbl(key_rows, [65*mm, 28*mm, 52*mm, W-145*mm])))
    story.append(Spacer(1, 5*mm))

    # ── 1. Summary ────────────────────────────────────────────────────────────
    story.append(Paragraph("1  Summary of Results", sH1))
    story.append(hr())

    story.append(KT(tbl([
        [PH("Parameter"), PH("Value"), PH("Reference"), PH("Status")],
        [P("FEA Ampacity (mutual heating)"),
         P(f"{I_amp:.0f} A"), P(f"IEC single-cable: {I_iec:.0f} A"),
         P(f"{diff:+.1f}% vs IEC")],
        [P("Peak conductor temperature"),
         P(f"{T_max:.1f} °C"), P(f"Limit: {T_lim:.0f} °C"),
         pf(T_max, T_lim, ".1f")],
        [P("Number of cables"),
         P(str(inst_params.n_cables)), P("Flat formation"), P("—")],
        [P("Cable spacing"),
         P(f"{inst_params.axial_spacing_m*1000:.0f} mm c/c"), P("—"), P("—")],
        [P("Burial depth (top of duct)"),
         P(f"{inst_params.depth_m:.2f} m"), P("—"), P("—")],
        [P("Ambient temperature"),
         P(f"{inst_params.ambient_temp_C:.1f} °C"), P("—"), P("—")],
    ], [55*mm, 35*mm, 55*mm, W-145*mm])))

    if T_cond:
        story.append(Paragraph("Conductor temperatures at ampacity", sH2))
        tc_rows = [[PH("Cable"), PH("Label"), PH("Temperature"), PH("Status")]]
        for i, (lbl, Tc) in enumerate(zip(labels, T_cond)):
            tc_rows.append([P(f"Cable {i+1}"), P(lbl), P(f"{Tc:.1f} °C"),
                             pf(Tc, T_lim, ".1f")])
        story.append(KT(tbl(tc_rows, [25*mm, 55*mm, 35*mm, W-115*mm])))

    # ── 2. Input data ─────────────────────────────────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("2  Input Data", sH1))
    story.append(hr())

    c = cable_params.conductor
    story.append(Paragraph("2.1  Conductor", sH2))
    story.append(KT(tbl([
        [PH("Parameter"), PH("Value"), PH("Source")],
        [P("Material"),            P(c.material.capitalize()),           P("ConductorParams")],
        [P("Outer diameter"),      P(f"{c.outer_diam_m*1000:.1f} mm"),   P("Datasheet")],
        [P("Rdc at 20 °C"),      P(f"{c.Rdc20_ohm_per_m:.4e} ohm/m"), P("IEC 60228 / datasheet")],
        [P("Skin effect ys"),      P(f"{c.ys:.4f}"),                     P("IEC 60287-1-1 Table 2")],
        [P("Proximity effect yp"), P(f"{c.yp:.4f}"),                     P("IEC 60287-1-1 Table 4")],
        [P("Fill factor"),         P(f"{c.fill_factor:.2f}"),            P("TB 963 GP 6")],
    ], [55*mm, 45*mm, W-100*mm], hbg=C_BLUE)))

    ins = cable_params.insulation
    story.append(Paragraph("2.2  Insulation", sH2))
    story.append(KT(tbl([
        [PH("Parameter"), PH("Value"), PH("Source")],
        [P("Material"),              P(ins.material.upper()),               P("InsulationParams")],
        [P("Outer diameter"),        P(f"{ins.outer_diam_m*1000:.1f} mm"), P("Datasheet")],
        [P("Relative permittivity"), P(f"{ins.relative_permittivity:.2f}"),P("IEC / datasheet")],
        [P("Loss factor tan-delta"), P(f"{ins.loss_factor:.4f}"),          P("IEC / datasheet")],
    ], [55*mm, 45*mm, W-100*mm], hbg=C_BLUE)))

    sh = cable_params.sheath
    story.append(Paragraph("2.3  Metallic Sheath", sH2))
    story.append(KT(tbl([
        [PH("Parameter"), PH("Value"), PH("Source")],
        [P("Material"),       P(sh.material),                          P("SheathParams")],
        [P("Outer diameter"), P(f"{sh.outer_diam_m*1000:.1f} mm"),     P("Datasheet")],
        [P("Bonding"),        P(sh.bonding.replace("_"," ").title()),  P("Design")],
    ], [55*mm, 45*mm, W-100*mm], hbg=C_BLUE)))

    ov = cable_params.oversheath
    story.append(Paragraph("2.4  Oversheath", sH2))
    story.append(KT(tbl([
        [PH("Parameter"), PH("Value"), PH("Source")],
        [P("Material"),                  P(ov.material.upper()),               P("OversheathParams")],
        [P("Outer diameter (cable OD)"), P(f"{ov.outer_diam_m*1000:.1f} mm"), P("Datasheet")],
    ], [60*mm, 45*mm, W-105*mm], hbg=C_BLUE)))

    d = duct_params
    story.append(Paragraph("2.5  Duct", sH2))
    story.append(KT(tbl([
        [PH("Parameter"), PH("Value"), PH("Source")],
        [P("Material"),       P(d.material.upper()),                  P("DuctParams")],
        [P("Outer diameter"), P(f"{d.outer_diam_m*1000:.1f} mm"),    P("Datasheet")],
        [P("Wall thickness"), P(f"{d.wall_thickness_m*1000:.1f} mm"),P("Datasheet")],
        [P("Inner diameter"), P(f"{d.inner_diam_m*1000:.1f} mm"),    P("Calculated")],
    ], [55*mm, 45*mm, W-100*mm], hbg=C_BLUE)))

    story.append(PageBreak())
    story.append(Paragraph("2.6  Installation", sH2))
    inst = inst_params
    inst_rows = [
        [PH("Parameter"), PH("Value"), PH("Notes")],
        [P("Number of cables"),    P(str(inst.n_cables)),                        P("Flat formation")],
        [P("Burial depth"),        P(f"{inst.depth_m:.2f} m"),                   P("To top of duct / cable")],
        [P("Axial spacing"),       P(f"{inst.axial_spacing_m*1000:.0f} mm c/c"), P("Equal spacing")],
        [P("Duct bank width"),     P(f"{inst.duct_bank_width_m:.2f} m"),         P("Backfill zone")],
        [P("Duct bank height"),    P(f"{inst.duct_bank_height_m:.2f} m"),        P("Auto-calculated")],
        [P("Asphalt depth"),       P(f"{inst.asphalt_depth_m*1000:.0f} mm"),     P("0 = no asphalt")],
        [P("Ambient temperature"), P(f"{inst.ambient_temp_C:.1f} °C"),         P("Ground surface")],
        [P("Max conductor temp"),  P(f"{inst.max_conductor_temp_C:.1f} °C"),   P("XLPE limit")],
        [P("System voltage"),      P(f"{cable_params.voltage_kV:.1f} kV"),       P("Line-to-line")],
        [P("Frequency"),           P(f"{cable_params.frequency_Hz:.1f} Hz"),     P("")],
    ]
    soil_layers = results.get("soil_layers", [])
    if soil_layers:
        for i, layer in enumerate(soil_layers):
            inst_rows.append([
                P(f"Soil layer {i+1} ({layer.get('name','')})"),
                P(f"{layer['resistivity']:.2f} K.m/W"),
                P(f"Depth {layer.get('depth_from',0):.1f} to {layer.get('depth_to',99):.1f} m"),
            ])
    else:
        inst_rows += [
            [P("Native soil resistivity"),  P(f"{inst.soil_thermal_res:.2f} K.m/W"),    P("Site survey")],
            [P("Backfill resistivity"),     P(f"{inst.backfill_thermal_res:.2f} K.m/W"),P("Engineered fill")],
            [P("Asphalt resistivity"),      P(f"{inst.asphalt_thermal_res:.2f} K.m/W"), P("IEC standard")],
        ]
    story.append(KT(tbl(inst_rows, [65*mm, 40*mm, W-105*mm], hbg=C_BLUE)))

    # ── 3. Thermal resistance ─────────────────────────────────────────────────
    if results.get("R_breakdown"):
        story.append(Paragraph("3  Thermal Resistance Breakdown", sH1))
        story.append(hr())
        R = results["R_breakdown"]
        bond = ("Solid bonding" if cable_params.sheath.bonding == "solid"
                else "Single-point (lambda1=0)")
        story.append(KT(tbl([
            [PH("Component"), PH("Symbol"), PH("Value (K.m/W)"), PH("Notes")],
            [P("XLPE insulation"),         P("T1"),    P(f"{R.get('T1_insul',0):.4f}"),     P("Conductor to sheath")],
            [P("PE oversheath"),           P("T2"),    P(f"{R.get('T2_oversheath',0):.4f}"), P("Sheath to cable OD")],
            [P("Duct air gap"),            P("T3"),    P(f"{R.get('T3_air',0):.4f}"),        P("k_air = 0.026 W/(m.K)")],
            [P("HDPE duct wall"),          P("T4"),    P(f"{R.get('T_hdpe_wall',0):.4f}"),   P("Duct wall conduction")],
            [P("Soil (self, image)"),      P("T5"),    P(f"{R.get('T4_soil_self',0):.4f}"),  P("IEC image method")],
            [P("Internal total (T1-T4)"),  P("R_int"), P(f"{R.get('R_internal',0):.4f}"),   P("Used in hybrid correction")],
            [P("Sheath loss factor"),      P("L1"),    P(f"{R.get('lam1',0):.4f}"),          P(bond)],
        ], [50*mm, 18*mm, 30*mm, W-98*mm])))

    # ── 4. Energy balance ─────────────────────────────────────────────────────
    if results.get("energy_balance"):
        story.append(Paragraph("4  Verification", sH1))
        story.append(hr())
        eb = results["energy_balance"]
        story.append(KT(tbl([
            [PH("Check"), PH("Value"), PH("Limit"), PH("Status")],
            [P("FEA total heat (Q)"),   P(f"{eb.get('fea_Q_W_per_m',0):.2f} W/m"),    P("—"), P("—")],
            [P("IEC theoretical Q"),    P(f"{eb.get('theory_Q_W_per_m',0):.2f} W/m"), P("—"), P("—")],
            [P("Energy balance error"), P(f"{eb.get('error_pct',0):.2f} %"),
             P("< 5 %"), pf(eb.get('error_pct',0), 5.0, ".2f")],
        ], [60*mm, 35*mm, 25*mm, W-120*mm])))

    # ── 5. Temperature Distribution — two separate pages ────────────────────
    _cap = (f"FEA temperature  /  I = {I_amp:.0f} A  /  "
            f"T_max = {T_max:.1f} °C  /  {inst_params.n_cables} cables")

    if plot_path and os.path.exists(plot_path):
        story.append(Paragraph("5  Temperature Distribution", sH1))
        story.append(hr())
        story.append(Paragraph(
            "Figure 5a (this page): full 40 m × 20 m soil domain. "
            "Figure 5b (next page): cable zone close-up with conductor "
            "temperatures at the ampacity current.", sBody))
        story.append(PageBreak())
        story.append(RotatedImagePage(plot_path,
                                      caption=_cap + "  /  Full domain"))
        story.append(PageBreak())

    if plot_zoom_path and os.path.exists(plot_zoom_path):
        from PIL import Image as PILImage
        with PILImage.open(plot_zoom_path) as _zim:
            _zw, _zh = _zim.size
        _za  = _zh / _zw
        _ziw = W
        _zih = _ziw * _za
        _zmh = (A4[1] - 20*mm - 22*mm) * 0.82
        if _zih > _zmh:
            _zih = _zmh
            _ziw = _zih / _za
        story.append(Paragraph("5b  Cable Zone Close-up", sH2))
        story.append(Spacer(1, 3*mm))
        story.append(Image(plot_zoom_path, width=_ziw, height=_zih))
        story.append(Paragraph(_cap + "  /  Cable zone close-up", sCap))
        story.append(Spacer(1, 4*mm))

    # ── 6. Physics notes ──────────────────────────────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("6  Physics Notes", sH1))
    story.append(hr())
    notes = [
        ("Governing equation",
         "The PDE -div(k grad T) = Q is solved in 2D by P1 triangular FEM "
         "(scikit-fem). Steady-state, per unit cable length."),
        ("Hybrid method (TB 963 S3.3)",
         "Soil FEA computes T at the duct surface for all cable heat sources "
         "simultaneously. T_conductor = T_duct_surface + Q x R_internal, "
         "where R_internal is computed analytically per IEC 60287-2-1."),
        ("Heat sources",
         "Conductor losses (IEC 60287 Eq. 7.2), sheath losses with lambda1 "
         "(Eq. 7.3), dielectric losses (Eq. 7.4). All temperature-dependent "
         "via Picard iteration."),
        ("Boundary conditions",
         "Isothermal ground surface T = T_amb (GP 44). "
         "No-flux (Neumann) on all other boundaries (GP 45)."),
        ("Mesh",
         "Graded mesh: 10 mm resolution in the cable zone, "
         "coarser in far-field soil. Approx 87k nodes / 173k elements (5-cable)."),
        ("Mutual heating",
         "All cable heat sources present simultaneously in the FEA soil model. "
         "Thermal interaction captured by the PDE — "
         "inner cables always run hotter than outer cables."),
    ]
    note_rows = [[PH("Topic"), PH("Description")]]
    for topic, desc in notes:
        note_rows.append([PB(topic), P(desc)])
    story.append(KT(tbl(note_rows, [48*mm, W-48*mm])))

    # ── End note ──────────────────────────────────────────────────────────────
    story.append(Spacer(1, 6*mm))
    story.append(HRFlowable(width="100%", thickness=1, color=C_ACCENT, spaceAfter=2*mm))
    story.append(Paragraph(
        f"Report generated {now_str}  /  "
        "Results are for engineering guidance only. "
        "Verify against site conditions and applicable standards before use.",
        ParagraphStyle("sEnd", parent=BASE["Normal"], fontSize=7,
                       textColor=HexColor("#808080"),
                       fontName="Helvetica-Oblique", alignment=TA_CENTER)))

    # ── Build ─────────────────────────────────────────────────────────────────
    meta = {"filename": os.path.basename(pdf_path), "date": date_footer}
    doc.build(
        story,
        canvasmaker=lambda *a, **kw: _FooterCanvas(*a, report_meta=meta, **kw),
    )
    return pdf_path
