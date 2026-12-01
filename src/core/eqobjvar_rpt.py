# eqobjvar_rpt.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * EQOBJVAR - the variable O&M, flow and commodity direct costs
# *  arg1 - mod or prefix
# *  arg2 - '1', or J(UNCD1),
# *  arg3 - '2', or J(UNCD1),
# *  arg4 - T OR Y_EOH
# *  arg5 - SUM or ''

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gamspy import Domain, Loop, Number, Sum, sparse
from gamspy.math import diag, power, project

from core.base_class import GamsClass
from core.cal_caps_mod import CalCapsModConfig, cal_caps_mod_GP
from core.utils import gams_display, wrap_in_sum
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy import Expression
    from gamspy._symbols.implicits import ImplicitSet

    from core.utils import SET_OR_ALIAS, TpulseType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class EqobjvarRptConfig:
    """Strongly typed data contract for eqobjvar.rpt."""

    # %1 - 'mod' selects the legacy reporting, anything else is a parameter prefix
    arg1: str = "mod"
    # %2 - leading J(...) index of the cost slice, e.g. (g.j["1"],) or (g.j[g.uncd1],)
    arg2: tuple[SET_OR_ALIAS, ...] | tuple[()] = ()
    # %3 - leading J(...) index of the tax/sub slice, e.g. (g.j["2"],)
    arg3: tuple[SET_OR_ALIAS, ...] | tuple[()] = ()
    # %4 - year index, e.g. (g.t,) or (g.YEoh,)
    arg4: tuple[SET_OR_ALIAS, ...] = ()
    # %5 - True where the legacy '%5' was SUM
    arg5: bool = False


class EqobjvarRpt(GamsClass):
    """Translation unit for eqobjvar.rpt."""

    # Instance attributes
    module_name: str = "eqobjvar_rpt"
    gams_source: str = "eqobjvar.rpt"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        config: EqobjvarRptConfig,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        self.tc.enqueue(
            self.exec_eqobjvar_rpt,
            config=self.config,
            pgprim=self.env.pgprim,
            tpulse=self.env.tpulse_GP,
            tmp=self.env.tmp_GP,
            stages=self.env.stages,
            is_vnret_defined=self.tc.defined("VNRET"),
            varv=self.env.varv_GP,
            sws=self.env.sws_GP,
            varm=self.env.varm_GP,
        )

    def exec_eqobjvar_rpt(
        self: EqobjvarRpt,
        config: EqobjvarRptConfig,
        pgprim: str,
        tpulse: TpulseType,
        tmp: Expression | Number | int | TpulseType,
        stages: str,
        is_vnret_defined: bool,
        varv: tuple[str, ImplicitSet | None],
        sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
        varm: tuple[str, ImplicitSet | None],
    ) -> None:
        eqobjvar_rpt_GP(
            g=self.tc,
            config=config,
            pgprim=pgprim,
            tpulse=tpulse,
            tmp=tmp,
            stages=stages,
            is_vnret_defined=is_vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
        )


def eqobjvar_rpt_GP(
    g: TimesModelClass,
    config: EqobjvarRptConfig,
    pgprim: str,
    tpulse: TpulseType | tuple[()],
    tmp: Expression | Number | int | TpulseType | tuple[()],
    stages: str,
    is_vnret_defined: bool,
    varv: tuple[str, ImplicitSet | None],
    sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
    varm: tuple[str, ImplicitSet | None],
) -> None:
    # $IFI '%1'==MOD $GOTO LEGACY
    if config.arg1.upper() != "MOD":
        # $IFI '%5'=='' $SET TPULSE '' SET TMP ''
        if not config.arg5:
            tpulse = ()
            tmp = ()
        eqobjvar_rpt_current_GP(
            g=g,
            config=config,
            pgprim=pgprim,
            tpulse=tpulse,
            tmp=tmp,
            stages=stages,
            is_vnret_defined=is_vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
        )
    else:
        eqobjvar_rpt_legacy_GP(
            g=g,
            is_vnret_defined=is_vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
        )


def eqobjvar_rpt_current_GP(
    g: TimesModelClass,
    config: EqobjvarRptConfig,
    pgprim: str,
    tpulse: TpulseType | tuple[()],
    tmp: Expression | Number | int | TpulseType | tuple[()],
    stages: str,
    is_vnret_defined: bool,
    varv: tuple[str, ImplicitSet | None],
    sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
    varm: tuple[str, ImplicitSet | None],
) -> None:
    cc = config
    # %4 is a single year index here; an empty %4 only occurs on the legacy (mod) path
    (arg4,) = cc.arg4
    actc = g.get_parameter(f"{cc.arg1}_ACTC")
    comc = g.get_parameter(f"{cc.arg1}_COMC")
    floc = g.get_parameter(f"{cc.arg1}_FLOC")

    if stages.upper() == "YES":
        g.z[...] = Sum(g.w[g.Sow], g.sw_prob[g.w])

    # *------------------------------------------------------------------------------
    actc.setRecords(None)
    comc.setRecords(None)
    floc.setRecords(None)

    # *------------------------------------------------------------------------------
    # * Costs based on overall activity of process
    # *------------------------------------------------------------------------------
    actc[*cc.arg2, g.RtpVintyr[g.r, g.v, g.t, g.p], pgprim, g.cur].where[
        g.Rdcur[g.r, g.cur].where[macro.obj_acost_GP(g.r, g.t, g.p, g.cur)]
    ] = wrap_in_sum(macro.obj_acost_GP(g.r, arg4, g.p, g.cur), tpulse) * Sum(
        g.PrcTs[g.r, g.p, g.s],
        g.VAR_ACT.l[g.r, g.v, g.t, g.p, g.s]
        * power(g.rs_stgav[g.r, g.s], Number(1).where[g.RpStg[g.r, g.p]]),
    )
    actc[*cc.arg3, g.RtpVintyr[g.r, g.v, g.t, g.p], g.c[pgprim], g.cur].where[
        g.RpcCur[g.r, g.p, g.c, g.cur]
    ] = (
        Sum(
            g.RpUps[g.r, g.p, g.tsl, g.lA["UP"]],
            wrap_in_sum(g.act_cstup[g.r, g.v, g.p, g.tsl, g.cur], tpulse)
            * Sum(
                g.TsGroup[g.r, g.tsl, g.s],
                g.rs_stgprd[g.r, g.s] * g.VAR_UPS.l[g.r, g.v, g.t, g.p, g.s, g.lA],
            ),
        )
        + Sum(
            g.RpUpt[g.r, g.p, g.upt, "UP"],
            wrap_in_sum(
                g.act_cstsd[g.r, g.v, g.p, g.upt, "FX", g.cur]
                * Sum(
                    g.TsGroup[g.r, g.tsl, g.s].where[g.RpDpl[g.r, g.p, g.tsl]],
                    g.rs_stgprd[g.r, g.s] * g.VAR_UPT.l[g.r, g.v, g.t, g.p, g.s, g.upt],
                ),
                tpulse,
            ),
        )
        + Sum(
            g.RpUpr[g.r, g.p, g.Bdneq[g.bd]],
            wrap_in_sum(g.act_cstrmp[g.r, g.v, g.p, g.bd, g.cur], tpulse)
            * Sum(
                g.PrcTs[g.r, g.p, g.s],
                g.rs_stgprd[g.r, g.s] * g.VAR_UDP.l[g.r, g.v, g.t, g.p, g.s, g.bd],
            ),
        )
    )

    # *------------------------------------------------------------------------------
    # * Commodity added costs and sub/tax
    # *------------------------------------------------------------------------------
    comc[*cc.arg2, g.r, g.t, g.c, g.cur].where[g.Rdcur[g.r, g.cur]] = sparse(
        Sum(
            g.RhsCombal[g.r, g.t, g.c, g.s],
            g.VAR_COMNET.l[g.r, g.t, g.c, g.s]
            * wrap_in_sum(g.obj_comnt[g.r, arg4, g.c, g.s, "COST", g.cur], tpulse),
        )
        + Sum(
            g.RhsComprd[g.r, g.t, g.c, g.s],
            g.VAR_COMPRD.l[g.r, g.t, g.c, g.s]
            * wrap_in_sum(g.obj_compd[g.r, arg4, g.c, g.s, "COST", g.cur], tpulse),
        )
    )
    comc[*cc.arg3, g.r, g.t, g.c, g.cur].where[g.Rdcur[g.r, g.cur]] = sparse(
        Sum(
            g.RhsCombal[g.r, g.t, g.c, g.s],
            g.VAR_COMNET.l[g.r, g.t, g.c, g.s]
            * wrap_in_sum(
                g.obj_comnt[g.r, arg4, g.c, g.s, "TAX", g.cur]
                + g.obj_comnt[g.r, arg4, g.c, g.s, "SUB", g.cur],
                tpulse,
            ),
        )
        + Sum(
            g.RhsComprd[g.r, g.t, g.c, g.s],
            g.VAR_COMPRD.l[g.r, g.t, g.c, g.s]
            * wrap_in_sum(
                g.obj_compd[g.r, arg4, g.c, g.s, "TAX", g.cur]
                + g.obj_compd[g.r, arg4, g.c, g.s, "SUB", g.cur],
                tpulse,
            ),
        )
    )
    if stages.upper() == "YES":
        comc[*cc.arg3, g.Rtc[g.r, g.t, g.c], g.cur].where[g.Rdcur[g.r, g.cur]] = sparse(
            Sum(
                Domain(
                    g.RtcsVarc[g.Rtc, g.s], g.comvar, g.SwTsw[g.Sow, g.t, g.w]
                ).where[g.s_com_tax[g.Rtc, g.s, g.comvar, g.cur, "1", g.w]],
                (
                    wrap_in_sum(
                        g.s_com_tax[g.r, arg4, g.c, g.s, g.comvar, g.cur, "1", g.w],
                        # %TMP% is a pulse pair whenever %5 is SUM (rpt_obj.rpt);
                        # env.tmp_GP's multiplier forms never reach this line
                        tmp,  # type: ignore[arg-type]
                    )
                    * (
                        g.VAR_COMPRD.l[g.Rtc, g.s].where[diag("PRD", g.comvar)]
                        + g.VAR_COMNET.l[g.Rtc, g.s].where[diag("NET", g.comvar)]
                    )
                    + comc[g.j, g.Rtc, g.cur] * g.g_yrfr[g.r, g.s]
                )
                * g.sw_prob[g.w]
                / g.z,
            )
        )

    # *------------------------------------------------------------------------------
    # * Commodity costs associated with imports/exports from outside study area
    # *------------------------------------------------------------------------------
    floc[*cc.arg2, g.RtpVintyr[g.r, g.v, g.t, g.p], g.c, g.cur].where[
        g.Rdcur[g.r, g.cur].where[g.Rpc[g.r, g.p, g.c].where[g.RpIre[g.r, g.p]]]
    ] = sparse(
        Sum(
            [
                g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s],
                g.RpcIreio[g.r, g.p, g.c, g.ie, "OUT"],
            ],
            wrap_in_sum(g.obj_ipric[g.r, arg4, g.p, g.c, g.s, g.ie, g.cur], tpulse)
            * g.par_ire[g.r, g.v, g.t, g.p, g.c, g.s, g.ie],
        )
    )

    # *------------------------------------------------------------------------------
    # * Flow level costs
    # *------------------------------------------------------------------------------
    project(source=g.par_flo, target=g.Trackpc)
    floc[*cc.arg2, g.RtpVintyr[g.r, g.v, g.t, g.p], g.c, g.cur].where[
        g.ObjVflo[g.r, g.p, g.c, g.cur, "COST"].where[g.Trackpc[g.r, g.p, g.c]]
    ] = Sum(
        g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s],
        Sum(
            g.TsAnn[g.s, g.ts],
            wrap_in_sum(
                macro.obj_fcost_GP(g.r, arg4, g.p, g.c, g.ts, g.cur)
                + macro.obj_fdelv_GP(g.r, arg4, g.p, g.c, g.ts, g.cur),
                tpulse,
            ),
        )
        * g.par_flo[g.r, g.v, g.t, g.p, g.c, g.s],
    )

    floc[*cc.arg2, g.RtpVintyr[g.r, g.v, g.t, g.p], g.c, g.cur].where[
        g.ObjVflo[g.r, g.p, g.c, g.cur, "COST"].where[g.RpcStg[g.r, g.p, g.c]]
    ] = Sum(
        g.RpcsVar[g.r, g.p, g.c, g.s],
        Sum(
            g.TsAnn[g.s, g.ts],
            wrap_in_sum(
                g.VAR_SIN.l[g.r, g.v, g.t, g.p, g.c, g.s]
                * macro.obj_fcost_GP(g.r, arg4, g.p, g.c, g.ts, g.cur)
                + g.VAR_SOUT.l[g.r, g.v, g.t, g.p, g.c, g.s]
                * g.stg_eff[g.r, g.v, g.p]
                * macro.obj_fdelv_GP(g.r, arg4, g.p, g.c, g.ts, g.cur),
                tpulse,
            ),
        ),
    )

    floc[*cc.arg2, g.RtpVintyr[g.r, g.v, g.t, g.p], g.c, g.cur].where[
        g.ObjVflo[g.r, g.p, g.c, g.cur, "COST"].where[g.RpIre[g.r, g.p]]
    ] = floc[g.j, g.r, g.v, g.t, g.p, g.c, g.cur] + Sum(
        g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s],
        Sum(
            g.TsAnn[g.s, g.ts],
            wrap_in_sum(
                macro.obj_fcost_GP(g.r, arg4, g.p, g.c, g.ts, g.cur)
                + macro.obj_fdelv_GP(g.r, arg4, g.p, g.c, g.ts, g.cur),
                tpulse,
            ),
        )
        * (
            Sum(
                g.RpcIre[g.r, g.p, g.c, g.ie],
                g.par_ire[g.r, g.v, g.t, g.p, g.c, g.s, g.ie],
            )
            + Sum(
                g.io.where[g.f_inouts[g.r, g.v, g.t, g.p, g.c, g.s, g.io]],
                g.f_inouts[g.r, g.v, g.t, g.p, g.c, g.s, g.io],
            )
        ),
    )

    # * handle the fact that commodity costs may be associated with capacity
    obj_fcost_fdelv = wrap_in_sum(
        macro.obj_fcost_GP(g.r, arg4, g.p, g.c, g.sl, g.cur)
        + macro.obj_fdelv_GP(g.r, arg4, g.p, g.c, g.sl, g.cur),
        tpulse,
    )
    # BATINCLUDE cal_caps.mod T 'SUM(TS_ANN(TS,SL),%5(%TPULSE%(OBJ_FCOST(R,%4,P,C,SL,CUR)+OBJ_FDELV(R,%4,P,C,SL,CUR))))' TS .L
    include_cal_caps_1 = cal_caps_mod_GP(
        g=g,
        config=CalCapsModConfig(
            is_vnret_defined=is_vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
            arg1=g.t,
            arg2=Sum(g.TsAnn[g.ts, g.sl], obj_fcost_fdelv),
            arg3=g.ts,
            is_output=True,
        ),
    )
    floc[*cc.arg2, g.r, g.v, g.t, g.p, g.c, g.cur].where[
        g.Vnt[g.v, g.t].where[
            g.ObjVflo[g.r, g.p, g.c, g.cur, "COST"].where[
                g.RpcCapflo[g.r, g.v, g.p, g.c]
            ]
        ]
    ] = floc[g.j, g.r, g.v, g.t, g.p, g.c, g.cur] + Sum(
        g.Annual[g.s], include_cal_caps_1
    )

    # *------------------------------------------------------------------------------
    # * Flow level tax/sub
    # *------------------------------------------------------------------------------
    floc[*cc.arg3, g.RtpVintyr[g.r, g.v, g.t, g.p], g.c, g.cur].where[
        g.ObjVflo[g.r, g.p, g.c, g.cur, "TAX"].where[g.Trackpc[g.r, g.p, g.c]]
    ] = Sum(
        g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s],
        Sum(
            g.TsAnn[g.s, g.ts],
            wrap_in_sum(macro.obj_ftax_GP(g.r, arg4, g.p, g.c, g.ts, g.cur), tpulse),
        )
        * g.par_flo[g.r, g.v, g.t, g.p, g.c, g.s],
    )

    floc[*cc.arg3, g.RtpVintyr[g.r, g.v, g.t, g.p], g.c, g.cur].where[
        g.ObjVflo[g.r, g.p, g.c, g.cur, "TAX"].where[g.RpIre[g.r, g.p]]
    ] = Sum(
        g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s],
        Sum(
            g.TsAnn[g.s, g.ts],
            wrap_in_sum(macro.obj_ftax_GP(g.r, arg4, g.p, g.c, g.ts, g.cur), tpulse),
        )
        * (
            Sum(
                g.RpcIre[g.r, g.p, g.c, g.ie],
                g.par_ire[g.r, g.v, g.t, g.p, g.c, g.s, g.ie],
            )
            + Sum(
                g.io.where[g.f_inouts[g.r, g.v, g.t, g.p, g.c, g.s, g.io]],
                g.f_inouts[g.r, g.v, g.t, g.p, g.c, g.s, g.io],
            )
        ),
    )

    # * handle the fact that commodity costs may be associated with capacity
    obj_ftax = wrap_in_sum(macro.obj_ftax_GP(g.r, arg4, g.p, g.c, g.sl, g.cur), tpulse)
    # BATINCLUDE cal_caps.mod T 'SUM(TS_ANN(TS,SL),%5(%TPULSE%(OBJ_FTAX(R,%4,P,C,SL,CUR))))' TS .L
    include_cal_caps_2 = cal_caps_mod_GP(
        g=g,
        config=CalCapsModConfig(
            is_vnret_defined=is_vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
            arg1=g.t,
            arg2=Sum(g.TsAnn[g.ts, g.sl], obj_ftax),
            arg3=g.ts,
            is_output=True,
        ),
    )
    floc[*cc.arg3, g.r, g.v, g.t, g.p, g.c, g.cur].where[
        g.Vnt[g.v, g.t].where[
            g.ObjVflo[g.r, g.p, g.c, g.cur, "TAX"].where[
                g.RpcCapflo[g.r, g.v, g.p, g.c]
            ]
        ]
    ] = floc[g.j, g.r, g.v, g.t, g.p, g.c, g.cur] + Sum(
        g.Annual[g.s], include_cal_caps_2
    )
    g.Trackpc.setRecords(None)

    # *------------------------------------------------------------------------------
    # * Commodity blending costs
    # *------------------------------------------------------------------------------
    comc[*cc.arg2, g.r, g.t, g.Ble, g.cur].where[g.Rdcur[g.r, g.cur]] = comc[
        g.j, g.r, g.t, g.Ble, g.cur
    ] + Sum(
        g.BleOpr[g.r, g.Ble, g.Opr],
        wrap_in_sum(g.obj_blndv[g.r, arg4, g.Ble, g.Opr, g.cur], tpulse)
        * g.VAR_BLND.l[g.r, g.t, g.Ble, g.Opr],
    )

    # *------------------------------------------------------------------------------


def eqobjvar_rpt_legacy_GP(
    g: TimesModelClass,
    is_vnret_defined: bool,
    varv: tuple[str, ImplicitSet | None],
    sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
    varm: tuple[str, ImplicitSet | None],
) -> None:
    include_cal_caps = cal_caps_mod_GP(
        g=g,
        config=CalCapsModConfig(
            is_vnret_defined=is_vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
            arg1=g.t,
            arg2=Sum(
                g.TsAnn[g.ts, g.sl],
                macro.obj_fcost_GP(g.r, g.YEoh, g.p, g.c, g.sl, g.cur)
                + macro.obj_fdelv_GP(g.r, g.YEoh, g.p, g.c, g.sl, g.cur)
                + macro.obj_ftax_GP(g.r, g.YEoh, g.p, g.c, g.sl, g.cur),
            ),
            arg3=g.ts,
            is_output=True,
        ),
    )

    # *==============================================================================
    # * Legacy reporting (by every year and timeslice, discounted):
    # * Generate Variable cost formulas summing over all active indexes by region and currency
    # *===============================================================================

    # *------------------------------------------------------------------------------
    # * Overall activity of a process based costs
    # *------------------------------------------------------------------------------
    with Loop(g.t):
        g.par_objact[g.r, g.v, g.YEoh, g.p, g.s, g.cur].where[
            g.Periodyr[g.t, g.YEoh]
            * g.RtpVintyr[g.r, g.v, g.t, g.p]
            * g.PrcTs[g.r, g.p, g.s]
        ] = (
            g.obj_disc[g.r, g.YEoh, g.cur]
            * macro.obj_acost_GP(g.r, g.YEoh, g.p, g.cur)
            * g.VAR_ACT.l[g.r, g.v, g.t, g.p, g.s]
            * power(g.rs_stgav[g.r, g.s], Number(1).where[g.RpStg[g.r, g.p]])
        )

    # *------------------------------------------------------------------------------
    # * Commodity added costs and sub/tax
    # *------------------------------------------------------------------------------
    with Loop(g.t):
        g.par_objcom[g.r, g.YEoh, g.c, g.s, g.cur].where[g.Periodyr[g.t, g.YEoh]] = (
            sparse(
                Sum(
                    g.RhsCombal[g.r, g.t, g.c, g.s],
                    g.obj_disc[g.r, g.YEoh, g.cur]
                    * g.VAR_COMNET.l[g.r, g.t, g.c, g.s]
                    * Sum(
                        g.costype, g.obj_comnt[g.r, g.YEoh, g.c, g.s, g.costype, g.cur]
                    ),
                )
                + Sum(
                    g.RhsComprd[g.r, g.t, g.c, g.s],
                    g.obj_disc[g.r, g.YEoh, g.cur]
                    * g.VAR_COMPRD.l[g.r, g.t, g.c, g.s]
                    * Sum(
                        g.costype, g.obj_compd[g.r, g.YEoh, g.c, g.s, g.costype, g.cur]
                    ),
                )
            )
        )

    # *------------------------------------------------------------------------------
    # * Commodity costs/tax/sub associated with imports/exports from outside study area (external regions)
    # *------------------------------------------------------------------------------
    with Loop(g.t):
        g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur].where[
            (
                g.Periodyr[g.t, g.YEoh]
                * g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s]
                * g.RtpVintyr[g.r, g.v, g.t, g.p]
            ).where[g.RpIre[g.r, g.p]]
        ] = sparse(
            Sum(
                g.RpcIreio[g.r, g.p, g.c, g.ie, "OUT"],
                g.obj_disc[g.r, g.YEoh, g.cur]
                * g.obj_ipric[g.r, g.YEoh, g.p, g.c, g.s, g.ie, g.cur]
                * g.par_ire[g.r, g.v, g.t, g.p, g.c, g.s, g.ie],
            )
        )

    # *------------------------------------------------------------------------------
    # * Flow level costs/tax/sub
    # *------------------------------------------------------------------------------
    with Loop(g.t):
        g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur].where[
            g.Periodyr[g.t, g.YEoh]
            * g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s]
            * g.RtpVintyr[g.r, g.v, g.t, g.p]
            * g.RpFlo[g.r, g.p]
        ] = (
            g.obj_disc[g.r, g.YEoh, g.cur]
            * g.par_flo[g.r, g.v, g.t, g.p, g.c, g.s]
            * Sum(
                g.TsAnn[g.s, g.ts],
                macro.obj_fcost_GP(g.r, g.YEoh, g.p, g.c, g.ts, g.cur)
                + macro.obj_fdelv_GP(g.r, g.YEoh, g.p, g.c, g.ts, g.cur)
                + macro.obj_ftax_GP(g.r, g.YEoh, g.p, g.c, g.ts, g.cur),
            )
        )

    with Loop(g.t):
        g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur].where[
            Sum(g.ObjVflo[g.r, g.p, g.c, g.cur, g.UcCost], 1).where[
                g.Periodyr[g.t, g.YEoh]
                * g.RtpcsVarf[g.r, g.t, g.p, g.c, g.s]
                * g.RtpVintyr[g.r, g.v, g.t, g.p].where[g.RpIre[g.r, g.p]]
            ]
        ] = g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur] + g.obj_disc[
            g.r, g.YEoh, g.cur
        ] * Sum(
            g.TsAnn[g.s, g.ts],
            macro.obj_fcost_GP(g.r, g.YEoh, g.p, g.c, g.ts, g.cur)
            + macro.obj_fdelv_GP(g.r, g.YEoh, g.p, g.c, g.ts, g.cur)
            + macro.obj_ftax_GP(g.r, g.YEoh, g.p, g.c, g.ts, g.cur),
        ) * (
            Sum(
                g.RpcIre[g.r, g.p, g.c, g.ie],
                g.par_ire[g.r, g.v, g.t, g.p, g.c, g.s, g.ie],
            )
            + Sum(
                g.io.where[g.f_inouts[g.r, g.v, g.t, g.p, g.c, g.s, g.io]],
                g.f_inouts[g.r, g.v, g.t, g.p, g.c, g.s, g.io],
            )
        )

    # * handle the fact that commodity costs may be associated with capacity
    with Loop(g.t):
        g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur].where[
            g.Periodyr[g.t, g.YEoh]
            * g.RpcsVar[g.r, g.p, g.c, g.s]
            * g.Vnt[g.v, g.t]
            * g.RpcCapflo[g.r, g.v, g.p, g.c]
        ] = (
            g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur]
            + g.obj_disc[g.r, g.YEoh, g.cur] * include_cal_caps
        )

    # *------------------------------------------------------------------------------
    # * Commodity blending costs
    # *------------------------------------------------------------------------------
    g.par_objble[g.r, g.YEoh, g.Ble, g.cur].where[g.Rdcur[g.r, g.cur]] = g.obj_disc[
        g.r, g.YEoh, g.cur
    ] * Sum(
        [g.BleOpr[g.r, g.Ble, g.Opr], g.Periodyr[g.t, g.YEoh]],
        g.obj_blndv[g.r, g.YEoh, g.Ble, g.Opr, g.cur]
        * g.VAR_BLND.l[g.r, g.t, g.Ble, g.Opr],
    )

    # * Check that the Calculated objective components are equal to those Derived by the solver:
    g.obj_c[...] = (
        Sum(
            Domain(g.r, g.v, g.YEoh, g.p, g.s, g.cur).where[
                g.par_objact[g.r, g.v, g.YEoh, g.p, g.s, g.cur]
            ],
            g.par_objact[g.r, g.v, g.YEoh, g.p, g.s, g.cur],
        )
        + Sum(
            Domain(g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur).where[
                g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur]
            ],
            g.par_objflo[g.r, g.v, g.YEoh, g.p, g.c, g.s, g.cur],
        )
        + Sum(
            Domain(g.r, g.YEoh, g.c, g.s, g.cur).where[
                g.par_objcom[g.r, g.YEoh, g.c, g.s, g.cur]
            ],
            g.par_objcom[g.r, g.YEoh, g.c, g.s, g.cur],
        )
    )
    g.obj_d[...] = Sum(
        g.Rdcur[g.r, g.cur],
        Sum(g.obv, g.sum_obj["OBJVAR", g.obv] * g.VAR_OBJ.l[g.r, g.obv, g.cur]),
    )
    gams_display(g, g.obj_c, g.obj_d)
