# rpt_objc_rpt.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * RPT_OBJC.rpt calculates the objective function coefficients for VAR_NCAP    *
# *=============================================================================*

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gamspy import (
    Alias,
    Domain,
    Loop,
    Number,
    Ord,
    Set,
    Smin,
    SpecialValues,
    Sum,
    sparse,
)
from gamspy.math import Max, Round, abs, project

from core.utils import gams_if, wrap_in_sum
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy._symbols.implicits import ImplicitParameter

    from core.utils import TpulseType
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class RptObjcRptConfig:
    """Strongly typed data contract for rpt_objc.rpt."""

    # %1 - prefix of the PAR_NCAPR parameter name ('' or 'S')
    arg1: str = ""
    # %2 - leading index of %1PAR_NCAPR, e.g. (SOW,) or ('1',)
    arg2: tuple[Set | Alias | str, ...] | tuple[()] = ()
    # %3 - prefix of the PAR_NCAPR indicator labels ('%3COST', '%3CGAP', ...)
    arg3: str = ""


def rpt_objc_rpt_GP(
    *,
    g: TimesModelClass,
    cc: RptObjcRptConfig,
    capjd: ImplicitParameter | Number,
    capwd: ImplicitParameter | Number,
    tpulse_GP: TpulseType,
    stages: str,
    bencost: str,
) -> None:
    """rpt_objc.rpt. Its runtime IFs use gams_if, so it also works inside a
    GAMSPy Loop (e.g. once solve.stc is translated)."""
    rkpcur = (g.r, g.k, g.p, g.cur)
    rtpcur = (g.r, g.t, g.p, g.cur)
    rypcslcur = (g.r, g.YEoh, g.p, g.c, g.sl, g.cur)

    # * Remove any invalid marginals of OFFed technologies
    g.VAR_NCAP.m[g.RtpOff[g.r, g.t, g.p]] = 0.0
    g.cnt[...] = g.rpt_opt["NCAP", "1"]
    # *-------------------------------------------------------------------------------
    # * Calculate the effect of a one unit of investment costs to the objective.
    g.par_objcap.setRecords(None)
    g.par_objcap[g.ObjIcur[*rtpcur]] = (
        g.cor_salvi[*rtpcur]
        / g.obj_divi[g.r, g.t, g.p]
        * Sum(
            g.ObjSumii[g.r, g.t, g.p, g.life, g.KEoh, g.jot],
            capjd
            * Sum(
                g.Invspred[g.KEoh, g.jot, g.Y, g.k],
                (1.0 - g.salv_inv[g.r, g.t, g.p, g.Y].where[g.ObjSums[g.r, g.t, g.p]])
                * g.obj_disc[g.r, g.k, g.cur],
            ),
        )
    )
    # * If does not carry investment costs, just undiscount with most common inv. spread
    with Loop(g.GRcur[g.r, g.cur]):
        g.my_array[g.t] = (
            Sum(g.Perdinv[g.t, g.Y], g.obj_disc[g.r, g.Y, g.cur]) / g.lead[g.t]
        )
        g.coef_objinv[g.Rtp[g.r, g.t, g.p]].where[g.PrcCap[g.r, g.p]] = g.my_array[g.t]
    g.coef_objinv[g.Rtp[g.r, g.t, g.p]] = sparse(
        Sum(
            g.Rdcur[g.r, g.cur].where[g.par_objcap[*rtpcur]],
            g.par_objcap[*rtpcur],
        )
    )
    # *-------------------------------------------------------------------------------
    # $IF %STAGES%==YES $SET BENCOST NO
    if stages == "YES":
        bencost = "NO"
    # $IFI '%BENCOST%'==YES CNT = 1;
    if bencost.upper() == "YES":
        g.cnt[...] = 1
    # *-------------------------------------------------------------------------------
    # * Investment cost coefficient
    g.par_objcap.setRecords(None)
    with gams_if(g, g.cnt):
        icost = (
            macro.obj_icost_GP(*rkpcur)
            + macro.obj_itax_GP(*rkpcur)
            - macro.obj_isub_GP(*rkpcur)
        )
        if stages.upper() == "YES":
            icost += Sum(
                g.SwTsw[g.Sow, g.t, g.ww].where[g.obj_sic[g.r, g.t, g.p, g.ww]],
                g.obj_sic[g.r, g.t, g.p, g.ww]
                * macro.obj_icost_GP(*rkpcur)
                * (1.0 - g.salv_inv[g.r, g.t, g.p, g.Y]),
            )
        g.par_objcap[g.ObjIcur[*rtpcur]] = (
            g.cor_salvi[*rtpcur]
            / g.obj_divi[g.r, g.t, g.p]
            * Sum(
                g.ObjSumii[g.r, g.t, g.p, g.life, g.KEoh, g.jot],
                capjd
                * Sum(
                    g.Invspred[g.KEoh, g.jot, g.Y, g.k],
                    g.obj_disc[g.r, g.k, g.cur] * icost,
                ),
            )
        )
        # * Decommissioning costs
        g.par_objsal.setRecords(None)
        g.par_objsal[g.Rtp[g.r, g.t, g.p], g.cur].where[g.Rdcur[g.r, g.cur]] = (
            g.cor_salvd[*rtpcur]
            / g.obj_diviii[g.r, g.t, g.p]
            * Sum(
                g.ObjSumiii[g.r, g.t, g.p, g.ll, g.k, g.Y].where[
                    macro.obj_dcost_GP(*rtpcur)
                ],
                g.obj_disc[g.r, g.Y, g.cur] * macro.obj_dcost_GP(*rkpcur),
            )
        )
        g.par_objcap[g.Rtp[g.r, g.t, g.p], g.cur].where[g.par_objsal[*rtpcur]] = (
            g.par_objcap[*rtpcur] + g.par_objsal[*rtpcur]
        )
    # *-------------------------------------------------------------------------------
    # * Fixed O&M cost coefficient
    g.par_objsal.setRecords(None)
    with gams_if(g, g.cnt):
        g.par_objsal[g.ObjFcur[*rtpcur]] = Sum(
            g.ObjSumiv[g.KEoh, g.r, g.t, g.p, g.jot, g.life].where[
                ~g.RtpIshpr[g.r, g.t, g.p]
            ],
            Sum(
                g.Invspred[g.KEoh, g.jot, g.ll, g.k],
                g.obj_life[g.ll, g.r, g.jot, g.life, g.cur]
                * capwd
                * (
                    macro.obj_fom_GP(*rkpcur)
                    + macro.obj_ftx_GP(*rkpcur)
                    - macro.obj_fsb_GP(*rkpcur)
                ),
            )
            / g.obj_diviv[g.r, g.t, g.p],
        ) + Sum(
            g.ObjSumiv[g.KEoh, g.RtpIshpr[g.r, g.t, g.p], g.jot, g.life],
            Sum(
                [
                    g.Invspred[g.KEoh, g.jot, g.ll, g.k],
                    g.Opyear[g.life, g.age],
                    g.YEoh[g.ll + (Ord(g.age) - 1.0)],
                ],
                g.obj_disc[g.r, g.YEoh, g.cur]
                * capwd
                * (
                    macro.obj_fom_GP(*rkpcur)
                    * (
                        1.0
                        + Sum(
                            g.RtpShape[g.r, g.t, g.p, "1", g.j, g.jj],
                            g.shape[g.j, g.age] * g.multi[g.jj, g.YEoh] - 1.0,
                        )
                    )
                    + macro.obj_ftx_GP(*rkpcur)
                    * (
                        1.0
                        + Sum(
                            g.RtpShape[g.r, g.t, g.p, "2", g.j, g.jj],
                            g.shape[g.j, g.age] * g.multi[g.jj, g.YEoh] - 1.0,
                        )
                    )
                    - macro.obj_fsb_GP(*rkpcur)
                    * (
                        1.0
                        + Sum(
                            g.RtpShape[g.r, g.t, g.p, "3", g.j, g.jj],
                            g.shape[g.j, g.age] * g.multi[g.jj, g.YEoh] - 1.0,
                        )
                    )
                ),
            )
            / g.obj_diviv[g.r, g.t, g.p],
        )
        g.par_objcap[g.Rtp[g.r, g.t, g.p], g.cur].where[g.par_objsal[*rtpcur]] = (
            g.par_objcap[*rtpcur] + g.par_objsal[*rtpcur]
        )
    # *-------------------------------------------------------------------------------
    # * Decommissioning Surveillance coefficient
    g.par_objcap[g.Rtp[g.r, g.t, g.p], g.cur].where[
        macro.obj_dlagc_GP(*rtpcur).where[g.cnt]
    ] = g.par_objcap[*rtpcur] + Sum(
        g.ObjSumivs[g.r, g.t, g.p, g.k, g.Y],
        g.obj_disc[g.r, g.Y, g.cur] * macro.obj_dlagc_GP(*rkpcur),
    )
    # *-------------------------------------------------------------------------------
    # * Capacity-related flow cost coefficient
    g.par_objsal.setRecords(None)
    flow_cost = Sum(
        g.RpcsVar[g.r, g.p, g.c, g.ts],
        g.g_yrfr[g.r, g.ts]
        * Sum(
            g.TsAnn[g.ts, g.sl],
            wrap_in_sum(
                macro.obj_fcost_GP(*rypcslcur)
                + macro.obj_fdelv_GP(*rypcslcur)
                + macro.obj_ftax_GP(*rypcslcur),
                tpulse_GP,
            ),
        ),
    )
    g.pastsum[g.Rtp[g.r, g.v[g.tt], g.p]].where[g.cnt] = Sum(
        [g.RpcCapflo[g.r, g.v, g.p, g.c], g.Rdcur[g.r, g.cur]],
        # * Flows related to investment / decommissioning
        Sum(
            g.Vnt[g.v, g.t].where[
                g.coef_icom[g.r, g.v, g.t, g.p, g.c]
                + g.coef_ocom[g.r, g.v, g.t, g.p, g.c]
            ],
            (
                g.coef_icom[g.r, g.v, g.t, g.p, g.c]
                + g.coef_ocom[g.r, g.v, g.t, g.p, g.c]
            )
            * flow_cost,
        )
        # * Flows related to existing capacity over lifetime
        + Sum(
            Domain(g.RtpCptyr[g.r, g.v, g.t, g.p], g.io).where[
                g.ncap_com[g.r, g.v, g.p, g.c, g.io]
            ],
            g.coef_cpt[g.r, g.v, g.t, g.p]
            * g.ncap_com[g.r, g.v, g.p, g.c, g.io]
            * (1.0 + g.coef_cio[g.r, g.v, g.t, g.p, g.c, g.io])
            * flow_cost,
        ),
    )
    # *-------------------------------------------------------------------------------
    # * Salvage coefficient
    g.par_objsal.setRecords(None)
    g.coef_rtp.setRecords(None)
    g.par_objsal[g.Rtp[g.r, g.t, g.p], g.cur].where[g.Rdcur[g.r, g.cur]] = (
        # *   Cases I - Investment Cost and II - Taxes/Subsidies
        Sum(g.ObjSums[g.r, g.t, g.p], g.objscc[g.r, g.t, g.p, g.cur])
        * g.obj_dceoh[g.r, g.cur]
        * (
            1.0
            + Sum(
                g.NcapYes[g.Rtp],
                g.VAR_SCAP.l[g.r, g.t, "0", g.p] / g.rtp_capvl[g.Rtp] - 1.0,
            ).where[g.rvprl[g.Rtp]]
        )
        # *   Cases III - Decommissioning
        + Sum(g.ObjSums3[g.r, g.t, g.p], g.salv_dec[g.r, g.t, g.p, g.cur])
        * g.obj_dceoh[g.r, g.cur]
        # *   Cases IV - Decommissioning Surveillance
        + Sum(
            g.ObjSumivs[g.r, g.t, g.p, g.k, g.Y].where[g.salv_inv[g.r, g.t, g.p, g.k]],
            g.obj_disc[g.r, g.Y, g.cur]
            * macro.obj_dlagc_GP(*rkpcur)
            * g.salv_inv[g.r, g.t, g.p, g.k],
        )
    )
    g.coef_rtp[g.r, g.t, g.p] = sparse(
        Sum(
            g.cur.where[g.par_objcap[g.r, g.t, g.p, g.cur]],
            Round(
                g.par_objcap[g.r, g.t, g.p, g.cur] - g.par_objsal[g.r, g.t, g.p, g.cur],
                7,
            ),
        )
    )
    # $IFI NOT '%BENCOST%'==YES $GOTO FINISH
    if bencost.upper() == "YES":
        par_ncapr = g.get_parameter(
            f"{cc.arg1}PAR_NCAPR"
        )  # either PAR_NCAPR or SPAR_NCAPR
        # *-------------------------------------------------------------------------------
        # * Add range information if available
        g.var_ncaprng.setRecords(None)
        # IF(CNT,
        # execute 'test -s timesrng.inc'
        # IF(NOT ERRORLEVEL,
        #   EXECUTE 'GAMS %system.fp%timesrng PS=0';
        #   EXECUTE_LOAD 'timesrng',VAR_NCAPRNG;
        # ));
        logger.warning(
            "BENCOST: ranging information (timesrng.inc) is not loaded, "
            "VAR_NCAPRNG stays empty."
        )
        # * Calculate CostBen indicators
        par_ncapr[*cc.arg2, g.Rtp[g.r, g.t, g.p], f"{cc.arg3}COST"] = sparse(
            g.coef_rtp[g.r, g.t, g.p] + g.pastsum[g.r, g.t, g.p]
        )
        g.pastsum[g.r, g.t, g.p].where[
            par_ncapr[*cc.arg2, g.r, g.t, g.p, f"{cc.arg3}COST"]
        ] = g.VAR_NCAP.m[g.r, g.t, g.p] + SpecialValues.EPS
        g.pastsum[g.Rtp[g.r, g.t, g.p]].where[
            (g.var_ncaprng[g.Rtp, "LO"] > -9e9).where[
                (abs(g.VAR_NCAP.l[g.Rtp]) < g.micro).where[g.pastsum[g.Rtp]]
            ]
        ] = Max(g.pastsum[g.Rtp], -g.var_ncaprng[g.Rtp, "LO"])
        project(source=g.pastsum, target=g.Rvp)
        par_ncapr[*cc.arg2, g.Rtp[g.r, g.t, g.p], f"{cc.arg3}CGAP"].where[
            par_ncapr[*cc.arg2, g.Rtp, f"{cc.arg3}COST"]
        ] = g.pastsum[g.Rtp] + SpecialValues.EPS
        par_ncapr[*cc.arg2, g.Rvp[g.r, g.t, g.p], g.Rnglim] = Sum(
            g.Rngmap[g.Rnglim, g.bd], g.var_ncaprng[g.r, g.t, g.p, g.bd]
        )
        # *-------------------------------------------------------------------------------
        # * Calculate the net activity benefits
        g.bc_invact[g.RtpVintyr[g.r, g.v, g.t, g.p], g.s].where[
            g.PrcTs[g.r, g.p, g.s].where[g.Rvp[g.r, g.v, g.p]]
        ] = -Round(
            g.VAR_ACT.m[g.r, g.v, g.t, g.p, g.s]
            + Smin(
                g.RpcPg[g.r, g.p, g.c],
                g.VAR_FLO.m[g.r, g.v, g.t, g.p, g.c, g.s]
                * g.prc_actflo[g.r, g.v, g.p, g.c],
            ),
            7,
        )
        # * Calculate the corresponding net NCAP benefits
        g.bc_invtot[g.Rvp[g.r, g.v, g.p]].where[~g.PrcVint[g.r, g.p]] = g.prc_capact[
            g.r, g.p
        ] * Sum(
            Domain(
                g.RtpCptyr[g.r, g.v, g.t, g.p],
                g.PrcTs[g.r, g.p, g.s],
                g.Bdupx[g.bd],
            ).where[g.coef_af[g.r, g.v, g.t, g.p, g.s, g.bd]],
            g.coef_cpt[g.r, g.v, g.t, g.p]
            * g.coef_af[g.r, g.v, g.t, g.p, g.s, g.bd]
            * g.g_yrfr[g.r, g.s]
            * Max(
                -Number(SpecialValues.POSINF).where[g.Bdlox[g.bd]],
                g.bc_invact[g.r, g.t, g.t, g.p, g.s],
            ),
        )
        g.bc_invtot[g.Rvp[g.r, g.v, g.p]].where[g.PrcVint[g.r, g.p]] = g.prc_capact[
            g.r, g.p
        ] * Sum(
            Domain(
                g.RtpVintyr[g.r, g.v, g.t, g.p], g.PrcTs[g.r, g.p, g.s], g.Bdupx[g.bd]
            ).where[g.coef_af[g.r, g.v, g.t, g.p, g.s, g.bd]],
            g.coef_cpt[g.r, g.v, g.t, g.p]
            * g.coef_af[g.r, g.v, g.t, g.p, g.s, g.bd]
            * g.g_yrfr[g.r, g.s]
            * Max(
                -Number(SpecialValues.POSINF).where[g.Bdlox[g.bd]],
                g.bc_invact[g.r, g.v, g.t, g.p, g.s],
            ),
        )
        # * Add the net activity benefits to the net capacity benefits
        g.bc_invtot[g.Rvp[g.r, g.t, g.p]] = (
            g.bc_invtot[g.r, g.t, g.p]
            - g.VAR_NCAP.m[g.r, g.t, g.p]
            - Sum(
                g.tt.where[g.coef_cpt[g.r, g.t, g.tt, g.p]],
                g.coef_cpt[g.r, g.t, g.tt, g.p] * g.VAR_CAP.m[g.r, g.tt, g.p],
            )
            + SpecialValues.EPS
        )
        par_ncapr[*cc.arg2, g.Rvp[g.r, g.t, g.p], f"{cc.arg3}GGAP"] = Max(
            -g.bc_invtot[g.r, g.t, g.p],
            g.pastsum[g.r, g.t, g.p]
            - Number(SpecialValues.POSINF).where[g.pastsum[g.r, g.t, g.p] <= g.micro],
        )
        # * Normalize and calculate RATIOs
        par_ncapr[*cc.arg2, g.Rtp[g.r, g.t, g.p], g.sysuc].where[
            par_ncapr[*cc.arg2, g.r, g.t, g.p, g.sysuc]
        ] = par_ncapr[*cc.arg2, g.r, g.t, g.p, g.sysuc] / g.coef_objinv[g.r, g.t, g.p]
        par_ncapr[*cc.arg2, g.Rvp[g.r, g.t, g.p], f"{cc.arg3}GRATIO"] = (
            1.0
            - Round(
                par_ncapr[*cc.arg2, g.r, g.t, g.p, f"{cc.arg3}GGAP"]
                / par_ncapr[*cc.arg2, g.r, g.t, g.p, f"{cc.arg3}COST"],
                7,
            )
            + SpecialValues.EPS
        )
        par_ncapr[*cc.arg2, g.r, g.t, g.p, f"{cc.arg3}RATIO"].where[
            g.coef_rtp[g.r, g.t, g.p]
        ] = (
            1.0
            - Round(
                par_ncapr[*cc.arg2, g.r, g.t, g.p, f"{cc.arg3}CGAP"]
                / par_ncapr[*cc.arg2, g.r, g.t, g.p, f"{cc.arg3}COST"],
                6,
            )
            + SpecialValues.EPS
        )
    g.Rvp.setRecords(None)
    g.pastsum.setRecords(None)
