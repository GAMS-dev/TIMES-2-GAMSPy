# rpt_obj_rpt.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * RPT_OBJ.rpt is the objective function reporter for rptlite TIMES
# *   %1 - S OR ''
# *   %2 - SOW, or '1', OR ''
# *   %3 - ,SOW OR ''
# *=============================================================================*

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gamspy import Domain, If, Loop, Number, Ord, SpecialValues, Sum, sparse
from gamspy.math import Max, Min, Round, abs, aggregate, power, project

from core.base_class import GamsClass
from core.eqobjvar_rpt import EqobjvarRptConfig, eqobjvar_rpt_GP
from core.rpt_objc_rpt import RptObjcRptConfig, rpt_objc_rpt_GP
from core.utils import gams_display, gams_if, set_tpulse_GP
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy import Alias, Expression, Set
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from core.utils import SET_OR_ALIAS, TpulseType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class RptObjRptConfig:
    """Strongly typed data contract for rpt_obj.rpt."""

    # %1 - S OR ''
    arg1: str = ""
    # %2 - SOW, or '1', OR '': the leading index of the %1 prefixed parameters
    arg2: tuple[Set | Alias | str, ...] | tuple[()] = ()
    # %3 - ,SOW OR '': the trailing index of %VAR%_OBJ / %VAR%_OBJELS
    arg3: tuple[Set | Alias | str, ...] | tuple[()] = ()
    # %4 - prefix of the SYSUC labels ('%4INV+', '%4FIX', ...)
    arg4: str = ""
    # %5 - '0' skips the VAR_NCAP coefficients of rpt_objc.rpt
    arg5: str = ""


class RptObjRpt(GamsClass):
    """Translation unit for rpt_obj.rpt."""

    module_name: str = "rpt_obj_rpt"
    gams_source: str = "rpt_obj.rpt"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        config: RptObjRptConfig,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        cc = self.config

        self.tc.enqueue(
            self.exec1,
            config=cc,
            stages=self.env.stages,
            sysprefix=self.env.sysprefix,
            etl=self.env.etl,
            capjd=self.env.capjd_GP,
            capwd=self.env.capwd_GP,
            var=self.env.var,
            discshift=self.env.discshift,
            is_vnret_defined=self.tc.defined("VNRET"),
            timesed=self.env.timesed,
            pgprim=self.env.pgprim,
            obj=self.env.obj,
            varcost=self.env.varcost,
            varv=self.env.varv_GP,
            sws=self.env.sws_GP,
            varm=self.env.varm_GP,
            bencost=self.env.bencost,
        )

    def exec1(
        self: RptObjRpt,
        config: RptObjRptConfig,
        stages: str,
        sysprefix: str,
        etl: str,
        capjd: ImplicitParameter | Number,
        capwd: ImplicitParameter | Number,
        var: str,
        discshift: float,
        is_vnret_defined: bool,
        timesed: str,
        pgprim: str,
        obj: str,
        varcost: str,
        varv: tuple[str, ImplicitSet | None],
        sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
        varm: tuple[str, ImplicitSet | None],
        bencost: str,
    ) -> None:
        rpt_obj_rpt_GP(
            g=self.tc,
            cc=config,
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


def rpt_obj_rpt_GP(
    g: TimesModelClass,
    cc: RptObjRptConfig,
    stages: str,
    sysprefix: str,
    etl: str,
    capjd: ImplicitParameter | Number,
    capwd: ImplicitParameter | Number,
    var: str,
    discshift: float,
    is_vnret_defined: bool,
    timesed: str,
    pgprim: str,
    obj: str,
    varcost: str,
    varv: tuple[str, ImplicitSet | None],
    sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
    varm: tuple[str, ImplicitSet | None],
    bencost: str,
) -> None:
    """rpt_obj.rpt, including the $BATINCLUDE of rpt_objc.rpt."""

    rkpcur = (g.r, g.k, g.p, g.cur)
    sic: Number | Expression = (
        1 + g.pastsum[g.r, g.v, g.p] if stages.upper() == "YES" else Number(1)
    )
    p1 = f"{sysprefix}INSTCAP"
    tpulse = set_tpulse_GP(g=g, varcost=varcost, obj=obj)
    g.NcapYes.setRecords(None)
    g.rtp_obj.setRecords(None)
    g.rtp_npv.setRecords(None)
    g.rtp_capvl.setRecords(None)

    g.rtp_capvl[g.Rtp] = g.VAR_NCAP.l[g.Rtp] + g.ncap_pasti[g.Rtp]
    g.NcapYes[g.Rtp].where[g.rtp_capvl[g.Rtp] > 0] = True
    g.my_f[...] = Round(g.rpt_opt["OBJ", "1"])
    # $ SETLOCAL SIC '' SET TMP ''
    tmp: Number | Expression = Number(1)
    if stages.upper() == "YES":
        g.pastsum[g.NcapYes[g.r, g.t, g.p]] = Sum(
            g.SwTsw[g.Sow, g.t, g.ww], g.obj_sic[g.r, g.t, g.p, g.ww]
        )
        g.my_f[...] = Number(SpecialValues.EPS).where[g.my_f]
    # *------------------------------------------------------------------------------
    # * Hurdle rates
    g.coef_crf[g.ObjIcur[g.NcapYes[g.r, g.v, g.p], g.cur]].where[
        (g.ncap_drate[g.r, g.v, g.p] > 0.0)
    ] = Max(
        0.0,
        1.0
        - (
            (
                1.0
                - (
                    (1.0 + g.ncap_drate[g.r, g.v, g.p])
                    ** (-g.ncap_elife[g.r, g.v, g.p])
                )
            )
            / (
                1.0
                - ((1.0 + g.obj_rfr[g.r, g.v, g.cur]) ** (-g.ncap_elife[g.r, g.v, g.p]))
            )
        )
        / (
            g.ncap_drate[g.r, g.v, g.p]
            / g.obj_rfr[g.r, g.v, g.cur]
            * (
                (
                    (1.0 + g.ncap_drate[g.r, g.v, g.p])
                    / (1.0 + g.obj_rfr[g.r, g.v, g.cur])
                )
                ** Min(discshift - 1.0, -Number(0.5).where[g.ncap_iled[g.r, g.v, g.p]])
            )
        ),
    )
    # *------------------------------------------------------------------------------
    # * Lump-sum investment costs
    # *------------------------------------------------------------------------------
    cap_new = g.get_parameter(f"{cc.arg1}CAP_NEW")
    g.f[...] = g.rpt_opt["NCAP", "7"] > 0.0
    g.coef_rtp[g.Rtp[g.r, g.t, g.p]].where[g.PrcCap[g.r, g.p]] = (
        g.VAR_NCAP.l[g.Rtp].where[g.NcapYes[g.Rtp]]
        + Sum(
            g.Periodyr[g.t, g.YEoh].where[g.ncap_pasti[g.r, g.YEoh, g.p]],
            g.ncap_pasti[g.r, g.YEoh, g.p]
            * power(g.coef_rpti[g.Rtp], Number(1.0).where[g.t[g.YEoh]] - 1.0),
        ).where[g.f]
    )
    cap_new[*cc.arg2, g.Rvpt[g.r, g.t, g.p, g.tt], p1] = sparse(
        g.coef_rtp[g.r, g.t, g.p]
    )
    cap_new[*cc.arg2, g.Rtp[g.r, g.t, g.p], g.t, p1].where[
        ((~(g.Obj2a[g.Rtp])).where[g.coef_rtp[g.Rtp]])
    ] = g.coef_rpti[g.Rtp] * g.coef_rtp[g.Rtp]
    g.uncd1.setRecords(None)
    g.uncd1[g.j].where[(Ord(g.j) < 3.0)] = True
    etl_term = (
        (g.VAR_IC.l[g.r, g.t, g.p] * g.cor_salvi[g.r, g.t, g.p, g.cur]).where[
            g.seg[g.r, g.p]
        ]
        if etl == "YES"
        else 0
    )
    g.rtp_obj[g.jj[g.uncd1[g.j]], g.ObjIcur[g.NcapYes[g.r, g.t[g.v], g.p], g.cur]] = (
        etl_term
        + Sum(
            [
                g.ObjSumii[g.r, g.t, g.p, g.life, g.KEoh, g.jot],
                g.Invspred[g.KEoh, g.jot, g.Y, g.k],
            ],
            (
                macro.obj_icost_GP(*rkpcur) * sic.where[(Ord(g.j) == 2.0)]
                + (macro.obj_itax_GP(*rkpcur) - macro.obj_isub_GP(*rkpcur)).where[
                    (Ord(g.j) == 1.0)
                ]
            ),
        )
        * g.coef_rtp[g.r, g.t, g.p]
        * g.cor_salvi[g.r, g.t, g.p, g.cur]
        / g.obj_divi[g.r, g.t, g.p]
        / (
            (1.0 + g.g_drate[g.r, g.t, g.cur])
            ** (Number(discshift).where[(~(g.ncap_iled[g.r, g.t, g.p]))])
        )
    )
    g.sysplit[g.sysuc] = 1.0 - Sum(g.Sysucmap[g.sysuc, g.item], 1.0)
    with Loop(g.uncd1[g.j]):
        cap_new[*cc.arg2, g.r, g.t, g.p, g.tt, g.sysuc].where[
            (cap_new[*cc.arg2, g.r, g.t, g.p, g.tt, p1].where[g.Sucmap[g.j, g.sysuc]])
        ] = Sum(
            g.Rdcur[g.r, g.cur],
            g.rtp_obj[g.j, g.r, g.t, g.p, g.cur]
            * abs(g.sysplit[g.sysuc] - g.coef_crf[g.r, g.t, g.p, g.cur]),
        )
        with If(~(g.my_f)):
            g.coef_crf.setRecords(None)
    g.coef_rtp.setRecords(None)
    g.rtp_obj.setRecords(None)

    # *-----------------------------------------------------------------------------
    # * Objective function by component
    # *-----------------------------------------------------------------------------
    # * Check objective INV
    g.rtp_obj["1", g.ObjIcur[g.NcapYes[g.r, g.v, g.p], g.cur]] = (
        Sum(
            g.ObjSumii[g.r, g.v, g.p, g.age, g.KEoh, g.jot],
            capjd
            * Sum(
                g.Invspred[g.KEoh, g.jot, g.year, g.k],
                g.obj_disc[g.r, g.k, g.cur]
                * (1.0 - g.salv_inv[g.r, g.v, g.p, g.year])
                * macro.obj_icost_GP(*rkpcur),
            )
            * (
                g.VAR_NCAP.l[g.r, g.v, g.p].where[g.t[g.v]]
                + g.obj_pasti[g.r, g.v, g.p, g.cur]
            )
            * sic
            * g.cor_salvi[g.r, g.v, g.p, g.cur]
            / g.obj_divi[g.r, g.v, g.p],
        )
        + Sum(
            g.ObjSumiii[g.r, g.v, g.p, g.ll, g.k, g.Y],
            g.obj_disc[g.r, g.Y, g.cur]
            * (1.0 - g.salv_inv[g.r, g.v, g.p, g.ll])
            * (
                g.VAR_NCAP.l[g.r, g.v, g.p].where[g.t[g.v]]
                + g.obj_pasti[g.r, g.v, g.p, g.cur]
            )
            / g.obj_diviii[g.r, g.v, g.p]
            * (
                g.cor_salvd[g.r, g.v, g.p, g.cur] * macro.obj_dcost_GP(*rkpcur)
                - Sum(
                    g.c.where[g.ncap_ocom[g.r, g.v, g.p, g.c]],
                    g.ncap_ocom[g.r, g.v, g.p, g.c]
                    * g.ncap_valu[g.r, g.k, g.p, g.c, g.cur],
                ).where[(~(g.YEoh[g.Y]))]
            ),
        )
        - Sum(
            g.ObjSumivs[g.r, g.v, g.p, g.k, g.Y],
            g.obj_disc[g.r, g.Y, g.cur]
            * g.salv_inv[g.r, g.v, g.p, g.k]
            * macro.obj_dlagc_GP(*rkpcur)
            * g.rtp_capvl[g.r, g.v, g.p],
        )
    )

    # * Discounted taxes & subsidies
    g.rtp_obj["2", g.ObjIcur[g.NcapYes[g.r, g.v, g.p], g.cur]] = Sum(
        g.ObjSumii[g.r, g.v, g.p, g.age, g.KEoh, g.jot],
        capjd
        * Sum(
            g.Invspred[g.KEoh, g.jot, g.year, g.k],
            g.obj_disc[g.r, g.k, g.cur]
            * (1.0 - g.salv_inv[g.r, g.v, g.p, g.year])
            * (macro.obj_itax_GP(*rkpcur) - macro.obj_isub_GP(*rkpcur)),
        )
        * (
            g.VAR_NCAP.l[g.r, g.v, g.p].where[g.t[g.v]]
            + g.obj_pasti[g.r, g.v, g.p, g.cur]
        )
        * g.cor_salvi[g.r, g.v, g.p, g.cur]
        / g.obj_divi[g.r, g.v, g.p],
    )

    # $IF NOT DEFINED VNRET $GOTO ISUM
    if is_vnret_defined:
        g.VAR_SCAP.l[g.r, g.t, "0", g.p].where[
            g.ncap_fdr[g.r, g.t, g.p].where[
                g.rvprl[g.r, "0", g.p].where[g.rvprl[g.r, g.t, g.p]]
            ]
        ] = g.rtp_capvl[g.r, g.t, g.p]
        g.par_objcap[g.ObjIcur[g.NcapYes[g.r, g.v, g.p], g.cur]].where[
            g.rvprl[g.r, g.v, g.p]
        ] = (
            g.objscc[g.r, g.v, g.p, g.cur]
            * g.obj_dceoh[g.r, g.cur]
            * (g.rtp_capvl[g.r, g.v, g.p] - g.VAR_SCAP.l[g.r, g.v, "0", g.p]).where[
                g.ObjSums[g.r, g.v, g.p]
            ]
        )
        g.rtp_obj["1", g.r, g.v, g.p, g.cur].where[
            g.par_objcap[g.r, g.v, g.p, g.cur]
        ] = g.rtp_obj["1", g.r, g.v, g.p, g.cur] + g.par_objcap[
            g.r, g.v, g.p, g.cur
        ] * (
            1.0
            - (
                1.0
                / (
                    1.0
                    + g.rtp_obj["1", g.r, g.v, g.p, g.cur]
                    / g.rtp_obj["2", g.r, g.v, g.p, g.cur]
                )
            ).where[(g.rtp_obj["2", g.r, g.v, g.p, g.cur] > 0.0)]
        )
        g.rtp_obj["2", g.r, g.v, g.p, g.cur].where[
            (
                (g.rtp_obj["2", g.r, g.v, g.p, g.cur] > 0.0).where[
                    g.par_objcap[g.r, g.v, g.p, g.cur]
                ]
            )
        ] = g.rtp_obj["2", g.r, g.v, g.p, g.cur] + g.par_objcap[
            g.r, g.v, g.p, g.cur
        ] / (
            1.0
            + g.rtp_obj["1", g.r, g.v, g.p, g.cur]
            / g.rtp_obj["2", g.r, g.v, g.p, g.cur]
        )
        g.RtpIshpr[g.Rtp[g.r, g.v, g.p]].where[g.PrcRcap[g.r, g.p]] = True
        # $ SET TMP (1-(VAR_SCAP.L(R,V,Y,P)/PASTSUM(R,V,P)/OBJ_DIVIV(R,V,P))$PRC_RCAP(R,P))*
        tmp = (
            1.0
            - (
                g.VAR_SCAP.l[g.r, g.v, g.Y, g.p]
                / g.pastsum[g.r, g.v, g.p]
                / g.obj_diviv[g.r, g.v, g.p]
            ).where[g.PrcRcap[g.r, g.p]]
        )
    # $LABEL ISUM

    reg_wobj = g.get_parameter(f"{cc.arg1}REG_WOBJ")
    cst_pvp = g.get_parameter(f"{cc.arg1}CST_PVP")
    var_obj = g.get_variable(f"{var}_OBJ")
    reg_wobj[*cc.arg2, g.r, "INVX", g.cur] = Sum(
        g.ObjIcur[g.NcapYes[g.r, g.v, g.p], g.cur],
        g.rtp_obj["2", g.r, g.v, g.p, g.cur],
    )
    g.objval_1[...] = Sum(
        g.ObjIcur[g.NcapYes[g.r, g.v, g.p], g.cur], g.rtp_obj["1", g.r, g.v, g.p, g.cur]
    ) + Sum(g.Rdcur[g.r, g.cur], reg_wobj[*cc.arg2, g.r, "INVX", g.cur])
    g.objval_2[...] = Sum(
        g.Rdcur[g.r, g.cur],
        Sum(g.obv, g.sum_obj["OBJINV", g.obv] * var_obj.l[g.r, g.obv, g.cur, *cc.arg3])
        - var_obj.l[g.r, "OBJSAL", g.cur, *cc.arg3],
    )
    # $IF NOT %1==S DISPLAY OBJVAL_1,OBJVAL_2;
    if cc.arg1 != "S":
        gams_display(g, g.objval_1, g.objval_2)

    with gams_if(g, g.my_f):
        g.Sysinv[f"{cc.arg4}INV+"] = True
    with gams_if(g, g.my_f > 0):
        project(source=g.rtp_obj, target=g.Trackp)
        cst_pvp[*cc.arg2, g.Sysinv, g.Trackp[g.r, g.p]] = Sum(
            Domain(g.j, g.v, g.cur).where[g.rtp_obj[g.j, g.r, g.v, g.p, g.cur]],
            g.rtp_obj[g.j, g.r, g.v, g.p, g.cur]
            * abs(g.sysone[g.Sysinv] - g.coef_crf[g.r, g.v, g.p, g.cur]),
        )

    # *------------------------------------------------------------------------------
    # * Fixed costs / sub / tax
    # *------------------------------------------------------------------------------
    # * Check objective FIX
    g.pastsum[g.NcapYes[g.r, g.v, g.p]].where[g.obj_diviv[g.r, g.v, g.p]] = (
        g.rtp_capvl[g.r, g.v, g.p] / g.obj_diviv[g.r, g.v, g.p]
    )

    g.rtp_npv["1", g.ObjFcur[g.NcapYes[g.r, g.v, g.p], g.cur]] = (
        Sum(
            g.ObjSumiv[g.KEoh, g.r, g.v, g.p, g.jot, g.life].where[
                (~(g.RtpIshpr[g.r, g.v, g.p]))
            ],
            Sum(
                g.Invspred[g.KEoh, g.jot, g.ll, g.k],
                g.obj_life[g.ll, g.r, g.jot, g.life, g.cur]
                * capwd
                * macro.obj_fom_GP(*rkpcur),
            )
            * g.pastsum[g.r, g.v, g.p],
        )
        + Sum(
            g.ObjSumiv[g.KEoh, g.RtpIshpr[g.r, g.v, g.p], g.jot, g.life],
            g.pastsum[g.r, g.v, g.p]
            * Sum(
                g.Invspred[g.KEoh, g.jot, g.ll, g.k],
                capwd
                * Sum(
                    g.Ktyage[g.ll, g.Y, g.YEoh, g.age].where[g.Opyear[g.life, g.age]],
                    g.obj_disc[g.r, g.YEoh, g.cur]
                    * (
                        1.0
                        + g.rtp_cpx[g.r, g.v, g.p, g.Y].where[g.ncap_cpx[g.r, g.v, g.p]]
                    )
                    * tmp
                    * macro.obj_fom_GP(*rkpcur)
                    * (
                        1.0
                        + Sum(
                            g.RtpShape[g.r, g.v, g.p, "1", g.j, g.jj],
                            g.shape[g.j, g.age] * g.multi[g.jj, g.YEoh] - 1.0,
                        )
                    ),
                ),
            ),
        )
        + Sum(
            g.ObjSumivs[g.r, g.v, g.p, g.k, g.Y],
            g.obj_disc[g.r, g.Y, g.cur]
            * macro.obj_dlagc_GP(*rkpcur)
            * g.pastsum[g.r, g.v, g.p],
        )
    )

    # * Discounted taxes & subsidies
    g.rtp_npv["2", g.ObjFcur[g.NcapYes[g.r, g.v, g.p], g.cur]] = Sum(
        g.ObjSumiv[g.KEoh, g.r, g.v, g.p, g.jot, g.life].where[
            (~(g.RtpIshpr[g.r, g.v, g.p]))
        ],
        Sum(
            g.Invspred[g.KEoh, g.jot, g.ll, g.k],
            g.obj_life[g.ll, g.r, g.jot, g.life, g.cur]
            * capwd
            * (macro.obj_ftx_GP(*rkpcur) - macro.obj_fsb_GP(*rkpcur)),
        )
        * g.pastsum[g.r, g.v, g.p],
    ) + Sum(
        g.ObjSumiv[g.KEoh, g.RtpIshpr[g.r, g.v, g.p], g.jot, g.life],
        g.pastsum[g.r, g.v, g.p]
        * Sum(
            g.Invspred[g.KEoh, g.jot, g.ll, g.k],
            capwd
            * Sum(
                g.Ktyage[g.ll, g.Y, g.YEoh, g.age].where[g.Opyear[g.life, g.age]],
                g.obj_disc[g.r, g.YEoh, g.cur]
                * (1.0 + g.rtp_cpx[g.r, g.v, g.p, g.Y].where[g.ncap_cpx[g.r, g.v, g.p]])
                * tmp
                * (
                    macro.obj_ftx_GP(*rkpcur)
                    * (
                        1.0
                        + Sum(
                            g.RtpShape[g.r, g.v, g.p, "2", g.j, g.jj],
                            g.shape[g.j, g.age] * g.multi[g.jj, g.YEoh] - 1.0,
                        )
                    )
                    - macro.obj_fsb_GP(*rkpcur)
                    * (
                        1.0
                        + Sum(
                            g.RtpShape[g.r, g.v, g.p, "3", g.j, g.jj],
                            g.shape[g.j, g.age] * g.multi[g.jj, g.YEoh] - 1.0,
                        )
                    )
                ),
            ),
        ),
    )

    reg_wobj[*cc.arg2, g.r, "FIXX", g.cur] = Sum(
        g.ObjFcur[g.NcapYes[g.r, g.v, g.p], g.cur], g.rtp_npv["2", g.r, g.v, g.p, g.cur]
    )
    g.objval_1[...] = Sum(
        g.ObjFcur[g.NcapYes[g.r, g.v, g.p], g.cur], g.rtp_npv["1", g.r, g.v, g.p, g.cur]
    ) + Sum(g.Rdcur[g.r, g.cur], reg_wobj[*cc.arg2, g.r, "FIXX", g.cur])
    g.objval_2[...] = Sum(
        g.Rdcur[g.Reg, g.cur],
        Sum(
            g.obv, g.sum_obj["OBJFIX", g.obv] * var_obj.l[g.Reg, g.obv, g.cur, *cc.arg3]
        ),
    )
    # $IF NOT %1==S DISPLAY OBJVAL_1,OBJVAL_2;
    if cc.arg1 != "S":
        gams_display(g, g.objval_1, g.objval_2)

    with gams_if(g, g.my_f > 0):
        project(source=g.rtp_npv, target=g.Trackp)
        cst_pvp[*cc.arg2, f"{cc.arg4}FIX", g.Trackp[g.r, g.p]] = Sum(
            Domain(g.j, g.v, g.cur).where[g.rtp_npv[g.j, g.r, g.v, g.p, g.cur]],
            g.rtp_npv[g.j, g.r, g.v, g.p, g.cur],
        )
    g.pastsum.setRecords(None)
    g.Trackp.setRecords(None)

    g.uncd1.setRecords(None)
    g.uncd1["1"] = g.my_f + g.acl

    # $ BATINCLUDE eqobjvar.rpt PAR J(UNCD1), "J('2')," Y_EOH SUM
    eqobjvar_tmp: TpulseType = (
        g.YEoh.where[g.obj_lint[g.r, g.t, g.YEoh, g.cur]],
        g.obj_lint[g.r, g.t, g.YEoh, g.cur],
    )
    eqobjvar_rpt_GP(
        g=g,
        config=EqobjvarRptConfig(
            arg1="PAR",
            arg2=(g.j[g.uncd1],),
            arg3=(g.j["2"],),
            arg4=(g.YEoh,),
            arg5=True,
        ),
        pgprim=pgprim,
        tpulse=tpulse,
        tmp=eqobjvar_tmp,
        stages=stages,
        is_vnret_defined=is_vnret_defined,
        varv=varv,
        sws=sws,
        varm=varm,
    )
    cst_pvc = g.get_parameter(f"{cc.arg1}CST_PVC")

    with gams_if(g, g.my_f > 0):
        aggregate(source=g.par_actc, target=g.par_rpmx)
        cst_pvp[*cc.arg2, f"{cc.arg4}ACT", g.Rp[g.r, g.p]] = sparse(
            Sum(
                Domain(g.j, g.v, g.t, g.c, g.cur).where[
                    g.par_rpmx[g.r, g.p, g.j, g.v, g.t, g.c, g.cur]
                ],
                g.par_rpmx[g.r, g.p, g.j, g.v, g.t, g.c, g.cur],
            )
        )
        aggregate(source=g.par_floc, target=g.par_rpmx)
        cst_pvp[*cc.arg2, f"{cc.arg4}FLO", g.Rp[g.r, g.p]] = sparse(
            Sum(
                Domain(g.j, g.v, g.t, g.c, g.cur).where[
                    g.par_rpmx[g.r, g.p, g.j, g.v, g.t, g.c, g.cur]
                ],
                g.par_rpmx[g.r, g.p, g.j, g.v, g.t, g.c, g.cur],
            )
        )
        aggregate(source=g.par_comc, target=g.par_rcmx)
        cst_pvc[*cc.arg2, f"{cc.arg4}COM", g.Rc[g.r, g.c]] = sparse(
            Sum(
                Domain(g.j, g.t, g.cur).where[g.par_rcmx[g.r, g.c, g.j, g.t, g.cur]],
                g.par_rcmx[g.r, g.c, g.j, g.t, g.cur],
            )
        )
    reg_wobj[*cc.arg2, g.r, "VARX", g.cur] = Sum(
        Domain(g.v, g.t, g.p, g.c).where[
            g.par_floc["2", g.r, g.v, g.t, g.p, g.c, g.cur]
        ],
        g.par_floc["2", g.r, g.v, g.t, g.p, g.c, g.cur],
    ) + Sum(
        Domain(g.t, g.c).where[g.par_comc["2", g.r, g.t, g.c, g.cur]],
        g.par_comc["2", g.r, g.t, g.c, g.cur],
    )
    # *------------------------------------------------------------------------------
    with Loop(g.Rdcur[g.r, g.cur]):
        reg_wobj[*cc.arg2, g.r, "INV", g.cur] = (
            Sum(
                g.obv,
                g.sum_obj["OBJINV", g.obv] * var_obj.l[g.r, g.obv, g.cur, *cc.arg3],
            )
            - var_obj.l[g.r, "OBJSAL", g.cur, *cc.arg3]
            - reg_wobj[*cc.arg2, g.r, "INVX", g.cur]
            + SpecialValues.EPS
        )
        reg_wobj[*cc.arg2, g.r, "FIX", g.cur] = (
            Sum(
                g.obv,
                g.sum_obj["OBJFIX", g.obv] * var_obj.l[g.r, g.obv, g.cur, *cc.arg3],
            )
            - reg_wobj[*cc.arg2, g.r, "FIXX", g.cur]
            + SpecialValues.EPS
        )
        reg_wobj[*cc.arg2, g.r, "VAR", g.cur] = (
            Sum(
                g.obv,
                g.sum_obj["OBJVAR", g.obv] * var_obj.l[g.r, g.obv, g.cur, *cc.arg3],
            )
            - reg_wobj[*cc.arg2, g.r, "VARX", g.cur]
            + SpecialValues.EPS
        )
        # * Elastic demand costs
        # Not folded into an identity 0: EPS is a Python -0.0, so EPS + 0 would drop it.
        if timesed == "YES":
            var_objels = g.get_variable(f"{var}_OBJELS")
            reg_wobj[*cc.arg2, g.r, "ELS", g.cur] = SpecialValues.EPS + Sum(
                g.bd,
                var_objels.l[g.r, g.bd, g.cur, *cc.arg3]
                * (g.bdsig[g.bd] - Number(1.0).where[g.Lnx[g.bd]]),
            )
        else:
            reg_wobj[*cc.arg2, g.r, "ELS", g.cur] = SpecialValues.EPS

    # $IFI %5==0 $EXIT
    if cc.arg5.upper() != "0":
        # *------------------------------------------------------------------------------
        # * Calculate VAR_NCAP coefficients
        # $BATINCLUDE rpt_objc.rpt "%1" "%2" %4
        rpt_objc_rpt_GP(
            g=g,
            cc=RptObjcRptConfig(arg1=cc.arg1, arg2=cc.arg2, arg3=cc.arg4),
            capjd=capjd,
            capwd=capwd,
            tpulse_GP=tpulse,
            stages=stages,
            bencost=bencost,
        )
