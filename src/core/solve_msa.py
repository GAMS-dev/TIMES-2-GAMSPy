# solve_msa.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * Solve.MSA is the wrapper for solving the soft-linked standalone MACRO
# *   arg1 - mod or v# for the source code to be used

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

from gamspy import (
    Card,
    Domain,
    Else,
    ElseIf,
    If,
    Loop,
    Model,
    Ord,
    Parameter,
    Problem,
    Set,
    Smax,
    SpecialValues,
    Sum,
)
from gamspy.math import Max, Min, Round, abs, aggregate, log

from core.base_class import GamsClass
from core.clearsol_stp import clearsol_stp_GP
from core.ddfupd_msa import ddfupd_msa_GP
from core.preppm_msa import preppm_msa_label_tolp_GP
from core.rptlite_rpt import RptliteRpt, RptliteRptConfig
from core.solprep_msa import SolprepMsaConfig, solprep_msa_GP
from core.solve_mod import solver_for_method, write_run_solver_options
from core.writeddf_msa import writeddf_msa

if TYPE_CHECKING:
    from gamspy import Number
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from core.utils import SET_OR_ALIAS, SowGPType, TpulseType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class SolveMsa(GamsClass):
    """Translation unit for solve.msa."""

    # Instance attributes
    module_name: str = "solve_msa"
    gams_source: str = "solve.msa"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: str = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.arg1 = arg1  # Never used
        self.compile()

    def compile(self) -> None:
        if self.env.msa == "CSA":
            self.tc.enqueue(self.exec_tm_ycheck)

        self.comp1(is_tm_catt_defined=self.tc.defined("TM_CATT"))
        self.tc.enqueue(self.comp1_seed)

        if self.env.msa.upper() == "MSA":
            # POLICY
            self.tc.enqueue(self.exec_policy)
        else:
            self.tc.enqueue(self.exec2)
            if self.env.objann.upper() == "YES":
                self.tc.enqueue(
                    self.exec3,
                    msa=self.env.msa,
                    v=self.env.v,
                    pgprim=self.env.pgprim,
                    sow=self.env.sow_GP,
                    rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
                    stages=self.env.stages,
                    etl=self.env.etl,
                    invlif=self.env.invlif,
                    anncost=self.env.anncost,
                    sysprefix=self.env.sysprefix,
                    tpulse=self.env.tpulse_GP,
                    is_vnret_defined=self.tc.defined("VNRET"),
                    varv=self.env.varv_GP,
                    sws=self.env.sws_GP,
                    varm=self.env.varm_GP,
                    is_obj_combal_defined=self.tc.defined("OBJ_COMBAL"),
                    var=self.env.var,
                    vart=self.env.vart_GP,
                    micro=self.env.micro,
                    is_mi_agc_defined=self.tc.defined("MI_AGC"),
                    capjd=self.env.capjd_GP,
                    capwd=self.env.capwd_GP,
                    timesed=self.env.timesed,
                    obj=self.env.obj,
                    varcost=self.env.varcost,
                    is_tm_catt_defined=self.tc.defined("TM_CATT"),
                    is_dam_cost_defined=self.tc.defined("DAM_COST"),
                    solveda=self.env.solveda,
                    objann=self.env.objann,
                    dflbl=self.env.dflbl,
                    bencost=self.env.bencost,
                    discshift=self.env.discshift,
                )

        # NEGISHI
        self.tc.enqueue(
            self.exec_negishi_iteration,
            msa=self.env.msa,
            is_tm_catt_defined=self.tc.defined("TM_CATT"),
            var=self.env.var,
            sow=self.env.sow_GP,
            eq=self.env.eq,
            swt=self.env.swt_GP,
            cli=self.env.cli,
            abs_=self.env.abs,
            macro=self.env.macro,
            stages=self.env.stages,
            v=self.env.v,
            pgprim=self.env.pgprim,
            rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
            etl=self.env.etl,
            invlif=self.env.invlif,
            anncost=self.env.anncost,
            sysprefix=self.env.sysprefix,
            tpulse=self.env.tpulse_GP,
            is_vnret_defined=self.tc.defined("VNRET"),
            varv=self.env.varv_GP,
            sws=self.env.sws_GP,
            varm=self.env.varm_GP,
            is_obj_combal_defined=self.tc.defined("OBJ_COMBAL"),
            vart=self.env.vart_GP,
            micro=self.env.micro,
            is_mi_agc_defined=self.tc.defined("MI_AGC"),
            capjd=self.env.capjd_GP,
            capwd=self.env.capwd_GP,
            timesed=self.env.timesed,
            obj=self.env.obj,
            varcost=self.env.varcost,
            is_dam_cost_defined=self.tc.defined("DAM_COST"),
            solveda=self.env.solveda,
            objann=self.env.objann,
            dflbl=self.env.dflbl,
            bencost=self.env.bencost,
            discshift=self.env.discshift,
        )

        self.env.set_scoped("solveda", "1")
        self.include(
            RptliteRpt(
                self.tc,
                self.env,
                config=RptliteRptConfig(arg4="NO"),
            )
        )

        if self.env.qsf.upper() == "YES":
            self.tc.enqueue(
                solprep_msa_GP,
                module=self,
                cc=SolprepMsaConfig(arg1="OUT"),
                msa=self.env.msa,
                v=self.env.v,
                pgprim=self.env.pgprim,
                sow=self.env.sow_GP,
                stages=self.env.stages,
                etl=self.env.etl,
                invlif=self.env.invlif,
                anncost=self.env.anncost,
                sysprefix=self.env.sysprefix,
                tpulse=self.env.tpulse_GP,
                varv=self.env.varv_GP,
                sws=self.env.sws_GP,
                varm=self.env.varm_GP,
                var=self.env.var,
                vart=self.env.vart_GP,
                micro=self.env.micro,
                capjd=self.env.capjd_GP,
                capwd=self.env.capwd_GP,
                timesed=self.env.timesed,
                obj=self.env.obj,
                varcost=self.env.varcost,
                solveda=self.env.solveda,
                objann=self.env.objann,
                dflbl=self.env.dflbl,
                bencost=self.env.bencost,
                discshift=self.env.discshift,
                rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
                is_vnret_defined=self.tc.defined("VNRET"),
                is_obj_combal_defined=self.tc.defined("OBJ_COMBAL"),
                is_mi_agc_defined=self.tc.defined("MI_AGC"),
                is_tm_catt_defined=self.tc.defined("TM_CATT"),
                is_dam_cost_defined=self.tc.defined("DAM_COST"),
            )

        if self.env.msa.upper() != "CSA":
            return

        self.tc.enqueue(self.exec_calc_ivetol)

        self.tc.enqueue(self.exec_writeddf_msa)

    def exec_writeddf_msa(self) -> None:
        self.tc.add_gams_code(
            module=self,
            phase="run",
            code=writeddf_msa(arg1="MSADDF", arg2="PAR_GRGDP"),
        )

    def exec_tm_ycheck(self) -> None:
        g = self.tc
        g.tm_ycheck[g.r] = g.tm_ivetol[g.r]
        g.tm_ivetol[g.r] = Max(1.0, g.tm_ivetol[g.r])

    def comp1(self: SolveMsa, is_tm_catt_defined: bool) -> None:
        g = self.tc
        m = g.container
        # * Abort execution if execute errors
        # ABORT$EXECERROR -- GAMSPy raises on execution errors itself
        # OPTION SOLPRINT = OFF; -- report_solution=0 on every solve below
        # OPTION SOLVELINK = 1; -- solver process/memory handling only; GAMSPy
        # has no SOLVELINK=1 (solve_link_type offers only disk=2/memory=5)
        # OPTION DECIMALS = 5; -- display-only, no GAMSPy equivalent

        equations = [
            g.eq_util,
            g.eq_conso,
            g.eq_prod_y,
            g.eq_mcap,
            g.eq_tmc,
            g.eq_dd,
            g.eq_ivecbnd,
            g.eq_escost,
            g.eq_trdbal,
        ]
        if is_tm_catt_defined:
            equations += [
                g.eq_ccdm,
                g.eq_clitot,
                g.eq_cliconc,
                g.eq_clitemp,
                g.eq_clibeoh,
            ]
        g.mce = Model(
            m,
            name="MCE",
            equations=equations,
            problem="NLP",
            sense="MAX",
            objective=g.VAR_UTIL,
        )
        # MCE.MODELSTAT=0; MCE.SOLVESTAT=0; -- GAMSPy sets both on every solve()
        # MCE.OPTFILE=1; -- MCE solves (all USING NLP) read the NLP solver's .opt file
        self.mce_solver_options = write_run_solver_options(
            g, solver_for_method(g, "NLP")
        )

        g.loops = Set(m, name="LOOPS", records=["NWT", "DDF", "GDP"])
        g.gdploss = Parameter(
            m,
            name="GDPLOSS",
            domain=[g.miter, g.Reg, g.tp],
            description="GDP losses in percent",
        )
        g.msa_err = Parameter(
            m, name="MSA_ERR", domain=[g.miter, g.niter, g.loops, g.Reg]
        )
        g.tm_tol = Parameter(
            m,
            name="TM_TOL",
            domain=[g.item],
            records=[
                ("CAL", 7e-07),
                ("MST", 1e-05),
                ("BND", 0.5),
                ("TIG", 0.6),
                ("DEM", 0),
                ("EQUIL", 1),
            ],
        )
        g.errdem = Parameter(m, name="ERRDEM", records=0)
        g.errgdp = Parameter(m, name="ERRGDP", records=0)
        g.tm_cal = Parameter(m, name="TM_CAL", records=1)
        g.doiter = Parameter(m, name="DOITER", records=1)

    def comp1_seed(self: SolveMsa) -> None:
        g = self.tc
        g.tm_gdp[g.Mr[g.r], g.t] = g.tm_gdpgoal[g.r, g.t]
        g.par_y[g.r, g.t] = g.tm_gdpgoal[g.r, g.t]
        g.tm_nwt[g.Mr] = 1.0

    def exec_policy(self: SolveMsa) -> None:
        g = self.tc
        # * Get initial solution
        g.tm_cal[...] = 0.0
        # OPTION SOLVEOPT=MERGE;
        with Loop(g.Mreg):
            g.Mr[g.r] = False
            g.Mr[g.r[g.Mreg]] = True
            g.mce.solve(
                options=g.solve_options.model_copy(
                    update={"report_solution": 0, "merge_strategy": "merge"}
                ),
                solver_options=self.mce_solver_options,
            )
        g.Mr[g.r[g.Mreg]] = True

    def exec2(self: SolveMsa) -> None:
        g = self.tc
        g.tm_growv[g.r, g.t] = g.tm_gr[g.r, g.t]
        g.par_grgdp[g.r, g.t] = g.tm_gr[g.r, g.t]
        g.par_mc[g.r, g.t, g.Dm].where[g.tm_dem[g.r, g.t, g.Dm]] = g.tm_dmc[
            g.r, g.t, g.Dm
        ]
        g.doiter[...] = 1.0
        # OPTION SOLVEOPT=MERGE,LIMROW=0,BRATIO=0.25;
        mce_options = g.solve_options.model_copy(
            update={
                "report_solution": 0,
                "merge_strategy": "merge",
                "equation_listing_limit": 0,
                "basis_detection_threshold": 0.25,
            }
        )
        with Loop(g.niter.where[g.doiter]):
            ddfupd_msa_GP(g)
            with If(Ord(g.niter) < 5.0):
                with Loop(g.Mreg):
                    g.Mr[g.r] = False
                    g.Mr[g.r[g.Mreg]] = True
                    g.mce.solve(
                        options=mce_options, solver_options=self.mce_solver_options
                    )
                g.Mr[g.r[g.Mreg]] = True
            with Else():
                g.mce.solve(options=mce_options, solver_options=self.mce_solver_options)
            g.tm_gdp[g.r, g.t] = g.VAR_C.l[g.r, g.t] + g.VAR_INV.l[g.r, g.t]
            g.par_grgdp[g.Mr[g.r], g.tp[g.t - 1]] = 100.0 * (
                ((g.tm_gdp[g.r, g.t] / g.tm_gdp[g.r, g.tp]) ** (1.0 / g.nyper[g.tp]))
                - 1.0
            )
            g.par_y[g.r, g.t] = g.VAR_Y.l[g.r, g.t]
            g.par_mc[g.Mr[g.r], g.Pp[g.t], g.c].where[g.tm_dem[g.r, g.t, g.c]] = (
                Max(
                    abs(g.VAR_SP.m[g.r, g.t, g.c] * g.tm_scale_nrg),
                    abs(g.eq_dd.m[g.r, g.t, g.c]),
                )
                / Max(g.eq_escost.m[g.r, g.t], -g.VAR_EC.m[g.r, g.t])
                / g.tm_scale_cst
            )
            g.msa_err["1", g.niter, "DDF", g.Mr[g.r]] = Smax(
                Domain(g.t, g.c).where[g.tm_dem[g.r, g.t, g.c]],
                abs(g.tm_dem[g.r, g.t, g.c] - g.VAR_DEM.l[g.r, g.t, g.c])
                / g.tm_dem[g.r, g.t, g.c],
            )
            g.msa_err["1", g.niter, "GDP", g.Mr[g.r]] = Smax(
                g.t,
                abs(g.tm_gdpgoal[g.r, g.t] - g.tm_gdp[g.r, g.t])
                / g.tm_gdpgoal[g.r, g.t],
            )
            g.errdem[...] = Smax(g.Mr, g.msa_err["1", g.niter, "DDF", g.Mr])
            g.errgdp[...] = Smax(g.Mr, g.msa_err["1", g.niter, "GDP", g.Mr])
            with If(Max(g.errdem, g.errgdp) < g.tm_tol["CAL"] * Ord(g.niter)):
                g.doiter[...] = 0.0
        print(g.msa_err.records)
        g.tm_ddf_dm[g.Mr, g.tp, g.Dm].where[g.tm_dem[g.Mr, g.tp, g.Dm]] = (
            1.0 - g.VAR_DEM.l[g.Mr, g.tp, g.Dm] / g.tm_dem[g.Mr, g.tp, g.Dm]
        ) * 100.0
        aggregate(source=g.tm_ddf_dm, target=g.tm_dd)
        print(f"estimated to assumed demand difference in percent {g.tm_dd.records}")
        g.tm_tol["DEM"] = g.errdem
        g.tm_tol["GDP"] = g.errgdp

    def exec3(
        self: SolveMsa,
        msa: str,
        v: str,
        pgprim: str,
        sow: SowGPType,
        rtp_ffcs_defined: bool,
        stages: str,
        etl: str,
        invlif: str,
        anncost: str,
        sysprefix: str,
        tpulse: TpulseType,
        is_vnret_defined: bool,
        varv: tuple[str, ImplicitSet | None],
        sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
        varm: tuple[str, ImplicitSet | None],
        is_obj_combal_defined: bool,
        var: str,
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        micro: str,
        is_mi_agc_defined: bool,
        capjd: ImplicitParameter | Number,
        capwd: ImplicitParameter | Number,
        timesed: str,
        obj: str,
        varcost: str,
        is_tm_catt_defined: bool,
        is_dam_cost_defined: bool,
        solveda: str,
        objann: str,
        dflbl: str,
        bencost: str,
        discshift: float,
    ) -> None:
        g = self.tc

        # * Update discounting factors
        g.tm_cal[...] = 2.0
        with Loop(g.Pp[g.t - 1]):
            g.obj_pvt[g.Mr[g.r], g.t, g.cur] = (
                g.obj_pvt[g.r, g.Pp, g.cur]
                * g.eq_escost.m[g.r, g.t]
                / g.eq_escost.m[g.r, g.Pp]
            )
        g.coef_pvt[g.Mr[g.r], g.t] = Sum(
            g.GRcur[g.r, g.cur], g.obj_pvt[g.r, g.t, g.cur]
        )
        # OPTION SOLVEOPT=REPLACE,LIMROW=0,BRATIO=1;
        # SOLVE %MODEL_NAME% MINIMIZING objZ USING LP;
        # %MODEL_NAME% is the TIMES model solve_mod built (OBJZ, MIN) as g.model_GP,
        # solved USING LP whatever problem type solve_mod gave it (GAMS $65 if the
        # model has discrete variables)
        problem = g.model_GP.problem
        g.model_GP.problem = Problem.LP
        # USING LP holds for this SOLVE only (GAMS models have no stored type):
        # restore solve_mod's problem type afterwards, even if the solve raises
        try:
            g.model_GP.solve(
                output=sys.stdout,
                options=g.solve_options.model_copy(
                    update={
                        "report_solution": 0,
                        "merge_strategy": "replace",
                        "equation_listing_limit": 0,
                        "basis_detection_threshold": 1.0,
                    }
                ),
                solver_options=write_run_solver_options(g, solver_for_method(g, "LP")),
            )
        finally:
            g.model_GP.problem = problem

        solprep_msa_GP(
            self,
            cc=SolprepMsaConfig(),
            msa=msa,
            v=v,
            pgprim=pgprim,
            sow=sow,
            rtp_ffcs_defined=rtp_ffcs_defined,
            stages=stages,
            etl=etl,
            invlif=invlif,
            anncost=anncost,
            sysprefix=sysprefix,
            tpulse=tpulse,
            is_vnret_defined=is_vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
            is_obj_combal_defined=is_obj_combal_defined,
            var=var,
            vart=vart,
            micro=micro,
            is_mi_agc_defined=is_mi_agc_defined,
            capjd=capjd,
            capwd=capwd,
            timesed=timesed,
            obj=obj,
            varcost=varcost,
            is_tm_catt_defined=is_tm_catt_defined,
            is_dam_cost_defined=is_dam_cost_defined,
            solveda=solveda,
            objann=objann,
            dflbl=dflbl,
            bencost=bencost,
            discshift=discshift,
        )

    def exec_negishi_iteration(
        self: SolveMsa,
        msa: str,
        is_tm_catt_defined: bool,
        var: str,
        sow: SowGPType,
        eq: str,
        swt: tuple[SET_OR_ALIAS, ...] | tuple[()],
        cli: str,
        abs_: str,
        macro: str,
        stages: str,
        v: str,
        pgprim: str,
        rtp_ffcs_defined: bool,
        etl: str,
        invlif: str,
        anncost: str,
        sysprefix: str,
        tpulse: TpulseType,
        is_vnret_defined: bool,
        varv: tuple[str, ImplicitSet | None],
        sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
        varm: tuple[str, ImplicitSet | None],
        is_obj_combal_defined: bool,
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        micro: str,
        is_mi_agc_defined: bool,
        capjd: ImplicitParameter | Number,
        capwd: ImplicitParameter | Number,
        timesed: str,
        obj: str,
        varcost: str,
        is_dam_cost_defined: bool,
        solveda: str,
        objann: str,
        dflbl: str,
        bencost: str,
        discshift: float,
    ) -> None:
        g = self.tc
        # * Prepare Negishi iterations
        # * Calculate initial Negishi weights as in MERGE, e.g. based on the regional GDP
        g.tm_nwt[g.Mr[g.r]] = Sum(g.tp, g.tm_gdpgoal[g.r, g.tp] * g.tm_dfact[g.r, g.tp])
        g.z[...] = Sum(g.Mr[g.r], g.tm_nwt[g.r])
        g.tm_nwt[g.Mr[g.r]] = g.tm_nwt[g.r] / g.z
        g.msa_err.setRecords(None)
        # * Relax trades
        g.VAR_NTX.up[g.Mr, g.Pp, g.trd] = SpecialValues.POSINF
        g.VAR_NTX.lo[g.Mr, g.Pp, g.trd] = SpecialValues.NEGINF
        g.RtPp[g.r, g.t].where[(~(g.no_rt[g.r, g.t]))] = True
        g.doiter[...] = 1.0
        g.errdem[...] = 0.8
        with Loop(g.miter.where[g.doiter]):
            # *   Heuristic tightening of demand bounds
            g.tm_tol["BND"] = Min(g.tm_tol["BND"], g.errdem)
            with If(~(g.tm_cal)):
                g.VAR_DEM.lo[g.RtPp[g.Mr[g.r], g.t], g.c].where[
                    ((g.tm_ddatpref[g.r, g.c] > 0.0).where[g.tm_dem[g.r, g.t, g.c]])
                ] = g.tm_dem[g.r, g.t, g.c] * (1.0 - g.tm_tol["BND"] * g.tm_tol["TIG"])
                g.VAR_DEM.up[g.RtPp[g.Mr[g.r], g.t], g.c].where[
                    ((g.tm_ddatpref[g.r, g.c] > 0.0).where[g.tm_dem[g.r, g.t, g.c]])
                ] = g.tm_dem[g.r, g.t, g.c] * (1.0 + g.tm_tol["BND"] * g.tm_tol["TIG"])
            with Loop(g.niter.where[g.doiter]):
                # OPTION BRATIO=0.25,SOLVEOPT=REPLACE;
                g.mce.solve(
                    options=g.solve_options.model_copy(
                        update={
                            "report_solution": 0,
                            "basis_detection_threshold": 0.25,
                            "merge_strategy": "replace",
                        }
                    ),
                    solver_options=self.mce_solver_options,
                )
                # *-- Calculate Macro parameters
                g.eq_trdbal.m[g.Pp, g.trd] = g.eq_trdbal.m[g.Pp, "NMR"]
                g.VAR_NTX.l[g.Mr, g.Pp, g.trd["IRE"]] = (
                    -g.reg_acost[g.Mr, g.Pp, g.trd] * g.tm_scale_cst
                )
                g.tm_gdp[g.Mr[g.r], g.Pp] = (
                    g.VAR_C.l[g.r, g.Pp]
                    + g.VAR_INV.l[g.r, g.Pp]
                    + Sum(
                        g.trd,
                        abs(g.eq_trdbal.m[g.Pp, g.trd] / g.eq_trdbal.m[g.Pp, "NMR"])
                        * g.VAR_NTX.l[g.r, g.Pp, g.trd],
                    )
                )
                g.par_grgdp[g.Mr[g.r], g.tp[g.t - 1]] = 100.0 * (
                    (
                        (g.tm_gdp[g.r, g.t] / g.tm_gdp[g.r, g.tp])
                        ** (1.0 / g.nyper[g.tp])
                    )
                    - 1.0
                )
                g.par_y[g.r, g.t] = g.VAR_Y.l[g.r, g.t]
                g.par_mc[g.Mr[g.r], g.Pp[g.t], g.c].where[g.tm_dem[g.r, g.t, g.c]] = (
                    Max(
                        abs(g.VAR_SP.m[g.r, g.t, g.c] * g.tm_scale_nrg),
                        abs(g.eq_dd.m[g.r, g.t, g.c]),
                    )
                    / Max(g.eq_escost.m[g.r, g.t], -g.VAR_EC.m[g.r, g.t])
                    / g.tm_scale_cst
                )
                g.msa_err[g.miter, g.niter, "DDF", g.Mr[g.r]] = Smax(
                    Domain(g.t, g.c).where[g.tm_dem[g.r, g.t, g.c]],
                    abs(g.tm_dem[g.r, g.t, g.c] - g.VAR_DEM.l[g.r, g.t, g.c])
                    / g.tm_dem[g.r, g.t, g.c],
                )
                g.msa_err[g.miter, g.niter, "GDP", g.Mr[g.r]] = Smax(
                    g.t,
                    abs(g.tm_gdpgoal[g.r, g.t] - g.tm_gdp[g.r, g.t])
                    / g.tm_gdpgoal[g.r, g.t],
                )
                g.errdem[...] = Smax(g.Mr, g.msa_err[g.miter, g.niter, "DDF", g.Mr])
                # print(g.errdem) # inside Loop
                g.errgdp[...] = Smax(g.Mr, g.msa_err[g.miter, g.niter, "GDP", g.Mr])
                g.dfunc[...] = (
                    (g.errgdp > 1.5 * g.tm_tol["GDP"])
                    + (g.errdem > 1.5 * g.tm_tol["DEM"])
                ) * (Max(g.errdem, g.errgdp) > g.tm_tol["MST"]).where[g.tm_cal]
                # *-- Calculate deflators and new Negishi weights
                with Loop(g.Tb[g.t - 1]):
                    g.tm_pvpi[g.trd, g.Pp] = abs(
                        g.eq_trdbal.m[g.Pp, g.trd] / g.eq_trdbal.m[g.t, "NMR"]
                    )
                g.tm_nwt[g.Mr[g.r]] = Sum(
                    g.Pp,
                    g.tm_pvpi["NMR", g.Pp] * g.VAR_C.l[g.r, g.Pp]
                    + Sum(
                        g.trd, g.tm_pvpi[g.trd, g.Pp] * g.VAR_NTX.l[g.r, g.Pp, g.trd]
                    ),
                )
                g.tm_nwt[g.Mr] = g.tm_nwt[g.Mr] / Sum(g.Reg, g.tm_nwt[g.Reg])
                g.tm_nwtit[g.niter, g.Mr] = g.tm_nwt[g.Mr]
                with If(Card(g.Mr) == 1.0):
                    g.tm_tol["EQUIL"] = 0.0
                with Else():
                    g.tm_tol["EQUIL"] = Sum(
                        g.Mr, abs(g.tm_nwtit[g.niter - 1, g.Mr] - g.tm_nwt[g.Mr])
                    )
                g.msa_err[g.miter, g.niter, "NWT", g.Mr] = g.tm_tol["EQUIL"]
                with If((g.tm_cal == 1.0).where[g.dfunc]):
                    g.tm_tol["EQUIL"] = 1.0
                    g.dfunc[...] = 0.0
                with If(
                    (g.tm_tol["EQUIL"] <= g.tm_tol["MST"])
                    | (Ord(g.niter) == Card(g.niter))
                ):
                    g.doiter[...] = 0.0
                if msa.upper() == "CSA":
                    with If(g.doiter + g.dfunc):
                        # *-- Recalibrate DDF factors
                        ddfupd_msa_GP(g)

            g.gdploss[g.miter, g.Mr, g.tp] = (
                100.0
                * (g.tm_gdpgoal[g.Mr, g.tp] - g.tm_gdp[g.Mr, g.tp])
                / g.tm_gdpgoal[g.Mr, g.tp]
            )
            g.tm_ddf_dm[g.Mr, g.tp, g.Dm].where[g.tm_dem[g.Mr, g.tp, g.Dm]] = (
                g.VAR_DEM.l[g.Mr, g.tp, g.Dm] / g.tm_dem[g.Mr, g.tp, g.Dm]
            )
            aggregate(source=g.tm_ddf_dm, target=g.tm_dd)
            # *  DISPLAY 'Demand ratio VAR_DEM/TM_DEM', TM_dd;
            with If(g.tm_cal == 2.0):
                g.doiter[...] = g.dfunc
            with ElseIf(~(g.tm_cal)):
                g.doiter[...] = Round(g.errdem / Card(g.Mr), 5) > 3.0 * g.tm_tol["MST"]
            if is_tm_catt_defined:
                preppm_msa_label_tolp_GP(g)
            with If(g.doiter.where[Ord(g.miter) < Card(g.miter)]):
                # *     Update either demands or PVT factors
                with If(~(g.tm_cal)):
                    g.Rcj[...] = False
                    g.com_proj[g.Mr[g.r], g.Pp[g.t], g.c].where[
                        g.tm_dem[g.r, g.t, g.c]
                    ] = (
                        g.com_proj[g.r, g.t, g.c]
                        + g.VAR_DEM.l[g.r, g.t, g.c]
                        - g.tm_dem[g.r, g.t, g.c]
                    )
                with ElseIf(g.tm_cal == 2.0):
                    with Loop(g.Pp[g.t - 1]):
                        g.obj_pvt[g.Mr[g.r], g.t, g.cur] = (
                            g.obj_pvt[g.r, g.Pp, g.cur]
                            * g.eq_escost.m[g.r, g.t]
                            / g.eq_escost.m[g.r, g.Pp]
                        )
                    g.coef_pvt[g.Mr[g.r], g.t] = Sum(
                        g.GRcur[g.r, g.cur], g.obj_pvt[g.r, g.t, g.cur]
                    )
                    # DISPLAY "UDF updated";
                clearsol_stp_GP(
                    g=g,
                    var=var,
                    sow=sow,
                    eq=eq,
                    swt=swt,
                    cli=cli,
                    abs_=abs_,
                    macro=macro,
                    stages=stages,
                )
                # OPTION BRATIO=1; OPTION SOLVEOPT=MERGE;
                # SOLVE %MODEL_NAME% MINIMIZING objZ USING LP;
                # g.model_GP = solve_mod's %MODEL_NAME%: already MIN objZ, only LP set here
                problem = g.model_GP.problem
                g.model_GP.problem = Problem.LP
                # USING LP holds for this SOLVE only (GAMS models have no stored type):
                # restore solve_mod's problem type afterwards, even if the solve raises
                try:
                    g.model_GP.solve(
                        output=sys.stdout,
                        options=g.solve_options.model_copy(
                            update={
                                "report_solution": 0,
                                "merge_strategy": "merge",
                                "basis_detection_threshold": 1.0,
                            }
                        ),
                        solver_options=write_run_solver_options(
                            g, solver_for_method(g, "LP")
                        ),
                    )
                finally:
                    g.model_GP.problem = problem
                solprep_msa_GP(
                    self,
                    cc=SolprepMsaConfig(),
                    msa=msa,
                    v=v,
                    pgprim=pgprim,
                    sow=sow,
                    rtp_ffcs_defined=rtp_ffcs_defined,
                    stages=stages,
                    etl=etl,
                    invlif=invlif,
                    anncost=anncost,
                    sysprefix=sysprefix,
                    tpulse=tpulse,
                    is_vnret_defined=is_vnret_defined,
                    varv=varv,
                    sws=sws,
                    varm=varm,
                    is_obj_combal_defined=is_obj_combal_defined,
                    var=var,
                    vart=vart,
                    micro=micro,
                    is_mi_agc_defined=is_mi_agc_defined,
                    capjd=capjd,
                    capwd=capwd,
                    timesed=timesed,
                    obj=obj,
                    varcost=varcost,
                    is_tm_catt_defined=is_tm_catt_defined,
                    is_dam_cost_defined=is_dam_cost_defined,
                    solveda=solveda,
                    objann=objann,
                    dflbl=dflbl,
                    bencost=bencost,
                    discshift=discshift,
                )
        # OPTION MSA_ERR:6:3:1;  (.lst display format: 6 decimals, 3 row/1 col dims)
        # DISPLAY MSA_ERR,GDPLOSS,ERRDEM,ERRGDP;
        print(g.msa_err.records)
        print(g.gdploss.records)
        print(g.errdem.records)
        print(g.errgdp.records)

    def exec_calc_ivetol(self: SolveMsa) -> None:
        g = self.tc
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
        g.par_iv[g.Mr[g.r], g.t] = g.VAR_INV.l[g.r, g.t]
        # * Write out final calibrated DDF factors and realized GDP
        g.tm_udf.setRecords(None)
        if ((g.tm_cal == 2.0) * 1).toValue():
            g.tm_udf[g.Mr[g.r], g.t] = g.coef_pvt[g.r, g.t]
            print(g.tm_udf)
