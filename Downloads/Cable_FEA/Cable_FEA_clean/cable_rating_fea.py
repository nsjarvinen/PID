"""
cable_rating_fea.py
===================
FEA for Cable Current Rating  –  CIGRE TB 963 (May 2025)

Architecture: Hybrid method (TB 963 §3.3)
─────────────────────────────────────────
  1. SOIL FEA  (this module)
     Solves the 2D steady-state heat conduction PDE in the soil domain:
         −∇·(k_soil ∇T) = Q_surface   in Ω_soil
     Each duct is represented as a DISC of equivalent conductivity,
     with distributed heat sources at the cable centroids.
     This correctly captures mutual heating, heterogeneous soils,
     and complex geometry without requiring mesh resolution of thin cable layers.

  2. CABLE INTERNAL RESISTANCE  (analytical, IEC 60287)
     T_conductor = T_duct_surface  +  Q_cable × R_cable_internal
     where R_cable_internal = T1 + T2 + T3_air + T_hdpe_wall (K·m/W per W/m)
     computed analytically per IEC 60287-2-1.

  Governing PDE (2D, steady-state, per unit length):
      −∇·(k(x,y) ∇T) = Q(x,y)    [W/m³]

  Boundary conditions (TB 963 §5.7):
      T = T_amb    on Γ_top   (isothermal ground surface, GP 44)
      ∂T/∂n = 0   on Γ_rest  (no-flux, GP 45)

  Heat sources: IEC 60287-1-1 Eqs. 7.2–7.4 (GP 33, 34, 36)

References: CIGRE TB 963 §3.3, §5, §6, §7.1; IEC 60287-1-1; IEC 60287-2-1
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Optional, List, Tuple
import warnings

try:
    import skfem
    from skfem import (MeshTri, Basis, ElementTriP1,
                       BilinearForm, LinearForm, asm, solve, condense)
    from skfem.helpers import grad, dot
    HAS_SKFEM = True
except ImportError:
    HAS_SKFEM = False
    warnings.warn("scikit-fem not available: pip install scikit-fem")

try:
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.tri as mtri
    HAS_MPL = True
except ImportError:
    HAS_MPL = False


# ══════════════════════════════════════════════════════════════════════════════
# Material Properties  (Appendix C, TB 963)
# ══════════════════════════════════════════════════════════════════════════════

# Table C-1: Thermal resistivity [K·m/W]
THERMAL_RESISTIVITY = {
    "copper":            2.50e-3,
    "aluminium":         5.00e-3,
    "xlpe":              3.50,
    "pe":                3.50,
    "hdpe":              5.00,
    "lead":              2.86e-2,
    "aluminium_sheath":  5.00e-3,
}

# Table C-4: Electrical properties at 20 °C [Ω·m, 1/K]
ELECTRICAL = {
    "copper":            {"rho0": 1.7241e-8, "alpha": 3.93e-3},
    "aluminium":         {"rho0": 2.8264e-8, "alpha": 4.03e-3},
    "aluminium_sheath":  {"rho0": 2.84e-8,   "alpha": 4.03e-3},
}

def k_of(material: str) -> float:
    return 1.0 / THERMAL_RESISTIVITY[material]

K_AIR = 0.026   # W/(m·K) physical air conductivity at ~60°C


# ══════════════════════════════════════════════════════════════════════════════
# Data Classes
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class ConductorParams:
    """
    TB 963 GP 6.  Rdc20 calibrated to match Rac(90°C) from datasheet.
    ys, yp: IEC 60287-1-1 skin and proximity effect factors.
    """
    material: str          = "copper"
    outer_diam_m: float    = 0.044
    fill_factor: float     = 0.93
    Rdc20_ohm_per_m: float = 2.884e-5   # calibrated to TB 963 Table 7-11
    ys: float              = 0.039       # skin effect factor (IEC 60287-1-1 §2.1)
    yp: float              = 0.002       # proximity effect factor


@dataclass
class InsulationParams:
    material: str               = "xlpe"
    outer_diam_m: float         = 0.092
    relative_permittivity: float = 2.5
    loss_factor: float          = 0.001   # tan δ


@dataclass
class SheathParams:
    """TB 963 GP 34. bonding: 'solid' | 'single_point'"""
    material: str       = "aluminium_sheath"
    outer_diam_m: float = 0.096
    bonding: str        = "solid"


@dataclass
class OversheathParams:
    material: str       = "pe"
    outer_diam_m: float = 0.105


@dataclass
class CableParams:
    conductor:  ConductorParams  = field(default_factory=ConductorParams)
    insulation: InsulationParams = field(default_factory=InsulationParams)
    sheath:     SheathParams     = field(default_factory=SheathParams)
    oversheath: OversheathParams = field(default_factory=OversheathParams)
    voltage_kV:   float = 132.0
    frequency_Hz: float = 50.0


@dataclass
class DuctParams:
    material: str           = "hdpe"
    outer_diam_m: float     = 0.140
    wall_thickness_m: float = 0.0103

    @property
    def inner_diam_m(self) -> float:
        return self.outer_diam_m - 2 * self.wall_thickness_m


@dataclass
class InstallationParams:
    n_cables: int               = 3
    depth_m: float              = 1.0
    axial_spacing_m: float      = 0.3
    duct_bank_width_m: float    = 1.0
    duct_bank_height_m: float   = 0.5
    asphalt_depth_m: float      = 0.1
    ambient_temp_C: float       = 20.0
    max_conductor_temp_C: float = 90.0
    soil_thermal_res: float     = 1.00
    backfill_thermal_res: float = 0.50
    asphalt_thermal_res: float  = 1.33
    domain_half_width_m: float  = 20.0
    domain_depth_m: float       = 20.0


# ══════════════════════════════════════════════════════════════════════════════
# IEC 60287 Loss Calculations  (TB 963 §5.5, Eqs. 7.1–7.4)
# ══════════════════════════════════════════════════════════════════════════════

class IEC60287Losses:
    """
    IEC 60287-1-1 heat source equations.
    All equations referenced to TB 963 §7.1.3.3.2 and IEC 60287-1-1.
    """

    def __init__(self, cable: CableParams, inst: InstallationParams):
        self.cable = cable
        self.inst  = inst

    # ── Eq. 7.1: AC resistance at temperature T ──────────────────────────────
    def Rac_at_T(self, T_C: float) -> float:
        """Ω/m."""
        c = self.cable.conductor
        e = ELECTRICAL[c.material]
        Rdc_T = c.Rdc20_ohm_per_m * (1.0 + e["alpha"] * (T_C - 20.0))
        return Rdc_T * (1.0 + c.ys + c.yp)

    # ── Sheath DC resistance ──────────────────────────────────────────────────
    def _Rsh_at_T(self, T_C: float) -> float:
        s   = self.cable.sheath
        ins = self.cable.insulation
        e   = ELECTRICAL[s.material]
        A_sh = np.pi * ((s.outer_diam_m/2)**2 - (ins.outer_diam_m/2)**2)
        return e["rho0"] * (1.0 + e["alpha"] * (T_C - 20.0)) / A_sh

    # ── Sheath loss factor λ1  (IEC 60287-1-1 §5.3.4) ────────────────────────
    def sheath_loss_factor(self, T_C: float = 90.0) -> float:
        """λ1 = λ1' for solid bonded flat formation. λ1''=0 neglected."""
        s = self.cable.sheath
        if s.bonding != "solid":
            return 0.0
        ins   = self.cable.insulation
        rs    = (ins.outer_diam_m + s.outer_diam_m) / 4.0
        d     = self.inst.axial_spacing_m
        omega = 2.0 * np.pi * self.cable.frequency_Hz
        X     = 2.0 * np.sqrt(3.0) * omega * 1.0e-7 * np.log(d / rs)
        Rsh   = self._Rsh_at_T(T_C)
        m     = X / Rsh
        return (m**2) / (1.0 + m**2) * (Rsh / self.Rac_at_T(T_C))

    # ── Eq. 7.2: conductor volumetric heat source [W/m³] ─────────────────────
    def conductor_Qvol(self, I_A: float, T_C: float) -> float:
        c  = self.cable.conductor
        Ac = np.pi * (c.outer_diam_m / 2.0) ** 2
        return I_A**2 * self.Rac_at_T(T_C) / Ac

    # ── Eq. 7.3: sheath volumetric heat source [W/m³] ────────────────────────
    def sheath_Qvol(self, I_A: float, T_C: float) -> float:
        s   = self.cable.sheath
        ins = self.cable.insulation
        A_sh = np.pi * ((s.outer_diam_m/2)**2 - (ins.outer_diam_m/2)**2)
        return I_A**2 * self.Rac_at_T(T_C) * self.sheath_loss_factor(T_C) / A_sh

    # ── Eq. 7.4: dielectric loss per metre [W/m] ─────────────────────────────
    def dielectric_Wpm(self) -> float:
        ins   = self.cable.insulation
        c     = self.cable.conductor
        U0    = self.cable.voltage_kV * 1e3 / np.sqrt(3.0)
        omega = 2.0 * np.pi * self.cable.frequency_Hz
        C     = 2.0*np.pi*8.854e-12*ins.relative_permittivity / np.log(ins.outer_diam_m/c.outer_diam_m)
        return omega * C * U0**2 * ins.loss_factor

    # ── Total loss per metre per cable [W/m] ─────────────────────────────────
    def losses_per_m(self, I_A: float, T_C: float) -> float:
        lam1 = self.sheath_loss_factor(T_C)
        return I_A**2 * self.Rac_at_T(T_C) * (1.0 + lam1) + self.dielectric_Wpm()

    # ── Cable internal thermal resistance [K·m/W per W/m] ────────────────────
    def R_cable_internal(self) -> float:
        """
        Total thermal resistance from conductor centre to duct outer surface.
        Components: T1 (insulation) + T2 (oversheath) + T3 (duct air, physical k)
                  + T_hdpe (duct wall).
        Used in hybrid method to convert T_duct_surface → T_conductor.
        TB 963 §3.3; IEC 60287-2-1.
        """
        c   = self.cable.conductor
        ins = self.cable.insulation
        sh  = self.cable.sheath
        ov  = self.cable.oversheath
        d   = self.inst.__class__.__new__(self.inst.__class__)

        T1    = (THERMAL_RESISTIVITY["xlpe"]  / (2*np.pi)) * np.log(ins.outer_diam_m / c.outer_diam_m)
        T2    = (THERMAL_RESISTIVITY["pe"]    / (2*np.pi)) * np.log(ov.outer_diam_m  / sh.outer_diam_m)
        return T1 + T2

    def R_duct_to_surface(self, duct: "DuctParams") -> float:
        """
        Thermal resistance from duct outer surface to cable outer surface.
        T3 (air gap, physical k_air) + T_hdpe (duct wall).
        """
        ov = self.cable.oversheath
        T3    = (1.0/K_AIR / (2*np.pi)) * np.log(duct.inner_diam_m / ov.outer_diam_m)
        T_hdpe = (THERMAL_RESISTIVITY["hdpe"] / (2*np.pi)) * np.log(duct.outer_diam_m / duct.inner_diam_m)
        return T3 + T_hdpe

    def R_internal_total(self, duct: "DuctParams") -> float:
        """Total: conductor centre → duct outer surface [K·m/W per W/m]."""
        return self.R_cable_internal() + self.R_duct_to_surface(duct)


# ══════════════════════════════════════════════════════════════════════════════
# IEC 60287 Analytical Ampacity  (benchmark, TB 963 §6.5)
# ══════════════════════════════════════════════════════════════════════════════

def analytical_ampacity(cable: CableParams,
                        inst:  InstallationParams,
                        duct:  DuctParams) -> float:
    """
    Single-cable IEC 60287 ampacity.  Used as benchmark (TB 963 §6.5).
    """
    losses = IEC60287Losses(cable, inst)
    T_max, T_amb = inst.max_conductor_temp_C, inst.ambient_temp_C
    c, ins, sh, ov = cable.conductor, cable.insulation, cable.sheath, cable.oversheath

    T1 = (THERMAL_RESISTIVITY["xlpe"] / (2*np.pi)) * np.log(ins.outer_diam_m / c.outer_diam_m)
    T2 = (THERMAL_RESISTIVITY["pe"]   / (2*np.pi)) * np.log(ov.outer_diam_m  / sh.outer_diam_m)
    T3 = (1.0/K_AIR / (2*np.pi)) * np.log(duct.inner_diam_m / ov.outer_diam_m)
    T_hdpe = (THERMAL_RESISTIVITY["hdpe"] / (2*np.pi)) * np.log(duct.outer_diam_m / duct.inner_diam_m)
    T4 = (inst.soil_thermal_res / (2*np.pi)) * np.log(4.0 * inst.depth_m / duct.outer_diam_m)

    Wd   = losses.dielectric_Wpm()
    lam1 = losses.sheath_loss_factor(T_max)
    Rac  = losses.Rac_at_T(T_max)

    dT   = T_max - T_amb
    num  = dT - Wd * (T1/2.0 + T2 + T3 + T_hdpe + T4)
    Rd   = T1 + (1.0 + lam1) * (T2 + T3 + T_hdpe + T4)
    if Rd <= 0 or num <= 0:
        return 0.0
    return np.sqrt(num / (Rac * Rd))


# ══════════════════════════════════════════════════════════════════════════════
# 2D FEA Thermal Solver  –  Hybrid Method (TB 963 §3.3)
# ══════════════════════════════════════════════════════════════════════════════

class CableRatingFEA:
    """
    Hybrid 2D FEA solver for buried cable thermal rating.

    Approach (TB 963 §3.3):
      Phase 1 – SOIL FEA
        The cable+duct cross-section is modelled as a SINGLE DISC of radius
        R_duct_eq, assigned a conductivity that matches the soil so the disc
        is thermally transparent at the macroscopic scale.  Total cable heat
        Q_cable [W/m] is deposited as a uniform volumetric source inside this
        disc.  The FEA then solves for T_duct_surface accounting for
        mutual heating between cables, layered soil, etc.

      Phase 2 – ANALYTICAL CORRECTION
        T_conductor = T_duct_surface  +  Q_cable × R_internal(T_cond)
        where R_internal = T1 + T2 + T3_air + T_hdpe_wall [K·m/W]

    Advantages over full-resolution approach:
      • No need to mesh sub-10 mm cable layers (GP 50)
      • Correct soil temperature field without layer resolution artefacts
      • Picard iteration for temperature-dependent losses (GP 33)
      • Easily extended to multi-circuit, heterogeneous soil, crossings

    BCs:
      T = T_amb    on Γ_top   (isothermal ground surface, GP 44)
      ∂T/∂n = 0   on Γ_rest  (no-flux sides and bottom, GP 45)
    """

    def __init__(self, cable: CableParams, inst: InstallationParams,
                 duct: DuctParams, current_A: float = 600.0):
        if not HAS_SKFEM:
            raise ImportError("pip install scikit-fem")
        self.cable  = cable
        self.inst   = inst
        self.duct   = duct
        self.I      = current_A
        self.losses = IEC60287Losses(cable, inst)
        self._T_soil   = None   # FEA soil temperature field
        self._T_cond   = None   # conductor temperatures per cable [list]
        self._mesh     = None
        self._basis    = None

    # ── Cable centre positions ─────────────────────────────────────────────
    def cable_centres(self) -> List[Tuple[float, float]]:
        n  = self.inst.n_cables
        sp = self.inst.axial_spacing_m
        xs = np.linspace(-(n-1)/2.0*sp, (n-1)/2.0*sp, n)
        return [(float(x), -self.inst.depth_m) for x in xs]

    # ── Graded mesh (GP 50) ────────────────────────────────────────────────
    def build_mesh(self) -> "MeshTri":
        """
        Graded mesh: 10 mm resolution in ±0.7 m × 2 m cable zone;
        coarser elsewhere out to ±20 m × 20 m domain.
        The duct OD is 140 mm, so 10 mm cells give ~14 elements across
        the duct diameter — well above the GP 50 minimum.
        """
        W = self.inst.domain_half_width_m
        D = self.inst.domain_depth_m
        dx = 0.010   # 10 mm in cable zone

        # Fine zone covers ±1.50 m — wide enough for up to 5 cables at 0.6 m spacing
        x_cable = np.arange(-1.50, 1.50 + dx/2, dx)
        x_left  = np.linspace(-W, x_cable[0],  35, endpoint=False)
        x_right = np.linspace(x_cable[-1], W,  35)[1:]
        xs = np.concatenate([x_left, x_cable, x_right])

        y_near = np.arange(-2.00, 0.0 + dx/2, dx)
        y_deep = np.linspace(-D, y_near[0],   35, endpoint=False)
        ys = np.concatenate([y_deep, y_near])

        X, Y = np.meshgrid(xs, ys)
        pts  = np.column_stack([X.ravel(), Y.ravel()])
        nx_m, ny_m = len(xs) - 1, len(ys) - 1

        def vid(i, j): return j * (nx_m + 1) + i
        tris = []
        for j in range(ny_m):
            for i in range(nx_m):
                a, b = vid(i, j),     vid(i+1, j)
                c, d = vid(i, j+1),   vid(i+1, j+1)
                tris.append([a, b, d])
                tris.append([a, d, c])

        self._mesh = MeshTri(pts.T, np.array(tris, dtype=np.int32).T)
        return self._mesh

    # ── Soil thermal conductivity field ───────────────────────────────────
    def _k_soil(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """
        k [W/(m·K)] at each point.
        Hybrid method: duct cross-section filled with SOIL k (transparent disc).
        Layered soil regions: native / backfill duct bank / asphalt.
        """
        inst = self.inst
        k = np.full(x.shape, 1.0 / inst.soil_thermal_res, dtype=float)

        # Asphalt layer (GP 17)
        k[y >= -inst.asphalt_depth_m] = 1.0 / inst.asphalt_thermal_res

        # Backfill duct bank region
        bx = np.abs(x) <= inst.duct_bank_width_m / 2.0
        by = (y <= -inst.asphalt_depth_m) & \
             (y >= -(inst.depth_m + inst.duct_bank_height_m / 2.0))
        k[bx & by] = 1.0 / inst.backfill_thermal_res

        # Duct discs: keep soil k (transparent) — hybrid approach
        # No cable layer assignments needed; heat deposited uniformly in disc.
        return k

    # ── Heat source field [W/m³] ───────────────────────────────────────────
    def _Q_soil(self, x: np.ndarray, y: np.ndarray,
                T_cond: float = 90.0) -> np.ndarray:
        """
        Total cable heat Q_cable [W/m] deposited uniformly over a disc of
        radius R_src = duct OD / 2 at each cable centre.
        Q = (Wc + Wsh + Wd) per cable, redistributed to W/m³.
        """
        Q       = np.zeros(x.shape, dtype=float)
        R_disc  = self.duct.outer_diam_m / 2.0
        A_disc  = np.pi * R_disc**2
        Q_cable = self.losses.losses_per_m(self.I, T_cond)   # W/m per cable
        Q_vol   = Q_cable / A_disc                            # W/m³

        for cx, cy in self.cable_centres():
            r = np.sqrt((x - cx)**2 + (y - cy)**2)
            Q[r <= R_disc] += Q_vol

        return Q

    # ── Assemble and solve soil FEA ────────────────────────────────────────
    def solve(self, iterations: int = 4) -> Tuple[np.ndarray, List[float]]:
        """
        Solve soil FEA and compute conductor temperatures via hybrid method.

        Returns
        -------
        T_soil : np.ndarray  – nodal soil temperature field [°C]
        T_cond : list[float] – conductor temperature per cable [°C]
        """
        mesh  = self.build_mesh()
        basis = Basis(mesh, ElementTriP1())
        self._basis = basis

        top_nodes = np.where(np.isclose(mesh.p[1], 0.0, atol=1e-8))[0]
        T_approx  = float(self.inst.max_conductor_temp_C)

        for _it in range(iterations):
            _Ta = T_approx

            @BilinearForm
            def stiff(u, v, w):
                sh = w.x[0].shape
                kv = self._k_soil(w.x[0].ravel(), w.x[1].ravel()).reshape(sh)
                return kv * dot(grad(u), grad(v))

            @LinearForm
            def rhs(v, w):
                sh = w.x[0].shape
                Qv = self._Q_soil(w.x[0].ravel(), w.x[1].ravel(), _Ta).reshape(sh)
                return Qv * v

            K = asm(stiff, basis)
            f = asm(rhs,   basis)

            T_sol = np.zeros(basis.N)
            T_sol[top_nodes] = self.inst.ambient_temp_C
            K_c, f_c, _, I_free = condense(K, f, x=T_sol, D=top_nodes)
            T_sol[I_free] = solve(K_c, f_c)

            # Hybrid correction: T_conductor = T_duct_surface + Q × R_internal
            R_int = self.losses.R_internal_total(self.duct)
            Q_cb  = self.losses.losses_per_m(self.I, T_approx)

            T_cond = []
            for cx, cy in self.cable_centres():
                # T_duct_surface: average nodal temperature on duct outer boundary
                Rdo   = self.duct.outer_diam_m / 2.0
                dists = np.sqrt((mesh.p[0] - cx)**2 + (mesh.p[1] - cy)**2)
                # Nodes within the disc (filled with soil k in FEA)
                inner = dists <= Rdo
                T_ds  = float(T_sol[inner].max()) if np.any(inner) else T_sol[dists.argmin()]
                T_cond.append(T_ds + Q_cb * R_int)

            T_approx = max(T_cond)

        self._T_soil = T_sol
        self._T_cond = T_cond
        return T_sol, T_cond

    # ── Post-processing ────────────────────────────────────────────────────

    def max_conductor_temperature(self) -> float:
        if self._T_cond is None:
            raise RuntimeError("Call solve() first.")
        return max(self._T_cond)

    def conductor_temperatures(self) -> List[float]:
        if self._T_cond is None:
            raise RuntimeError("Call solve() first.")
        return list(self._T_cond)

    def heat_balance_check(self) -> dict:
        """Energy balance verification (TB 963 §6.3.6)."""
        if self._T_soil is None:
            raise RuntimeError("Call solve() first.")
        mesh = self._mesh; p = mesh.p; t = mesh.t
        cx_e = (p[0,t[0]]+p[0,t[1]]+p[0,t[2]])/3
        cy_e = (p[1,t[0]]+p[1,t[1]]+p[1,t[2]])/3
        x1,y1 = p[0,t[0]],p[1,t[0]]; x2,y2 = p[0,t[1]],p[1,t[1]]
        x3,y3 = p[0,t[2]],p[1,t[2]]
        areas  = 0.5*np.abs((x2-x1)*(y3-y1)-(x3-x1)*(y2-y1))
        T_pk   = self.max_conductor_temperature()
        Q_elem = self._Q_soil(cx_e, cy_e, T_pk)
        Q_fea  = float(np.sum(Q_elem * areas))
        Q_iec  = self.inst.n_cables * self.losses.losses_per_m(self.I, T_pk)
        return {"fea_Q_W_per_m": Q_fea, "theory_Q_W_per_m": Q_iec,
                "error_pct": abs(Q_fea - Q_iec) / max(Q_iec, 1e-9) * 100}

    def thermal_resistance_breakdown(self) -> dict:
        """
        Print all thermal resistance components for verification (TB 963 §6.5).
        """
        losses = self.losses
        duct   = self.duct
        inst   = self.inst
        c      = self.cable.conductor
        ins    = self.cable.insulation
        sh     = self.cable.sheath
        ov     = self.cable.oversheath

        T1    = (THERMAL_RESISTIVITY["xlpe"]  / (2*np.pi)) * np.log(ins.outer_diam_m / c.outer_diam_m)
        T2    = (THERMAL_RESISTIVITY["pe"]    / (2*np.pi)) * np.log(ov.outer_diam_m  / sh.outer_diam_m)
        T3    = (1.0/K_AIR / (2*np.pi)) * np.log(duct.inner_diam_m / ov.outer_diam_m)
        T_hdpe = (THERMAL_RESISTIVITY["hdpe"] / (2*np.pi)) * np.log(duct.outer_diam_m / duct.inner_diam_m)
        T4    = (inst.soil_thermal_res / (2*np.pi)) * np.log(4.0 * inst.depth_m / duct.outer_diam_m)
        lam1  = losses.sheath_loss_factor(inst.max_conductor_temp_C)

        return {"T1_insul": T1, "T2_oversheath": T2, "T3_air": T3,
                "T_hdpe_wall": T_hdpe, "T4_soil_self": T4,
                "lam1": lam1, "R_internal": T1+T2+T3+T_hdpe}

    def plot(self, save_path: Optional[str] = None) -> Optional["plt.Figure"]:
        """Temperature contour of soil field + annotated conductor temps (TB 963 §3.7)."""
        if not HAS_MPL or self._T_soil is None:
            return None
        mesh = self._mesh
        tri  = mtri.Triangulation(mesh.p[0], mesh.p[1], mesh.t.T)
        fig, axes = plt.subplots(1, 2, figsize=(16, 7),
                                  gridspec_kw={"width_ratios": [1.2, 1]})

        for ax, xlim, ylim, title in [
            (axes[0], (-self.inst.domain_half_width_m, self.inst.domain_half_width_m),
             (-self.inst.domain_depth_m, 0.5), "Full domain"),
            (axes[1], (-1.8, 1.8), (-1.8, 0.3), "Cable zone (zoom)"),
        ]:
            tc = ax.tricontourf(tri, self._T_soil, levels=30, cmap="plasma")
            ax.tricontour(tri, self._T_soil, levels=10,
                          colors="white", linewidths=0.3, alpha=0.4)
            fig.colorbar(tc, ax=ax, label="T_soil  [°C]")
            for i, (cx, cy) in enumerate(self.cable_centres()):
                Tc = self._T_cond[i]
                ax.plot(cx, cy, "w+", ms=12, mew=2.5)
                if xlim[1] < 5:   # only label in zoom view
                    ax.annotate(f"C{i+1}\n{Tc:.1f}°C",
                                (cx, cy+0.08), color="white",
                                fontsize=8, ha="center")
            # Draw duct circles in zoom view
            if xlim[1] < 5:
                theta = np.linspace(0, 2*np.pi, 80)
                for cx, cy in self.cable_centres():
                    ax.plot(cx + self.duct.outer_diam_m/2*np.cos(theta),
                            cy + self.duct.outer_diam_m/2*np.sin(theta),
                            "w--", lw=0.8, alpha=0.7)
            ax.set_xlim(*xlim); ax.set_ylim(*ylim)
            ax.set_xlabel("x  [m]"); ax.set_ylabel("y  [m]")
            ax.set_title(title)
            if xlim[1] < 5:
                ax.set_aspect("equal")

        fig.suptitle(
            f"CIGRE TB 963  –  FEA Cable Temperature Distribution\n"
            f"I = {self.I:.0f} A  |  T_cond_max = {self.max_conductor_temperature():.1f} °C  |  "
            f"3 × 132 kV XLPE, flat formation, solid bonded\n"
            f"Hybrid method: soil FEA + analytical cable internal resistance",
            fontsize=10,
        )
        fig.tight_layout()
        if save_path:
            fig.savefig(save_path, dpi=150, bbox_inches="tight")
        return fig


# ══════════════════════════════════════════════════════════════════════════════
# Bisection Ampacity Search
# ══════════════════════════════════════════════════════════════════════════════

def find_ampacity_fea(cable: CableParams,
                      inst:  InstallationParams,
                      duct:  DuctParams,
                      I_lo: float = 300.0,
                      I_hi: float = 900.0,
                      tol_A: float = 2.0) -> Tuple[dict, CableRatingFEA]:
    """
    Bisection search for I such that max T_conductor = T_max_permitted.
    Returns (results_dict, final FEA object with plot capability).
    TB 963 §6.5: result compared against IEC analytical ampacity.
    """
    T_target = inst.max_conductor_temp_C
    last_fea = None
    Tp = T_target  # initial guess

    for _ in range(15):
        I_mid = (I_lo + I_hi) / 2.0
        fea   = CableRatingFEA(cable, inst, duct, current_A=I_mid)
        fea.solve(iterations=3)
        Tp = fea.max_conductor_temperature()
        last_fea = fea
        if Tp < T_target:
            I_lo = I_mid
        else:
            I_hi = I_mid
        if (I_hi - I_lo) < tol_A:
            break

    I_amp = (I_lo + I_hi) / 2.0
    I_iec = analytical_ampacity(cable, inst, duct)
    return {
        "fea_ampacity_A":  I_amp,
        "fea_peak_temp_C": Tp,
        "iec_ampacity_A":  I_iec,
        "diff_pct": (I_amp - I_iec) / I_iec * 100 if I_iec > 0 else None,
    }, last_fea


# ══════════════════════════════════════════════════════════════════════════════
# Multi-Cable Configuration  (up to 20 cables, mixed types, arbitrary positions)
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class CableSpec:
    """
    Full specification for one cable in a multi-cable installation.
    Allows different cable types, ducts, depths and x-positions per cable.
    """
    cable:    CableParams  = field(default_factory=CableParams)
    duct:     DuctParams   = field(default_factory=DuctParams)
    x_m:      float        = 0.0      # horizontal position [m]
    depth_m:  float        = 1.0      # burial depth to duct centre [m]
    label:    str          = ""       # e.g. "Phase A" or "Cable 1"
    current_A: float       = 0.0     # 0 = use global circuit current


class MultiCableRatingFEA:
    """
    FEA thermal solver for up to 20 cables with:
      - Different cable types per cable
      - Different duct sizes per cable
      - Arbitrary x-positions and depths (groups, staggered, trefoil, etc.)
      - Per-cable or global current

    Architecture: same hybrid method as CableRatingFEA (TB 963 §3.3).
    The soil mesh is built to cover all cable positions automatically.
    """

    def __init__(self,
                 specs:        List[CableSpec],
                 inst:         InstallationParams,
                 global_current_A: float = 600.0):
        if not HAS_SKFEM:
            raise ImportError("pip install scikit-fem")
        if len(specs) > 20:
            raise ValueError("Maximum 20 cables supported")

        self.specs   = specs
        self.inst    = inst
        self.I_global = global_current_A

        # Per-cable effective current
        self.currents = [
            s.current_A if s.current_A > 0 else global_current_A
            for s in specs
        ]

        # Per-cable IEC loss calculators
        self.losses = [IEC60287Losses(s.cable, inst) for s in specs]

        self._T_soil  = None
        self._T_cond  = None
        self._mesh    = None
        self._basis   = None

    def cable_centres(self) -> List[Tuple[float, float]]:
        return [(s.x_m, -s.depth_m) for s in self.specs]

    # ── Auto-sizing mesh to cover all cables ──────────────────────────────
    def build_mesh(self) -> "MeshTri":
        centres = self.cable_centres()
        xs_pos  = [c[0] for c in centres]
        ys_pos  = [c[1] for c in centres]  # negative depths

        W = self.inst.domain_half_width_m
        D = self.inst.domain_depth_m
        dx = 0.010   # 10 mm fine resolution

        # Fine zone: cover all cable x-positions with 0.20 m margin each side
        x_lo = min(xs_pos) - 0.20
        x_hi = max(xs_pos) + 0.20
        x_cable = np.arange(x_lo, x_hi + dx/2, dx)
        x_left  = np.linspace(-W, x_cable[0],  35, endpoint=False)
        x_right = np.linspace(x_cable[-1], W,  35)[1:]
        xs = np.concatenate([x_left, x_cable, x_right])

        # Fine zone in y: cover all depths with 0.30 m margin
        y_lo = min(ys_pos) - 0.30
        y_near = np.arange(y_lo, 0.0 + dx/2, dx)
        y_deep = np.linspace(-D, y_near[0], 35, endpoint=False)
        ys = np.concatenate([y_deep, y_near])

        X, Y = np.meshgrid(xs, ys)
        pts  = np.column_stack([X.ravel(), Y.ravel()])
        nx_m, ny_m = len(xs) - 1, len(ys) - 1

        def vid(i, j): return j * (nx_m + 1) + i
        tris = []
        for j in range(ny_m):
            for i in range(nx_m):
                a, b = vid(i, j),     vid(i+1, j)
                c, d = vid(i, j+1),   vid(i+1, j+1)
                tris.append([a, b, d])
                tris.append([a, d, c])

        self._mesh = MeshTri(pts.T, np.array(tris, dtype=np.int32).T)
        return self._mesh

    # ── Soil k field ──────────────────────────────────────────────────────
    def _k_soil(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        inst = self.inst
        k = np.full(x.shape, 1.0 / inst.soil_thermal_res, dtype=float)
        k[y >= -inst.asphalt_depth_m] = 1.0 / inst.asphalt_thermal_res

        # Backfill: bounding box covering all ducts
        centres = self.cable_centres()
        if centres:
            xs_all = [c[0] for c in centres]
            x_bank_lo = min(xs_all) - self.inst.duct_bank_width_m / 2
            x_bank_hi = max(xs_all) + self.inst.duct_bank_width_m / 2
            y_bank_hi = -inst.asphalt_depth_m
            y_bank_lo = -(inst.depth_m + inst.duct_bank_height_m / 2.0)
            bx = (x >= x_bank_lo) & (x <= x_bank_hi)
            by = (y <= y_bank_hi) & (y >= y_bank_lo)
            k[bx & by] = 1.0 / inst.backfill_thermal_res

        return k

    # ── Heat source field ─────────────────────────────────────────────────
    def _Q_soil(self, x: np.ndarray, y: np.ndarray,
                T_approx: float = 90.0) -> np.ndarray:
        Q = np.zeros(x.shape, dtype=float)
        for i, (spec, loss, I_cab) in enumerate(
                zip(self.specs, self.losses, self.currents)):
            cx, cy = spec.x_m, -spec.depth_m
            R_disc = spec.duct.outer_diam_m / 2.0
            A_disc = np.pi * R_disc**2
            Q_cab  = loss.losses_per_m(I_cab, T_approx)
            Q_vol  = Q_cab / A_disc
            r = np.sqrt((x - cx)**2 + (y - cy)**2)
            Q[r <= R_disc] += Q_vol
        return Q

    # ── Solve ─────────────────────────────────────────────────────────────
    def solve(self, iterations: int = 4) -> Tuple[np.ndarray, List[float]]:
        mesh  = self.build_mesh()
        basis = Basis(mesh, ElementTriP1())
        self._basis = basis

        top_nodes = np.where(np.isclose(mesh.p[1], 0.0, atol=1e-8))[0]
        T_approx  = float(self.inst.max_conductor_temp_C)

        for _it in range(iterations):
            _Ta = T_approx

            @BilinearForm
            def stiff(u, v, w):
                sh = w.x[0].shape
                kv = self._k_soil(w.x[0].ravel(), w.x[1].ravel()).reshape(sh)
                return kv * dot(grad(u), grad(v))

            @LinearForm
            def rhs(v, w):
                sh = w.x[0].shape
                Qv = self._Q_soil(w.x[0].ravel(), w.x[1].ravel(), _Ta).reshape(sh)
                return Qv * v

            K = asm(stiff, basis)
            f = asm(rhs,   basis)

            T_sol = np.zeros(basis.N)
            T_sol[top_nodes] = self.inst.ambient_temp_C
            K_c, f_c, _, I_free = condense(K, f, x=T_sol, D=top_nodes)
            T_sol[I_free] = solve(K_c, f_c)

            T_cond = []
            for spec, loss, I_cab in zip(self.specs, self.losses, self.currents):
                cx, cy = spec.x_m, -spec.depth_m
                R_int = loss.R_internal_total(spec.duct)
                Q_cb  = loss.losses_per_m(I_cab, T_approx)
                Rdo   = spec.duct.outer_diam_m / 2.0
                dists = np.sqrt((mesh.p[0] - cx)**2 + (mesh.p[1] - cy)**2)
                inner = dists <= Rdo
                T_ds  = float(T_sol[inner].max()) if np.any(inner) else T_sol[dists.argmin()]
                T_cond.append(T_ds + Q_cb * R_int)

            T_approx = max(T_cond)

        self._T_soil = T_sol
        self._T_cond = T_cond
        return T_sol, T_cond

    def max_conductor_temperature(self) -> float:
        if self._T_cond is None:
            raise RuntimeError("Call solve() first.")
        return max(self._T_cond)

    def conductor_temperatures(self) -> List[float]:
        if self._T_cond is None:
            raise RuntimeError("Call solve() first.")
        return list(self._T_cond)

    def heat_balance_check(self) -> dict:
        if self._T_soil is None:
            raise RuntimeError("Call solve() first.")
        mesh = self._mesh; p = mesh.p; t = mesh.t
        cx_e = (p[0,t[0]]+p[0,t[1]]+p[0,t[2]])/3
        cy_e = (p[1,t[0]]+p[1,t[1]]+p[1,t[2]])/3
        x1,y1 = p[0,t[0]],p[1,t[0]]; x2,y2 = p[0,t[1]],p[1,t[1]]
        x3,y3 = p[0,t[2]],p[1,t[2]]
        areas  = 0.5*np.abs((x2-x1)*(y3-y1)-(x3-x1)*(y2-y1))
        T_pk   = self.max_conductor_temperature()
        Q_elem = self._Q_soil(cx_e, cy_e, T_pk)
        Q_fea  = float(np.sum(Q_elem * areas))
        Q_iec  = sum(
            loss.losses_per_m(I_cab, T_pk)
            for loss, I_cab in zip(self.losses, self.currents)
        )
        return {"fea_Q_W_per_m": Q_fea, "theory_Q_W_per_m": Q_iec,
                "error_pct": abs(Q_fea - Q_iec) / max(Q_iec, 1e-9) * 100}

    def plot(self, save_path=None):
        """
        Save TWO separate PNG files:
          save_path          -> landscape full-domain plot (wide 2:1 aspect)
          save_path (zoom)   -> portrait cable-zone zoom plot (black text)
        The zoom path is derived by inserting "_zoom" before the extension.
        Returns (fig_wide, fig_zoom).
        """
        if not HAS_MPL or self._T_soil is None:
            return None, None
        import matplotlib.tri as mtri
        mesh    = self._mesh
        centres = self.cable_centres()
        tri     = mtri.Triangulation(mesh.p[0], mesh.p[1], mesh.t.T)

        xs_all = [c[0] for c in centres]
        ys_all = [c[1] for c in centres]
        x_mid  = (max(xs_all) + min(xs_all)) / 2
        x_span = max(max(xs_all) - min(xs_all) + 0.6, 1.2)

        n     = len(self.specs)
        T_max = self.max_conductor_temperature()
        title_str = (f"FEA Temperature Distribution  /  "
                     f"I = {self.I_global:.0f} A  /  "
                     f"T_max = {T_max:.1f} °C  /  {n} cables")

        # ── Figure 1: full domain (landscape, dark background) ────────────────
        fig1, ax1 = plt.subplots(figsize=(16, 7), facecolor="#1C2833")
        ax1.set_facecolor("#1C2833")
        tc1 = ax1.tricontourf(tri, self._T_soil, levels=30, cmap="plasma")
        ax1.tricontour(tri, self._T_soil, levels=10,
                       colors="white", linewidths=0.3, alpha=0.4)
        cb1 = fig1.colorbar(tc1, ax=ax1, label="T [°C]")
        cb1.ax.yaxis.label.set_color("white")
        cb1.ax.tick_params(colors="white")
        for i, (spec, Tc) in enumerate(zip(self.specs, self._T_cond)):
            ax1.plot(spec.x_m, -spec.depth_m, "w+", ms=10, mew=2)
        ax1.set_xlim(-self.inst.domain_half_width_m, self.inst.domain_half_width_m)
        ax1.set_ylim(-self.inst.domain_depth_m, 0.5)
        ax1.set_xlabel("x [m]", color="white")
        ax1.set_ylabel("y [m]", color="white")
        ax1.tick_params(colors="white")
        ax1.set_title("Full Domain", color="white", fontsize=11)
        fig1.suptitle(title_str, fontsize=10, color="white")
        fig1.tight_layout()
        if save_path:
            fig1.savefig(save_path, dpi=150, bbox_inches="tight",
                         facecolor=fig1.get_facecolor())

        # ── Figure 2: cable-zone zoom (portrait, WHITE background, black text) ─
        zoom_w  = x_span + 0.2
        zoom_h  = max(1.5, abs(min(ys_all)) + 0.8)
        # Portrait: taller than wide
        fig2_w  = 8.0
        fig2_h  = min(11.0, max(8.0, fig2_w * zoom_h / zoom_w))
        fig2, ax2 = plt.subplots(figsize=(fig2_w, fig2_h), facecolor="white")
        ax2.set_facecolor("white")
        tc2 = ax2.tricontourf(tri, self._T_soil, levels=30, cmap="plasma")
        # No dotted contour lines on zoom plot (cleaner with white background)
        cb2 = fig2.colorbar(tc2, ax=ax2, label="T [°C]")
        cb2.ax.yaxis.label.set_color("black")
        cb2.ax.tick_params(colors="black")
        for i, (spec, Tc) in enumerate(zip(self.specs, self._T_cond)):
            ax2.plot(spec.x_m, -spec.depth_m, "k+", ms=12, mew=2)
            lbl = spec.label or f"C{i+1}"
            ax2.annotate(
                f"{lbl}\n{Tc:.1f}°C",
                (spec.x_m, -spec.depth_m + 0.06),
                color="black", fontsize=8, ha="center", fontweight="bold"
            )
            theta = np.linspace(0, 2*np.pi, 60)
            ax2.plot(spec.x_m + spec.duct.outer_diam_m/2*np.cos(theta),
                     -spec.depth_m + spec.duct.outer_diam_m/2*np.sin(theta),
                     "k--", lw=0.7, alpha=0.6)
        ax2.set_xlim(x_mid - x_span/2 - 0.1, x_mid + x_span/2 + 0.1)
        ax2.set_ylim(min(ys_all) - 0.5, 0.3)
        ax2.set_aspect("equal")
        ax2.set_xlabel("x [m]", color="black")
        ax2.set_ylabel("y [m]", color="black")
        ax2.tick_params(colors="black")
        for spine in ax2.spines.values():
            spine.set_edgecolor("black")
        ax2.set_title("Cable Zone  (close-up)", color="black", fontsize=11)
        fig2.suptitle(title_str, fontsize=10, color="black")
        fig2.tight_layout()
        if save_path:
            zoom_path = save_path.replace(".png", "_zoom.png")
            fig2.savefig(zoom_path, dpi=150, bbox_inches="tight",
                         facecolor="white")

        plt.close(fig1)
        plt.close(fig2)
        return fig1, fig2


def find_ampacity_multi(specs:     List[CableSpec],
                        inst:      InstallationParams,
                        I_lo:      float = 200.0,
                        I_hi:      float = 900.0,
                        tol_A:     float = 2.0) -> Tuple[dict, MultiCableRatingFEA]:
    """
    Bisection ampacity search for multi-cable configurations.
    All cables carry the same global current unless per-cable current is set.
    """
    T_target = inst.max_conductor_temp_C
    last_fea = None
    Tp = T_target

    for _ in range(15):
        I_mid = (I_lo + I_hi) / 2.0
        fea   = MultiCableRatingFEA(specs, inst, global_current_A=I_mid)
        fea.solve(iterations=3)
        Tp = fea.max_conductor_temperature()
        last_fea = fea
        if Tp < T_target:
            I_lo = I_mid
        else:
            I_hi = I_mid
        if (I_hi - I_lo) < tol_A:
            break

    I_amp = (I_lo + I_hi) / 2.0
    # IEC benchmark uses first cable as reference
    I_iec = analytical_ampacity(specs[0].cable, inst, specs[0].duct)
    return {
        "fea_ampacity_A":  I_amp,
        "fea_peak_temp_C": Tp,
        "iec_ampacity_A":  I_iec,
        "diff_pct": (I_amp - I_iec) / I_iec * 100 if I_iec > 0 else None,
    }, last_fea
