"""
run_with_report.py
==================
Main entry point that ties together all three features:

  1. Numbered PDF report  (report_generator.py)
  2. Auto-open PNG plot   (subprocess / os.startfile on Windows)
  3. GUI data entry       (data_entry_gui.py)

Usage
-----
  # Run with GUI data entry:
  python run_with_report.py

  # Run with an existing data file (GUI still opens for review/edit):
  python run_with_report.py my_data_file.py

  # Run silently from another script (no GUI):
  from run_with_report import run_analysis
  run_analysis(cable, inst, duct, data_file=__file__)
"""

import os, sys, time, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Output directory — all data files (plots, PDFs, saved .py) go here
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(_SCRIPT_DIR, "Data")
os.makedirs(DATA_DIR, exist_ok=True)

from cable_rating_fea import (
    CableParams, ConductorParams, InsulationParams, SheathParams,
    OversheathParams, DuctParams, InstallationParams,
    CableRatingFEA, IEC60287Losses, analytical_ampacity, find_ampacity_fea,
    K_AIR
)
from report_generator import generate_report, _next_filename
from data_entry_gui import launch_gui, _load_from_pyfile, HAS_TK

import numpy as np


# ── Helpers ───────────────────────────────────────────────────────────────────

def _open_file(path: str):
    """Open a file with the default Windows application."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        print(f"  (Could not auto-open file: {e})")


def _vals_to_params(vals: dict):
    """Convert GUI vals dict back to CableParams / InstallationParams / DuctParams."""
    cable = CableParams(
        conductor  = ConductorParams(
            material           = str(vals.get("cond_material", "copper")),
            outer_diam_m       = float(vals["cond_od_mm"])    / 1000,
            Rdc20_ohm_per_m    = float(vals["cond_rdc20"]),
            ys                 = float(vals["cond_ys"]),
            yp                 = float(vals["cond_yp"]),
            fill_factor        = float(vals.get("cond_fill", 0.93)),
        ),
        insulation = InsulationParams(
            outer_diam_m           = float(vals["ins_od_mm"]) / 1000,
            relative_permittivity  = float(vals["ins_permittivity"]),
            loss_factor            = float(vals["ins_loss_factor"]),
        ),
        sheath     = SheathParams(
            outer_diam_m = float(vals["sh_od_mm"]) / 1000,
            bonding      = str(vals.get("sh_bonding", "solid")),
        ),
        oversheath = OversheathParams(
            outer_diam_m = float(vals["ov_od_mm"]) / 1000,
        ),
        voltage_kV   = float(vals.get("voltage_kv",   132.0)),
        frequency_Hz = float(vals.get("frequency_hz", 50.0)),
    )
    duct = DuctParams(
        outer_diam_m     = float(vals["duct_od_mm"])   / 1000,
        wall_thickness_m = float(vals["duct_wall_mm"]) / 1000,
    )
    inst = InstallationParams(
        n_cables             = int(vals.get("n_cables",  3)),
        depth_m              = float(vals["depth_m"]),
        axial_spacing_m      = float(vals["spacing_mm"]) / 1000,
        duct_bank_width_m    = float(vals.get("bank_width_m",  1.0)),
        duct_bank_height_m   = float(vals.get("bank_height_m", 0.5)),
        asphalt_depth_m      = float(vals.get("asphalt_mm", 100)) / 1000,
        ambient_temp_C       = float(vals["ambient_c"]),
        max_conductor_temp_C = float(vals["max_temp_c"]),
        soil_thermal_res     = float(vals.get("soil1_res", 1.0)),
        backfill_thermal_res = float(vals.get("soil2_res", 0.5)),
        asphalt_thermal_res  = float(vals.get("soil3_res", 1.33)),
        domain_half_width_m  = 20.0,
        domain_depth_m       = 20.0,
    )
    return cable, inst, duct


# ── Core analysis function ────────────────────────────────────────────────────

def run_analysis(cable: CableParams,
                 inst:  InstallationParams,
                 duct:  DuctParams,
                 data_file: str  = None,
                 base_name: str  = "cable_rating_report"):
    """
    Run the full FEA analysis, print results, save PDF report, open PNG.
    This function is called both from the GUI workflow and from standalone scripts.
    """
    script_dir = DATA_DIR

    n = inst.n_cables
    sp = inst.axial_spacing_m
    labels_map = {
        1: ["Centre"],
        2: ["Left", "Right"],
        3: ["Outer left", "Centre", "Outer right"],
        4: ["Outer left", "Inner left", "Inner right", "Outer right"],
        5: ["Outer left", "Inner left", "Centre", "Inner right", "Outer right"],
    }
    labels = labels_map.get(n, [f"Cable {i+1}" for i in range(n)])

    # ── Header ────────────────────────────────────────────────────────────────
    sep = "=" * 62
    print(f"\n{sep}")
    print(f"  FEA Cable Rating Analysis")
    if data_file:
        print(f"  Data file: {os.path.basename(data_file)}")
    print(f"{sep}")

    # ── Cable layout ──────────────────────────────────────────────────────────
    fea_layout = CableRatingFEA(cable, inst, duct, current_A=1.0)
    centres    = fea_layout.cable_centres()
    print(f"\nCable positions ({n} cables, flat formation):")
    for i, ((cx, cy), lbl) in enumerate(zip(centres, labels)):
        print(f"  Cable {i+1} ({lbl:>12s}):  x = {cx:+.3f} m   depth = {abs(cy):.3f} m")

    # ── IEC benchmark ─────────────────────────────────────────────────────────
    losses = IEC60287Losses(cable, inst)
    I_iec  = analytical_ampacity(cable, inst, duct)
    R      = fea_layout.thermal_resistance_breakdown()

    print(f"\nIEC 60287 single-cable benchmark:  {I_iec:.1f} A")
    print(f"  (FEA will be lower due to mutual heating between {n} cables)")

    print(f"\nThermal resistance breakdown (K·m/W):")
    print(f"  T1 insulation   = {R['T1_insul']:.4f}")
    print(f"  T2 oversheath   = {R['T2_oversheath']:.4f}")
    print(f"  T3 duct air gap = {R['T3_air']:.4f}  (k_air = {K_AIR} W/(m·K))")
    print(f"  T4 duct wall    = {R['T_hdpe_wall']:.4f}")
    print(f"  T5 soil (self)  = {R['T4_soil_self']:.4f}")
    print(f"  R_internal      = {R['R_internal']:.4f}")
    print(f"  lambda1         = {R['lam1']:.4f}")

    # ── FEA solve ─────────────────────────────────────────────────────────────
    print(f"\n{'-'*62}")
    print("  Bisection ampacity search ...")
    t0 = time.time()
    results, fea_amp = find_ampacity_fea(
        cable, inst, duct,
        I_lo=max(100, I_iec * 0.5),
        I_hi=I_iec * 1.1,
        tol_A=2.0,
    )
    elapsed = time.time() - t0

    I_amp  = results["fea_ampacity_A"]
    T_peak = results["fea_peak_temp_C"]
    diff   = results["diff_pct"] or 0
    T_cond = fea_amp.conductor_temperatures()
    mesh   = fea_amp._mesh

    print(f"  Mesh: {mesh.p.shape[1]:,} nodes   {mesh.t.shape[1]:,} elements   ({elapsed:.1f} s)")
    print(f"{'-'*62}")

    # ── Results ───────────────────────────────────────────────────────────────
    print(f"\nRESULTS")
    print(f"  FEA Ampacity ({n}-cable, mutual heating):  {I_amp:.0f} A")
    print(f"  IEC Ampacity (single cable):               {I_iec:.0f} A")
    print(f"  Mutual heating penalty:                    {diff:+.1f} %")
    print(f"  Peak conductor temperature:                {T_peak:.1f} °C")
    print(f"  Conductor temperature limit:               {inst.max_conductor_temp_C:.0f} °C")
    verdict = "PASS" if T_peak <= inst.max_conductor_temp_C + 1 else "CHECK"
    print(f"  Status:                                    {verdict}")

    print(f"\nConductor temperatures at {I_amp:.0f} A:")
    hottest = max(range(len(T_cond)), key=lambda i: T_cond[i])
    for i, (lbl, Tc) in enumerate(zip(labels, T_cond)):
        marker = "  <-- hottest" if i == hottest else ""
        print(f"  Cable {i+1} ({lbl:>12s}):  {Tc:.1f} °C{marker}")

    # ── Energy balance ────────────────────────────────────────────────────────
    eb = fea_amp.heat_balance_check()
    print(f"\nEnergy balance:  FEA = {eb['fea_Q_W_per_m']:.2f} W/m   "
          f"IEC = {eb['theory_Q_W_per_m']:.2f} W/m   "
          f"Error = {eb['error_pct']:.2f} %  "
          f"{'OK' if eb['error_pct'] < 5 else 'CHECK'}")

    # ── Save plot (feature 2: auto-open) ──────────────────────────────────────
    plot_base = base_name.replace("report", "temperature").replace("data_", "temp_")
    plot_path = _next_filename(script_dir, plot_base, ".png")
    fea_amp.plot(save_path=plot_path)
    print(f"\nTemperature plot saved:  {plot_path}")

    # Auto-open PNG (feature 2)
    print("  Opening plot...")
    _open_file(plot_path)

    # ── PDF report (feature 1: numbered) ─────────────────────────────────────
    full_results = {
        **results,
        "T_cond":        T_cond,
        "cable_labels":  labels,
        "R_breakdown":   R,
        "energy_balance": eb,
        "soil_layers":   [],
    }

    pdf_path = generate_report(
        results       = full_results,
        cable_params  = cable,
        inst_params   = inst,
        duct_params   = duct,
        data_file     = data_file,
        plot_path     = plot_path,
        output_folder = script_dir,
        base_name     = base_name,
    )
    print(f"PDF report saved:        {pdf_path}")

    # Auto-open PDF
    print("  Opening report...")
    _open_file(pdf_path)

    # ── Final summary ─────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("  SUMMARY")
    print(f"{sep}")
    print(f"  Configuration   : {n} cables  |  {inst.depth_m:.1f} m depth  |  "
          f"{inst.axial_spacing_m*1000:.0f} mm spacing")
    print(f"  FEA Ampacity    : {I_amp:.0f} A")
    print(f"  IEC Benchmark   : {I_iec:.0f} A  (no mutual heating)")
    print(f"  Penalty         : {diff:+.1f} %")
    print(f"  Hottest cable   : {labels[hottest]}  ({max(T_cond):.1f} °C)")
    print(f"  Output plot     : {os.path.basename(plot_path)}")
    print(f"  Output report   : {os.path.basename(pdf_path)}")
    print(f"{sep}\n")

    return full_results, fea_amp


# ── Main entry point ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    script_dir = DATA_DIR

    # Check if a data file was passed on the command line
    initial_file = None
    if len(sys.argv) > 1 and sys.argv[1].endswith(".py"):
        initial_file = sys.argv[1]
        if not os.path.isabs(initial_file):
            initial_file = os.path.join(script_dir, initial_file)
        if not os.path.exists(initial_file):
            print(f"Data file not found: {initial_file}")
            sys.exit(1)

    # Launch GUI — the GUI itself runs analysis in a background thread
    # when the user clicks "Save and Run". The GUI window persists.
    if HAS_TK:
        print("Opening data entry form...")
        from data_entry_gui import launch_gui as _launch
        _launch(initial_file=initial_file, base_dir=DATA_DIR)
        # Returns after GUI is closed by user pressing Cancel or closing window
        print("GUI closed.")
    else:
        # No tkinter — run directly from a data file
        if initial_file:
            from data_entry_gui import _load_from_pyfile, _build_specs_from_data
            iv, cable_data = _load_from_pyfile(initial_file)
            specs, inst = _build_specs_from_data(iv, cable_data)
            base_name = os.path.splitext(os.path.basename(initial_file))[0]
            run_analysis_multi(specs, inst, data_file=initial_file, base_name=base_name)
        else:
            print("tkinter is not available and no data file was specified.")
            print("Usage:  python run_with_report.py my_data_file.py")
            sys.exit(1)


# ── Multi-cable analysis entry point ─────────────────────────────────────────

def run_analysis_multi(specs,
                       inst,
                       data_file=None,
                       base_name="cable_rating_report"):
    """
    Run FEA analysis for a multi-cable configuration (CableSpec list).
    Produces PDF report, PNG plot, and auto-opens both.
    """
    from cable_rating_fea import MultiCableRatingFEA, find_ampacity_multi, analytical_ampacity

    script_dir = DATA_DIR
    n = len(specs)
    labels = [s.label or f"Cable {i+1}" for i, s in enumerate(specs)]

    sep = "=" * 62
    print(f"\n{sep}")
    print(f"  FEA Cable Rating  -  {n} cables")
    if data_file:
        print(f"  Data file: {os.path.basename(data_file)}")
    print(f"{sep}")

    print(f"\nCable positions:")
    for i, s in enumerate(specs):
        print(f"  Cable {i+1} ({labels[i]:>14s}): x={s.x_m:+.3f} m  depth={s.depth_m:.3f} m  "
              f"type={s.cable.conductor.material}  I={'global' if s.current_A==0 else str(s.current_A)+' A'}")

    I_iec = analytical_ampacity(specs[0].cable, inst, specs[0].duct)
    print(f"\nIEC single-cable benchmark: {I_iec:.1f} A")

    print(f"\nSearching for ampacity...")
    t0 = time.time()
    results, fea = find_ampacity_multi(specs, inst,
                                        I_lo=max(100, I_iec*0.45),
                                        I_hi=I_iec*1.1, tol_A=2.0)
    elapsed = time.time() - t0

    I_amp  = results["fea_ampacity_A"]
    T_peak = results["fea_peak_temp_C"]
    diff   = results["diff_pct"] or 0
    T_cond = fea.conductor_temperatures()
    mesh   = fea._mesh

    print(f"  Mesh: {mesh.p.shape[1]:,} nodes  {mesh.t.shape[1]:,} elements  ({elapsed:.1f}s)")
    print(f"\nRESULTS")
    print(f"  FEA Ampacity ({n} cables):  {I_amp:.0f} A")
    print(f"  IEC Benchmark (1 cable):   {I_iec:.0f} A")
    print(f"  Mutual heating penalty:    {diff:+.1f}%")
    print(f"  Peak temperature:          {T_peak:.1f} degC  (limit {inst.max_conductor_temp_C:.0f} degC)")

    print(f"\nConductor temperatures at {I_amp:.0f} A:")
    hottest = max(range(len(T_cond)), key=lambda i: T_cond[i])
    for i, (lbl, Tc) in enumerate(zip(labels, T_cond)):
        marker = "  <-- hottest" if i == hottest else ""
        print(f"  Cable {i+1} ({lbl:>14s}): {Tc:.1f} degC{marker}")

    eb = fea.heat_balance_check()
    print(f"\nEnergy balance: error = {eb['error_pct']:.2f}%  "
          f"{'OK' if eb['error_pct'] < 5 else 'CHECK'}")

    # Compute trench depth for filenames
    _clearance = 0.050   # default 50 mm clearance
    _deepest   = max(s.depth_m + s.duct.outer_diam_m/2 for s in specs)
    _bank_h    = inst.duct_bank_height_m
    _trench_d  = max(_deepest + _clearance, _bank_h)
    _depth_tag = f"{_trench_d*1000:.0f}mmTD"   # e.g. 1120mmTD

    # Save two plot files
    plot_base  = base_name.replace("data_", "temp_")
    plot_path  = _next_filename(script_dir, plot_base + f"_{_depth_tag}", ".png")
    fea.plot(save_path=plot_path)
    zoom_path  = plot_path.replace(".png", "_zoom.png")
    print(f"\nPlot saved:      {plot_path}")
    print(f"Zoom plot saved: {zoom_path}")
    _open_file(plot_path)
    if os.path.exists(zoom_path):
        _open_file(zoom_path)

    # Generate PDF report
    from report_generator import generate_report
    R_layout = MultiCableRatingFEA(specs, inst, global_current_A=I_amp)
    try:
        R_layout.build_mesh()
        R_vals = R_layout.specs[0]
        from cable_rating_fea import IEC60287Losses, THERMAL_RESISTIVITY, K_AIR
        import numpy as np
        losses0 = IEC60287Losses(specs[0].cable, inst)
        d0 = specs[0].duct
        c  = specs[0].cable.conductor
        ins = specs[0].cable.insulation
        sh  = specs[0].cable.sheath
        ov  = specs[0].cable.oversheath
        T1  = (THERMAL_RESISTIVITY["xlpe"]/(2*np.pi))*np.log(ins.outer_diam_m/c.outer_diam_m)
        T2  = (THERMAL_RESISTIVITY["pe"]  /(2*np.pi))*np.log(ov.outer_diam_m/sh.outer_diam_m)
        T3  = (1.0/K_AIR/(2*np.pi))*np.log(d0.inner_diam_m/ov.outer_diam_m)
        Th  = (THERMAL_RESISTIVITY["hdpe"]/(2*np.pi))*np.log(d0.outer_diam_m/d0.inner_diam_m)
        T4  = (inst.soil_thermal_res/(2*np.pi))*np.log(4*inst.depth_m/d0.outer_diam_m)
        lam1 = losses0.sheath_loss_factor(inst.max_conductor_temp_C)
        R_bk = {"T1_insul":T1,"T2_oversheath":T2,"T3_air":T3,
                "T_hdpe_wall":Th,"T4_soil_self":T4,"R_internal":T1+T2+T3+Th,"lam1":lam1}
    except Exception:
        R_bk = {}

    full_results = {**results, "T_cond": T_cond, "cable_labels": labels,
                    "R_breakdown": R_bk, "energy_balance": eb, "soil_layers": []}

    # Build soil_info dict for the layout diagram
    _soil_info = {"layers": [
        {"name": "Native soil",       "res": inst.soil_thermal_res,    "depth": 20},
        {"name": "Engineered backfill","res": inst.backfill_thermal_res,"depth": 5},
        {"name": "Asphalt / surface", "res": inst.asphalt_thermal_res, "depth": inst.asphalt_depth_m},
    ]}
    pdf_path = generate_report(
        results=full_results, cable_params=specs[0].cable,
        inst_params=inst, duct_params=specs[0].duct,
        data_file=data_file, plot_path=plot_path,
        plot_zoom_path=zoom_path if os.path.exists(zoom_path) else None,
        output_folder=script_dir, base_name=base_name,
        cable_specs=specs, soil_info=_soil_info,
        trench_depth_m=_trench_d,
    )
    print(f"Report saved: {pdf_path}")
    _open_file(pdf_path)

    print(f"\n{sep}")
    print(f"  FEA Ampacity : {I_amp:.0f} A")
    print(f"  IEC Benchmark: {I_iec:.0f} A  (no mutual heating)")
    print(f"  Hottest cable: {labels[hottest]}  ({max(T_cond):.1f} degC)")
    print(f"  Plot  : {os.path.basename(plot_path)}")
    print(f"  Report: {os.path.basename(pdf_path)}")
    print(f"{sep}\n")
    return full_results, fea
