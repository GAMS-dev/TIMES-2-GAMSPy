# rpt_ext_ecb.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *-----------------------------------------------------------------------------
# * RPT_EXT.ecb - Extension for the Market Sharing Mechanism (economic choices)
# *-----------------------------------------------------------------------------

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import Else, Equation, If, Loop, Number, Smax, SpecialValues, Sum, sparse
from gamspy.math import Max, Round, abs, diag, power, project

from core.base_class import GamsClass
from core.rptlite_rpt import RptliteRpt, RptliteRptConfig
from core.solve_mod import SolveMod
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy._symbols.implicits import ImplicitParameter

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class RptExtEcb(GamsClass):
    """Translation unit for rpt_ext.ecb."""

    # Instance attributes
    module_name: str = "rpt_ext_ecb"
    gams_source: str = "rpt_ext.ecb"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: str,
        model_name: str,
        equations: list[Equation],
        arg2: str = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.model_name = model_name
        self.equations = equations
        self.arg1 = arg1
        self.tc = tc
        self.compile()

    def compile(self) -> None:
        if not self.tc.defined("RTC_MS"):
            return

        self.tc.enqueue(self.exec1, self.env.capjd_GP)

        if "DOITER" in self.tc.container.listParameters():
            self.tc.enqueue(self.exec_doiter_na)

        if self.env.macro.upper() == "MLF":
            return

        # * Resolve model
        self.tc.enqueue(self.exec_set_solveopt_merge)
        self.include(
            SolveMod(
                self.tc,
                self.env,
                arg1=self.arg1,
                model_name=self.model_name,
                equations=self.equations,
            )
        )
        self.env.set_scoped("solveda", "1")
        self.include(
            RptliteRpt(
                self.tc,
                self.env,
                config=RptliteRptConfig(arg4="NO"),
            )
        )
        self.tc.enqueue(self.exec2)

    def exec1(self: RptExtEcb, capjd: ImplicitParameter | Number) -> None:
        g = self.tc
        project(source=g.coef_lms, target=g.Rvp)
        g.ObjSumsi.setRecords(None)
        g.ObjSumsi[g.Rtp[g.r, g.t, g.p], g.v].where[g.Rvpt[g.r, g.v, g.p, g.t]] = True
        g.ObjSumsi[g.Rtp[g.r, g.t, g.p], g.t].where[
            (g.coef_cpt[g.r, g.t, g.t, g.p] > 0.0)
        ] = True
        # * Existence flags
        g.par_top[g.Rvp[g.r, g.t, g.p], g.c, "OUT"].where[
            g.coef_lms[g.r, g.t, g.c, g.p]
        ] = Sum(
            [g.ObjSumsi[g.Rvp, g.v], g.PrcTs[g.r, g.p, g.s]],
            g.par_ncapl[g.r, g.v, g.p] * g.par_flo[g.r, g.v, g.t, g.p, g.c, g.s] > 0.0,
        )
        g.par_top[g.Rvp[g.r, g.t, g.p], g.c, g.io].where[
            g.par_top[g.Rvp, g.c, g.io]
        ] = (
            Sum(
                g.ObjSumsi[g.Rvp, g.v],
                g.par_ncapl[g.r, g.v, g.p]
                * g.prc_capact[g.r, g.p]
                * power(
                    g.coef_cpt[g.r, g.v, g.t, g.p],
                    Number(0.5).where[(diag(g.v, g.t) - 1.0)],
                ),
            )
            / g.VAR_XCAP.l[g.r, g.t, g.c]
            + SpecialValues.EPS
        )
        # * Implied utilization factors
        g.pastsum[g.Rvp[g.r, g.t, g.p]].where[g.par_capl[g.Rvp]] = (
            (g.par_capl[g.Rvp] + Sum(g.pastcv, g.par_pasti[g.r, g.t, g.p, g.pastcv]))
            * g.prc_capact[g.r, g.p]
            + 1.0
            - 1.0
        )
        g.pastsum[g.NcapYes[g.Rvp[g.r, g.v, g.p]]] = (
            Sum(
                g.RtpCptyr[g.r, g.v, g.t, g.p],
                g.coef_pvt[g.r, g.t]
                * Sum(
                    g.RpcsVar[g.RpcPg[g.r, g.p, g.c], g.s],
                    g.par_flo[g.r, g.v, g.t, g.p, g.c, g.s],
                ),
            )
            / Sum(
                g.RtpCptyr[g.r, g.v, g.t, g.p],
                g.coef_pvt[g.r, g.t]
                * g.VAR_NCAP.l[g.Rvp]
                * g.coef_cpt[g.r, g.v, g.t, g.p]
                * g.prc_capact[g.r, g.p],
            )
        ).where[g.PrcVint[g.r, g.p]] + (
            Sum(
                g.RtpCptyr[g.r, g.v, g.t, g.p].where[g.pastsum[g.r, g.t, g.p]],
                g.coef_pvt[g.r, g.t]
                * g.coef_cpt[g.r, g.v, g.t, g.p]
                / g.pastsum[g.r, g.t, g.p]
                * Sum(
                    g.RpcsVar[g.RpcPg[g.r, g.p, g.c], g.s],
                    g.par_flo[g.r, g.t, g.t, g.p, g.c, g.s],
                ),
            )
            / Sum(
                g.RtpCptyr[g.r, g.v, g.t, g.p],
                g.coef_pvt[g.r, g.t] * g.coef_cpt[g.r, g.v, g.t, g.p],
            )
        ).where[(~(g.PrcVint[g.r, g.p]))]
        g.pastsum[g.Rvp].where[((g.pastsum[g.Rvp] == 0.0).where[g.pastsum[g.Rvp]])] = (
            0.0
        )
        # * Calculate INV unit cost annuity and intangibles
        g.coef_rtp[g.Rvp[g.r, g.t, g.p]] = Sum(
            g.ObjIcur[g.Rvp, g.cur],
            Sum(
                g.ObjSumii[g.Rvp, g.life, g.KEoh, g.jot],
                capjd
                * g.obj_crf[g.Rvp, g.cur]
                / g.obj_divi[g.Rvp]
                * Sum(
                    g.Invspred[g.KEoh, g.jot, g.Y, g.k],
                    macro.obj_icost_GP(g.r, g.k, g.p, g.cur),
                ),
            ),
        )
        g.ncap_msprf[g.r, g.t, g.c, g.p, "FX"].where[g.coef_lms[g.r, g.t, g.c, g.p]] = (
            g.ncap_msprf[g.r, g.t, g.c, g.p, "LO"]
            * Sum(
                g.ObjSumsi[g.r, g.t, g.p, g.v].where[g.pastsum[g.r, g.v, g.p]],
                g.coef_rtp[g.r, g.v, g.p]
                / g.prc_capact[g.r, g.p]
                / g.pastsum[g.r, g.v, g.p],
            )
        )
        # * Map LEC(v) and IUF(v) to t
        g.ecb_ncapr[g.Rvp].where[g.pastsum[g.Rvp]] = sparse(
            g.par_ncapr[g.Rvp, "LEVCOST"]
        )
        g.par_ncapr[g.Rvp[g.r, g.t, g.p], "LEVCOST"] = Sum(
            g.ObjSumsi[g.Rvp, g.v], g.par_ncapr[g.r, g.v, g.p, "LEVCOST"]
        )
        g.pastsum[g.Rvp[g.r, g.t, g.p]] = Sum(
            g.ObjSumsi[g.Rvp, g.v], g.pastsum[g.r, g.v, g.p]
        )
        g.Rvp.setRecords(None)
        g.coef_rtp.setRecords(None)
        # *-----------------------------------------------------------------------------
        # * Calculate logit market shares
        with Loop(g.RtcMs[g.Rtc[g.r, g.t, g.c]]):
            g.z[...] = -abs(g.com_mshgv[g.Rtc])
            g.prc_ymin.setRecords(None)
            # * Get weights for shares and their sum
            g.prc_ymin[g.r, g.p].where[g.par_top[g.r, g.t, g.p, g.c, "OUT"]] = (
                g.ncap_msprf[g.Rtc, g.p, "N"] / g.pastsum[g.r, g.t, g.p]
            ) * (
                (g.par_ncapr[g.r, g.t, g.p, "LEVCOST"] + g.ncap_msprf[g.Rtc, g.p, "FX"])
                ** g.z
            ).where[(g.par_ncapr[g.r, g.t, g.p, "LEVCOST"] > 0.001)]
            g.f[...] = Sum(g.p.where[g.prc_ymin[g.r, g.p]], g.prc_ymin[g.r, g.p])
            with If(g.f > 0.0):
                # * Get initial shares and their Max
                g.prc_ymin[g.r, g.p].where[g.prc_ymin[g.r, g.p]] = (
                    g.prc_ymin[g.r, g.p] / g.f
                )
                g.f[...] = Smax(g.p.where[g.prc_ymin[g.r, g.p]], g.prc_ymin[g.r, g.p])
                g.my_f[...] = Smax(
                    g.p.where[g.prc_ymin[g.r, g.p]],
                    g.par_top[g.r, g.t, g.p, g.c, "OUT"],
                )
                # * Adjust shares, normalize, and get sum over cutoff
                g.prc_ymin[g.r, g.p].where[
                    ((g.prc_ymin[g.r, g.p] > 0.05).where[g.prc_ymin[g.r, g.p]])
                ] = Max(
                    g.prc_ymin[g.r, g.p],
                    g.par_top[g.r, g.t, g.p, g.c, "OUT"] / g.my_f * g.f,
                )
                g.f[...] = Sum(g.p.where[g.prc_ymin[g.r, g.p]], g.prc_ymin[g.r, g.p])
                g.prc_ymin[g.r, g.p].where[g.prc_ymin[g.r, g.p]] = (
                    g.prc_ymin[g.r, g.p] / g.f
                ).where[(g.prc_ymin[g.r, g.p] / g.f > 0.005)]
                g.f[...] = (
                    Sum(g.p.where[g.prc_ymin[g.r, g.p]], g.prc_ymin[g.r, g.p]) * 0.9999
                )
                # * Get MY_F = Max share, and Z = sum of differences from max
                g.my_f[...] = Smax(
                    g.p.where[g.prc_ymin[g.r, g.p]], g.prc_ymin[g.r, g.p]
                )
                g.z[...] = Sum(
                    g.p.where[g.prc_ymin[g.r, g.p]], g.my_f - g.prc_ymin[g.r, g.p]
                )
                with If(g.z):
                    g.cnt[...] = 1.0
                with Else():
                    g.cnt[...] = g.f
                # * Final normalized share values: V0i+(MAX0-V0i)*(1-SUM0)/DIFSUM
                g.coef_lms[g.Rtc, g.p].where[g.coef_lms[g.Rtc, g.p]] = (
                    g.prc_ymin[g.r, g.p] / g.cnt
                    + ((g.my_f - g.prc_ymin[g.r, g.p]) * (1.0 - g.f) / g.z).where[
                        g.prc_ymin[g.r, g.p].where[g.z]
                    ]
                )
            with Else():
                g.coef_lms[g.Rtc, g.p].where[g.coef_lms[g.Rtc, g.p]] = 0.0
        g.prc_ymin.setRecords(None)
        g.ObjSumsi.setRecords(None)
        g.pastsum.setRecords(None)
        g.par_top.setRecords(None)
        # *-----------------------------------------------------------------------------
        # * Reports clear
        g.reg_wobj.setRecords(None)
        g.reg_irec.setRecords(None)
        g.reg_acost.setRecords(None)
        g.cap_new.setRecords(None)
        g.par_eout.setRecords(None)
        g.f_in.setRecords(None)
        g.f_out.setRecords(None)
        g.p_out.setRecords(None)
        g.agg_out.setRecords(None)
        g.par_actl.setRecords(None)
        g.par_actm.setRecords(None)
        g.par_pasti.setRecords(None)
        g.par_capl.setRecords(None)
        g.par_capm.setRecords(None)
        g.par_capbd.setRecords(None)
        g.par_cumret.setRecords(None)
        g.par_ncapl.setRecords(None)
        g.par_ncapm.setRecords(None)
        g.par_ncapr.setRecords(None)
        g.par_objsal.setRecords(None)
        g.par_comprdl.setRecords(None)
        g.par_comprdm.setRecords(None)
        g.par_comnetl.setRecords(None)
        g.par_comnetm.setRecords(None)
        g.par_combalem.setRecords(None)
        g.par_combalgm.setRecords(None)
        g.par_ipric.setRecords(None)
        g.par_peakm.setRecords(None)
        g.par_ucsl.setRecords(None)
        g.par_ucsm.setRecords(None)
        g.par_cumflol.setRecords(None)
        g.par_cumflom.setRecords(None)
        g.par_cumcst.setRecords(None)
        g.par_ucmrk.setRecords(None)
        g.par_ucrtp.setRecords(None)
        g.par_ucmax.setRecords(None)
        g.cst_invc.setRecords(None)
        g.cst_invx.setRecords(None)
        g.cst_decc.setRecords(None)
        g.cst_fixc.setRecords(None)
        g.cst_fixx.setRecords(None)
        g.cst_actc.setRecords(None)
        g.cst_floc.setRecords(None)
        g.cst_flox.setRecords(None)
        g.cst_irec.setRecords(None)
        g.cst_comc.setRecords(None)
        g.cst_comx.setRecords(None)
        g.cst_come.setRecords(None)
        g.cst_salv.setRecords(None)
        g.cst_time.setRecords(None)
        # *-----------------------------------------------------------------------------
        g.f[...] = g.rpt_opt["NCAP", "101"]
        if g.f.toValue():
            g.rpt_opt["NCAP", "1"] = Round(g.f)

    def exec_doiter_na(self: RptExtEcb) -> None:
        self.tc.doiter[...] = SpecialValues.NA

    def exec_set_solveopt_merge(self: RptExtEcb) -> None:
        # OPTION SOLVEOPT=MERGE;
        self.tc.solve_options.merge_strategy = "merge"

    def exec2(self: RptExtEcb) -> None:
        g = self.tc
        g.par_ncapr[g.Rtp, "COST"] = sparse(g.ecb_ncapr[g.Rtp])
