# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *-----------------------------------------------------------------------------
# * RPT_EXT.mlf - Extension for MACRO MLF: Negishi iteration and reporting
# *-----------------------------------------------------------------------------


from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

from gamspy import (
    Card,
    Domain,
    Else,
    If,
    Loop,
    Number,
    Ord,
    Parameter,
    Problem,
    Smax,
    SpecialValues,
    Sum,
    sparse,
)
from gamspy.math import Max, Min, abs, log

from core.base_class import GamsClass
from core.cost_ann_rpt import CostAnnRptConfig, cost_ann_rpt_GP
from core.par_uc_rpt import ParUcRpt, ParUcRptConfig
from core.rpt_obj_rpt import RptObjRptConfig, rpt_obj_rpt_GP
from core.rptlite_rpt import RptliteRpt, RptliteRptConfig
from core.rptmisc_rpt import RptmiscRpt, RptmiscRptConfig
from core.sol_flo_red import SolFloRed, SolFloRedConfig, sol_flo_red_GP
from core.sol_ire_rpt import SolIreRptConfig, sol_ire_rpt_GP
from core.solve_mod import solver_for_method, write_run_solver_options
from core.utils import expand_set

if TYPE_CHECKING:
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from core.utils import SET_OR_ALIAS, SowGPType, TpulseType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class RptExtMlf(GamsClass):
    """Translation unit for rpt_ext.mlf."""

    # Instance attributes
    module_name: str = "rpt_ext_mlf"
    gams_source: str = "rpt_ext.mlf"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: str = "",
        arg2: str = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.compile()

    def compile(self) -> None:
        g = self.tc
        m = g.container
        self.env.set_scoped("solveda", "1")

        self.include(RptliteRpt(self.tc, self.env, config=RptliteRptConfig()))

        # * Scenario index not supported in current version, use SOW 1
        expand_set(g.Sow, ["1"])
        self.env.set_scoped("method", "LP")

        if self.env.nonlp.upper() == "NL":
            self.env.set_scoped("method", "NLP")

        self.env.set_scoped("timesed", "NO")
        self.tc.enqueue(
            self.exec_loop,
            method=self.env.method,
            v=self.env.v,
            pgprim=self.env.pgprim,
            sow=self.env.sow_GP,
            rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
            stages=self.env.stages,
            etl=self.env.etl,
            capjd=self.env.capjd_GP,
            capwd=self.env.capwd_GP,
            var=self.env.var,
            timesed=self.env.timesed,
            obj=self.env.obj,
            varcost=self.env.varcost,
            is_vnret_defined=self.tc.defined("VNRET"),
            invlif=self.env.invlif,
            anncost=self.env.anncost,
            sysprefix=self.env.sysprefix,
            tpulse_GP=self.env.tpulse_GP,
            varv=self.env.varv_GP,
            sws=self.env.sws_GP,
            varm=self.env.varm_GP,
            is_obj_combal_defined=self.tc.defined("OBJ_COMBAL"),
            vart=self.env.vart_GP,
            micro=self.env.micro,
            is_mi_agc_defined=self.tc.defined("MI_AGC"),
            bencost=self.env.bencost,
            discshift=self.env.discshift,
        )

        # * Calculation of undiscounted shadow prices in MACRO
        g.vda_disc = Parameter(m, name="VDA_DISC", domain=[g.r, g.allyear])

        self.tc.enqueue(self.exec1)

        # * Miscellaneous reportings
        self.include(
            SolFloRed(
                self.tc,
                self.env,
                config=SolFloRedConfig(arg1="PAR_FLO", arg2="M", arg3=".M"),
            )
        )
        self.tc.enqueue(self.exec2)
        # $ BATINCLUDE rptmisc.rpt '' ''
        self.include(
            RptmiscRpt(self.tc, self.env, config=RptmiscRptConfig(arg1="", arg2=()))
        )

        self.tc.enqueue(self.exec3, dam_cost_defined=self.tc.defined("DAM_COST"))

        # *---------------------------------------------------------------------
        # * Shadow prices of user constraints
        # *---------------------------------------------------------------------
        # * Note: undiscounting only done for user constraints having region and period as index

        if self.env.var_uc != "YES":
            for config in (
                ParUcRptConfig(arg1="SM", arg2="EQE"),
                ParUcRptConfig(arg1="SM", arg2="EQG"),
                ParUcRptConfig(arg1="SM", arg2="EQL"),
            ):
                self.include(ParUcRpt(self.tc, self.env, config=config))

        # GAMS registers these literals (used in exec4) as UELs at compile time
        self.add_records_to_universe_item(
            records=[
                "TM_GDP-REF",
                "TM_GDP-ACT",
                "TM_PRD-Y",
                "TM_CON-C",
                "TM_CAP-K",
                "TM_INV-I",
                "TM_ESCOST",
                "TM_GDPLOS",
            ]
        )

        self.tc.enqueue(self.exec4)

    def exec_loop(
        self: RptExtMlf,
        method: str,
        v: str,
        pgprim: str,
        sow: SowGPType,
        rtp_ffcs_defined: bool,
        stages: str,
        etl: str,
        capjd: ImplicitParameter | Number,
        capwd: ImplicitParameter | Number,
        var: str,
        timesed: str,
        obj: str,
        varcost: str,
        is_vnret_defined: bool,
        invlif: str,
        anncost: str,
        sysprefix: str,
        tpulse_GP: TpulseType,
        varv: tuple[str, ImplicitSet | None],
        sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
        varm: tuple[str, ImplicitSet | None],
        is_obj_combal_defined: bool,
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        micro: str,
        is_mi_agc_defined: bool,
        bencost: str,
        discshift: float,
    ) -> None:
        g = self.tc
        g.doiter[...] = (
            1.0 - Number(SpecialValues.POSINF).where[g.doiter == SpecialValues.NA]
        )
        with Loop(g.niter.where[g.doiter]):
            # *   Perform Negishi iterations with tax rebate
            # *-----------------------------------------------------------------------
            # *   Calculation of annual costs and commodity marginals
            g.par_flo.setRecords(None)
            g.par_ire.setRecords(None)
            sol_flo_red_GP(
                g=g,
                config=SolFloRedConfig(arg1="PAR_FLO", arg2="", arg3=".L"),
                v=v,
                pgprim=pgprim,
                sow=sow,
                rtp_ffcs_defined=rtp_ffcs_defined,
            )
            sol_ire_rpt_GP(
                g=g,
                config=SolIreRptConfig(),
                v=v,
                sow=sow,
                rtp_ffcs_defined=rtp_ffcs_defined,
            )
            g.cst_pvp.setRecords(None)
            g.cst_actc.setRecords(None)
            g.cst_invc.setRecords(None)
            g.cst_invx.setRecords(None)
            g.cst_fixc.setRecords(None)
            g.cst_fixx.setRecords(None)
            g.cap_new.setRecords(None)
            g.cst_floc.setRecords(None)
            g.cst_flox.setRecords(None)
            g.cst_comc.setRecords(None)
            g.cst_comx.setRecords(None)
            g.cst_irec.setRecords(None)
            rpt_obj_rpt_GP(
                g=g,
                cc=RptObjRptConfig(arg4=sysprefix, arg5="0"),
                stages=stages,
                sysprefix=sysprefix,
                etl=etl,
                capjd=capjd,
                capwd=capwd,
                var=var,
                discshift=discshift,
                is_vnret_defined=is_vnret_defined,
                timesed=timesed,
                pgprim=pgprim,
                obj=obj,
                varcost=varcost,
                varv=varv,
                sws=sws,
                varm=varm,
                bencost=bencost,
            )
            cost_ann_rpt_GP(
                g=g,
                cc=CostAnnRptConfig(),
                stages=stages,
                etl=etl,
                invlif=invlif,
                anncost=anncost,
                sysprefix=sysprefix,
                pgprim=pgprim,
                tpulse_GP=tpulse_GP,
                is_vnret_defined=is_vnret_defined,
                varv=varv,
                sws=sws,
                varm=varm,
                is_obj_combal_defined=is_obj_combal_defined,
                sow=sow,
                var=var,
                vart=vart,
                micro=micro,
                is_mi_agc_defined=is_mi_agc_defined,
            )
            # *-----------------------------------------------------------------------
            # *   Calculate new Negishi weights
            with If(Card(g.Mr) - Min(0.0, g.doiter)):
                g.tm_nwtit[g.niter, g.Mr] = g.tm_nwt[g.Mr]
                g.my_array[g.Pp] = abs(g.eq_trdbal.m[g.Pp])
                g.tm_nwt[g.Mr[g.r]] = Sum(
                    g.Pp,
                    g.my_array[g.Pp] * (g.VAR_C.l[g.r, g.Pp] + g.VAR_NTX.l[g.r, g.Pp]),
                )
                g.z[...] = Sum(g.Mr[g.r], g.tm_nwt[g.r])
                with If(g.z > 0.0):
                    g.tm_nwt[g.Mr] = g.tm_nwt[g.Mr] / g.z
                with If(Card(g.Mr) == 1.0):
                    g.z[...] = 0.0
                with Else():
                    g.z[...] = Sum(
                        g.Mr, abs(g.tm_nwtit[g.niter, g.Mr] - g.tm_nwt[g.Mr])
                    )
                g.f[...] = g.tm_defval["NEGTOL"]
                with If(Ord(g.niter) == 1.0):
                    g.f[...] = g.f * (1.0 + log(10.0**0.1))
                with Else():
                    g.f[...] = abs(g.f)
                # *     Calculate rebate of tax revenues
                g.rb[g.Mr[g.r], g.t] = g.tm_taxrev[g.r, g.t]
                g.tm_taxrev[g.Mr[g.r], g.Pp[g.t]] = (
                    g.reg_acost[g.r, g.t, "INVX"]
                    + g.reg_acost[g.r, g.t, "FIXX"]
                    + g.reg_acost[g.r, g.t, "VARX"]
                )
                g.dfunc[...] = Smax(
                    g.Mr[g.r],
                    g.tm_scale_cst
                    * Sum(
                        g.Pp[g.t],
                        g.coef_pvt[g.r, g.t]
                        * abs(g.tm_taxrev[g.r, g.t] - g.rb[g.r, g.t]),
                    )
                    / Sum(
                        g.Pp[g.t],
                        g.coef_pvt[g.r, g.t]
                        * g.VAR_EC.l[g.r, g.t]
                        * g.tm_hdf[g.r, g.t],
                    ),
                )
                # DISPLAY "Negishi Tolerance, Negishi Gap, Tax Gap:",F,Z,DFUNC;
                # per-iteration display, no GAMSPy equivalent inside Loop
                g.doiter[...] = Max(g.z, g.dfunc) >= g.f + Min(0.0, g.doiter)
                with If(g.doiter):
                    # SOLVE %MODEL_NAME% MAXIMIZING VAR_UTIL USING %METHOD%: the
                    # model built by solve_mod.build_model, solved USING this
                    # loop's METHOD whatever problem type solve_mod gave it; its
                    # MODELSTAT stays tracked by g.model_status_GP
                    problem = g.model_GP.problem
                    g.model_GP.problem = Problem(method)
                    g.model_GP.solve(
                        output=sys.stdout,
                        options=g.solve_options,
                        solver_options=write_run_solver_options(
                            g, solver_for_method(g, method)
                        ),
                    )
                    g.model_GP.problem = problem
            with Else():
                g.doiter[...] = 0.0

    def exec1(self: RptExtMlf) -> None:
        g = self.tc
        g.vda_disc[g.Mr, g.t] = abs(-g.eq_enscst.m[g.Mr, g.t] * g.tm_scale_cst)
        g.vda_disc[g.Mr, g.t].where[(~(g.RtPp[g.Mr, g.t]))] = g.coef_pvt[g.Mr, g.t]
        with Loop(g.Miyr1[g.tt[g.t - 1]]):
            g.vda_disc[g.r, g.tt].where[(g.vda_disc[g.r, g.tt] <= 0.0)] = (
                g.coef_pvt[g.r, g.tt] / g.coef_pvt[g.r, g.t] * g.vda_disc[g.r, g.t]
            )
        g.VAR_OBJ.l[g.r, g.obv[g.Obvann], g.cur] = 0.0
        # * Trade prices and implied costs/revenues
        g.par_ipric[g.Mr[g.r], g.Pp[g.t], g.p, g.c, g.ts, g.ie].where[
            g.par_ipric[g.r, g.t, g.p, g.c, g.ts, g.ie]
        ] = (
            -g.par_ipric[g.r, g.t, g.p, g.c, g.ts, g.ie]
            * g.coef_pvt[g.r, g.t]
            / g.vda_disc[g.r, g.t]
        )
        g.cst_irec[g.RtpVintyr[g.Mr[g.r], g.v, g.Pp[g.t], g.p], g.c].where[
            (g.Rpc[g.r, g.p, g.c].where[g.RpIre[g.r, g.p]])
        ] = sparse(
            Sum(
                [
                    g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s],
                    g.RpcIreio[g.r, g.p, g.c, g.ie, "IN"],
                ],
                g.par_ipric[g.r, g.t, g.p, g.c, g.s, g.ie]
                * g.par_ire[g.r, g.v, g.t, g.p, g.c, g.s, g.ie],
            )
        )
        g.reg_acost[g.Mr[g.r], g.Pp[g.t], "IRE"] = Sum(
            Domain(g.Vnt[g.v, g.t], g.p, g.c).where[
                g.cst_irec[g.r, g.v, g.t, g.p, g.c]
            ],
            g.cst_irec[g.r, g.v, g.t, g.p, g.c],
        )

    def exec2(self: RptExtMlf) -> None:
        g = self.tc
        g.tm_udf[g.r, g.t] = g.coef_pvt[g.r, g.t]
        g.coef_pvt[g.RtPp[g.Mr, g.t]] = -g.vda_disc[g.Mr, g.t]

    def exec3(self: RptExtMlf, dam_cost_defined: bool) -> None:
        g = self.tc
        g.VAR_UTIL.up[...] = SpecialValues.POSINF
        g.par_ncapm[g.Rtp[g.r, g.t, g.p]].where[
            (g.VAR_NCAP.m[g.Rtp] * g.coef_objinv[g.Rtp])
        ] = (
            g.VAR_NCAP.m[g.Rtp]
            * g.tm_udf[g.r, g.t]
            / g.coef_pvt[g.r, g.t]
            / g.coef_objinv[g.Rtp]
        )
        # *-----------------------------------------------------------------------
        # * Discounted objective values by cost type(INV, FIX, VAR etc.)
        # *-----------------------------------------------------------------------
        # * Discounted objective value by region
        g.reg_wobj[g.r, "INV", g.cur] = Sum(
            g.t, g.obj_pvt[g.r, g.t, g.cur] * g.reg_acost[g.r, g.t, "INV"]
        )
        g.reg_wobj[g.r, "INVX", g.cur] = Sum(
            g.t, g.obj_pvt[g.r, g.t, g.cur] * g.reg_acost[g.r, g.t, "INVX"]
        )
        g.reg_wobj[g.r, "FIX", g.cur] = Sum(
            g.t, g.obj_pvt[g.r, g.t, g.cur] * g.reg_acost[g.r, g.t, "FIX"]
        )
        g.reg_wobj[g.r, "FIXX", g.cur] = Sum(
            g.t, g.obj_pvt[g.r, g.t, g.cur] * g.reg_acost[g.r, g.t, "FIXX"]
        )
        g.reg_wobj[g.r, "VAR", g.cur] = Sum(
            g.t, g.obj_pvt[g.r, g.t, g.cur] * g.reg_acost[g.r, g.t, "VAR"]
        )
        g.reg_wobj[g.r, "VARX", g.cur] = Sum(
            g.t, g.obj_pvt[g.r, g.t, g.cur] * g.reg_acost[g.r, g.t, "VARX"]
        )
        g.reg_wobj[g.r, "ELS", g.cur] = Sum(
            g.t, g.obj_pvt[g.r, g.t, g.cur] * g.reg_acost[g.r, g.t, "ELS"]
        )
        if dam_cost_defined:
            g.reg_wobj[g.r, "DAM", g.cur] = g.VAR_OBJ.l[g.r, "OBJDAM", g.cur]

        g.reg_irec[g.r] = Sum(g.t, g.tm_udf[g.r, g.t] * g.reg_acost[g.r, g.t, "IRE"])
        g.reg_obj[g.r] = Sum(
            Domain(g.item, g.Rdcur[g.r, g.cur]).where[g.reg_wobj[g.r, g.item, g.cur]],
            g.reg_wobj[g.r, g.item, g.cur],
        )
        g.OBJZ.l[...] = Sum(g.r, g.reg_obj[g.r])

    def exec4(self: RptExtMlf) -> None:
        g = self.tc
        g.f_inout.setRecords(None)
        g.f_inouts.setRecords(None)
        g.FIoset.setRecords(None)
        # *---------------------------------------------------------------------
        # * Report parameters for TIMES-MACRO
        # *---------------------------------------------------------------------
        g.par_y[g.Mr[g.r], g.t[g.tb]] = g.tm_y0[g.r]
        g.par_y[g.Mr[g.r], g.Pp[g.t]] = (
            g.VAR_C.l[g.r, g.t]
            + g.VAR_INV.l[g.r, g.t]
            + g.VAR_EC.l[g.r, g.t]
            + g.VAR_NTX.l[g.r, g.t]
        )
        g.tm_gdp[g.Mr[g.r], g.t[g.tb]] = g.tm_gdp0[g.r]
        g.tm_gdp[g.Mr[g.r], g.Pp[g.t]] = (
            g.VAR_C.l[g.r, g.t] + g.VAR_INV.l[g.r, g.t] + g.VAR_NTX.l[g.r, g.t]
        )
        # * Reporting parameters
        g.tm_result["TM_GDP-REF", g.Mr, g.t] = g.tm_gdpgoal[g.Mr, g.t]
        g.tm_result["TM_GDP-ACT", g.Mr, g.t] = g.tm_gdp[g.Mr, g.t]
        g.tm_result["TM_PRD-Y", g.Mr, g.t] = g.par_y[g.Mr, g.t]
        g.tm_result["TM_CON-C", g.Mr, g.t] = g.VAR_C.l[g.Mr, g.t]
        g.tm_result["TM_CAP-K", g.Mr, g.t] = g.VAR_K.l[g.Mr, g.t]
        g.tm_result["TM_INV-I", g.Mr, g.t] = g.VAR_INV.l[g.Mr, g.t]
        g.tm_result["TM_ESCOST", g.Mr, g.t] = g.VAR_EC.l[g.Mr, g.t]
        g.tm_result["TM_GDPLOS", g.Mr, g.t] = (
            100.0
            * (g.tm_gdpgoal[g.Mr, g.t] - g.tm_gdp[g.Mr, g.t])
            / g.tm_gdpgoal[g.Mr, g.t]
        )
        print(g.tm_result.records)
