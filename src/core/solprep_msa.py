# solprep_msa.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *============================================================================*
# * SOLPREP.MSA Preprocessing routine for MACRO Stand-Alone
# *============================================================================*
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from gamspy import Domain, Loop, SpecialValues, Sum, sparse
from gamspy.math import Min, project

from core.cost_ann_rpt import CostAnnRptConfig, cost_ann_rpt, cost_ann_rpt_GP
from core.filparam_gms import FilparamGmsConfig, filparam_gms, filparam_gms_gp
from core.preppm_msa import preppm_msa_label_tonlp, preppm_msa_label_tonlp_GP
from core.rpt_obj_rpt import RptObjRptConfig, rpt_obj_rpt, rpt_obj_rpt_GP
from core.sol_flo_red import SolFloRedConfig, sol_flo_red, sol_flo_red_GP
from core.sol_ire_rpt import SolIreRptConfig, sol_ire_rpt, sol_ire_rpt_GP
from core.utils import put_label, put_number, put_values, records_frame

if TYPE_CHECKING:
    from gamspy import Number
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from core.base_class import GamsClass
    from core.utils import SET_OR_ALIAS, SowGPType, TpulseType
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class SolprepMsaConfig:
    """Strongly typed data contract for solprep.msa."""

    # %1 - section to run: '' or INIT (INIT + QSF), QSF, OUT
    arg1: Literal["", "INIT", "QSF", "OUT"] = ""
    # %2 - appended to %MSA% for the CSA0 test of the QSF section
    arg2: str = ""


def solprep_msa_GP(
    module: GamsClass,
    cc: SolprepMsaConfig,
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
    g = module.tc
    if cc.arg1 in ["", "INIT"]:
        _solprep_msa_init_GP(
            module=module,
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
        _solprep_msa_qsf_GP(g=g, flag=f"{msa}{cc.arg2}".upper() == "CSA0")
    elif cc.arg1 == "QSF":
        _solprep_msa_qsf_GP(g=g, flag=f"{msa}{cc.arg2}".upper() == "CSA0")
    elif cc.arg1 == "OUT":
        _solprep_msa_out_GP(g=g)


def solprep_msa(
    arg1: str,
    arg2: str,
    msa: str,
    v: str,
    pgprim: str,
    sow: str,
    rtp_ffcs_defined: bool,
    stages: str,
    etl: str,
    invlif: str,
    anncost: str,
    sysprefix: str,
    tpulse: str,
    is_vnret_defined: bool,
    varv: str,
    sws: str,
    varm: str,
    is_obj_combal_defined: bool,
    var: str,
    vart: str,
    micro: str,
    is_mi_agc_defined: bool,
    capjd: str,
    capwd: str,
    timesed: str,
    obj: str,
    varcost: str,
    vnret_defined: bool,
    is_tm_catt_defined: bool,
    is_dam_cost_defined: bool,
    cli: str,
    solveda: str,
    scum: str,
    sw_notags: str,
    objann: str,
    mx: str,
    dflbl: str,
    bencost: str,
    discshift: float,
) -> str:
    execution_str: str = ""

    if arg1 in ["", "INIT"]:
        execution_str += _solprep_msa_init(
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
            mx=mx,
            vart=vart,
            micro=micro,
            is_mi_agc_defined=is_mi_agc_defined,
            capjd=capjd,
            capwd=capwd,
            timesed=timesed,
            obj=obj,
            bencost=bencost,
            varcost=varcost,
            vnret_defined=vnret_defined,
            is_tm_catt_defined=is_tm_catt_defined,
            is_dam_cost_defined=is_dam_cost_defined,
            cli=cli,
            solveda=solveda,
            scum=scum,
            sw_notags=sw_notags,
            objann=objann,
            dflbl=dflbl,
            discshift=discshift,
        )
        execution_str += _solprep_msa_qsf(arg2=arg2, msa=msa)
    elif arg1 == "QSF":
        execution_str += _solprep_msa_qsf(arg2=arg2, msa=msa)
    elif arg1 == "OUT":
        # MSAQSF.DD is written natively by _solprep_msa_out_GP
        raise ValueError("solprep_msa: OUT is native only, use solprep_msa_GP")

    return execution_str


# to clear up the goto logic make individual functions
def _solprep_msa_init_GP(
    module: GamsClass,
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
    g = module.tc
    g.par_flo.setRecords(None)
    g.par_ire.setRecords(None)

    sol_flo_red_GP(
        g=g,
        config=SolFloRedConfig(
            arg1="PAR_FLO",
            arg2="",
            arg3=".L",
        ),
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

    # *-----------------------------------------------------------------------------
    # * Calculation of annual costs and commodity marginals
    # *-----------------------------------------------------------------------------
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
        tpulse_GP=tpulse,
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

    # * Commodity levels and marginals
    g.par_combalem.setRecords(None)
    g.par_comprdl[g.r, g.t, g.c, g.s] = sparse(g.VAR_COMPRD.l[g.r, g.t, g.c, g.s])
    g.par_comnetl[g.r, g.t, g.c, g.s] = sparse(g.VAR_COMNET.l[g.r, g.t, g.c, g.s])
    g.par_combalem[g.r, g.t, g.c, g.s] = sparse(
        g.eqg_combal.m[g.r, g.t, g.c, g.s] * (1.0 / g.coef_pvt[g.r, g.t])
    )
    g.par_combalem[g.r, g.t, g.c, g.s] = sparse(
        g.eqe_combal.m[g.r, g.t, g.c, g.s] * (1.0 / g.coef_pvt[g.r, g.t])
    )

    preppm_msa_label_tonlp_GP(
        module,
        is_tm_catt_defined=is_tm_catt_defined,
        is_dam_cost_defined=is_dam_cost_defined,
        solveda=solveda,
    )

    # *=============================================================================
    # * Annual costs for MACRO
    g.NcapYes.setRecords(None)
    g.par_objinv.setRecords(None)
    g.par_objfix.setRecords(None)
    g.NcapYes[g.r, g.v, g.p].where[
        g.VAR_NCAP.l[g.r, g.v, g.p] + g.ncap_pasti[g.r, g.v, g.p]
    ] = True
    g.par_objinv[g.RtpCptyr[g.r, g.v, g.t, g.p], g.cur].where[
        g.NcapYes[g.r, g.v, g.p].where[g.coef_obinvn[g.r, g.v, g.p, g.cur]]
    ] = (
        g.coef_cpt[g.r, g.v, g.t, g.p]
        * g.coef_obinvn[g.r, g.v, g.p, g.cur]
        * (g.VAR_NCAP.l[g.r, g.v, g.p].where[g.t[g.v]] + g.ncap_pasti[g.r, g.v, g.p])
    )
    g.par_objfix[g.RtpCptyr[g.r, g.v, g.t, g.p], g.cur].where[
        g.NcapYes[g.r, g.v, g.p].where[g.coef_obfixn[g.r, g.v, g.p, g.cur]]
    ] = (
        g.coef_cpt[g.r, g.v, g.t, g.p]
        * g.coef_obfixn[g.r, g.v, g.p, g.cur]
        * (g.VAR_NCAP.l[g.r, g.v, g.p].where[g.t[g.v]] + g.ncap_pasti[g.r, g.v, g.p])
    )
    if objann.upper() == "YES":
        g.macst["VAR"] = False
        g.VAR_ANNCST.up["OBJVAR", g.r, g.t, g.cur] = SpecialValues.POSINF
    g.tm_annc[g.Mr[g.r], g.t] = (
        Sum(
            g.macst.where[g.reg_acost[g.r, g.t, g.macst]],
            g.reg_acost[g.r, g.t, g.macst],
        )
        + Sum(
            Domain(g.Vnt[g.v, g.t], g.p, g.Rdcur[g.r, g.cur]).where[
                g.par_objinv[g.r, g.v, g.t, g.p, g.cur]
            ],
            g.par_objinv[g.r, g.v, g.t, g.p, g.cur],
        )
        + Sum(
            Domain(g.Vnt[g.v, g.t], g.p, g.Rdcur[g.r, g.cur]).where[
                g.par_objfix[g.r, g.v, g.t, g.p, g.cur]
            ],
            g.par_objfix[g.r, g.v, g.t, g.p, g.cur],
        )
    )
    if objann.upper() == "YES":
        g.tm_annc[g.r, g.t] = g.tm_annc[g.r, g.t] + Sum(
            g.Rdcur[g.r, g.cur], g.VAR_ANNCST.l["OBJVAR", g.r, g.t, g.cur]
        )
    # *-----------------------------------------------------------------------------
    # * Marginal costs of demands
    g.tm_dmc.setRecords(None)
    g.tm_dmc[g.Rtc[g.Mr[g.r], g.t, g.c]].where[g.Dem[g.r, g.c]] = Sum(
        g.RtcsVarc[g.r, g.t, g.c, g.s],
        g.par_combalem[g.r, g.t, g.c, g.s] * g.g_yrfr[g.r, g.s],
    )
    g.tm_dmc[g.r, g.t, g.c].where[g.tm_dmc[g.r, g.t, g.c] == 0.0] = 0.0
    with Loop(g.Miyr1[g.tt[g.t - 1]]):
        g.tm_dmc[g.r, g.tt, g.c].where[
            (g.tm_dmc[g.r, g.tt, g.c] > g.tm_dmc[g.r, g.t, g.c]).where[g.Dem[g.r, g.c]]
        ] = g.tm_dmc[g.r, g.t, g.c]

    filparam_gms_gp(
        g=g,
        cc=FilparamGmsConfig(
            src=g.tm_dmc,
            arg2=(g.r,),
            tail1=(g.c,),
            arg4=("0",) * 5,
            arg5=g.Datayear,
            arg6=g.t,
        ),
        dflbl=dflbl,
    )

    with Loop(g.Miyr1[g.tt[g.t - 1]]):
        g.tm_dmc[g.r, g.tt, g.c].where[
            (g.tm_dmc[g.r, g.tt, g.c] < g.tm_dmc[g.r, g.t, g.c] * 0.7).where[
                g.Dem[g.r, g.c]
            ]
        ] = g.tm_dmc[g.r, g.t, g.c] * 0.7
    # * Demand levels
    g.tm_dem[g.Mr[g.r], g.t, g.c].where[
        (g.com_proj[g.r, g.t, g.c] > 0.0).where[g.Dem[g.r, g.c]]
    ] = (
        g.com_proj[g.r, g.t, g.c]
        - Sum(
            [g.RtcsVarc[g.r, g.t, g.c, g.s], g.Rcj[g.r, g.c, g.j, "LO"]],
            g.VAR_ELAST.l[g.r, g.t, g.c, g.s, g.j, "LO"],
        )
        + Sum(
            [g.RtcsVarc[g.r, g.t, g.c, g.s], g.Rcj[g.r, g.c, g.j, "UP"]],
            g.VAR_ELAST.l[g.r, g.t, g.c, g.s, g.j, "UP"],
        )
    )


def _solprep_msa_init(
    v: str,
    pgprim: str,
    sow: str,
    rtp_ffcs_defined: bool,
    stages: str,
    etl: str,
    invlif: str,
    anncost: str,
    sysprefix: str,
    tpulse: str,
    is_vnret_defined: bool,
    varv: str,
    sws: str,
    varm: str,
    is_obj_combal_defined: bool,
    var: str,
    vart: str,
    micro: str,
    is_mi_agc_defined: bool,
    capjd: str,
    capwd: str,
    timesed: str,
    obj: str,
    varcost: str,
    vnret_defined: bool,
    is_tm_catt_defined: bool,
    is_dam_cost_defined: bool,
    cli: str,
    solveda: str,
    scum: str,
    sw_notags: str,
    mx: str,
    objann: str,
    dflbl: str,
    bencost: str,
    discshift: float,
) -> str:
    execution_str = "OPTION CLEAR=PAR_FLO,CLEAR=PAR_IRE;"

    execution_str += sol_flo_red(
        arg1="PAR_FLO",
        arg2="",
        arg3=".L",
        v=v,
        pgprim=pgprim,
        sow=sow,
        rtp_ffcs_defined=rtp_ffcs_defined,
    )

    execution_str += sol_ire_rpt(v=v, sow=sow, mx=mx, rtp_ffcs_defined=rtp_ffcs_defined)

    execution_str += """
*-----------------------------------------------------------------------------
* Calculation of annual costs and commodity marginals
*-----------------------------------------------------------------------------
  OPTION CLEAR=CST_PVP,CLEAR=CST_ACTC,CLEAR=CST_INVC,CLEAR=CST_INVX,CLEAR=CST_FIXC,CLEAR=CST_FIXX;
  OPTION CLEAR=CAP_NEW,CLEAR=CST_FLOC,CLEAR=CST_FLOX,CLEAR=CST_COMC,CLEAR=CST_COMX,CLEAR=CST_IREC;
"""

    execution_str += rpt_obj_rpt(
        arg1="",
        arg2="",
        arg3="",
        arg4=sysprefix,
        arg5="0",
        stages=stages,
        sysprefix=sysprefix,
        etl=etl,
        capjd=capjd,
        capwd=capwd,
        var=var,
        varv=varv,
        varm=varm,
        sws=sws,
        pgprim=pgprim,
        bencost=bencost,
        timesed=timesed,
        obj=obj,
        varcost=varcost,
        discshift=discshift,
        vnret_defined=vnret_defined,
    )

    execution_str += cost_ann_rpt(
        arg1="",
        arg2="",
        stages=stages,
        etl=etl,
        invlif=invlif,
        anncost=anncost,
        sysprefix=sysprefix,
        pgprim=pgprim,
        tpulse=tpulse,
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

    execution_str += """
* Commodity levels and marginals
  OPTION CLEAR=PAR_COMBALEM;
  PAR_COMPRDL(R,T,C,S) $= VAR_COMPRD.L(R,T,C,S);
  PAR_COMNETL(R,T,C,S) $= VAR_COMNET.L(R,T,C,S);
  PAR_COMBALEM(R,T,C,S) $= EQG_COMBAL.M(R,T,C,S)*(1/COEF_PVT(R,T));
  PAR_COMBALEM(R,T,C,S) $= EQE_COMBAL.M(R,T,C,S)*(1/COEF_PVT(R,T));
"""

    execution_str += preppm_msa_label_tonlp(
        is_tm_catt_defined=is_tm_catt_defined,
        is_dam_cost_defined=is_dam_cost_defined,
        cli=cli,
        solveda=solveda,
        stages=stages,
        var=var,
        vart=vart,
        sws=sws,
        sow=sow,
        scum=scum,
        sw_notags=sw_notags,
    )

    execution_str += rf"""
*=============================================================================
* Annual costs for MACRO
  OPTION CLEAR=NCAP_YES,CLEAR=PAR_OBJINV,CLEAR=PAR_OBJFIX;
  NCAP_YES(R,V,P)$(VAR_NCAP.L(R,V,P)+NCAP_PASTI(R,V,P))=YES;
  PAR_OBJINV(RTP_CPTYR(R,V,T,P),CUR)$(NCAP_YES(R,V,P)$COEF_OBINVN(R,V,P,CUR)) = COEF_CPT(R,V,T,P) *
         COEF_OBINVN(R,V,P,CUR) * (VAR_NCAP.L(R,V,P)$T(V)+NCAP_PASTI(R,V,P));
  PAR_OBJFIX(RTP_CPTYR(R,V,T,P),CUR)$(NCAP_YES(R,V,P)$COEF_OBFIXN(R,V,P,CUR)) = COEF_CPT(R,V,T,P) *
         COEF_OBFIXN(R,V,P,CUR) * (VAR_NCAP.L(R,V,P)$T(V)+NCAP_PASTI(R,V,P));
{"MACST('VAR')=NO; VAR_ANNCST.UP('OBJVAR',R,T,CUR)=INF;" if objann.upper() == "YES" else ""}
  TM_ANNC(MR(R),T) = SUM(MACST$REG_ACOST(R,T,MACST),REG_ACOST(R,T,MACST)) +
     SUM((VNT(V,T),P,RDCUR(R,CUR))$PAR_OBJINV(R,V,T,P,CUR),PAR_OBJINV(R,V,T,P,CUR)) +
     SUM((VNT(V,T),P,RDCUR(R,CUR))$PAR_OBJFIX(R,V,T,P,CUR),PAR_OBJFIX(R,V,T,P,CUR));
{"TM_ANNC(R,T) = TM_ANNC(R,T)+SUM(RDCUR(R,CUR),VAR_ANNCST.L('OBJVAR',R,T,CUR));" if objann.upper() == "YES" else ""}
*-----------------------------------------------------------------------------
* Marginal costs of demands
  OPTION CLEAR=TM_DMC;
  TM_DMC(RTC(MR(R),T,C))$DEM(R,C) = SUM(RTCS_VARC(R,T,C,S),PAR_COMBALEM(R,T,C,S) * G_YRFR(R,S));
  TM_DMC(R,T,C)$(TM_DMC(R,T,C) EQ 0) = 0;
  LOOP(MIYR_1(TT(T-1)),TM_DMC(R,TT,C)$((TM_DMC(R,TT,C) GT TM_DMC(R,T,C))$DEM(R,C)) = TM_DMC(R,T,C));
"""
    execution_str += filparam_gms(
        arg1="TM_DMC",
        arg2="R,",
        arg3="C",
        arg4=",'0','0','0','0','0'",
        arg5="DATAYEAR",
        arg6="T",
        arg7="",
        arg8="",
        arg9="",
        arg10="",
        dflbl=dflbl,
    )

    execution_str += """
  LOOP(MIYR_1(TT(T-1)),TM_DMC(R,TT,C)$((TM_DMC(R,TT,C) LT TM_DMC(R,T,C)*0.7)$DEM(R,C)) = TM_DMC(R,T,C)*0.7);
* Demand levels
  TM_DEM(MR(R),T,C)$((COM_PROJ(R,T,C) GT 0)$DEM(R,C)) = COM_PROJ(R,T,C)
     - SUM((RTCS_VARC(R,T,C,S),RCJ(R,C,J,'LO')), VAR_ELAST.L(R,T,C,S,J,'LO'))
     + SUM((RTCS_VARC(R,T,C,S),RCJ(R,C,J,'UP')), VAR_ELAST.L(R,T,C,S,J,'UP'));
"""
    return execution_str


def _solprep_msa_qsf_GP(g: TimesModelClass, flag: bool) -> None:
    # * Quadratic supply function
    project(source=g.tm_dem, target=g.Dm)
    g.tm_dmc[g.Mr, g.Tb, g.Dm].where[
        g.tm_dmc[g.Mr, g.Tb, g.Dm] * g.tm_dem[g.Mr, g.Tb, g.Dm]
        < 1e-05 * g.tm_annc[g.Mr, g.Tb]
    ] = 0.0
    g.tm_annc[g.Reg, g.tp] = g.tm_annc[g.Reg, g.tp] * g.tm_scale_cst
    with Loop(g.Tb[g.t - 1]):
        g.tm_annc[g.Reg, g.Tb] = Min(g.tm_annc[g.Reg, g.t], g.tm_annc[g.Reg, g.Tb])
        if flag:
            g.tm_ec0[g.Reg] = g.tm_annc[g.Reg, g.Tb]
            g.tm_ddatpref[g.Reg, g.Dm] = g.tm_dmc[g.Reg, g.Tb, g.Dm]
        g.tm_annc[g.Reg, g.Tb] = g.tm_ec0[g.Reg]
        g.tm_dmc[g.Reg, g.Tb, g.Dm] = g.tm_ddatpref[g.Reg, g.Dm]
    g.tm_qsfb[g.Reg, g.tp, g.Dm].where[g.tm_dem[g.Reg, g.tp, g.Dm]] = (
        0.5 * g.tm_dmc[g.Reg, g.tp, g.Dm] * g.tm_scale_cst / g.tm_dem[g.Reg, g.tp, g.Dm]
    )
    g.tm_qsfa[g.Reg, g.tp] = g.tm_annc[g.Reg, g.tp] - Sum(
        g.Dm, g.tm_qsfb[g.Reg, g.tp, g.Dm] * (g.tm_dem[g.Reg, g.tp, g.Dm] ** 2.0)
    )


def _solprep_msa_qsf(arg2: str, msa: str) -> str:
    return rf"""
* Quadratic supply function
  OPTION DM < TM_DEM;
  TM_DMC(MR,TB,DM)$(TM_DMC(MR,TB,DM)*TM_DEM(MR,TB,DM) < 1E-5*TM_ANNC(MR,TB)) = 0;
  TM_ANNC(REG,TP)=TM_ANNC(REG,TP) * TM_SCALE_CST;
  LOOP(TB(T-1), TM_ANNC(REG,TB) = MIN(TM_ANNC(REG,T),TM_ANNC(REG,TB));
{"TM_EC0(REG) = TM_ANNC(REG,TB); TM_DDATPREF(REG,DM) = TM_DMC(REG,TB,DM); " if f"{msa}{arg2}".upper() == "CSA0" else ""}
   TM_ANNC(REG,TB) = TM_EC0(REG); TM_DMC(REG,TB,DM) = TM_DDATPREF(REG,DM));
  TM_QSFB(REG,TP,DM)$TM_DEM(REG,TP,DM) = 0.5*TM_DMC(REG,TP,DM)*TM_SCALE_CST/TM_DEM(REG,TP,DM);
  TM_QSFA(REG,TP)=TM_ANNC(REG,TP)- SUM(DM, TM_QSFB(REG,TP,DM)*TM_DEM(REG,TP,DM)**2);
"""


def _solprep_msa_out_GP(g: TimesModelClass, path: Path = Path("MSAQSF.DD")) -> None:
    """Write MSAQSF.DD, the data transfer attributes for MACRO stand-alone.

    The GAMS source does it with PUT statements; this writes the same file
    from the symbols' records, emulating PUT's formatting: labels padded to
    12, numbers per TIM2MSA's .nr/.nd/.nw/.nz, trailing blanks trimmed.
    """
    t = g.t.toList()
    mr = g.Mr.toList()
    lagt, d = put_values(g.lagt), put_values(g.d)
    num = partial(put_number, nr=1, nw=12, nd=2, nz=1e-10)

    # * Write data transfer attributes to file
    lines: list[str] = []
    lines.append("$ONMULTI")
    # * Milestones
    lines += ["SET T /", *(put_label(tt) for tt in t), "/;"]
    # * Lagtimes
    lines.append("PARAMETER LAGT /")
    lines += [put_label(tt) + num(lagt.get((tt,), 0.0)) for tt in t]
    lines.append("/;")
    # * Durations
    lines.append("PARAMETER D /")
    lines += [put_label(tt) + num(d.get((tt,), 0.0)) for tt in t]
    lines.append("/;")
    # * Regions
    lines += ["SET REG /", *(put_label(r) for r in mr), "/;"]
    # * Commodities
    lines += ["SET COM /", *(put_label(c) for c in g.Dm.toList()), "/;"]
    # *
    # TIM2MSA.nr = 2; TIM2MSA.nd = 9; TIM2MSA.nw = 17; TIM2MSA.nz = 1e-9;
    num = partial(put_number, nr=2, nw=17, nd=9, nz=1e-9)
    tm_scale_cst = g.tm_scale_cst.toValue()
    # * Annual regional costs
    tm_annc = put_values(g.tm_annc)
    lines.append("PARAMETER TM_ANNC /")
    lines += [
        f"{r}.{tt}" + num(tm_annc.get((r, tt), 0.0) / tm_scale_cst)
        for r in mr
        for tt in t
    ]
    lines.append("/;")
    # * GDP target
    tm_gr = put_values(g.tm_gr)
    lines.append("PARAMETER TM_GR /")
    lines += [f"{r}.{tt}" + num(tm_gr.get((r, tt), 0.0)) for r in mr for tt in t]
    lines.append("/;")
    # MRTC(MR(R),T,C), written by its element text (.TE), the labels if none
    mrtc_frame = records_frame(g.Mrtc, ["r", "t", "c", "text"])
    mrtc = [
        ((r, tt, c), te or f"{r}.{tt}.{c}")
        for r, tt, c, te in mrtc_frame.itertuples(index=False, name=None)
        if r in mr
    ]
    # * Demand levels
    tm_dem = put_values(g.tm_dem)
    lines.append("PARAMETER TM_DEM /")
    lines += [te + num(tm_dem.get(rtc, 0.0)) for rtc, te in mrtc]
    lines.append("/;")
    # * Demand marginals
    tm_dmc = put_values(g.tm_dmc)
    lines.append("PARAMETER TM_DMC /")
    lines += [te + num(tm_dmc[rtc]) for rtc, te in mrtc if rtc in tm_dmc]
    lines.append("/;")
    for name, scalar in [
        ("TM_ARBM", g.tm_arbm),
        ("TM_SCALE_UTIL", g.tm_scale_util),
        ("TM_SCALE_CST", g.tm_scale_cst),
        ("TM_SCALE_NRG", g.tm_scale_nrg),
    ]:
        # PUT 'SCALAR <name>' @25 '/' <name> ' /;' /;
        lines.append(f"{'SCALAR ' + name:<24}/{num(scalar.toValue())} /;")
    pending = False
    for header, param in [
        ("PARAMETER  TM_KGDP(R)", g.tm_kgdp),
        ("PARAMETER TM_KPVS(R)", g.tm_kpvs),
        ("PARAMETER TM_DEPR(R)", g.tm_depr),
        ("PARAMETER TM_ESUB(R)", g.tm_esub),
        ("PARAMETER TM_GDP0(R)", g.tm_gdp0),
        ("PARAMETER TM_DMTOL(R)", g.tm_dmtol),
        ("PARAMETER TM_IVETOL(R)", g.tm_ivetol),
    ]:
        # PUT / '<header>' @25 '/' /;
        # LOOP(MR(R), PUT @1 R.TL:0, <param>(R) / @1 '/;');
        # Each element overwrites the previous one's '/;' (@1), so only the
        # last '/;' stays, closing the list. The leading '/' ends that pending
        # line, or else writes a blank line
        if not pending:
            lines.append("")
        values = put_values(param)
        lines.append(f"{header:<24}/")
        lines += [r + num(values.get((r,), 0.0)) for r in mr]
        pending = bool(mr)
        if pending:
            lines.append("/;")

    # PUTCLOSE TIM2MSA; text mode writes the platform's line ends, as PUT does
    with path.open("w", encoding="utf-8") as tim2msa:
        tim2msa.writelines(line.rstrip() + "\n" for line in lines)
