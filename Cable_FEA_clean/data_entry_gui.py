# -*- coding: utf-8 -*-
"""
data_entry_gui.py
FEA Cable Rating - Data Entry GUI with live layout diagram.
"""

import os, re, sys, math
from datetime import datetime
from typing import Optional, Tuple, List, Dict

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
    HAS_TK = True
except ImportError:
    HAS_TK = False

# ── Built-in cable type library ───────────────────────────────────────────────
BUILTIN_TYPES = {
    "132kV Cu 1200mm2 XLPE": {
        "cond_material":"copper","cond_od_mm":44.0,"cond_rdc20":2.884e-5,
        "cond_ys":0.039,"cond_yp":0.002,"cond_fill":0.93,
        "ins_od_mm":92.0,"ins_permittivity":2.5,"ins_loss_factor":0.001,
        "sh_od_mm":96.0,"sh_bonding":"solid","ov_od_mm":105.0,
        "duct_od_mm":140.0,"duct_wall_mm":10.3,
        "voltage_kv":132.0,"frequency_hz":50.0,
    },
    "132kV Al 630mm2 XLPE": {
        "cond_material":"aluminium","cond_od_mm":30.0,"cond_rdc20":4.69e-5,
        "cond_ys":0.039,"cond_yp":0.002,"cond_fill":0.93,
        "ins_od_mm":80.0,"ins_permittivity":2.5,"ins_loss_factor":0.001,
        "sh_od_mm":84.0,"sh_bonding":"solid","ov_od_mm":92.0,
        "duct_od_mm":125.0,"duct_wall_mm":9.0,
        "voltage_kv":132.0,"frequency_hz":50.0,
    },
    "66kV Cu 630mm2 XLPE": {
        "cond_material":"copper","cond_od_mm":30.0,"cond_rdc20":2.77e-5,
        "cond_ys":0.039,"cond_yp":0.002,"cond_fill":0.93,
        "ins_od_mm":68.0,"ins_permittivity":2.5,"ins_loss_factor":0.001,
        "sh_od_mm":72.0,"sh_bonding":"single_point","ov_od_mm":80.0,
        "duct_od_mm":110.0,"duct_wall_mm":8.0,
        "voltage_kv":66.0,"frequency_hz":50.0,
    },
    "33kV Cu 300mm2 XLPE": {
        "cond_material":"copper","cond_od_mm":21.0,"cond_rdc20":6.01e-5,
        "cond_ys":0.039,"cond_yp":0.002,"cond_fill":0.93,
        "ins_od_mm":50.0,"ins_permittivity":2.5,"ins_loss_factor":0.001,
        "sh_od_mm":53.0,"sh_bonding":"single_point","ov_od_mm":60.0,
        "duct_od_mm":90.0,"duct_wall_mm":7.0,
        "voltage_kv":33.0,"frequency_hz":50.0,
    },
    "11kV Cu 185mm2 XLPE": {
        "cond_material":"copper","cond_od_mm":16.0,"cond_rdc20":9.95e-5,
        "cond_ys":0.039,"cond_yp":0.002,"cond_fill":0.93,
        "ins_od_mm":38.0,"ins_permittivity":2.5,"ins_loss_factor":0.001,
        "sh_od_mm":41.0,"sh_bonding":"single_point","ov_od_mm":48.0,
        "duct_od_mm":75.0,"duct_wall_mm":6.0,
        "voltage_kv":11.0,"frequency_hz":50.0,
    },
}

INSTALL_DEFAULTS = {
    "ambient_c":20.0,"max_temp_c":90.0,
    "bank_width_m":1.0,"bank_height_m":0.5,"asphalt_mm":100.0,"trench_clearance_mm":50.0,
    "soil1_name":"Native soil","soil1_res":1.00,
    "soil2_name":"Engineered backfill","soil2_res":0.50,
    "soil3_name":"Asphalt","soil3_res":1.33,"n_soil_layers":2,
}

# Group colours for diagram
GROUP_COLOURS = ["#2196F3","#F44336","#4CAF50","#FF9800","#9C27B0",
                 "#00BCD4","#FF5722","#607D8B","#795548","#E91E63"]


# ── File I/O ──────────────────────────────────────────────────────────────────

def _load_from_pyfile(path):
    iv = dict(INSTALL_DEFAULTS)
    cables = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            src = f.read()
        def get(pat, default, cast=float):
            m = re.search(pat, src)
            return cast(m.group(1)) if m else default
        iv["ambient_c"]    = get(r"ambient_temp_C\s*=\s*([\d.e+-]+)", 20.0)
        iv["max_temp_c"]   = get(r"max_conductor_temp_C\s*=\s*([\d.e+-]+)", 90.0)
        iv["bank_width_m"] = get(r"duct_bank_width_m\s*=\s*([\d.e+-]+)", 1.0)
        iv["bank_height_m"]= get(r"duct_bank_height_m\s*=\s*([\d.e+-]+)", 0.5)
        iv["asphalt_mm"]   = get(r"asphalt_depth_m\s*=\s*([\d.e+-]+)", 0.1) * 1000
        iv["soil1_res"]    = get(r"soil_thermal_res\s*=\s*([\d.e+-]+)", 1.0)
        iv["soil2_res"]    = get(r"backfill_thermal_res\s*=\s*([\d.e+-]+)", 0.5)
        iv["soil3_res"]    = get(r"asphalt_thermal_res\s*=\s*([\d.e+-]+)", 1.33)
        spec_blocks = re.findall(r"CableSpec\((.*?)\)", src, re.DOTALL)
        for blk in spec_blocks:
            cd = dict(list(BUILTIN_TYPES.values())[0])
            for pat, key, cast in [
                (r"x_m\s*=\s*([-\d.e+]+)",     "x_m",      float),
                (r"depth_m\s*=\s*([\d.e+-]+)",  "depth_m",  float),
                (r'label\s*=\s*"([^"]+)"',      "label",    str),
                (r"current_A\s*=\s*([\d.e+]+)", "current_A",float),
            ]:
                m2 = re.search(pat, blk)
                if m2: cd[key] = cast(m2.group(1))
            cd.setdefault("group", "A")
            cables.append(cd)
    except Exception:
        pass
    if not cables:
        for i in range(3):
            c = dict(list(BUILTIN_TYPES.values())[0])
            c["label"] = f"Cable {i+1}"; c["x_m"] = i*0.3; c["depth_m"] = 1.0
            c["group"] = "A"
            cables.append(c)
    return iv, cables


def _save_pyfile(iv, cables, cable_types, path):
    n_layers = int(iv.get("n_soil_layers", 2))
    soil_res = iv.get("soil1_res", 1.0)
    back_res = iv.get("soil2_res", 0.5) if n_layers >= 2 else soil_res
    asph_res = iv.get("soil3_res", 1.33) if n_layers >= 3 else 1.33
    asph_m   = float(iv.get("asphalt_mm", 100)) / 1000
    lines = []
    for i, c in enumerate(cables):
        tname = c.get("type_name", list(cable_types.keys())[0])
        td = cable_types.get(tname, c)
        lines.append(
            "    CableSpec(\n"
            "        cable=CableParams(\n"
            "            conductor=ConductorParams(\n"
            f"                material={repr(str(td.get('cond_material','copper')))},\n"
            f"                outer_diam_m={float(td.get('cond_od_mm',44))/1000:.4f},\n"
            f"                Rdc20_ohm_per_m={float(td.get('cond_rdc20',2.884e-5)):.4e},\n"
            f"                ys={float(td.get('cond_ys',0.039)):.4f},yp={float(td.get('cond_yp',0.002)):.4f},\n"
            f"                fill_factor={float(td.get('cond_fill',0.93)):.3f}),\n"
            "            insulation=InsulationParams(\n"
            f"                outer_diam_m={float(td.get('ins_od_mm',92))/1000:.4f},\n"
            f"                relative_permittivity={float(td.get('ins_permittivity',2.5)):.2f},\n"
            f"                loss_factor={float(td.get('ins_loss_factor',0.001)):.4f}),\n"
            "            sheath=SheathParams(\n"
            f"                outer_diam_m={float(td.get('sh_od_mm',96))/1000:.4f},\n"
            f"                bonding={repr(str(td.get('sh_bonding','solid')))}),\n"
            f"            oversheath=OversheathParams(outer_diam_m={float(td.get('ov_od_mm',105))/1000:.4f}),\n"
            f"            voltage_kV={float(td.get('voltage_kv',132)):.1f},frequency_Hz={float(td.get('frequency_hz',50)):.1f}),\n"
            "        duct=DuctParams(\n"
            f"            outer_diam_m={float(td.get('duct_od_mm',140))/1000:.4f},\n"
            f"            wall_thickness_m={float(td.get('duct_wall_mm',10.3))/1000:.4f}),\n"
            f"        x_m={float(c.get('x_m',0)):.4f},depth_m={float(c.get('depth_m',1.0)):.4f},\n"
            f"        label={repr(str(c.get('label',f'Cable {i+1}')))},current_A={float(c.get('current_A',0)):.1f}),"
        )
    content = (
        "# -*- coding: utf-8 -*-\n"
        f'"""\n{os.path.basename(path)}\nFEA Cable Rating - {datetime.now().strftime("%d %B %Y %H:%M")}\n"""\n'
        "import sys,os\nsys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))\n"
        "from cable_rating_fea import (\n"
        "    CableParams,ConductorParams,InsulationParams,SheathParams,\n"
        "    OversheathParams,DuctParams,InstallationParams,\n"
        "    CableSpec,MultiCableRatingFEA,find_ampacity_multi,K_AIR)\n"
        "import numpy as np\n\n"
        "specs=[\n" + "\n".join(lines) + "\n]\n\n"
        "inst=InstallationParams(\n"
        f"    n_cables={len(cables)},depth_m={float(cables[0].get('depth_m',1.0)):.3f},\n"
        "    axial_spacing_m=0.300,\n"
        f"    duct_bank_width_m={float(iv.get('bank_width_m',1.0)):.3f},\n"
        f"    duct_bank_height_m={_auto_bank_height(cables, float(iv.get('trench_clearance_mm',50))/1000):.3f},  # auto: deepest bottom + clearance\n"
        f"    asphalt_depth_m={asph_m:.4f},ambient_temp_C={float(iv.get('ambient_c',20)):.1f},\n"
        f"    max_conductor_temp_C={float(iv.get('max_temp_c',90)):.1f},\n"
        f"    soil_thermal_res={soil_res:.3f},backfill_thermal_res={back_res:.3f},\n"
        f"    asphalt_thermal_res={asph_res:.3f},domain_half_width_m=20.0,domain_depth_m=20.0)\n\n"
        "if __name__=='__main__':\n"
        "    from run_with_report import run_analysis_multi\n"
        f"    run_analysis_multi(specs,inst,data_file=__file__,base_name={repr(os.path.splitext(os.path.basename(path))[0])})\n"
    )
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(content)


def _centre_depth(top_depth_m, duct_od_mm):
    """Convert top-of-duct (surface to top of cable) depth to centre depth for the FEA solver."""
    return float(top_depth_m) + float(duct_od_mm) / 2000.0


def _auto_bank_height(cables, clearance_m=0.050):
    """
    Duct bank height = (deepest cable top-of-duct + full duct OD + clearance_m)
    minus shallowest cable top-of-duct.
    Minimum 0.3 m.
    """
    if not cables:
        return 0.5
    max_bottom = max(
        float(c.get("depth_m", 1.0)) + float(c.get("duct_od_mm", 140)) / 1000.0
        for c in cables
    )
    min_top = min(
        float(c.get("depth_m", 1.0))
        for c in cables
    )
    height = max_bottom - min_top + clearance_m
    return max(0.3, round(height, 3))


def _build_specs_from_data(iv, cables):
    """
    Convert GUI data into CableSpec list + InstallationParams.
    GUI depths are top-of-duct (surface to top of cable); FEA needs centre depth.
    Duct bank height is auto-calculated to cover all cables + 0.05 m.
    """
    from cable_rating_fea import (CableParams, ConductorParams, InsulationParams,
                                   SheathParams, OversheathParams, DuctParams,
                                   InstallationParams, CableSpec)
    n_layers = int(iv.get("n_soil_layers", 2))

    # Auto-calculate duct bank height from cable geometry
    clearance_m = float(iv.get("trench_clearance_mm", 50.0)) / 1000.0
    bank_height = _auto_bank_height(cables, clearance_m=clearance_m)

    # Reference depth for InstallationParams = shallowest cable centre depth
    ref_centre = _centre_depth(
        cables[0].get("depth_m", 1.0),
        cables[0].get("duct_od_mm", 140)
    ) if cables else 1.0

    inst = InstallationParams(
        n_cables=len(cables),
        depth_m=ref_centre,
        axial_spacing_m=0.300,
        duct_bank_width_m=float(iv.get("bank_width_m", 1.0)),
        duct_bank_height_m=bank_height,
        asphalt_depth_m=float(iv.get("asphalt_mm", 100)) / 1000,
        ambient_temp_C=float(iv.get("ambient_c", 20.0)),
        max_conductor_temp_C=float(iv.get("max_temp_c", 90.0)),
        soil_thermal_res=float(iv.get("soil1_res", 1.0)),
        backfill_thermal_res=float(iv.get("soil2_res", 0.5)) if n_layers >= 2 else float(iv.get("soil1_res", 1.0)),
        asphalt_thermal_res=float(iv.get("soil3_res", 1.33)) if n_layers >= 3 else 1.33,
        domain_half_width_m=20.0, domain_depth_m=20.0,
    )
    specs = []
    for c in cables:
        cable = CableParams(
            conductor=ConductorParams(
                material=str(c.get("cond_material","copper")),
                outer_diam_m=float(c.get("cond_od_mm",44))/1000,
                Rdc20_ohm_per_m=float(c.get("cond_rdc20",2.884e-5)),
                ys=float(c.get("cond_ys",0.039)), yp=float(c.get("cond_yp",0.002)),
                fill_factor=float(c.get("cond_fill",0.93))),
            insulation=InsulationParams(
                outer_diam_m=float(c.get("ins_od_mm",92))/1000,
                relative_permittivity=float(c.get("ins_permittivity",2.5)),
                loss_factor=float(c.get("ins_loss_factor",0.001))),
            sheath=SheathParams(
                outer_diam_m=float(c.get("sh_od_mm",96))/1000,
                bonding=str(c.get("sh_bonding","solid"))),
            oversheath=OversheathParams(outer_diam_m=float(c.get("ov_od_mm",105))/1000),
            voltage_kV=float(c.get("voltage_kv",132)),
            frequency_Hz=float(c.get("frequency_hz",50)),
        )
        duct = DuctParams(
            outer_diam_m=float(c.get("duct_od_mm",140))/1000,
            wall_thickness_m=float(c.get("duct_wall_mm",10.3))/1000,
        )
        # depth in GUI = top of duct (surface to top of cable); FEA solver needs centre depth
        centre_depth = _centre_depth(c.get("depth_m", 1.0), c.get("duct_od_mm", 140))
        specs.append(CableSpec(
            cable=cable, duct=duct,
            x_m=float(c.get("x_m",0)),
            depth_m=centre_depth,
            label=str(c.get("label","")),
            current_A=float(c.get("current_A",0)),
        ))
    return specs, inst


# ══════════════════════════════════════════════════════════════════════════════
# Layout Diagram Canvas
# ══════════════════════════════════════════════════════════════════════════════

class LayoutDiagram:
    """
    Live cross-section diagram drawn on a tkinter Canvas.
    Shows cables as circles labelled with number and group,
    depth markers on the right, and offset dimension lines top and bottom.
    Cables at different depths get separate rows; offset lines shown per row.
    All x-offsets referenced from leftmost cable.
    """

    PAD   = 40    # pixels margin
    SCALE = 260   # pixels per metre (horizontal)
    VSCALE= 200   # pixels per metre (vertical) -- stretched to make depths readable
    CMIN  = 18    # min cable circle radius px
    CMAX  = 38    # max cable circle radius px
    DIM_H = 28    # height of dimension line zone above/below each row

    def __init__(self, parent):
        self.canvas = tk.Canvas(parent, bg="#1C2833", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._cables = []   # list of dicts

    def update(self, cables: list, cable_types: dict):
        """Redraw the diagram from the current cable list."""
        self.canvas.delete("all")
        enabled = [c for c in cables if c.get("enabled", True)]
        if not enabled:
            self._draw_empty()
            return
        self._cables = enabled
        self._draw_diagram(cable_types)

    def _draw_empty(self):
        W = self.canvas.winfo_width() or 500
        H = self.canvas.winfo_height() or 300
        self.canvas.create_text(W//2, H//2, text="No cables defined",
                                 fill="#5D6D7E", font=("Arial", 12))

    def _draw_diagram(self, cable_types: dict):
        W = self.canvas.winfo_width()  or 700
        H = self.canvas.winfo_height() or 380
        cables = self._cables

        # Collect x positions and depths
        try:
            xs_raw  = [float(c.get("x_m", 0)) for c in cables]
            depths  = [float(c.get("depth_m", 1.0)) for c in cables]  # top-of-duct
        except (ValueError, TypeError):
            self._draw_empty(); return

        x_min   = min(xs_raw)
        xs_lhs  = [x - x_min for x in xs_raw]   # offset from LHS
        x_span  = max(xs_lhs) if max(xs_lhs) > 0 else 0.3
        d_max   = max(depths)

        # Unique depth rows (sorted shallowest first for display)
        depth_rows = sorted(set(depths))
        n_rows = len(depth_rows)

        # Layout geometry
        avail_w = W - 2 * self.PAD
        avail_h = H - 2 * self.PAD - n_rows * self.DIM_H * 2

        # Scale: fit horizontally, fit vertically
        hscale  = avail_w / (x_span + 0.001)
        vscale  = avail_h / (d_max + 0.001) if d_max > 0 else 100
        hscale  = min(hscale, self.SCALE * 3)
        vscale  = min(vscale, self.VSCALE * 2)

        # Cable radius in pixels (proportional to duct OD)
        duct_ods = []
        for c in cables:
            tname = c.get("type_name","")
            td = cable_types.get(tname, c)
            duct_ods.append(float(td.get("duct_od_mm", 140)))
        od_max = max(duct_ods) if duct_ods else 140
        od_min = min(duct_ods) if duct_ods else 140

        def cable_r(od):
            if od_max == od_min: return (self.CMIN + self.CMAX) // 2
            return int(self.CMIN + (od - od_min) / (od_max - od_min + 1) * (self.CMAX - self.CMIN))

        # Ground line y
        ground_y = self.PAD + 20

        # Draw ground surface
        self.canvas.create_line(0, ground_y, W, ground_y,
                                 fill="#85C1E9", width=2, dash=(8,4))
        self.canvas.create_text(self.PAD, ground_y - 8,
                                 text="Ground surface", fill="#85C1E9",
                                 font=("Arial", 8), anchor="w")

        # Draw soil fill below ground
        self.canvas.create_rectangle(0, ground_y, W, H,
                                      fill="#212F3D", outline="")

        # Group colour map
        groups = sorted(set(str(c.get("group","A")) for c in cables))
        gcol = {g: GROUP_COLOURS[i % len(GROUP_COLOURS)]
                for i, g in enumerate(groups)}

        # Assign pixel positions per cable
        pxs = []  # (px, py, r, cable_dict)
        for i, c in enumerate(cables):
            px = self.PAD + int(xs_lhs[i] * hscale)
            # Position circle at duct centre: top-of-duct + half OD
            duct_od_m = duct_ods[i] / 1000.0
            centre_d  = depths[i] + duct_od_m / 2.0
            py = ground_y + int(centre_d * vscale)
            r  = cable_r(duct_ods[i])
            pxs.append((px, py, r, c))

        # ── Draw depth markers per depth row ────────────────────────────────
        drawn_depths = set()
        for (px, py, r, c) in pxs:
            d = float(c.get("depth_m", 1.0))  # top-of-duct depth (GUI value)
            if d not in drawn_depths:
                drawn_depths.add(d)
                # Dashed horizontal depth line at cable centre
                self.canvas.create_line(0, py, W, py,
                                         fill="#4A5568", width=1, dash=(4, 4))
                # Label shows top-of-duct depth (what the user entered)
                self.canvas.create_text(W - 4, py,
                                         text=f"{d:.2f} m (top)",
                                         fill="#A0AEC0", font=("Arial", 8),
                                         anchor="e")

        # ── Draw vertical depth marker arrows ───────────────────────────────
        dep_x = W - 60
        for d in depth_rows:
            py_d = ground_y + int(d * vscale)
            self.canvas.create_line(dep_x, ground_y, dep_x, py_d,
                                     fill="#5D6D7E", width=1, arrow=tk.LAST,
                                     arrowshape=(6,8,4))
            self.canvas.create_line(dep_x, ground_y, dep_x, py_d,
                                     fill="#5D6D7E", width=1, arrow=tk.FIRST,
                                     arrowshape=(6,8,4))

        # ── Draw offset dimension lines per depth row ────────────────────────
        for row_depth in depth_rows:
            row_cables = [(px, py, r, c) for (px, py, r, c) in pxs
                          if abs(float(c.get("depth_m",1.0)) - row_depth) < 0.001]
            if len(row_cables) < 2:
                continue
            row_cables_sorted = sorted(row_cables, key=lambda t: t[0])
            dim_y_top = min(t[1] - t[2] for t in row_cables_sorted) - self.DIM_H
            dim_y_bot = max(t[1] + t[2] for t in row_cables_sorted) + self.DIM_H
            tick_len  = 6

            # Draw spacing dimension line once only — below the cable row
            dim_y = dim_y_bot
            if dim_y >= ground_y + 5:
                for j in range(len(row_cables_sorted) - 1):
                    ax, _ay, _ar, _ac = row_cables_sorted[j]
                    bx, _by, _br, _bc = row_cables_sorted[j+1]
                    xa_lhs = float(_ac.get("x_m",0)) - x_min
                    xb_lhs = float(_bc.get("x_m",0)) - x_min
                    gap_m  = xb_lhs - xa_lhs
                    # dim line
                    self.canvas.create_line(ax, dim_y, bx, dim_y,
                                             fill="#F39C12", width=1)
                    # ticks
                    for tx in (ax, bx):
                        self.canvas.create_line(tx, dim_y - tick_len,
                                                 tx, dim_y + tick_len,
                                                 fill="#F39C12", width=1)
                    # label — placed below the line so it never overlaps cables above
                    mx = (ax + bx) // 2
                    self.canvas.create_text(mx, dim_y + tick_len + 2,
                                             text=f"{gap_m*1000:.0f}mm",
                                             fill="#F39C12",
                                             font=("Arial", 7), anchor="n")

        # ── Draw group shading bands ─────────────────────────────────────────
        for g in groups:
            g_cables = [(px, py, r, c) for (px, py, r, c) in pxs
                        if str(c.get("group","A")) == g]
            if len(g_cables) < 2: continue
            g_sorted = sorted(g_cables, key=lambda t: t[0])
            x1 = g_sorted[0][0]  - g_sorted[0][2]  - 6
            x2 = g_sorted[-1][0] + g_sorted[-1][2] + 6
            ys_all = [t[1] for t in g_cables]
            y1 = min(ys_all) - max(t[2] for t in g_cables) - 6
            y2 = max(ys_all) + max(t[2] for t in g_cables) + 6
            col = gcol[g]
            self.canvas.create_rectangle(x1, y1, x2, y2,
                                          outline=col, width=1,
                                          dash=(4,3), fill="")

        # ── Draw cables ──────────────────────────────────────────────────────
        for i, (px, py, r, c) in enumerate(pxs):
            g   = str(c.get("group","A"))
            col = gcol.get(g, "#2196F3")
            lbl = str(c.get("label",""))
            num = str(i + 1)

            # Outer circle (duct)
            self.canvas.create_oval(px-r, py-r, px+r, py+r,
                                     outline="#90A4AE", width=1, fill="#2C3E50")
            # Inner circle (cable body) ~60% of duct radius
            ri = max(4, int(r * 0.60))
            self.canvas.create_oval(px-ri, py-ri, px+ri, py+ri,
                                     outline=col, width=2, fill="#1A252F")
            # Group colour dot centre
            rd = max(3, int(r * 0.25))
            self.canvas.create_oval(px-rd, py-rd, px+rd, py+rd,
                                     fill=col, outline="")

            # Cable number inside circle
            self.canvas.create_text(px, py, text=num,
                                     fill="white", font=("Arial", 7, "bold"))

            # Label below circle: "C3\nGrp A"
            short_lbl = lbl.split()[0] if lbl else f"C{num}"
            tag_text  = f"{short_lbl}\nGrp {g}"
            self.canvas.create_text(px, py + r + 12, text=tag_text,
                                     fill=col, font=("Arial", 7),
                                     justify="center")

        # ── Legend ───────────────────────────────────────────────────────────
        lx, ly = self.PAD, H - 14
        for g in groups:
            col = gcol.get(g, "#888")
            self.canvas.create_rectangle(lx, ly-8, lx+12, ly,
                                          fill=col, outline="")
            self.canvas.create_text(lx+15, ly-4, text=f"Group {g}",
                                     fill=col, font=("Arial", 8), anchor="w")
            lx += 75


# ══════════════════════════════════════════════════════════════════════════════
# Main GUI
# ══════════════════════════════════════════════════════════════════════════════

class DataEntryGUI:
    MAX_CABLES = 20

    def __init__(self, initial_file=None, base_dir=None):
        if not HAS_TK:
            raise ImportError("tkinter required")
        self.base_dir    = base_dir or os.path.dirname(os.path.abspath(__file__))
        self.result_iv   = None
        self.result_specs= None
        self.result_path = None
        # Cable type library starts with all built-ins
        self.cable_types = dict(BUILTIN_TYPES)
        self.type_names  = list(self.cable_types.keys())
        self.iv, self.cable_data = (
            _load_from_pyfile(initial_file) if initial_file
            else (dict(INSTALL_DEFAULTS), [])
        )
        if not self.cable_data:
            for i in range(3):
                c = dict(list(BUILTIN_TYPES.values())[0])
                c["label"]=f"Cable {i+1}"; c["x_m"]=i*0.3
                c["depth_m"]=1.0; c["group"]="A"
                self.cable_data.append(c)
        self.root = tk.Tk()
        self.root.title("FEA Cable Rating  -  Data Entry")
        self.root.geometry("1100x780")
        self.root.resizable(True, True)
        self._apply_style()
        self._build()

    def _apply_style(self):
        s = ttk.Style(); s.theme_use("clam")
        s.configure("TNotebook.Tab", padding=[10,5], font=("Arial",10))
        s.configure("H.TLabel",  font=("Arial",10,"bold"), foreground="#2E4057")
        s.configure("I.TLabel",  font=("Arial",9),          foreground="#1F618D")
        s.configure("Run.TButton", font=("Arial",11,"bold"), padding=7)
        s.configure("Sm.TButton",  font=("Arial",9),          padding=3)

    def _build(self):
        # Top bar
        top = ttk.Frame(self.root, padding=(8,4)); top.pack(fill="x")
        ttk.Label(top, text="FEA Cable Rating  -  Data Entry",
                  style="H.TLabel").pack(side="left")
        ttk.Button(top, text="Load .py file",
                   command=self._load_file).pack(side="right", padx=3)

        # Paned window: left=notebook, right=diagram
        pane = tk.PanedWindow(self.root, orient=tk.HORIZONTAL,
                               sashwidth=5, bg="#BDC3C7")
        pane.pack(fill="both", expand=True, padx=6, pady=4)

        # Left: notebook
        left_frame = ttk.Frame(pane)
        pane.add(left_frame, minsize=560)

        self.nb = ttk.Notebook(left_frame)
        self.nb.pack(fill="both", expand=True)
        self._build_cables_tab()
        self._build_install_tab()
        self._build_soil_tab()
        self._build_types_tab()
        self._build_output_tab()

        # Right: live diagram
        right_frame = ttk.Frame(pane)
        pane.add(right_frame, minsize=320)
        ttk.Label(right_frame, text="Layout Preview",
                  style="H.TLabel").pack(anchor="w", padx=6, pady=(4,2))
        ttk.Label(right_frame,
                  text="Updates as you edit. Yellow = spacing. Teal = LHS offset. Dashed border = group.",
                  style="I.TLabel", wraplength=300,
                  justify="left").pack(anchor="w", padx=6)
        self.diagram = LayoutDiagram(right_frame)

        # Bottom bar
        bot = ttk.Frame(self.root, padding=(8,4)); bot.pack(fill="x", side="bottom")
        ttk.Button(bot, text="Cancel",       command=self._cancel).pack(side="right", padx=3)
        ttk.Button(bot, text="Save and RUN", command=self._save_and_run,
                   style="Run.TButton").pack(side="right", padx=3)
        ttk.Button(bot, text="Save only",    command=self._save_only).pack(side="right", padx=3)
        ttk.Button(bot, text="Refresh diagram", command=self._refresh_diagram,
                   style="Sm.TButton").pack(side="left", padx=3)
        self._status = tk.StringVar()
        ttk.Label(bot, textvariable=self._status,
                  style="I.TLabel").pack(side="left", padx=8)

        # Delayed first draw
        self.root.after(300, self._refresh_diagram)

    # ── Cables tab ────────────────────────────────────────────────────────────
    def _build_cables_tab(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="  Cables  ")

        # Controls row
        ctrl = ttk.Frame(f); ctrl.pack(fill="x", pady=(0,4))
        ttk.Label(ctrl, text="Cables:").pack(side="left")
        self._n_var = tk.StringVar(value=str(len(self.cable_data)))
        sb = ttk.Spinbox(ctrl, from_=1, to=self.MAX_CABLES, width=4,
                         textvariable=self._n_var, command=self._rebuild_rows)
        sb.pack(side="left", padx=4)
        sb.bind("<Return>", lambda e: self._rebuild_rows())

        ttk.Label(ctrl, text="  Quick layout:").pack(side="left", padx=(10,0))
        self._mode = tk.StringVar(value="equal")
        for val, txt in [("equal","Equal"),("groups","Groups"),("manual","Manual")]:
            ttk.Radiobutton(ctrl, text=txt, variable=self._mode,
                            value=val, command=self._on_mode).pack(side="left", padx=3)

        # Equal layout
        self._eq_fr = ttk.Frame(f); self._eq_fr.pack(fill="x", pady=2)
        for attr, lbl, default in [("_eq_sp","Spacing (mm):","300"),
                                    ("_eq_dep","Depth (m):","1.00")]:
            ttk.Label(self._eq_fr, text=lbl).pack(side="left")
            v = tk.StringVar(value=default); setattr(self, attr, v)
            ttk.Entry(self._eq_fr, textvariable=v, width=7).pack(side="left", padx=3)
        ttk.Button(self._eq_fr, text="Apply to all", style="Sm.TButton",
                   command=self._apply_equal).pack(side="left", padx=6)

        # Group layout
        self._grp_fr = ttk.Frame(f); self._grp_fr.pack(fill="x", pady=2)
        for attr, lbl, default, w in [
            ("_gs",  "Group sizes:", "3,3",  10),
            ("_gsp", "Spacing mm:",  "300",  10),
            ("_gd",  "Depth m:",     "1.0",  10),
            ("_gg",  "Gap mm:",      "600",  7),
        ]:
            ttk.Label(self._grp_fr, text=lbl).pack(side="left", padx=(4,0))
            v = tk.StringVar(value=default); setattr(self, attr, v)
            ttk.Entry(self._grp_fr, textvariable=v, width=w).pack(side="left", padx=2)
        ttk.Button(self._grp_fr, text="Apply groups", style="Sm.TButton",
                   command=self._apply_groups).pack(side="left", padx=6)

        # Column headers
        hdr = ttk.Frame(f); hdr.pack(fill="x")
        cols = [("#",2),("On",2),("Label",10),("Type",20),("Group",5),
                ("x offset (m)\nfrom LHS",9),("Depth top(m)",9),("Current A",8)]
        for i,(t,w) in enumerate(cols):
            ttk.Label(hdr, text=t, font=("Arial",8,"bold"), foreground="#2E4057",
                      width=w, justify="center").grid(row=0, column=i, padx=2)

        # Scrollable rows
        cf = ttk.Frame(f); cf.pack(fill="both", expand=True, pady=(2,0))
        self._cv = tk.Canvas(cf, highlightthickness=0)
        sb2 = ttk.Scrollbar(cf, orient="vertical", command=self._cv.yview)
        self._cv.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self._cv.pack(side="left", fill="both", expand=True)
        self._rf = ttk.Frame(self._cv)
        self._cw = self._cv.create_window((0,0), window=self._rf, anchor="nw")
        self._rf.bind("<Configure>",
            lambda e: self._cv.configure(scrollregion=self._cv.bbox("all")))
        self._cv.bind("<Configure>",
            lambda e: self._cv.itemconfig(self._cw, width=e.width))

        self._row_vars = []
        self._rebuild_rows()
        self._on_mode()

    def _rebuild_rows(self, *_):
        try: n = max(1, min(self.MAX_CABLES, int(self._n_var.get())))
        except ValueError: return
        while len(self.cable_data) < n:
            c = dict(list(BUILTIN_TYPES.values())[0])
            c["label"]=f"Cable {len(self.cable_data)+1}"
            c["x_m"]=0.0; c["depth_m"]=1.0; c["group"]="A"
            self.cable_data.append(c)
        for w in self._rf.winfo_children(): w.destroy()
        self._row_vars.clear()
        for i in range(n):
            cd = self.cable_data[i]
            rv = {
                "on":  tk.BooleanVar(value=cd.get("enabled", True)),
                "lbl": tk.StringVar(value=cd.get("label", f"Cable {i+1}")),
                "typ": tk.StringVar(value=cd.get("type_name", self.type_names[0])),
                "grp": tk.StringVar(value=str(cd.get("group","A")).upper()),
                "x":   tk.StringVar(value=f"{float(cd.get('x_m',0)):.4f}"),
                "dep": tk.StringVar(value=f"{float(cd.get('depth_m',1.0)):.4f}"),
                "cur": tk.StringVar(value=f"{float(cd.get('current_A',0)):.1f}"),
            }
            # Trace changes to auto-refresh diagram
            for key in ("x","dep","grp","on","lbl","typ"):
                rv[key].trace_add("write", lambda *a: self.root.after(200, self._refresh_diagram))

            bg = "#F5F5F5" if i%2==0 else "#FFFFFF"
            fr = tk.Frame(self._rf, bg=bg); fr.pack(fill="x", padx=2, pady=1)

            tk.Label(fr, text=str(i+1), width=2, bg=bg,
                     font=("Arial",9,"bold"), fg="#2E4057").grid(row=0,column=0,padx=2)
            tk.Checkbutton(fr, variable=rv["on"], bg=bg).grid(row=0,column=1)
            tk.Entry(fr, textvariable=rv["lbl"], width=10,
                     font=("Arial",9)).grid(row=0,column=2,padx=2)
            ttk.Combobox(fr, textvariable=rv["typ"], values=self.type_names,
                         width=20, state="readonly").grid(row=0,column=3,padx=2)
            # Group letter entry
            ge = tk.Entry(fr, textvariable=rv["grp"], width=4,
                          font=("Arial",9,"bold"), justify="center")
            ge.grid(row=0,column=4,padx=2)
            # x, depth, current
            for col, var, w in [(5,rv["x"],9),(6,rv["dep"],8),(7,rv["cur"],8)]:
                tk.Entry(fr, textvariable=var, width=w,
                         font=("Arial",9)).grid(row=0,column=col,padx=2)
            self._row_vars.append(rv)

    def _on_mode(self):
        m = self._mode.get()
        self._eq_fr.pack_forget(); self._grp_fr.pack_forget()
        if m == "equal":   self._eq_fr.pack(fill="x", pady=2)
        elif m == "groups": self._grp_fr.pack(fill="x", pady=2)

    def _apply_equal(self):
        try:
            sp = float(self._eq_sp.get())/1000
            dep= float(self._eq_dep.get())
        except ValueError:
            messagebox.showerror("Error","Enter valid spacing (mm) and depth (m)"); return
        n = len(self._row_vars)
        for i, rv in enumerate(self._row_vars):
            x = (i - (n-1)/2) * sp
            rv["x"].set(f"{x:.4f}"); rv["dep"].set(f"{dep:.4f}")
        self._refresh_diagram()

    def _apply_groups(self):
        try:
            sizes = [int(x.strip()) for x in self._gs.get().split(",")]
            sps   = [float(x.strip())/1000 for x in self._gsp.get().split(",")]
            deps  = [float(x.strip()) for x in self._gd.get().split(",")]
            gap   = float(self._gg.get())/1000
        except ValueError:
            messagebox.showerror("Error","Check comma-separated values"); return
        while len(sps)  < len(sizes): sps.append(sps[-1])
        while len(deps) < len(sizes): deps.append(deps[-1])
        import string
        group_letters = list(string.ascii_uppercase)
        pos=[]; grp_assigns=[]
        x=0.0
        for gi,(sz,sp) in enumerate(zip(sizes,sps)):
            for j in range(sz):
                pos.append((x, deps[gi])); grp_assigns.append(group_letters[gi % 26])
                if j < sz-1: x += sp
            x += gap
        if pos:
            mid=(pos[0][0]+pos[-1][0])/2
            pos=[(p[0]-mid,p[1]) for p in pos]
        for i,rv in enumerate(self._row_vars):
            if i < len(pos):
                rv["x"].set(f"{pos[i][0]:.4f}"); rv["dep"].set(f"{pos[i][1]:.4f}")
                rv["grp"].set(grp_assigns[i])
        self._refresh_diagram()

    # ── Install tab ───────────────────────────────────────────────────────────
    def _build_install_tab(self):
        f = ttk.Frame(self.nb, padding=10); self.nb.add(f, text="  Installation  ")
        self._iv_vars = {}
        def row(p,lbl,key,r,tip=""):
            ttk.Label(p,text=lbl).grid(row=r,column=0,sticky="w",pady=3)
            v=tk.StringVar(value=str(self.iv.get(key,INSTALL_DEFAULTS.get(key,""))))
            self._iv_vars[key]=v
            ttk.Entry(p,textvariable=v,width=12).grid(row=r,column=1,padx=6,sticky="w")
            if tip: ttk.Label(p,text=tip,foreground="#888",font=("Arial",8)).grid(row=r,column=2,sticky="w")
        lf1=ttk.LabelFrame(f,text="Operating conditions",padding=8); lf1.pack(fill="x",pady=4)
        row(lf1,"Ambient temperature (degC)","ambient_c",0,"Max ground surface temperature")
        row(lf1,"Max conductor temperature (degC)","max_temp_c",1,"90 degC for XLPE")
        lf2=ttk.LabelFrame(f,text="Duct bank",padding=8); lf2.pack(fill="x",pady=4)
        row(lf2,"Duct bank width (m)","bank_width_m",0)
        # Duct bank height is auto-calculated - show as info label
        ttk.Label(lf2,text="Duct bank height (m):").grid(row=1,column=0,sticky="w",pady=3)
        self._bank_h_label = ttk.Label(lf2,text="Auto (calculated)",foreground="#1F618D",
                                        font=("Arial",9,"italic"))
        self._bank_h_label.grid(row=1,column=1,padx=6,sticky="w")
        ttk.Label(lf2,text="= deepest cable bottom + 0.05 m",foreground="#888",
                  font=("Arial",8)).grid(row=1,column=2,sticky="w")
        row(lf2,"Asphalt depth (mm)","asphalt_mm",2,"0 = no asphalt")
        row(lf2,"Trench clearance below lowest duct (mm)","trench_clearance_mm",3,
            "Minimum gap from base of lowest duct to trench bottom. Default 50 mm.")
        ttk.Label(f,text="Cable positions and depths are set in the Cables tab.",
                  style="I.TLabel").pack(anchor="w",pady=6)

    # ── Soil tab ──────────────────────────────────────────────────────────────
    def _build_soil_tab(self):
        f=ttk.Frame(self.nb,padding=10); self.nb.add(f,text="  Soil Layers  ")
        ttk.Label(f,text="Up to 3 layers. Layer 1=native soil. Layer 2=backfill. Layer 3=surface.",
                  style="I.TLabel",justify="left").pack(anchor="w",pady=(0,6))
        self._soil_vars={}
        def row(p,lbl,key,r,tip=""):
            ttk.Label(p,text=lbl).grid(row=r,column=0,sticky="w",pady=3)
            v=tk.StringVar(value=str(self.iv.get(key,INSTALL_DEFAULTS.get(key,""))))
            self._soil_vars[key]=v
            ttk.Entry(p,textvariable=v,width=18).grid(row=r,column=1,padx=6,sticky="w")
            if tip: ttk.Label(p,text=tip,foreground="#888",font=("Arial",8)).grid(row=r,column=2,sticky="w")
        lf0=ttk.LabelFrame(f,text="Number of layers",padding=8); lf0.pack(fill="x",pady=4)
        ttk.Label(lf0,text="Layers (1-3):").grid(row=0,column=0,sticky="w")
        v0=tk.StringVar(value=str(self.iv.get("n_soil_layers",2))); self._soil_vars["n_soil_layers"]=v0
        ttk.Combobox(lf0,textvariable=v0,values=["1","2","3"],width=5,
                     state="readonly").grid(row=0,column=1,padx=6)
        for title,sfx in [("Layer 1 - Native soil","1"),
                           ("Layer 2 - Backfill (optional)","2"),
                           ("Layer 3 - Surface material (optional)","3")]:
            lf=ttk.LabelFrame(f,text=title,padding=8); lf.pack(fill="x",pady=4)
            row(lf,"Name",f"soil{sfx}_name",0)
            row(lf,"Thermal resistivity K.m/W",f"soil{sfx}_res",1,"0.5 wet  1.0 typical  2.5 dry")

    # ── Cable types tab ───────────────────────────────────────────────────────
    def _build_types_tab(self):
        f=ttk.Frame(self.nb,padding=10); self.nb.add(f,text="  Cable Types  ")
        ttk.Label(f,text="Built-in types are pre-loaded. Add custom types as needed. "
                  "Each cable row references one type.",
                  style="I.TLabel",wraplength=480).pack(anchor="w",pady=(0,6))
        ctrl=ttk.Frame(f); ctrl.pack(fill="x",pady=4)
        ttk.Label(ctrl,text="Type:").pack(side="left")
        self._tsel=tk.StringVar(value=self.type_names[0])
        self._tcb=ttk.Combobox(ctrl,textvariable=self._tsel,values=self.type_names,
                                width=35,state="readonly")
        self._tcb.pack(side="left",padx=4)
        self._tcb.bind("<<ComboboxSelected>>",self._load_type)
        for txt,cmd in [("New type",self._new_type),("Save type",self._save_type),
                        ("Delete type",self._del_type)]:
            ttk.Button(ctrl,text=txt,style="Sm.TButton",command=cmd).pack(side="left",padx=3)
        nf=ttk.Frame(f); nf.pack(fill="x",pady=4)
        ttk.Label(nf,text="Type name:").pack(side="left")
        self._tname=tk.StringVar(value=self.type_names[0])
        ttk.Entry(nf,textvariable=self._tname,width=45).pack(side="left",padx=4)
        ff=ttk.Frame(f); ff.pack(fill="both",expand=True)
        self._tvars={}
        fields=[
            ("Conductor material","cond_material",0,0,["copper","aluminium"]),
            ("Conductor OD (mm)", "cond_od_mm",   1,0,None),
            ("Rdc20 (ohm/m)",     "cond_rdc20",   2,0,None),
            ("ys skin factor",    "cond_ys",       3,0,None),
            ("yp proximity",      "cond_yp",       4,0,None),
            ("Insulation OD (mm)","ins_od_mm",     5,0,None),
            ("Permittivity",      "ins_permittivity",6,0,None),
            ("Loss factor",       "ins_loss_factor", 7,0,None),
            ("Sheath OD (mm)",    "sh_od_mm",      8,0,None),
            ("Bonding",           "sh_bonding",    9,0,["solid","single_point"]),
            ("Oversheath OD (mm)","ov_od_mm",     10,0,None),
            ("Voltage (kV)",      "voltage_kv",    0,4,None),
            ("Frequency (Hz)",    "frequency_hz",  1,4,None),
            ("Duct OD (mm)",      "duct_od_mm",    2,4,None),
            ("Duct wall (mm)",    "duct_wall_mm",  3,4,None),
        ]
        for lbl,key,r,c,choices in fields:
            ttk.Label(ff,text=lbl).grid(row=r,column=c,sticky="w",
                                         padx=(12 if c else 0,3),pady=2)
            v=tk.StringVar(); self._tvars[key]=v
            if choices:
                ttk.Combobox(ff,textvariable=v,values=choices,width=14,
                             state="readonly").grid(row=r,column=c+1,padx=3,sticky="w")
            else:
                ttk.Entry(ff,textvariable=v,width=14).grid(row=r,column=c+1,padx=3,sticky="w")
        self._load_type()

    def _load_type(self,event=None):
        name=self._tsel.get(); td=self.cable_types.get(name,dict(list(BUILTIN_TYPES.values())[0]))
        self._tname.set(name)
        for k,v in self._tvars.items(): v.set(str(td.get(k,"")))

    def _save_type(self):
        old=self._tsel.get(); new=self._tname.get().strip()
        if not new: messagebox.showerror("Error","Type name cannot be empty"); return
        td={}
        for k,v in self._tvars.items():
            try: td[k]=float(v.get())
            except: td[k]=v.get()
        if old in self.cable_types: del self.cable_types[old]
        self.cable_types[new]=td; self.type_names=list(self.cable_types.keys())
        self._tcb["values"]=self.type_names; self._tsel.set(new)
        self._refresh_type_combos(); self._status.set(f"Type '{new}' saved.")

    def _new_type(self):
        name=f"Custom Type {len(self.cable_types)+1}"
        self.cable_types[name]=dict(list(BUILTIN_TYPES.values())[0])
        self.type_names=list(self.cable_types.keys())
        self._tcb["values"]=self.type_names; self._tsel.set(name); self._load_type()
        self._refresh_type_combos()

    def _del_type(self):
        if len(self.cable_types)<=1:
            messagebox.showinfo("Info","Cannot delete the last type"); return
        name=self._tsel.get()
        if name in BUILTIN_TYPES:
            if not messagebox.askyesno("Confirm",f"Delete built-in type '{name}'?"): return
        del self.cable_types[name]
        self.type_names=list(self.cable_types.keys())
        self._tcb["values"]=self.type_names; self._tsel.set(self.type_names[0]); self._load_type()
        self._refresh_type_combos()

    def _refresh_type_combos(self):
        for row_vars in self._row_vars:
            pass  # combobox values update on next rebuild

    # ── Output tab ────────────────────────────────────────────────────────────
    def _build_output_tab(self):
        f=ttk.Frame(self.nb,padding=10); self.nb.add(f,text="  Output  ")
        lf=ttk.LabelFrame(f,text="Output filename",padding=8)
        lf.pack(fill="x",pady=4); lf.columnconfigure(1,weight=1)
        ttk.Label(lf,text="Save path:").grid(row=0,column=0,sticky="w",pady=4)
        self._fname=tk.StringVar()
        ttk.Entry(lf,textvariable=self._fname,width=55).grid(row=0,column=1,sticky="ew",padx=4)
        ttk.Button(lf,text="Browse",command=self._browse).grid(row=0,column=2,padx=3)
        lf2=ttk.LabelFrame(f,text="Suggested filenames",padding=8); lf2.pack(fill="x",pady=4)
        self._slist=tk.Listbox(lf2,height=6,font=("Courier New",9))
        self._slist.pack(fill="x")
        self._slist.bind("<<ListboxSelect>>",self._use_sugg)
        ttk.Button(lf2,text="Refresh",style="Sm.TButton",
                   command=self._refresh_suggestions).pack(anchor="w",pady=4)
        self._refresh_suggestions()

    def _refresh_suggestions(self):
        cd=self._collect_cables(); iv=self._collect_iv()
        n=len(cd)
        kv=int(float(cd[0].get("voltage_kv",132))) if cd else 132
        deps=sorted(set(float(c.get("depth_m",1.0)) for c in cd))
        dep_str="_".join(f"{d:.1f}m" for d in deps[:3])
        soil=float(iv.get("soil1_res",1.0))
        bond="SP" if any(str(c.get("sh_bonding",""))=="single_point" for c in cd) else "SB"
        groups=sorted(set(str(c.get("group","A")) for c in cd))
        grp_str="".join(groups)
        suggestions=[
            f"{kv}kV_{n}cables_{dep_str}_{bond}",
            f"{kv}kV_{n}cables_grp{grp_str}_soil{soil:.1f}",
            f"study_{n}cables_{kv}kV_{bond}",
            f"cable_fea_{n}cables_{kv}kV",
            f"run_{n}cables",
        ]
        self._slist.delete(0,"end")
        for s in suggestions: self._slist.insert("end",s)
        if not self._fname.get() and suggestions:
            self._fname.set(os.path.join(self.base_dir,suggestions[0]+".py"))

    def _use_sugg(self,event):
        sel=self._slist.curselection()
        if sel: self._fname.set(os.path.join(self.base_dir,self._slist.get(sel[0])+".py"))

    def _browse(self):
        p=filedialog.asksaveasfilename(initialdir=self.base_dir,
                                        defaultextension=".py",
                                        filetypes=[("Python","*.py")])
        if p: self._fname.set(p)

    # ── Live diagram refresh ──────────────────────────────────────────────────
    def _refresh_diagram(self, *_):
        try:
            cables = self._collect_cables()
            self.diagram.update(cables, self.cable_types)
        except Exception:
            pass

    # ── Data collection ───────────────────────────────────────────────────────
    def _collect_cables(self):
        result=[]
        for i,rv in enumerate(self._row_vars):
            if not rv["on"].get(): continue
            tname=rv["typ"].get(); td=self.cable_types.get(tname,dict(list(BUILTIN_TYPES.values())[0]))
            c=dict(td); c["label"]=rv["lbl"].get(); c["type_name"]=tname
            c["group"]=rv["grp"].get().upper() or "A"
            try: c["x_m"]=float(rv["x"].get())
            except: c["x_m"]=0.0
            try: c["depth_m"]=float(rv["dep"].get())
            except: c["depth_m"]=1.0
            try: c["current_A"]=float(rv["cur"].get())
            except: c["current_A"]=0.0
            result.append(c)
        return result

    def _collect_iv(self):
        iv={}
        for k,v in {**self._iv_vars,**self._soil_vars}.items():
            raw=v.get()
            try: iv[k]=float(raw) if k not in ("soil1_name","soil2_name","soil3_name") else raw
            except: iv[k]=raw
        return iv

    def _get_path(self):
        p=self._fname.get().strip()
        if not p: self._refresh_suggestions(); p=self._fname.get().strip()
        if not p.endswith(".py"): p+=".py"
        return p

    # ── Validation ────────────────────────────────────────────────────────────
    def _validate(self):
        cables=self._collect_cables()
        if not cables: messagebox.showerror("Error","No cables enabled."); return False
        for i,c in enumerate(cables):
            try:
                assert float(c["cond_od_mm"])>0
                assert float(c["ins_od_mm"])>float(c["cond_od_mm"])
                assert float(c["sh_od_mm"])>float(c["ins_od_mm"])
                assert float(c["ov_od_mm"])>float(c["sh_od_mm"])
                assert float(c["duct_od_mm"])>float(c["ov_od_mm"])
            except AssertionError:
                messagebox.showerror("Validation",
                    f"Cable {i+1}: layer ODs must increase outward.\n"
                    "Conductor < Insulation < Sheath < Oversheath < Duct")
                return False
        return True

    # ── File load ─────────────────────────────────────────────────────────────
    def _load_file(self):
        p=filedialog.askopenfilename(initialdir=self.base_dir,
                                      filetypes=[("Python","*.py")])
        if not p: return
        iv,cable_data=_load_from_pyfile(p)
        self.iv=iv; self.cable_data=cable_data
        for k,v in self._iv_vars.items(): v.set(str(iv.get(k,INSTALL_DEFAULTS.get(k,""))))
        for k,v in self._soil_vars.items(): v.set(str(iv.get(k,INSTALL_DEFAULTS.get(k,""))))
        self._n_var.set(str(len(cable_data)))
        self._rebuild_rows(); self._refresh_suggestions(); self._refresh_diagram()

    # ── Save / Run ────────────────────────────────────────────────────────────
    def _save_only(self):
        if not self._validate(): return
        cables=self._collect_cables(); iv=self._collect_iv()
        self._refresh_suggestions()   # ensure filename matches current data
        path=self._get_path()
        _save_pyfile(iv,cables,self.cable_types,path)
        self.result_iv=iv; self.result_specs=cables; self.result_path=path
        messagebox.showinfo("Saved",f"Saved:\n{path}\n\nRun:\n  python \"{os.path.basename(path)}\"")

    def _save_and_run(self):
        if not self._validate(): return
        cables = self._collect_cables()
        iv     = self._collect_iv()
        # Refresh suggestions from current data so filename matches what was entered
        self._refresh_suggestions()
        path   = self._get_path()
        _save_pyfile(iv, cables, self.cable_types, path)
        self.result_iv    = iv
        self.result_specs = cables
        self.result_path  = path
        # Keep GUI window open; run analysis in a background thread
        import threading
        self._status.set("Running FEA... (see CMD window for progress)")
        base_dir = self.base_dir
        def _run():
            try:
                from data_entry_gui import _build_specs_from_data
                specs, inst = _build_specs_from_data(iv, cables)
                import sys, os as _os
                sys.path.insert(0, base_dir)
                from run_with_report import run_analysis_multi
                run_analysis_multi(specs, inst, data_file=path,
                    base_name=_os.path.splitext(_os.path.basename(path))[0])
                self.root.after(0, lambda: self._status.set(
                    "Done - PDF and PNG saved and opened. Ready for next run."))
            except Exception as exc:
                msg = str(exc)
                self.root.after(0, lambda: self._status.set("Error: " + msg))
        threading.Thread(target=_run, daemon=True).start()

    def _cancel(self):
        self.result_iv=self.result_specs=self.result_path=None
        self.root.destroy()

    def run(self):
        self.root.mainloop()
        return self.result_iv, self.result_specs, self.result_path


# ── Public entry point ────────────────────────────────────────────────────────

def launch_gui(initial_file=None, base_dir=None):
    if not HAS_TK: raise ImportError("tkinter not available")
    gui = DataEntryGUI(initial_file=initial_file, base_dir=base_dir)
    return gui.run()   # returns (iv_dict, cable_list, saved_path)
