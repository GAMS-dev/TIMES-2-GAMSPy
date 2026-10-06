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


def rpt_objc_rpt(
    *,
    arg1: str = "",
    arg2: str = "",
    arg3: str = "",
    capjd: str,
    capwd: str,
    tpulse: str,
    stages: str,
    bencost: str,
) -> str:
    effective_bencost = "NO" if stages == "YES" else bencost
    bencost_yes = effective_bencost.upper() == "YES"

    return rf"""
* Remove any invalid marginals of OFFed technologies
  VAR_NCAP.M(RTP_OFF(R,T,P)) = 0; CNT = RPT_OPT('NCAP','1');
*-------------------------------------------------------------------------------
* Calculate the effect of a one unit of investment costs to the objective.
  OPTION CLEAR=PAR_OBJCAP;
  PAR_OBJCAP(OBJ_ICUR(R,T,P,CUR)) = COR_SALVI(R,T,P,CUR) / OBJ_DIVI(R,T,P) *
    SUM(OBJ_SUMII(R,T,P,LIFE,K_EOH,JOT), {capjd}
      SUM(INVSPRED(K_EOH,JOT,Y,K), (1-SALV_INV(R,T,P,Y)$OBJ_SUMS(R,T,P)) * OBJ_DISC(R,K,CUR)));
* If does not carry investment costs, just undiscount with most common inv. spread
  LOOP(G_RCUR(R,CUR), MY_ARRAY(T)=SUM(PERDINV(T,Y),OBJ_DISC(R,Y,CUR))/LEAD(T); COEF_OBJINV(RTP(R,T,P))$PRC_CAP(R,P)=MY_ARRAY(T));
  COEF_OBJINV(RTP(R,T,P)) $= SUM(RDCUR(R,CUR)$PAR_OBJCAP(R,T,P,CUR),PAR_OBJCAP(R,T,P,CUR));
*-------------------------------------------------------------------------------
{"  CNT = 1;" if bencost_yes else ""}
*-------------------------------------------------------------------------------
* Investment cost coefficient
  OPTION CLEAR=PAR_OBJCAP;
  IF(CNT,
  PAR_OBJCAP(OBJ_ICUR(R,T,P,CUR)) = COR_SALVI(R,T,P,CUR) / OBJ_DIVI(R,T,P) *
    SUM(OBJ_SUMII(R,T,P,LIFE,K_EOH,JOT), {capjd}
      SUM(INVSPRED(K_EOH,JOT,Y,K), OBJ_DISC(R,K,CUR) *
        ({macro.obj_icost("R", "K", "P", "CUR")} + {
        macro.obj_itax("R", "K", "P", "CUR")
    } - {macro.obj_isub("R", "K", "P", "CUR")}
{
        f"        +SUM(SW_TSW(SOW,T,WW)$OBJ_SIC(R,T,P,WW),OBJ_SIC(R,T,P,WW)*{macro.obj_icost('R', 'K', 'P', 'CUR')}*(1-SALV_INV(R,T,P,Y)))"
        if stages.upper() == "YES"
        else ""
    }
        )));

* Decommissioning costs
  OPTION CLEAR=PAR_OBJSAL;
  PAR_OBJSAL(RTP(R,T,P),CUR)$RDCUR(R,CUR) = COR_SALVD(R,T,P,CUR) / OBJ_DIVIII(R,T,P) *
    SUM(OBJ_SUMIII(R,T,P,LL,K,Y)${
        macro.obj_dcost("R", "T", "P", "CUR")
    }, OBJ_DISC(R,Y,CUR) * {macro.obj_dcost("R", "K", "P", "CUR")});

  PAR_OBJCAP(RTP(R,T,P),CUR)$PAR_OBJSAL(R,T,P,CUR) = PAR_OBJCAP(R,T,P,CUR) + PAR_OBJSAL(R,T,P,CUR));
*-------------------------------------------------------------------------------
* Fixed O&M cost coefficient
  OPTION CLEAR=PAR_OBJSAL;
  IF(CNT,
  PAR_OBJSAL(OBJ_FCUR(R,T,P,CUR)) =
    SUM(OBJ_SUMIV(K_EOH,R,T,P,JOT,LIFE)$(NOT RTP_ISHPR(R,T,P)),
       SUM(INVSPRED(K_EOH,JOT,LL,K), OBJ_LIFE(LL,R,JOT,LIFE,CUR) * {capwd}
        ({macro.obj_fom("R", "K", "P", "CUR")}+{macro.obj_ftx("R", "K", "P", "CUR")}-{
        macro.obj_fsb("R", "K", "P", "CUR")
    })) / OBJ_DIVIV(R,T,P)) +

    SUM(OBJ_SUMIV(K_EOH,RTP_ISHPR(R,T,P),JOT,LIFE),
       SUM((INVSPRED(K_EOH,JOT,LL,K),OPYEAR(LIFE,AGE),Y_EOH(LL+(ORD(AGE)-1))),
           OBJ_DISC(R,Y_EOH,CUR) * {capwd}
              (
                {
        macro.obj_fom("R", "K", "P", "CUR")
    } * (1+SUM(RTP_SHAPE(R,T,P,'1',J,JJ),SHAPE(J,AGE)*MULTI(JJ,Y_EOH)-1)) +
                {
        macro.obj_ftx("R", "K", "P", "CUR")
    } * (1+SUM(RTP_SHAPE(R,T,P,'2',J,JJ),SHAPE(J,AGE)*MULTI(JJ,Y_EOH)-1)) -
                {
        macro.obj_fsb("R", "K", "P", "CUR")
    } * (1+SUM(RTP_SHAPE(R,T,P,'3',J,JJ),SHAPE(J,AGE)*MULTI(JJ,Y_EOH)-1))
              )
           ) / OBJ_DIVIV(R,T,P));

  PAR_OBJCAP(RTP(R,T,P),CUR)$PAR_OBJSAL(R,T,P,CUR) = PAR_OBJCAP(R,T,P,CUR) + PAR_OBJSAL(R,T,P,CUR));
*-------------------------------------------------------------------------------
* Decommissioning Surveillance coefficient
  PAR_OBJCAP(RTP(R,T,P),CUR)$({
        macro.obj_dlagc("R", "T", "P", "CUR")
    }$CNT) = PAR_OBJCAP(R,T,P,CUR) +
        SUM(OBJ_SUMIVS(R,T,P,K,Y), OBJ_DISC(R,Y,CUR) * {
        macro.obj_dlagc("R", "K", "P", "CUR")
    });
*-------------------------------------------------------------------------------
* Capacity-related flow cost coefficient
  OPTION CLEAR=PAR_OBJSAL;
  PASTSUM(RTP(R,V(TT),P))$CNT =
    SUM((RPC_CAPFLO(R,V,P,C),RDCUR(R,CUR)),
* Flows related to investment / decommissioning
      SUM(VNT(V,T)$(COEF_ICOM(R,V,T,P,C)+COEF_OCOM(R,V,T,P,C)),(COEF_ICOM(R,V,T,P,C)+COEF_OCOM(R,V,T,P,C)) *
        SUM(RPCS_VAR(R,P,C,TS), G_YRFR(R,TS) * SUM(TS_ANN(TS,SL),SUM({tpulse}({
        macro.obj_fcost("R", "Y_EOH", "P", "C", "SL", "CUR")
    }+{macro.obj_fdelv("R", "Y_EOH", "P", "C", "SL", "CUR")}+{
        macro.obj_ftax("R", "Y_EOH", "P", "C", "SL", "CUR")
    }))))) +
* Flows related to existing capacity over lifetime
      SUM((RTP_CPTYR(R,V,T,P),IO)$NCAP_COM(R,V,P,C,IO),
        COEF_CPT(R,V,T,P) * NCAP_COM(R,V,P,C,IO) * (1 + COEF_CIO(R,V,T,P,C,IO)) *
        SUM(RPCS_VAR(R,P,C,TS), G_YRFR(R,TS) * SUM(TS_ANN(TS,SL),SUM({tpulse}({
        macro.obj_fcost("R", "Y_EOH", "P", "C", "SL", "CUR")
    }+{macro.obj_fdelv("R", "Y_EOH", "P", "C", "SL", "CUR")}+{
        macro.obj_ftax("R", "Y_EOH", "P", "C", "SL", "CUR")
    })))))
    );
*-------------------------------------------------------------------------------
* Salvage coefficient
  OPTION CLEAR=PAR_OBJSAL,CLEAR=COEF_RTP;
  PAR_OBJSAL(RTP(R,T,P),CUR)$RDCUR(R,CUR) =
*   Cases I - Investment Cost and II - Taxes/Subsidies
    SUM(OBJ_SUMS(R,T,P), OBJSCC(R,T,P,CUR)) * OBJ_DCEOH(R,CUR) * (1+SUM(NCAP_YES(RTP),VAR_SCAP.L(R,T,'0',P)/RTP_CAPVL(RTP)-1)$RVPRL(RTP)) +
*   Cases III - Decommissioning
    SUM(OBJ_SUMS3(R,T,P), SALV_DEC(R,T,P,CUR)) * OBJ_DCEOH(R,CUR) +
*   Cases IV - Decommissioning Surveillance
      SUM(OBJ_SUMIVS(R,T,P,K,Y)$SALV_INV(R,T,P,K),
          OBJ_DISC(R,Y,CUR) * {
        macro.obj_dlagc("R", "K", "P", "CUR")
    } * SALV_INV(R,T,P,K));

  COEF_RTP(R,T,P) $= SUM(CUR$PAR_OBJCAP(R,T,P,CUR),ROUND(PAR_OBJCAP(R,T,P,CUR)-PAR_OBJSAL(R,T,P,CUR),7));
{
        ""
        if not bencost_yes
        else rf"""
*-------------------------------------------------------------------------------
* Add range information if available
  OPTION CLEAR=VAR_NCAPRNG;
  IF(CNT,
  execute 'test -s timesrng.inc'
  IF(NOT ERRORLEVEL,
   EXECUTE 'GAMS %system.fp%timesrng PS=0';
   EXECUTE_LOAD 'timesrng',VAR_NCAPRNG;
  ));
* Calculate CostBen indicators
  {arg1}PAR_NCAPR({arg2}RTP(R,T,P),'{arg3}COST') $= COEF_RTP(R,T,P)+PASTSUM(R,T,P);
  PASTSUM(R,T,P)${arg1}PAR_NCAPR({arg2}R,T,P,'{arg3}COST') = VAR_NCAP.M(R,T,P)+EPS;
  PASTSUM(RTP(R,T,P))$((VAR_NCAPRNG(RTP,'LO') GT -9E9)$(ABS(VAR_NCAP.L(RTP)) LT MICRO)$PASTSUM(RTP)) = MAX(PASTSUM(RTP),-VAR_NCAPRNG(RTP,'LO'));
  OPTION RVP < PASTSUM;
  {arg1}PAR_NCAPR({arg2}RTP(R,T,P),'{arg3}CGAP')${arg1}PAR_NCAPR({arg2}RTP,'{arg3}COST') = PASTSUM(RTP)+EPS;
  {arg1}PAR_NCAPR({arg2}RVP(R,T,P),RNGLIM) = SUM(RNGMAP(RNGLIM,BD),VAR_NCAPRNG(R,T,P,BD));
*-------------------------------------------------------------------------------
* Calculate the net activity benefits
  BC_INVACT(RTP_VINTYR(R,V,T,P),S)$(PRC_TS(R,P,S)$RVP(R,V,P)) =
    -ROUND(VAR_ACT.M(R,V,T,P,S)+SMIN(RPC_PG(R,P,C),VAR_FLO.M(R,V,T,P,C,S)*PRC_ACTFLO(R,V,P,C)),7);
* Calculate the corresponding net NCAP benefits
  BC_INVTOT(RVP(R,V,P))$(NOT PRC_VINT(R,P)) = PRC_CAPACT(R,P) *
    SUM((RTP_CPTYR(R,V,T,P),PRC_TS(R,P,S),BDUPX(BD))$COEF_AF(R,V,T,P,S,BD), COEF_CPT(R,V,T,P) * COEF_AF(R,V,T,P,S,BD) *
       G_YRFR(R,S) * MAX(-INF$BDLOX(BD),BC_INVACT(R,T,T,P,S)));
  BC_INVTOT(RVP(R,V,P))$PRC_VINT(R,P) = PRC_CAPACT(R,P) *
    SUM((RTP_VINTYR(R,V,T,P),PRC_TS(R,P,S),BDUPX(BD))$COEF_AF(R,V,T,P,S,BD), COEF_CPT(R,V,T,P) * COEF_AF(R,V,T,P,S,BD) *
       G_YRFR(R,S) * MAX(-INF$BDLOX(BD),BC_INVACT(R,V,T,P,S)));
* Add the net activity benefits to the net capacity benefits
  BC_INVTOT(RVP(R,T,P)) = BC_INVTOT(R,T,P) - VAR_NCAP.M(R,T,P) - SUM(TT$COEF_CPT(R,T,TT,P), COEF_CPT(R,T,TT,P) * VAR_CAP.M(R,TT,P)) +EPS;
  {arg1}PAR_NCAPR({arg2}RVP(R,T,P),'{arg3}GGAP') = MAX(-BC_INVTOT(R,T,P),(PASTSUM(R,T,P)-INF$(PASTSUM(R,T,P) LE MICRO)));
* Normalize and calculate RATIOs
  {arg1}PAR_NCAPR({arg2}RTP(R,T,P),SYSUC)${arg1}PAR_NCAPR({arg2}R,T,P,SYSUC) = {arg1}PAR_NCAPR({arg2}R,T,P,SYSUC)/COEF_OBJINV(R,T,P);
  {arg1}PAR_NCAPR({arg2}RVP(R,T,P),'{arg3}GRATIO') = 1-ROUND({arg1}PAR_NCAPR({arg2}R,T,P,'{arg3}GGAP')/{arg1}PAR_NCAPR({arg2}R,T,P,'{arg3}COST'),7)+EPS;
  {arg1}PAR_NCAPR({arg2}R,T,P,'{arg3}RATIO')$COEF_RTP(R,T,P) = 1-ROUND({arg1}PAR_NCAPR({arg2}R,T,P,'{arg3}CGAP')/{arg1}PAR_NCAPR({arg2}R,T,P,'{arg3}COST'),6)+EPS;
"""
    }
  OPTION CLEAR=RVP,CLEAR=PASTSUM;
"""
