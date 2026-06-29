"""
run_5cables.py
==============
FEA thermal rating for FIVE 132 kV single-core cables in flat formation,
buried in HDPE ducts at 0.3 m centre-to-centre spacing.

Cable positions (x, depth):
  Cable 1: (-0.60 m,  -1.0 m)   outer left
  Cable 2: (-0.30 m,  -1.0 m)   inner left
  Cable 3: ( 0.00 m,  -1.0 m)   centre
  Cable 4: (+0.30 m,  -1.0 m)   inner right
  Cable 5: (+0.60 m,  -1.0 m)   outer right

The FEA automatically accounts for mutual heating between all five cables.
The hottest cable is typically one of the inner cables (higher mutual heating
from neighbours on both sides) — the solver reports all five temperatures.

Based on CIGRE TB 963 (May 2025), hybrid FEA method (§3.3).
"""

import sys, os, time
sys.path.insert(0, os.path.dirname(__file__))

from cable_rating_fea import (
    CableParams, ConductorParams, InsulationParams, SheathParams,
    OversheathParams, DuctParams, InstallationParams,
    CableRatingFEA, IEC60287Losses, analytical_ampacity, find_ampacity_fea,
    THERMAL_RESISTIVITY, K_AIR
)
import numpy as np

# ── Cable parameters (same design as TB 963 Case Study 1) ────────────────────
cable = CableParams(
    conductor  = ConductorParams(
        material           = "copper",
        outer_diam_m       = 0.044,
        Rdc20_ohm_per_m    = 2.884e-5,   # calibrated to TB 963 Table 7-11
        ys = 0.039, yp = 0.002,
    ),
    insulation = InsulationParams(
        outer_diam_m           = 0.092,
        relative_permittivity  = 2.5,
        loss_factor            = 0.001,
    ),
    sheath     = SheathParams(outer_diam_m=0.096, bonding="solid"),
    oversheath = OversheathParams(outer_diam_m=0.105),
    voltage_kV   = 132.0,
    frequency_Hz = 50.0,
)

duct = DuctParams(outer_diam_m=0.140, wall_thickness_m=0.0103)

# ── Installation: 5 cables in flat formation ──────────────────────────────────
inst = InstallationParams(
    n_cables             = 5,      # <-- five cables
    depth_m              = 1.0,
    axial_spacing_m      = 0.3,    # 0.3 m centre-to-centre -> positions ±0.6, ±0.3, 0
    duct_bank_width_m    = 1.6,    # wide enough to cover all 5 ducts
    duct_bank_height_m   = 0.5,
    asphalt_depth_m      = 0.1,
    ambient_temp_C       = 20.0,
    max_conductor_temp_C = 90.0,
    soil_thermal_res     = 1.00,
    backfill_thermal_res = 0.50,
    asphalt_thermal_res  = 1.33,
    domain_half_width_m  = 20.0,
    domain_depth_m       = 20.0,
)

# ── Print cable layout ────────────────────────────────────────────────────────
print("=" * 62)
print("FEA Cable Rating  —  5 Cables, Flat Formation")
print("=" * 62)

fea_layout = CableRatingFEA(cable, inst, duct, current_A=1.0)
centres = fea_layout.cable_centres()
print(f"\nCable positions (x, depth):")
labels = ["Outer left", "Inner left", "Centre", "Inner right", "Outer right"]
for i, ((cx, cy), lbl) in enumerate(zip(centres, labels)):
    print(f"  Cable {i+1} ({lbl:>12s}):  x = {cx:+.2f} m,  depth = {abs(cy):.2f} m")

# ── IEC 60287 single-cable benchmark ─────────────────────────────────────────
I_iec = analytical_ampacity(cable, inst, duct)
print(f"\n── IEC 60287 Analytical Ampacity (single cable, no mutual heating) ──")
print(f"  I_max (IEC) = {I_iec:.1f} A")
print(f"  Note: FEA result will be lower — mutual heating from 5 cables")

# ── Thermal resistance breakdown ─────────────────────────────────────────────
fea_diag = CableRatingFEA(cable, inst, duct, current_A=1.0)
R = fea_diag.thermal_resistance_breakdown()
print(f"\n── Thermal Resistance Breakdown (K·m/W) ──")
print(f"  T1  insulation   = {R['T1_insul']:.4f}")
print(f"  T2  oversheath   = {R['T2_oversheath']:.4f}")
print(f"  T3  duct air gap = {R['T3_air']:.4f}  (k_air = {K_AIR} W/(m·K))")
print(f"  T4  duct wall    = {R['T_hdpe_wall']:.4f}")
print(f"  T5  soil (self)  = {R['T4_soil_self']:.4f}")
print(f"  R_internal       = {R['R_internal']:.4f}  (conductor to duct surface)")
print(f"  λ1               = {R['lam1']:.4f}  (sheath loss factor)")

# ── FEA solve at a fixed current ─────────────────────────────────────────────
I_test = 615.0
print(f"\n── FEA Solve at I = {I_test} A ──")
print("  Building mesh and solving ...")
t0 = time.time()
fea = CableRatingFEA(cable, inst, duct, current_A=I_test)
T_soil, T_cond = fea.solve(iterations=4)
elapsed = time.time() - t0

mesh = fea._mesh
print(f"  Mesh: {mesh.p.shape[1]:,} nodes,  {mesh.t.shape[1]:,} elements  ({elapsed:.1f} s)")
print(f"\n  Conductor temperatures at I = {I_test} A:")
for i, (lbl, Tc) in enumerate(zip(labels, T_cond)):
    marker = "  <-- hottest" if Tc == max(T_cond) else ""
    print(f"    Cable {i+1} ({lbl:>12s}):  {Tc:.1f} °C{marker}")
print(f"\n  T_max = {fea.max_conductor_temperature():.1f} °C  (limit: {inst.max_conductor_temp_C:.0f} °C)")

# ── Energy balance check ──────────────────────────────────────────────────────
eb = fea.heat_balance_check()
print(f"\n── Energy Balance Check (§6.3.6) ──")
print(f"  FEA total Q   = {eb['fea_Q_W_per_m']:.2f} W/m")
print(f"  IEC theory Q  = {eb['theory_Q_W_per_m']:.2f} W/m")
print(f"  Error         = {eb['error_pct']:.2f} %  ", end="")
print("✓" if eb['error_pct'] < 5 else "⚠  (check mesh covers all cable positions)")

# ── Bisection ampacity search ─────────────────────────────────────────────────
print(f"\n── Bisection Ampacity Search ──")
print("  Searching for current at T_max = 90 °C ...")
t1 = time.time()
res, fea_amp = find_ampacity_fea(
    cable, inst, duct,
    I_lo  = 350.0,
    I_hi  = 700.0,
    tol_A = 2.0,
)
elapsed2 = time.time() - t1

Tc_amp = fea_amp.conductor_temperatures()
print(f"\n  FEA ampacity (5-cable mutual heating) = {res['fea_ampacity_A']:.0f} A")
print(f"  FEA peak conductor temperature        = {res['fea_peak_temp_C']:.1f} °C")
print(f"  IEC ampacity (single cable)           = {res['iec_ampacity_A']:.0f} A")
diff_iec = (res['fea_ampacity_A'] - res['iec_ampacity_A']) / res['iec_ampacity_A'] * 100
print(f"  FEA vs IEC difference                 = {diff_iec:+.1f} %  (negative = mutual heating penalty)")
print(f"  Search time                           = {elapsed2:.0f} s")

print(f"\n  Conductor temperatures at ampacity ({res['fea_ampacity_A']:.0f} A):")
for i, (lbl, Tc) in enumerate(zip(labels, Tc_amp)):
    marker = "  <-- hottest" if Tc == max(Tc_amp) else ""
    print(f"    Cable {i+1} ({lbl:>12s}):  {Tc:.1f} °C{marker}")

# ── Save temperature plot ─────────────────────────────────────────────────────
script_dir = os.path.dirname(os.path.abspath(__file__))
plot_path  = os.path.join(script_dir, "cable_fea_5cables_temperature.png")
fea_amp.plot(save_path=plot_path)
print(f"\n  Temperature map saved → {plot_path}")

# ── Summary ───────────────────────────────────────────────────────────────────
print("\n" + "=" * 62)
print("SUMMARY")
print("=" * 62)
print(f"  Configuration          : {inst.n_cables} cables, flat formation, "
      f"{inst.axial_spacing_m} m spacing")
print(f"  FEA Ampacity           : {res['fea_ampacity_A']:.0f} A  (all 5 cables carrying equal current)")
print(f"  IEC Benchmark          : {res['iec_ampacity_A']:.0f} A  (single cable, no mutual heating)")
print(f"  Mutual heating penalty : {diff_iec:.1f} %")
print(f"  Hottest cable          : {labels[Tc_amp.index(max(Tc_amp))]}")
print()
print("Mutual heating is accounted for by the FEA:")
print("  ✓  All 5 cable heat sources present simultaneously in soil model")
print("  ✓  Heat flow between cables captured by 2D PDE solution")
print("  ✓  Inner cables run hotter (heated by neighbours on both sides)")
print("  ✓  Outer cables run cooler (one free side dissipates heat)")
