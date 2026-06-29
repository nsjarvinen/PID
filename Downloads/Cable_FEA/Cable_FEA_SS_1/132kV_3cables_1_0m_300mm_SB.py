# -*- coding: utf-8 -*-
"""
132kV_3cables_1_0m_300mm_SB.py
FEA Cable Rating example data file
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cable_rating_fea import (
    CableParams, ConductorParams, InsulationParams, SheathParams,
    OversheathParams, DuctParams, InstallationParams,
    CableSpec, MultiCableRatingFEA, find_ampacity_multi, K_AIR)
import numpy as np

specs = [
    CableSpec(
        cable=CableParams(
            conductor=ConductorParams(
                material='copper',
                outer_diam_m=0.0440,
                Rdc20_ohm_per_m=2.8840e-05,
                ys=0.0390, yp=0.0020,
                fill_factor=0.930),
            insulation=InsulationParams(
                outer_diam_m=0.0920,
                relative_permittivity=2.50,
                loss_factor=0.0010),
            sheath=SheathParams(
                outer_diam_m=0.0960,
                bonding='solid'),
            oversheath=OversheathParams(outer_diam_m=0.1050),
            voltage_kV=132.0, frequency_Hz=50.0),
        duct=DuctParams(
            outer_diam_m=0.1400,
            wall_thickness_m=0.0103),
        x_m=0.0000, depth_m=0.8700,
        label='Cable 1', current_A=0.0),
    CableSpec(
        cable=CableParams(
            conductor=ConductorParams(
                material='copper',
                outer_diam_m=0.0440,
                Rdc20_ohm_per_m=2.8840e-05,
                ys=0.0390, yp=0.0020,
                fill_factor=0.930),
            insulation=InsulationParams(
                outer_diam_m=0.0920,
                relative_permittivity=2.50,
                loss_factor=0.0010),
            sheath=SheathParams(
                outer_diam_m=0.0960,
                bonding='solid'),
            oversheath=OversheathParams(outer_diam_m=0.1050),
            voltage_kV=132.0, frequency_Hz=50.0),
        duct=DuctParams(
            outer_diam_m=0.1400,
            wall_thickness_m=0.0103),
        x_m=0.3000, depth_m=0.8700,
        label='Cable 2', current_A=0.0),
    CableSpec(
        cable=CableParams(
            conductor=ConductorParams(
                material='copper',
                outer_diam_m=0.0440,
                Rdc20_ohm_per_m=2.8840e-05,
                ys=0.0390, yp=0.0020,
                fill_factor=0.930),
            insulation=InsulationParams(
                outer_diam_m=0.0920,
                relative_permittivity=2.50,
                loss_factor=0.0010),
            sheath=SheathParams(
                outer_diam_m=0.0960,
                bonding='solid'),
            oversheath=OversheathParams(outer_diam_m=0.1050),
            voltage_kV=132.0, frequency_Hz=50.0),
        duct=DuctParams(
            outer_diam_m=0.1400,
            wall_thickness_m=0.0103),
        x_m=0.6000, depth_m=0.8700,
        label='Cable 3', current_A=0.0),
]

inst = InstallationParams(
    n_cables=3, depth_m=0.870,
    axial_spacing_m=0.300,
    duct_bank_width_m=1.000,
    duct_bank_height_m=0.590,
    asphalt_depth_m=0.1000, ambient_temp_C=25.0,
    max_conductor_temp_C=90.0,
    soil_thermal_res=3.200, backfill_thermal_res=1.200,
    asphalt_thermal_res=1.330,
    domain_half_width_m=20.0, domain_depth_m=20.0)

if __name__ == '__main__':
    from run_with_report import run_analysis_multi
    run_analysis_multi(specs, inst, data_file=__file__,
                       base_name='132kV_3cables_1_0m_300mm_SB')
