"""
layout_image.py
===============
Publication-quality cable trench cross-section for the PDF report.

Changes from previous version:
  - No LHS offset arrows/lines (removed completely)
  - Depth labels on RHS are drawn at the exact y-position of the cable bottom
  - Cables labelled by number (C1, C2...) not by group letter
  - All text doubled in size vs previous version
  - Spacing dimension lines kept (between adjacent cables per depth row)
  - Trench walls and base clearly shown
  - Soil layer TR values labelled
"""

import os
from typing import List, Optional

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches
    from matplotlib.patches import Circle, Rectangle, FancyBboxPatch
    import numpy as np
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

# ── Colours ───────────────────────────────────────────────────────────────────
SOIL_COLS    = ["#4A3728", "#5D4037", "#795548"]
ASPH_COL     = "#37474F"
WALL_COL     = "#546E7A"
DIM_COL      = "#F39C12"    # yellow spacing dims
DEPTH_COL    = "#85C1E9"    # blue depth markers
GROUP_COLS   = [
    "#2196F3","#F44336","#4CAF50","#FF9800","#9C27B0",
    "#00BCD4","#FF5722","#607D8B","#795548","#E91E63",
]

# Base font size — all text in this module uses FS or FS_SM
FS    = 14    # doubled from previous 7
FS_SM = 12    # doubled from previous 6


def draw_layout_image(
    specs: list,
    inst,
    soil_info: dict,
    output_path: str,
    dpi: int = 150,
    trench_clearance_m: float = 0.050,
) -> str:
    """
    Draw the trench cross-section and save to output_path.

    specs               : list of CableSpec objects (depth_m = FEA centre depth)
    inst                : InstallationParams
    soil_info           : {"layers": [{"name":..,"res":..,"depth":..}, ...]}
    trench_clearance_m  : clearance below lowest duct bottom to trench base (default 50 mm)
    """
    if not HAS_MPL:
        return None

    # ── Cable geometry (convert FEA centre depth -> bottom of duct) ───────────
    cables = []
    for i, s in enumerate(specs):
        r = s.duct.outer_diam_m / 2.0
        cables.append({
            "x_m":      s.x_m,
            "centre_m": s.depth_m,
            "bottom_m": s.depth_m + r,          # bottom of duct (depth increases down)
            "top_m":    s.depth_m - r,           # top of duct
            "duct_r":   r,
            "num":      i + 1,
            "label":    s.label or f"Cable {i+1}",
        })

    # ── Unique colour per cable number ────────────────────────────────────────
    ccol = {c["num"]: GROUP_COLS[(c["num"]-1) % len(GROUP_COLS)] for c in cables}

    xs_m       = [c["x_m"]    for c in cables]
    x_min, x_max = min(xs_m), max(xs_m)
    max_r      = max(c["duct_r"] for c in cables)

    # Trench depth = max(deepest cable bottom + clearance, inst.duct_bank_height_m)
    deepest_bottom = max(c["bottom_m"] for c in cables)
    trench_depth   = max(deepest_bottom + trench_clearance_m,
                         inst.duct_bank_height_m)

    # ── Figure extents in metres ──────────────────────────────────────────────
    trench_margin = max(0.20, max_r * 2.0)
    trench_left   = x_min - trench_margin
    trench_right  = x_max + trench_margin
    trench_width  = trench_right - trench_left

    fig_top_m    = 0.30          # space above ground for labels
    ann_right_m  = 1.20          # right margin for depth annotations
    ann_left_m   = 1.40          # left margin for soil TR labels
    fig_left_m   = trench_left  - ann_left_m
    fig_right_m  = trench_right + ann_right_m
    fig_bot_m    = trench_depth + 0.30

    # ── Figure size ───────────────────────────────────────────────────────────
    fig_w_m  = fig_right_m - fig_left_m
    fig_h_m  = fig_top_m   + fig_bot_m
    # Scale so figure is reasonable on screen; min 10 inches wide
    px_per_m = max(400.0, 3000.0 / max(fig_w_m, 1.0))
    fig_w_in = min(18.0, max(10.0, fig_w_m * px_per_m / 100.0))
    fig_h_in = min(12.0, max( 6.0, fig_h_m * px_per_m / 100.0))

    fig, ax = plt.subplots(figsize=(fig_w_in, fig_h_in), facecolor="#1C2833")
    ax.set_facecolor("#1C2833")
    ax.set_xlim(fig_left_m,  fig_right_m)
    ax.set_ylim(fig_bot_m,  -fig_top_m)   # y=0 at top; depth increases downward
    ax.set_aspect("equal")
    ax.axis("off")

    # ── Soil layers ───────────────────────────────────────────────────────────
    layers = soil_info.get("layers", [])
    if not layers:
        layers = [{"name": "Native soil", "res": inst.soil_thermal_res, "depth": 20}]

    # Compute layer top/bottom boundaries
    layer_boundaries = []
    if len(layers) >= 2:
        bank_bot = max(c["centre_m"] for c in cables) + max_r + 0.05
        layer_boundaries.append(bank_bot)
    if len(layers) >= 3 and inst.asphalt_depth_m > 0.005:
        layer_boundaries.insert(0, inst.asphalt_depth_m)

    for li, layer in enumerate(layers):
        top_y = layer_boundaries[li - 1] if li > 0 else 0.0
        bot_y = layer_boundaries[li]     if li < len(layer_boundaries) else fig_bot_m
        scol  = SOIL_COLS[li % len(SOIL_COLS)]
        ax.add_patch(Rectangle((fig_left_m, top_y),
                                fig_right_m - fig_left_m, bot_y - top_y,
                                fc=scol, ec="none", alpha=0.70, zorder=1))
        # TR label on left
        mid_y = (top_y + bot_y) / 2
        # Place soil label at mid-depth of this layer, to the LEFT outside the trench
        label_x = fig_left_m + 0.08   # clearly outside trench in left annotation zone
        ax.text(label_x, mid_y,
                f"{layer['name']}\nTR = {layer['res']:.2f} K·m/W",
                color="white", fontsize=FS, va="center", ha="left",
                zorder=6,
                bbox=dict(fc=scol, ec="none", alpha=0.60,
                          boxstyle="round,pad=0.3"))
        # Dashed boundary
        if li < len(layer_boundaries):
            ax.axhline(layer_boundaries[li],
                       color="#90A4AE", lw=1.0, ls="--", alpha=0.5, zorder=3)

    # ── Ground surface ────────────────────────────────────────────────────────
    ax.add_patch(Rectangle((fig_left_m, -fig_top_m),
                             fig_right_m - fig_left_m, fig_top_m,
                             fc="#263238", ec="none", zorder=2))
    ax.axhline(0, color="#85C1E9", lw=2.0, ls="--", alpha=0.85, zorder=4)
    ax.text(trench_left, -0.10,
            "Ground surface",
            color="#85C1E9", fontsize=FS, va="bottom", ha="left", zorder=6)

    # ── Asphalt layer ─────────────────────────────────────────────────────────
    if inst.asphalt_depth_m > 0.005:
        ax.add_patch(Rectangle(
            (trench_left - 0.40, 0),
            trench_width + 0.80, inst.asphalt_depth_m,
            fc=ASPH_COL, ec="#78909C", lw=1.0, alpha=0.90, zorder=3))
        ax.text(trench_left + trench_width / 2,
                inst.asphalt_depth_m / 2,
                f"Asphalt  {inst.asphalt_depth_m*1000:.0f} mm\n"
                f"TR = {inst.asphalt_thermal_res:.2f} K·m/W",
                color="white", fontsize=FS, ha="center", va="center", zorder=6)

    # ── Backfill inside trench ────────────────────────────────────────────────
    asph_top = inst.asphalt_depth_m if inst.asphalt_depth_m > 0.005 else 0.0
    ax.add_patch(Rectangle(
        (trench_left, asph_top), trench_width, trench_depth - asph_top,
        fc=SOIL_COLS[1], ec="none", alpha=0.50, zorder=3))
    ax.text(trench_left + trench_width / 2,
            (asph_top + trench_depth) / 2,
            f"Backfill\nTR = {inst.backfill_thermal_res:.2f} K·m/W",
            color="white", fontsize=FS, ha="center", va="center",
            alpha=0.70, zorder=5)

    # ── Trench walls and base ─────────────────────────────────────────────────
    wt = 0.040   # wall thickness in metres
    # Left wall
    ax.add_patch(Rectangle((trench_left - wt, asph_top),
                             wt, trench_depth - asph_top,
                             fc=WALL_COL, ec="#90A4AE", lw=1.0, zorder=4))
    # Right wall
    ax.add_patch(Rectangle((trench_right, asph_top),
                             wt, trench_depth - asph_top,
                             fc=WALL_COL, ec="#90A4AE", lw=1.0, zorder=4))
    # Base
    ax.add_patch(Rectangle((trench_left - wt, trench_depth),
                             trench_width + 2 * wt, wt,
                             fc=WALL_COL, ec="#90A4AE", lw=1.0, zorder=4))

    # ── Spacing dimension lines (between adjacent cables per depth row) ────────
    by_depth: dict = {}
    for c in cables:
        key = round(c["bottom_m"], 3)
        by_depth.setdefault(key, [])
        by_depth[key].append(c)

    for bottom_d, row in by_depth.items():
        row_sorted = sorted(row, key=lambda c: c["x_m"])
        if len(row_sorted) < 2:
            continue
        row_max_r = max(c["duct_r"] for c in row_sorted)
        dim_y = bottom_d + row_max_r * 0.60 + 0.12   # just below bottom of ducts

        for j in range(len(row_sorted) - 1):
            ca, cb = row_sorted[j], row_sorted[j + 1]
            gap_m  = cb["x_m"] - ca["x_m"]
            mx     = (ca["x_m"] + cb["x_m"]) / 2
            # Dimension line
            ax.annotate("",
                xy=(cb["x_m"], dim_y), xytext=(ca["x_m"], dim_y),
                arrowprops=dict(arrowstyle="<->", color=DIM_COL,
                                lw=1.2, mutation_scale=12))
            ax.text(mx, dim_y + 0.04,
                    f"{gap_m*1000:.0f} mm",
                    color=DIM_COL, fontsize=FS, ha="center", va="top", zorder=10)
            # End ticks
            for tx in (ca["x_m"], cb["x_m"]):
                ax.plot([tx, tx], [dim_y - 0.04, dim_y + 0.04],
                        color=DIM_COL, lw=1.2, zorder=10)

    # ── Depth annotations on the right (aligned to cable CENTRE depth) ─────────
    ann_x  = trench_right + wt + 0.10
    text_x = ann_x + 0.08

    drawn_depths = set()
    for c in cables:
        bd     = c["bottom_m"]
        cy     = c["centre_m"]   # draw label AT cable centre level
        bd_key = round(bd, 4)
        # Horizontal reference line from trench wall to annotation column AT CENTRE
        ax.plot([trench_right + wt, ann_x + 0.04], [cy, cy],
                color=DEPTH_COL, lw=1.0, ls=":", alpha=0.7, zorder=10)
        # Arrow and label (only once per unique depth)
        if bd_key not in drawn_depths:
            drawn_depths.add(bd_key)
            # Arrow from ground surface to cable centre
            ax.annotate("",
                xy=(ann_x, cy), xytext=(ann_x, 0),
                arrowprops=dict(arrowstyle="<->", color=DEPTH_COL,
                                lw=1.2, mutation_scale=12))
            # Label AT cable centre y-position
            ax.text(text_x, cy,
                    f"{bd:.3f} m",
                    color=DEPTH_COL, fontsize=FS, va="center", ha="left",
                    zorder=10)

    # ── Trench depth annotation — LHS of trench ──────────────────────────────
    ann_x2 = trench_left - wt - 0.55
    ax.annotate("",
        xy=(ann_x2, trench_depth), xytext=(ann_x2, 0),
        arrowprops=dict(arrowstyle="<->", color="#CE93D8",
                        lw=1.2, mutation_scale=12))
    ax.text(ann_x2 - 0.06, trench_depth / 2,
            f"Trench\n{trench_depth:.3f} m",
            color="#CE93D8", fontsize=FS, va="center", ha="right", zorder=10)

    # ── Draw cables (labelled by number only, no number inside) ───────────────
    for c in cables:
        cx  = c["x_m"]
        cy  = c["centre_m"]
        dr  = c["duct_r"]
        col = ccol[c["num"]]

        # Duct
        ax.add_patch(Circle((cx, cy), dr,
                             fc="#2C3E50", ec="#90A4AE", lw=1.0, zorder=6))
        # Cable body
        ax.add_patch(Circle((cx, cy), dr * 0.60,
                             fc="#1A252F", ec=col, lw=2.0, zorder=7))
        # Centre dot
        ax.add_patch(Circle((cx, cy), dr * 0.22,
                             fc=col, ec="none", zorder=8))
        # Label below: "C1" only (no group) — black
        ax.text(cx, cy + dr + 0.06,
                f"C{c['num']}",
                color="black", fontsize=FS_SM, ha="center", va="top", zorder=9)

    # ── Scale bar — just above the Backfill area (at asphalt bottom) ──────────
    sb_len = 0.5 if trench_width < 3 else 1.0
    sb_x   = fig_left_m + 0.10                  # well left of trench
    sb_y   = asph_top - 0.10                    # just above top of backfill
    ax.plot([sb_x, sb_x + sb_len], [sb_y, sb_y],
            color="white", lw=2.5, zorder=10)
    for xx in (sb_x, sb_x + sb_len):
        ax.plot([xx, xx], [sb_y - 0.04, sb_y + 0.04],
                color="white", lw=2.0, zorder=10)
    ax.text(sb_x + sb_len / 2, sb_y - 0.06,
            f"{sb_len*1000:.0f} mm",
            color="white", fontsize=FS, ha="center", va="bottom", zorder=10)

    # ── Legend (cables only, by number) ──────────────────────────────────────
    patches = [mpatches.Patch(fc=ccol[c["num"]],
                              label=f"C{c['num']}: {c['label']}  "
                                    f"OD {c['duct_r']*2000:.0f} mm")
               for c in cables]
    patches += [
        mpatches.Patch(fc=SOIL_COLS[i],
                       label=f"Layer {i+1}: TR={layers[i]['res']:.2f} K·m/W"
                             f" ({layers[i].get('name','')})")
        for i in range(min(len(layers), 3))
    ]
    leg = ax.legend(handles=patches, loc="upper right",
                    fontsize=FS_SM, framealpha=0.45,
                    facecolor="#1C2833", edgecolor="#546E7A",
                    labelcolor="white")

    # ── Title ─────────────────────────────────────────────────────────────────
    ax.set_title("Cable Trench Layout / Cross Section",
                 color="white", fontsize=FS + 4, pad=10, fontweight="bold")

    plt.tight_layout(pad=0.8)
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    plt.close(fig)
    return output_path
