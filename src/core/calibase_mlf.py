# calibase_mlf.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * Calibase.MLF is the wrapper for calibrating the MACRO MLF
# *   %1 - mod or v# for the source code to be used
# *=============================================================================*


from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import (
    Card,
    Else,
    If,
    Loop,
    Model,
    Number,
    Options,
    Ord,
    Parameter,
    Set,
    Smax,
    SpecialValues,
    Sum,
)
from gamspy.math import Max, Round, abs, log

from core.base_class import GamsClass
from core.ddfupd_msa import ddfupd_msa_GP
from core.solve_mod import solver_for_method, write_run_solver_options

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class CalibaseMlf(GamsClass):
    """Translation unit for calibase.mlf."""

    # Instance attributes
    module_name: str = "calibase_mlf"
    gams_source: str = "calibase.mlf"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: str = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.arg1 = arg1
        self.compile()

    def compile(self) -> None:
        g = self.tc
        m = g.container
        self.tc.enqueue(self.exec1)
        g.mce = Model(
            m,
            name="MCE",
            problem="NLP",
            sense="MAX",
            objective=g.VAR_UTIL,
            equations=[
                g.eq_util,
                g.eq_prod_y,
                g.eq_akl,
                g.eq_labor,
                g.eq_kncap,
                g.eq_mcap,
                g.eq_tmc,
                g.eq_dd,
                g.eq_ivecbnd,
                g.eq_escost,
                g.eq_trdbal,
            ],
        )
        self.tc.enqueue(self.exec2)
        g.loops = Set(m, name="LOOPS", records=["NWT", "DDF", "GDP"])
        g.gdploss = Parameter(
            m, name="GDPLOSS", domain=[g.Reg, g.tp], description="GDP losses in percent"
        )
        g.msa_err = Parameter(m, name="MSA_ERR", domain=[g.niter, g.loops, g.Reg])
        g.tm_tol = Parameter(
            m,
            name="TM_TOL",
            domain=[g.item],
            records=[("CAL", 1e-05), ("MST", 1e-07), ("DEM", 0), ("EQUIL", 1)],
        )
        g.errdem = Parameter(m, name="ERRDEM", records=0)
        g.errgdp = Parameter(m, name="ERRGDP", records=0)
        g.doiter = Parameter(m, name="DOITER", records=1)
        self.tc.enqueue(self.exec3)

    def exec1(self: CalibaseMlf) -> None:
        g = self.tc
        g.tm_ycheck[g.r] = g.tm_ivetol[g.r]
        g.tm_ivetol[g.r] = Max(1.0, g.tm_ivetol[g.r])

    def exec2(self: CalibaseMlf) -> None:
        # OPTION SOLPRINT=OFF,SOLVELINK=1; OPTION SOLVEOPT=MERGE,BRATIO=0.25;
        # MCE.LIMROW=0; MCE.LIMCOL=0;
        # SOLVELINK=1 has no GAMSPy equivalent (only disk=2/memory=5) and does
        # not affect results. MCE.MODELSTAT/SOLVESTAT=0 only reset status
        # attributes that GAMSPy sets on every solve().
        # MCE.OPTFILE=1; -- MCE solves (all USING NLP) read the NLP solver's .opt file
        self.mce_solver_options = write_run_solver_options(
            self.tc, solver_for_method(self.tc, "NLP")
        )
        self.mce_options = Options(
            report_solution=0,
            merge_strategy="merge",
            basis_detection_threshold=0.25,
            equation_listing_limit=0,
            variable_listing_limit=0,
        )

    def exec3(self: CalibaseMlf) -> None:
        g = self.tc
        g.tm_gdp[g.Mr, g.t] = g.tm_gdpgoal[g.Mr, g.t]
        g.par_y[g.Mr, g.t] = g.tm_gdpgoal[g.Mr, g.t]
        g.tm_growv[g.r, g.t] = g.tm_gr[g.r, g.t]
        g.par_grgdp[g.r, g.t] = g.tm_gr[g.r, g.t]
        g.par_mc[g.r, g.t, g.Dm].where[g.tm_dem[g.r, g.t, g.Dm]] = g.tm_dmc[
            g.r, g.t, g.Dm
        ]
        g.Mreg[g.Mr] = True
        g.tm_nwt[g.Mr] = 1.0
        g.tm_hdf[g.Mr, g.t] = 1.0
        g.VAR_NTX.fx[g.Mr, g.Pp] = 0.0
        # OPTION DECIMALS=5; display-only, no GAMSPy equivalent
        g.doiter[...] = Number(1.0).where[Card(g.Mr)]
        with Loop(g.niter.where[g.doiter]):
            ddfupd_msa_GP(g)
            with If(Ord(g.niter) < 5.0):
                with Loop(g.Mreg):
                    g.Mr[g.r] = False
                    g.Mr[g.r[g.Mreg]] = True
                    g.mce.solve(
                        options=self.mce_options,
                        solver_options=self.mce_solver_options,
                    )
                g.Mr[g.r[g.Mreg]] = True
            with Else():
                g.mce.solve(
                    options=self.mce_options,
                    solver_options=self.mce_solver_options,
                )
            g.tm_gdp[g.r, g.t] = g.VAR_C.l[g.r, g.t] + g.VAR_INV.l[g.r, g.t]
            g.par_grgdp[g.Mr[g.r], g.tp[g.t - 1]] = 100.0 * (
                ((g.tm_gdp[g.r, g.t] / g.tm_gdp[g.r, g.tp]) ** (1.0 / g.nyper[g.tp]))
                - 1.0
            )
            g.par_y[g.r, g.t] = (
                g.VAR_C.l[g.r, g.t]
                + g.VAR_INV.l[g.r, g.t]
                + g.VAR_EC.l[g.r, g.t]
                + g.VAR_NTX.l[g.r, g.t].where[(~(g.tb[g.t]))]
            )
            g.par_mc[g.Mr[g.r], g.Pp[g.t], g.Dm[g.c]] = (
                Max(
                    abs(g.VAR_SP.m[g.r, g.t, g.c] * g.tm_scale_nrg),
                    abs(g.eq_dd.m[g.r, g.t, g.c]),
                )
                / Max(g.eq_escost.m[g.r, g.t], -g.VAR_EC.m[g.r, g.t])
                / g.tm_scale_cst
            )
            g.msa_err[g.niter, "DDF", g.Mr[g.r]] = Smax(
                [g.t, g.Dm[g.c]],
                abs(g.tm_dem[g.r, g.t, g.c] - g.VAR_DEM.l[g.r, g.t, g.c])
                / g.tm_dem[g.r, g.t, g.c],
            )
            g.msa_err[g.niter, "GDP", g.Mr[g.r]] = Smax(
                g.t,
                abs(g.tm_gdpgoal[g.r, g.t] - g.tm_gdp[g.r, g.t])
                / g.tm_gdpgoal[g.r, g.t],
            )
            g.errdem[...] = Smax(g.Mr, g.msa_err[g.niter, "DDF", g.Mr])
            g.errgdp[...] = Smax(g.Mr, g.msa_err[g.niter, "GDP", g.Mr])
            with If(Max(g.errdem, g.errgdp) < g.tm_tol["CAL"] * Ord(g.niter)):
                g.doiter[...] = 0.0
        print(g.msa_err.records)
        g.tm_tol["DEM"] = g.errdem / 300.0
        g.tm_tol["GDP"] = g.errgdp / 300.0
        # * Prepare for Negishi iterations, relax trades
        g.VAR_NTX.up[g.Mr, g.Pp] = SpecialValues.POSINF
        g.VAR_NTX.lo[g.Mr, g.Pp] = SpecialValues.NEGINF
        g.msa_err.setRecords(None)
        # * Calculate initial Negishi weights based on regional GDP
        g.tm_nwt[g.Mr[g.r]] = Sum(g.tp, g.tm_gdpgoal[g.r, g.tp] * g.tm_dfact[g.r, g.tp])
        g.z[...] = Sum(g.Mr[g.r], g.tm_nwt[g.r])
        g.tm_nwt[g.Mr[g.r]] = g.tm_nwt[g.r] / g.z
        g.doiter[...] = Number(1.0).where[Card(g.Mr)]
        with Loop(g.niter.where[g.doiter]):
            # OPTION BRATIO=0.25,SOLVEOPT=REPLACE;
            g.mce.solve(
                options=self.mce_options.model_copy(
                    update={"merge_strategy": "replace"}
                ),
                solver_options=self.mce_solver_options,
            )
            # *-- Calculate Macro parameters
            g.tm_udf[g.r, g.t] = g.tm_hdf[g.r, g.t]
            g.tm_hdf[g.r, g.t] = g.coef_pvt[g.r, g.t]
            with Loop(g.Pp[g.t - 1]):
                g.tm_hdf[g.Mr[g.r], g.t] = (
                    g.tm_hdf[g.r, g.Pp]
                    * g.eq_escost.m[g.r, g.t]
                    / g.eq_escost.m[g.r, g.Pp]
                )
            g.z[...] = Round(g.tm_defval["USEHDF"])
            g.tm_hdf[g.r, g.t] = (
                g.tm_udf[g.r, g.t]
                * (g.tm_hdf[g.r, g.t] / g.coef_pvt[g.r, g.t]) ** Number(0.5).where[g.z]
            )
            g.tm_gdp[g.Mr[g.r], g.Pp] = (
                g.VAR_C.l[g.r, g.Pp] + g.VAR_INV.l[g.r, g.Pp] + g.VAR_NTX.l[g.r, g.Pp]
            )
            g.par_grgdp[g.Mr[g.r], g.tp[g.t - 1]] = 100.0 * (
                ((g.tm_gdp[g.r, g.t] / g.tm_gdp[g.r, g.tp]) ** (1.0 / g.nyper[g.tp]))
                - 1.0
            )
            g.par_y[g.r, g.t] = (
                g.VAR_C.l[g.r, g.t]
                + g.VAR_INV.l[g.r, g.t]
                + g.VAR_EC.l[g.r, g.t]
                + g.VAR_NTX.l[g.r, g.t].where[(~(g.tb[g.t]))]
            )
            g.par_mc[g.Mr[g.r], g.Pp[g.t], g.Dm[g.c]] = (
                Max(
                    abs(g.VAR_SP.m[g.r, g.t, g.c] * g.tm_scale_nrg),
                    abs(g.eq_dd.m[g.r, g.t, g.c]),
                )
                / Max(g.eq_escost.m[g.r, g.t], -g.VAR_EC.m[g.r, g.t])
                / g.tm_scale_cst
                / g.tm_hdf[g.r, g.t]
            )
            g.msa_err[g.niter, "DDF", g.Mr[g.r]] = Smax(
                [g.t[g.tt + 1], g.Dm[g.c]],
                abs(g.tm_dem[g.r, g.t, g.c] - g.VAR_DEM.l[g.r, g.t, g.c])
                / g.tm_dem[g.r, g.t, g.c],
            )
            g.msa_err[g.niter, "GDP", g.Mr[g.r]] = Smax(
                g.t,
                abs(g.tm_gdpgoal[g.r, g.t] - g.tm_gdp[g.r, g.t])
                / g.tm_gdpgoal[g.r, g.t],
            )
            g.errdem[...] = Smax(g.Mr, g.msa_err[g.niter, "DDF", g.Mr])
            # DISPLAY ERRDEM; per-iteration display, no GAMSPy equivalent inside Loop
            g.errgdp[...] = Smax(g.Mr, g.msa_err[g.niter, "GDP", g.Mr])
            g.dfunc[...] = (
                (g.errgdp > 1.5 * g.tm_tol["GDP"]) + (g.errdem > 1.5 * g.tm_tol["DEM"])
            ) * (Max(g.errdem, g.errgdp) > g.tm_tol["MST"])
            # *-- Calculate deflators and new Negishi weights
            with Loop(g.tb[g.t - 1]):
                g.my_array[g.Pp] = abs(g.eq_trdbal.m[g.Pp] / g.eq_trdbal.m[g.t])
            g.tm_nwt[g.Mr[g.r]] = Sum(
                g.Pp,
                g.my_array[g.Pp] * g.VAR_C.l[g.r, g.Pp]
                + g.my_array[g.Pp] * g.VAR_NTX.l[g.r, g.Pp],
            )
            g.tm_nwt[g.Mr] = g.tm_nwt[g.Mr] / Sum(g.Reg, g.tm_nwt[g.Reg])
            g.tm_nwtit[g.niter, g.Mr] = g.tm_nwt[g.Mr]
            with If(Card(g.Mr) == 1.0):
                g.tm_tol["EQUIL"] = 0.0
            with Else():
                g.tm_tol["EQUIL"] = Sum(
                    g.Mr, abs(g.tm_nwtit[g.niter - 1, g.Mr] - g.tm_nwt[g.Mr])
                )
            g.msa_err[g.niter, "NWT", g.Mr] = g.tm_tol["EQUIL"]
            with If(g.dfunc):
                g.tm_tol["EQUIL"] = 1.0
            with If(
                (g.tm_tol["EQUIL"] <= g.tm_tol["MST"]) | (Ord(g.niter) == Card(g.niter))
            ):
                g.doiter[...] = 0.0
            with If(g.doiter):
                # *-- Recalibrate DDF factors
                ddfupd_msa_GP(g)
                g.tm_dfact[g.r, g.Pp] = g.tm_dfact[g.r, g.Pp] / g.tm_hdf[g.r, g.Pp]
        g.gdploss[g.Mr, g.tp] = (
            100.0
            * (g.tm_gdpgoal[g.Mr, g.tp] - g.tm_gdp[g.Mr, g.tp])
            / g.tm_gdpgoal[g.Mr, g.tp]
        )
        g.tm_ddf_dm[g.Mr, g.tp, g.Dm] = (
            g.VAR_DEM.l[g.Mr, g.tp, g.Dm] / g.tm_dem[g.Mr, g.tp, g.Dm]
        )

        print(g.msa_err.records)
        print(g.gdploss.records)
        print(g.errdem.records)
        print(g.errgdp.records)
        # * Calculate IVETOL for policy run
        g.tm_ivetol[g.Mr[g.r]] = Max(
            g.tm_ycheck[g.r],
            Smax(
                g.Pp.where[(g.tm_l[g.r, g.Pp] > 1.0)],
                log((g.VAR_INV.l[g.r, g.Pp] + g.VAR_EC.l[g.r, g.Pp]) / g.tm_y0[g.r])
                / log(g.tm_l[g.r, g.Pp]),
            )
            + 0.005,
        )
