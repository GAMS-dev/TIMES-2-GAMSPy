# rptmisc_rpt.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * RPTMISC.rpt: Miscellaneous shared reportings
# *  arg1 - Prefix for parameter names (optional)
# *  arg2 - SOW, (optional)
# *  arg3 - SOW
# *=============================================================================*
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from gamspy import (
    Card,
    Domain,
    Else,
    If,
    Loop,
    Number,
    Ord,
    Product,
    Set,
    Smin,
    SpecialValues,
    Sum,
    sparse,
)
from gamspy.math import Max, Min, Round, abs, project, sign

from core.base_class import GamsClass
from core.utils import extract_var_domain, wrap_in_sum
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy import Alias
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from core.utils import SowGPType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class RptmiscRptConfig:
    """Strongly typed data contract for rptmisc.rpt."""

    # %1 - Prefix for parameter names (optional)
    arg1: str = ""
    # %2 - SOW, (optional): the leading index of the %1 prefixed parameters
    arg2: tuple[Set | Alias | str, ...] | tuple[()] = ()
    # %3 - %SOW%: the trailing SOW index of the solution variables
    arg3: tuple[Set | Alias | str, ...] | tuple[()] = ()
    # %4 / %5 - extra trailing index and weight of the %VART% / %VAR% marginals:
    # rptmain.stc passes %4 = ,W)*SW_UNPB(T,W) and %5 = ,SOW)*SW_UNPB('0',SOW
    arg4: tuple[Set | Alias | ImplicitSet | str, ...] | tuple[()] = ()
    arg4_weight: ImplicitParameter | Number = field(default_factory=lambda: Number(1))
    arg5: tuple[Set | Alias | str, ...] | tuple[()] = ()
    arg5_weight: ImplicitParameter | Number = field(default_factory=lambda: Number(1))


class RptmiscRpt(GamsClass):
    """Translation unit for rptmisc.rpt."""

    # Instance attributes
    module_name: str = "rptmisc_rpt"
    gams_source: str = "rptmisc.rpt"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        config: RptmiscRptConfig,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        cc = self.config
        self.tc.enqueue(
            self.exec_rptmisc_rpt_GP,
            config=cc,
            var=self.env.var,
            cufscal=self.env.cufscal,
            var_uc=self.env.var_uc,
            sysprefix=self.env.sysprefix,
            vart_GP=self.env.vart_GP,
            sws_GP=self.env.sws_GP,
            sow_GP=self.env.sow_GP,
            eq=self.env.eq,
            rpt_flots=self.env.rpt_flots,
            stages=self.env.stages,
            solans=self.env.solans,
            if_defined_vnret=self.tc.defined("VNRET"),
            if_defined_eqe_ucrtp=self.tc.defined("EQE_UCRTP"),
            if_not_defined_eq_g_ucmax=not self.tc.defined(f"{self.env.eq}G_UCMAX"),
        )

    def exec_rptmisc_rpt_GP(
        self: RptmiscRpt,
        config: RptmiscRptConfig,
        var: str,
        cufscal: int,
        var_uc: str,
        sysprefix: str,
        vart_GP: tuple[str, object],
        sws_GP: tuple[Set | Alias | ImplicitSet | str, ...] | tuple[()],
        sow_GP: SowGPType,
        eq: str,
        rpt_flots: str,
        stages: str,
        solans: str,
        if_defined_vnret: bool,
        if_defined_eqe_ucrtp: bool,
        if_not_defined_eq_g_ucmax: bool,
    ) -> None:
        rptmisc_rpt_GP(
            g=self.tc,
            cc=config,
            var=var,
            cufscal=cufscal,
            var_uc=var_uc,
            sysprefix=sysprefix,
            vart=vart_GP,
            sws=sws_GP,
            sow=sow_GP,
            eq=eq,
            rpt_flots=rpt_flots,
            stages=stages,
            solans=solans,
            if_defined_vnret=if_defined_vnret,
            if_defined_eqe_ucrtp=if_defined_eqe_ucrtp,
            if_not_defined_eq_g_ucmax=if_not_defined_eq_g_ucmax,
        )


def rptmisc_rpt_GP(
    *,
    g: TimesModelClass,
    cc: RptmiscRptConfig,
    var: str,
    cufscal: int,
    var_uc: str,
    sysprefix: str,
    vart: tuple[str, object],
    sws: tuple[Set | Alias | ImplicitSet | str, ...] | tuple[()],
    sow: SowGPType,
    eq: str,
    rpt_flots: str,
    stages: str,
    solans: str,
    if_defined_vnret: bool,
    if_defined_eqe_ucrtp: bool,
    if_not_defined_eq_g_ucmax: bool,
) -> None:
    """rptmisc.rpt.

    A non-blank %4 also closes the ``SUM(`` that %VART% opens, hence the
    wrap_in_sum around the %4 terms.
    """
    arg1, arg2, arg3 = cc.arg1, cc.arg2, cc.arg3
    par_actl = g.get_parameter(f"{arg1}PAR_ACTL")
    par_actm = g.get_parameter(f"{arg1}PAR_ACTM")
    par_capl = g.get_parameter(f"{arg1}PAR_CAPL")
    par_pasti = g.get_parameter(f"{arg1}PAR_PASTI")
    par_cumret = g.get_parameter(f"{arg1}PAR_CUMRET")
    par_capm = g.get_parameter(f"{arg1}PAR_CAPM")
    par_capbd = g.get_parameter(f"{arg1}PAR_CAPBD")
    par_ncapl = g.get_parameter(f"{arg1}PAR_NCAPL")
    par_ncapm = g.get_parameter(f"{arg1}PAR_NCAPM")
    par_comprdl = g.get_parameter(f"{arg1}PAR_COMPRDL")
    par_comprdm = g.get_parameter(f"{arg1}PAR_COMPRDM")
    par_comnetl = g.get_parameter(f"{arg1}PAR_COMNETL")
    par_comnetm = g.get_parameter(f"{arg1}PAR_COMNETM")
    agg_out = g.get_parameter(f"{arg1}AGG_OUT")
    par_combalem = g.get_parameter(f"{arg1}PAR_COMBALEM")
    par_peakm = g.get_parameter(f"{arg1}PAR_PEAKM")
    par_combalgm = g.get_parameter(f"{arg1}PAR_COMBALGM")
    f_in = g.get_parameter(f"{arg1}F_IN")
    f_out = g.get_parameter(f"{arg1}F_OUT")
    p_out = g.get_parameter(f"{arg1}P_OUT")
    par_ucrtp = g.get_parameter(f"{arg1}PAR_UCRTP")
    par_ucmrk = g.get_parameter(f"{arg1}PAR_UCMRK")
    par_eout = g.get_parameter(f"{arg1}PAR_EOUT")
    par_ncapr = g.get_parameter(f"{arg1}PAR_NCAPR")
    cst_actc = g.get_parameter(f"{arg1}CST_ACTC")
    cst_floc = g.get_parameter(f"{arg1}CST_FLOC")
    cst_flox = g.get_parameter(f"{arg1}CST_FLOX")
    par_cumflol = g.get_parameter(f"{arg1}PAR_CUMFLOL")
    par_cumflom = g.get_parameter(f"{arg1}PAR_CUMFLOM")
    par_cumcst = g.get_parameter(f"{arg1}PAR_CUMCST")
    VAR_COMNET = g.get_variable(f"{var}_COMNET")
    VAR_CUMFLO = g.get_variable(f"{var}_CUMFLO")
    VAR_CUMCST = g.get_variable(f"{var}_CUMCST")

    g.r_df[g.r, g.t] = sign(g.coef_pvt[g.r, g.t]) / Max(
        1e-09, abs(g.coef_pvt[g.r, g.t])
    )
    rvtp = (g.r, g.v, g.t, g.p)
    rtcs = (g.r, g.t, g.c, g.s)
    # -------------------------------------------------------------------
    # Activity levels & marginals
    # -------------------------------------------------------------------
    par_actl[*arg2, g.RtpVintyr[*rvtp], g.s].where[g.PrcTs[g.r, g.p, g.s]] = sparse(
        g.VAR_ACT.l[*rvtp, g.s]
    )
    # * Shift up STS activity levels
    with Loop(
        Domain(g.RpStl[g.r, g.p, g.tsl, g.bd], g.TsGroup[g.r, g.tsl, g.ts]).where[
            g.Rlup[g.r, "DAYNITE", g.tsl]
        ]
    ):
        g.z[...] = g.g_yrfr[g.r, g.ts] * 365.0 / g.ts_cycle[g.r, g.ts]
        g.ykval[g.Vnt[g.v, g.t]] = Smin(
            g.RsBelow[g.r, g.ts, g.s], g.VAR_ACT.l[g.r, g.Vnt, g.p, g.s] / g.z
        ).where[g.NcapYes[g.r, g.v, g.p]]
        par_actl[*arg2, g.r, g.Vnt, g.p, g.s].where[
            (g.TsMap[g.r, g.ts, g.s].where[g.ykval[g.Vnt]])
        ] = g.VAR_ACT.l[g.r, g.Vnt, g.p, g.s] + g.ykval[g.Vnt] * (
            1.0 - (1.0 + g.z).where[g.RsBelow[g.r, g.ts, g.s]]
        )
    g.z[...] = g.rpt_opt["ACT", "2"] >= 0.0
    par_actm[*arg2, *rvtp, g.s].where[g.VAR_ACT.m[*rvtp, g.s]] = Round(
        g.VAR_ACT.m[*rvtp, g.s] * g.r_df[g.r, g.t], 7
    ).where[g.z]
    par_actm[*arg2, g.r, "0", g.t, g.p, g.s] = sparse(
        g.eql_actbnd.m[g.r, g.t, g.p, g.s] * g.r_df[g.r, g.t]
    )
    par_actm[*arg2, g.r, "0", g.t, g.p, g.s] = sparse(
        g.eqg_actbnd.m[g.r, g.t, g.p, g.s] * g.r_df[g.r, g.t]
    )
    par_actm[*arg2, g.r, "0", g.t, g.p, g.s] = sparse(
        g.eqe_actbnd.m[g.r, g.t, g.p, g.s] * g.r_df[g.r, g.t]
    )

    # -------------------------------------------------------------------
    # Capacity
    # -------------------------------------------------------------------
    g.RtpCapyr.setRecords(None)
    g.coef_cap.setRecords(None)
    g.RtpCapyr[g.RtpCptyr[g.r, g.tt, g.t, g.p]].where[g.VAR_NCAP.l[g.r, g.tt, g.p]] = (
        True
    )
    g.VAR_CAP.m[g.Rtp].where[(~(g.VAR_CAP.m[g.Rtp]))] = sparse(g.eqe_cpt.m[g.Rtp])
    par_capl[*arg2, g.Rtp[g.r, g.t, g.p]] = Sum(
        g.RtpCapyr[g.r, g.tt, g.t, g.p],
        g.coef_cpt[g.r, g.tt, g.t, g.p] * g.VAR_NCAP.l[g.r, g.tt, g.p],
    )
    par_pasti[*arg2, g.Rtp[g.r, g.t, g.p], "0"] = Sum(
        g.pyr[g.k].where[g.coef_cpt[g.r, g.k, g.t, g.p]],
        g.coef_cpt[g.r, g.k, g.t, g.p] * g.ncap_pasti[g.r, g.k, g.p]
        - g.rtforc[g.r, g.k, g.t, g.p].where[g.PyrS[g.k]],
    )
    if if_defined_vnret:
        g.coef_cap[*rvtp] = sparse(g.VAR_SCAP.l[*rvtp])
        par_pasti[*arg2, g.Rtp[g.r, g.t, g.p], "€"].where[g.PrcRcap[g.r, g.p]] = -Sum(
            g.Vnret[g.v, g.t],
            g.coef_cap[*rvtp] * g.coef_cpt[*rvtp] - g.rtforc[*rvtp],
        )
    with If(g.rpt_opt["CAP", "5"] > 0.0):
        par_cumret[*arg2, g.RtpCptyr] = sparse(g.coef_cap[g.RtpCptyr])
    par_capm[*arg2, g.Rtp[g.r, g.t, g.p]] = sparse(
        g.VAR_CAP.m[g.Rtp] * g.r_df[g.r, g.t]
    )
    par_capbd[*arg2, g.Rtp, "LO"] = sparse(g.cap_bnd[g.Rtp, "LO"])
    par_capbd[*arg2, g.RtpOff[g.Rtp], "UP"].where[g.rcap_bnd[g.Rtp, "N"]] = sparse(
        g.prc_resid[g.Rtp]
    )
    par_capbd[*arg2, g.Rtp, "UP"].where[
        (g.cap_bnd[g.Rtp, "UP"] != SpecialValues.POSINF)
    ] = sparse(g.cap_bnd[g.Rtp, "UP"])
    par_ncapl[*arg2, g.Rtp[g.r, g.v, g.p]] = sparse(g.VAR_NCAP.l[g.Rtp])
    par_ncapm[*arg2, g.Rtp].where[(g.VAR_NCAP.m[g.Rtp] * g.coef_objinv[g.Rtp])] = (
        g.VAR_NCAP.m[g.Rtp] / g.coef_objinv[g.Rtp]
    )

    # -------------------------------------------------------------------
    # Commodities
    # -------------------------------------------------------------------
    # Variables
    par_comprdl[*arg2, *rtcs] = sparse(g.VAR_COMPRD.l[*rtcs])
    par_comprdm[*arg2, *rtcs] = sparse(g.VAR_COMPRD.m[*rtcs] * g.r_df[g.r, g.t])
    par_comnetl[*arg2, *rtcs] = sparse(g.VAR_COMNET.l[*rtcs])
    par_comnetm[*arg2, *rtcs] = sparse(g.VAR_COMNET.m[*rtcs] * g.r_df[g.r, g.t])
    project(source=g.com_agg, target=g.Agr)
    agg_out[*arg2, *rtcs].where[(g.RtcsVarc[*rtcs].where[g.Agr[g.r, g.c]])] = Sum(
        g.Rtc[g.r, g.t, g.Com].where[g.com_agg[g.Rtc, g.c]],
        g.com_agg[g.Rtc, g.c]
        * Sum(
            g.RtcsVarc[g.Rtc, g.ts].where[g.rs_fr[g.r, g.s, g.ts]],
            g.rs_fr[g.r, g.s, g.ts]
            * (1.0 + macro.rtcs_fr.rtcs_fr_GP(g.r, g.t, g.Com, g.s, g.ts, sow))
            * (
                g.VAR_COMNET.l[g.Rtc, g.ts].where[g.RcAgp[g.r, g.Com, "LO"]]
                + g.VAR_COMPRD.l[g.Rtc, g.ts].where[g.RcAgp[g.r, g.Com, "FX"]]
            ),
        ),
    )
    g.Agr.setRecords(None)
    # Equations
    par_combalem[*arg2, *rtcs] = sparse(g.eqg_combal.m[*rtcs] * g.r_df[g.r, g.t])
    par_combalem[*arg2, *rtcs] = sparse(g.eqe_combal.m[*rtcs] * g.r_df[g.r, g.t])
    par_peakm[*arg2, g.r, g.t, g.cg, g.s] = sparse(
        g.eq_peak.m[g.r, g.t, g.cg, g.s] * g.r_df[g.r, g.t]
    )
    if arg1 == "S":
        par_combalgm[*arg2, g.Rtc, g.s] = sparse(g.eqg_combal.l[g.Rtc, g.s])

    # -------------------------------------------------------------------
    # Process flows
    # -------------------------------------------------------------------
    g.uncd1.setRecords(None)
    g.RtpCapyr.setRecords(None)
    g.f_inout.setRecords(None)
    g.f_inout[*rvtp, g.c, "IN"].where[g.coef_icom[*rvtp, g.c]] = (
        g.coef_icom[*rvtp, g.c] * g.rtp_capvl[g.r, g.v, g.p]
    )
    g.f_inout[*rvtp, g.c, "OUT"].where[g.coef_ocom[*rvtp, g.c]] = (
        g.coef_ocom[*rvtp, g.c] * g.rtp_capvl[g.r, g.v, g.p]
    )
    g.f_inout[g.RtpCptyr[*rvtp], g.c, g.io].where[
        g.ncap_com[g.r, g.v, g.p, g.c, g.io]
    ] = g.f_inout[*rvtp, g.c, g.io] + (
        g.rtp_capvl[g.r, g.v, g.p] - g.coef_cap[*rvtp]
    ) * g.coef_cpt[*rvtp] * g.ncap_com[g.r, g.v, g.p, g.c, g.io] * (
        1.0 + g.coef_cio[*rvtp, g.c, g.io]
    )
    g.f_inouts[*rvtp, g.c, g.Annual[g.s], g.io].where[g.f_inout[*rvtp, g.c, g.io]] = (
        g.f_inouts[*rvtp, g.c, g.s, g.io] + g.f_inout[*rvtp, g.c, g.io]
    )
    # inputs: main flows & emissions, aux flows & emissions
    f_in[*arg2, *rvtp, g.c, g.s].where[g.Top[g.r, g.p, g.c, "IN"]] = sparse(
        g.par_flo[*rvtp, g.c, g.s]
    )
    f_in[*arg2, *rvtp, g.c, g.s] = sparse(g.par_ire[*rvtp, g.c, g.s, "EXP"])
    f_in[*arg2, *rvtp, g.c, g.s].where[g.RpcsVar[g.r, g.p, g.c, g.s]] = sparse(
        g.VAR_SIN.l[*rvtp, g.c, g.s]
    )
    f_in[*arg2, *rvtp, g.c, g.s].where[g.f_inouts[*rvtp, g.c, g.s, "IN"]] = (
        f_in[*arg2, *rvtp, g.c, g.s] + g.f_inouts[*rvtp, g.c, g.s, "IN"]
    )
    # outputs: main flows & emissions, aux flows & emissions
    g.par_flo[*rvtp, g.c, g.s].where[g.RpcsVar[g.r, g.p, g.c, g.s]] = sparse(
        g.VAR_SOUT.l[*rvtp, g.c, g.s] * g.stg_eff[g.r, g.v, g.p]
    )
    f_out[*arg2, *rvtp, g.c, g.s].where[g.Top[g.r, g.p, g.c, "OUT"]] = sparse(
        g.par_flo[*rvtp, g.c, g.s]
    )
    f_out[*arg2, *rvtp, g.c, g.s] = sparse(g.par_ire[*rvtp, g.c, g.s, "IMP"])
    f_out[*arg2, *rvtp, g.c, g.s].where[g.f_inouts[*rvtp, g.c, g.s, "OUT"]] = (
        f_out[*arg2, *rvtp, g.c, g.s] + g.f_inouts[*rvtp, g.c, g.s, "OUT"]
    )
    # -------------------------------------------------------------------
    # Filter out small values if requested
    with If(Sum(g.ucgrptype.where[g.rpt_opt[g.ucgrptype, "9"]], 1.0)):
        g.rpt_opt[g.ucgrptype, "9"].where[(g.rpt_opt[g.ucgrptype, "9"] > 0.1)] = 0.0
        g.z[...] = g.rpt_opt["ACT", "9"]
        with If(g.z > 0.0):
            par_actl[*arg2, *rvtp, g.s].where[
                ((par_actl[*arg2, *rvtp, g.s] < g.z).where[par_actl[*arg2, *rvtp, g.s]])
            ] = 0.0
        g.z[...] = g.rpt_opt["CAP", "9"]
        with If(g.z > 0.0):
            par_capl[*arg2, g.Rtp].where[
                ((par_capl[*arg2, g.Rtp] < g.z).where[par_capl[*arg2, g.Rtp]])
            ] = 0.0
            par_pasti[*arg2, g.Rtp[g.r, g.t, g.p], "€"].where[
                (
                    (abs(par_pasti[*arg2, g.Rtp, "€"]) < g.z).where[
                        par_pasti[*arg2, g.Rtp, "€"]
                    ]
                )
            ] = 0.0
        g.z[...] = g.rpt_opt["NCAP", "9"]
        with If(g.z > 0.0):
            par_ncapl[*arg2, g.Rtp].where[
                ((par_ncapl[*arg2, g.Rtp] < g.z).where[par_ncapl[*arg2, g.Rtp]])
            ] = 0.0
        g.z[...] = g.rpt_opt["FLO", "9"]
        with If(g.z > 0.0):
            f_out[*arg2, *rvtp, g.c, g.s].where[
                (
                    (abs(f_out[*arg2, *rvtp, g.c, g.s]) < g.z).where[
                        f_out[*arg2, *rvtp, g.c, g.s]
                    ]
                )
            ] = 0.0
            f_in[*arg2, *rvtp, g.c, g.s].where[
                (
                    (abs(f_in[*arg2, *rvtp, g.c, g.s]) < g.z).where[
                        f_in[*arg2, *rvtp, g.c, g.s]
                    ]
                )
            ] = 0.0
    # -------------------------------------------------------------------
    # If power levels or fall-back to ANNUAL is requested, set reporting at com_TS
    g.uncd1[g.ComType[g.u2]].where[g.rpt_opt[g.u2, "3"]] = (
        True  # NOTE: The OG code has domain U2(COM_TYPE), U2(NRG_TYPE), U2(NRG_TYPE)
    )
    # However, u2 is an universal alias and thus cannot be indexed.
    g.uncd1[g.nrgtype[g.u2]].where[g.rpt_opt[g.u2, "1"]] = True
    g.uncd1[g.nrgtype[g.u2]].where[g.rpt_opt[g.u2, "3"]] = True
    g.rpt_opt["FLO", "1"].where[Card(g.uncd1)] = True
    g.MyTs[g.s] = Ord(g.s) == Card(g.s)
    g.rtp_capvl.setRecords(None)
    g.Rvtpc.setRecords(None)
    g.f_inouts.setRecords(None)
    g.Rcs.setRecords(None)
    # Check for unused COM variables
    g.Rttc[g.Rtc].where[(~(Sum(g.RhsComprd[g.Rtc, g.s], 1.0)))] = True
    g.Rxx.setRecords(None)
    g.Rxx[g.Rtc].where[(~(Sum(g.RcsCombal[g.Rtc, g.s, g.bd], 1.0)))] = True
    g.z[...] = g.rpt_opt["COMPRD", "1"] <= 0.0
    with If(g.z):
        g.Rttc[g.Rtc].where[(~(g.Rxx[g.Rtc]))] = False
    with If(g.rpt_opt["FLO", "1"] < 1.0):
        if rpt_flots.upper() == "ANNUAL":
            g.Rcs[g.Rc, g.Annual] = True
    with Else():
        g.Rcs[g.ComTs] = True
    with If(Card(g.Rcs)):
        # Represent all process flows at requested timeslices
        g.f_ios[*rvtp, g.c, g.s].where[(~(g.Rcs[g.r, g.c, g.s]))] = sparse(
            f_in[*arg2, *rvtp, g.c, g.s]
        )
        project(source=g.f_ios, target=g.Rvtpc)
        f_in[*arg2, g.Rvtpc, g.s].where[g.f_ios[g.Rvtpc, g.s]] = 0.0
        f_in[*arg2, g.Rvtpc[*rvtp, g.c], g.ts].where[g.Rcs[g.r, g.c, g.ts]] = f_in[
            *arg2, g.Rvtpc, g.ts
        ] + Sum(
            g.RsTree[g.r, g.ts, g.s].where[g.f_ios[g.Rvtpc, g.s]],
            g.rs_fr[g.r, g.ts, g.s]
            * (1.0 + macro.rtcs_fr.rtcs_fr_GP(g.r, g.t, g.c, g.ts, g.s, sow))
            * g.f_ios[g.Rvtpc, g.s],
        )
        g.Rvtpc.setRecords(None)
        g.f_ios.setRecords(None)
        g.f_ios[*rvtp, g.c, g.s].where[(~(g.Rcs[g.r, g.c, g.s]))] = sparse(
            f_out[*arg2, *rvtp, g.c, g.s]
        )
        project(source=g.f_ios, target=g.Rvtpc)
        f_out[*arg2, g.Rvtpc, g.s].where[g.f_ios[g.Rvtpc, g.s]] = 0.0
        f_out[*arg2, g.Rvtpc[*rvtp, g.c], g.ts].where[g.Rcs[g.r, g.c, g.ts]] = f_out[
            *arg2, g.Rvtpc, g.ts
        ] + Sum(
            g.RsTree[g.r, g.ts, g.s].where[g.f_ios[g.Rvtpc, g.s]],
            g.rs_fr[g.r, g.ts, g.s]
            * (1.0 + macro.rtcs_fr.rtcs_fr_GP(g.r, g.t, g.c, g.ts, g.s, sow))
            * g.f_ios[g.Rvtpc, g.s],
        )
        g.Rcs.setRecords(None)
        g.Rvtpc.setRecords(None)
        g.f_ios.setRecords(None)
        par_comprdl[*arg2, g.RtcsVarc[g.Rttc[g.r, g.t, g.c], g.s]] = Sum(
            Domain(g.Vnt[g.v, g.t], g.p).where[f_out[*arg2, *rvtp, g.c, g.s]],
            f_out[*arg2, *rvtp, g.c, g.s],
        )
        # ...optional power levels
        with Loop(g.nrgtype[g.u2].where[g.rpt_opt[g.u2, "1"]]):
            g.f[...] = Round(g.rpt_opt[g.u2, "3"]) == 2.0
            p_out[*arg2, g.Rtpc[g.r, g.t, g.p, g.c], g.s].where[
                (g.ComTs[g.r, g.c, g.s].where[g.NrgTmap[g.r, g.nrgtype, g.c]])
            ] = (
                Sum(
                    g.Vnt[g.v, g.t].where[f_out[*arg2, *rvtp, g.c, g.s]],
                    f_out[*arg2, *rvtp, g.c, g.s]
                    / g.g_yrfr[g.r, g.s]
                    / g.rpt_opt[g.u2, "1"],
                )
                - Sum(
                    g.Vnt[g.v, g.t].where[f_in[*arg2, *rvtp, g.c, g.s]],
                    f_in[*arg2, *rvtp, g.c, g.s]
                    / g.g_yrfr[g.r, g.s]
                    / g.rpt_opt[g.u2, "1"],
                ).where[g.f]
            )
    with Else():
        par_comprdl[*arg2, g.Rttc[g.r, g.t, g.c], g.Annual] = Sum(
            Domain(g.Vnt[g.v, g.t], g.p, g.s).where[f_out[*arg2, *rvtp, g.c, g.s]],
            f_out[*arg2, *rvtp, g.c, g.s],
        )

    if stages.upper() == "YES":
        g.rpt_opt["FLO", "3"] = 0.0
    with If(g.rpt_opt["FLO", "3"]):
        g.val_flo[*rvtp, g.c] = sparse(
            Sum(
                g.s.where[f_in[*arg2, *rvtp, g.c, g.s]],
                f_in[*arg2, *rvtp, g.c, g.s] * par_combalem[*arg2, *rtcs],
            )
        )
        g.f_inouts[*rvtp, g.c, g.Annual, "OUT"] = sparse(
            Sum(
                g.s.where[f_out[*arg2, *rvtp, g.c, g.s]],
                f_out[*arg2, *rvtp, g.c, g.s] * par_combalem[*arg2, *rtcs],
            )
        )
        g.val_flo[*rvtp, g.c].where[g.f_inouts[*rvtp, g.c, "ANNUAL", "OUT"]] = (
            g.val_flo[*rvtp, g.c] - g.f_inouts[*rvtp, g.c, "ANNUAL", "OUT"]
        )
        g.f_inouts.setRecords(None)

    # Complete COMPRDL & COMNETL reporting
    par_comprdl[*arg2, g.Rttc[g.r, g.t, g.c], g.s].where[
        agg_out[*arg2, g.Rttc, g.s]
    ] = par_comprdl[*arg2, g.Rttc, g.s] + agg_out[*arg2, g.Rttc, g.s]
    par_comnetl[*arg2, g.Rtc[g.Rxx[g.r, g.t, g.c]], g.s] = sparse(
        par_comprdl[*arg2, g.Rtc, g.s]
    )
    par_comnetl[*arg2, g.RtcsVarc[g.Rxx[g.r, g.t, g.c], g.Annual[g.s]]] = par_comprdl[
        *arg2, *rtcs
    ] * Product(g.Rttc[g.r, g.t, g.c], g.com_ie[g.Rttc, g.s]) - Sum(
        g.RpcCapflo[g.r, g.v, g.p, g.c].where[g.Vnt[g.v, g.t]],
        g.f_inout[*rvtp, g.c, "IN"],
    )
    par_comprdl[*arg2, g.Rxx[g.Rttc[g.r, g.t, g.c]], g.s] = 0.0
    VAR_COMNET.l[g.Rtc[g.Rxx[g.r, g.t, g.c]], g.s, *arg3] = sparse(
        par_comnetl[*arg2, g.Rtc, g.s]
    )
    # -------------------------------------------------------------------
    # Cumflo results (unscaling)
    par_cumflol[*arg2, g.r, g.p, g.c, g.year, g.ll] = sparse(
        VAR_CUMFLO.l[g.r, g.p, g.c, g.year, g.ll, *arg3] * cufscal
    )
    par_cumflom[*arg2, g.r, g.p, g.c, g.year, g.ll] = sparse(
        VAR_CUMFLO.m[g.r, g.p, g.c, g.year, g.ll, *cc.arg5]
        * cc.arg5_weight
        * (1.0 / cufscal)
    )
    par_cumcst[*arg2, g.r, g.year, g.ll, g.costagg, g.cur] = sparse(
        VAR_CUMCST.l[g.r, g.year, g.ll, g.costagg, g.cur, *arg3]
    )
    # Marginals of Dynamic process bounds
    if if_defined_eqe_ucrtp:
        g.eqn_ucrtp.m[g.ucn, g.r, g.t, g.p, g.ucgrptype, g.bd["FX"]] = sparse(
            g.eqe_ucrtp.m[g.ucn, g.r, g.t, g.p, g.ucgrptype, g.bd]
        )
    par_ucrtp[*arg2, g.ucn, g.r, g.t, g.p, g.ucgrptype] = sparse(
        Sum(
            g.bd.where[g.prc_dynuc[g.ucn, "RHS", g.r, g.t, g.p, g.ucgrptype, g.bd]],
            g.eqn_ucrtp.m[g.ucn, g.r, g.t, g.p, g.ucgrptype, g.bd]
            * (1.0 / g.coef_objinv[g.r, g.t, g.p]).where[g.coef_objinv[g.r, g.t, g.p]],
        )
    )
    par_ucrtp[*arg2, g.ucn, g.r, g.t, g.p, "ACT"] = sparse(
        Sum(
            g.bd.where[g.prc_dynuc[g.ucn, "RHS", g.r, g.t, g.p, "ACT", g.bd]],
            g.eqn_ucrtp.m[g.ucn, g.r, g.t, g.p, "ACT", g.bd] * g.r_df[g.r, g.t],
        )
    )
    with If(g.rpt_opt["COMPRD", "4"]):
        par_ucmrk[*arg2, g.r, g.t, g.item, g.c, g.s] = sparse(
            g.eql_flomrk.m[g.r, g.t, g.item, g.c, g.s]
        )
        par_ucmrk[*arg2, g.r, g.t, g.item, g.c, g.s] = sparse(
            g.eqg_flomrk.m[g.r, g.t, g.item, g.c, g.s]
        )
        par_ucmrk[*arg2, g.r, g.t, g.item, g.c, g.s] = sparse(
            g.eqe_flomrk.m[g.r, g.t, g.item, g.c, g.s]
        )
        par_ucmrk[*arg2, g.r, g.t, g.item, g.c, g.s].where[
            par_ucmrk[*arg2, g.r, g.t, g.item, g.c, g.s]
        ] = (par_ucmrk[*arg2, g.r, g.t, g.item, g.c, g.s] / g.coef_pvt[g.r, g.t]).where[
            (~(Sum(g.RxMark[g.r, g.ll, g.item, g.c, g.bd], 1.0)))
        ]

    # -------------------------------------------------------------------
    # User constraints
    # -------------------------------------------------------------------
    if var_uc == "YES":
        VAR_UC = g.get_variable(f"{var}_UC")
        VAR_UCR = g.get_variable(f"{var}_UCR")
        vart_id, vart_domain = extract_var_domain(vart)
        VART_UCT = g.get_variable(f"{vart_id}_UCT")
        VART_UCRT = g.get_variable(f"{vart_id}_UCRT")
        VART_UCTS = g.get_variable(f"{vart_id}_UCTS")
        VART_UCRTS = g.get_variable(f"{vart_id}_UCRTS")
        par_ucsl = g.get_parameter(f"{arg1}PAR_UCSL")
        par_ucsm = g.get_parameter(f"{arg1}PAR_UCSM")

        # Levels
        ms = g.model_status_GP
        VAR_UC.l[f"{sysprefix}SOLVE_STATUS", *arg3].where[ms] = ms
        par_ucsl[*arg2, g.ucn, "NONE", "NONE", "NONE"] = sparse(VAR_UC.l[g.ucn, *arg3])
        par_ucsl[*arg2, g.ucn, g.r, "NONE", "NONE"] = sparse(
            VAR_UCR.l[g.ucn, g.r, *arg3]
        )
        par_ucsl[*arg2, g.ucn, "NONE", g.t, "NONE"] = sparse(
            wrap_in_sum(target=VART_UCT.l[g.ucn, g.t, *sws], domain=vart_domain)
        )
        par_ucsl[*arg2, g.ucn, g.r, g.t, "NONE"] = sparse(
            wrap_in_sum(target=VART_UCRT.l[g.ucn, g.r, g.t, *sws], domain=vart_domain)
        )
        par_ucsl[*arg2, g.ucn, "NONE", g.t, g.s] = sparse(
            wrap_in_sum(target=VART_UCTS.l[g.ucn, g.t, g.s, *sws], domain=vart_domain)
        )
        par_ucsl[*arg2, g.ucn, g.r, g.t, g.s] = sparse(
            wrap_in_sum(
                target=VART_UCRTS.l[g.ucn, g.r, g.t, g.s, *sws],
                domain=vart_domain,
            )
        )
        # Marginals
        par_ucsm[*arg2, g.ucnA, g.r, g.t, g.Annual].where[g.UcRSum[g.r, g.ucnA]] = (
            sparse(
                wrap_in_sum(
                    target=VART_UCT.m[g.ucnA, g.t, *cc.arg4] * cc.arg4_weight,
                    domain=vart_domain,
                )
                * g.r_df[g.r, g.t]
            )
        )
        par_ucsm[*arg2, g.ucnA, g.r, g.t, g.s].where[g.UcTsEach[g.r, g.ucnA, g.s]] = (
            sparse(
                wrap_in_sum(
                    target=VART_UCTS.m[g.ucnA, g.t, g.s, *cc.arg4] * cc.arg4_weight,
                    domain=vart_domain,
                )
                * g.r_df[g.r, g.t]
            )
        )
        par_ucsm[*arg2, g.ucn, "NONE", "NONE", "NONE"] = sparse(
            VAR_UC.m[g.ucn, *cc.arg5] * cc.arg5_weight
        )
        par_ucsm[*arg2, g.ucn, g.r, "NONE", "NONE"] = sparse(
            VAR_UCR.m[g.ucn, g.r, *cc.arg5] * cc.arg5_weight
        )
        par_ucsm[*arg2, g.ucn, "NONE", g.t, "NONE"] = sparse(
            wrap_in_sum(
                target=VART_UCT.m[g.ucn, g.t, *cc.arg4] * cc.arg4_weight,
                domain=vart_domain,
            )
        )
        par_ucsm[*arg2, g.ucn, g.r, g.t, "NONE"] = sparse(
            wrap_in_sum(
                target=VART_UCRT.m[g.ucn, g.r, g.t, *cc.arg4] * cc.arg4_weight,
                domain=vart_domain,
            )
            * g.r_df[g.r, g.t]
        )
        par_ucsm[*arg2, g.ucn, "NONE", g.t, g.s] = sparse(
            wrap_in_sum(
                target=VART_UCTS.m[g.ucn, g.t, g.s, *cc.arg4] * cc.arg4_weight,
                domain=vart_domain,
            )
        )
        par_ucsm[*arg2, g.ucn, g.r, g.t, g.s] = sparse(
            wrap_in_sum(
                target=VART_UCRTS.m[g.ucn, g.r, g.t, g.s, *cc.arg4] * cc.arg4_weight,
                domain=vart_domain,
            )
            * g.r_df[g.r, g.t]
        )

        # UCMAX equations
        if not if_not_defined_eq_g_ucmax:
            UcGmax = g.get_set("UC_GMAX")
            EQ_G_UCMAX = g.get_equation(f"{eq}G_UCMAX")
            par_ucmax = g.get_parameter(f"{arg1}PAR_UCMAX")
            par_ucmax[*arg2, g.ucn, g.allr, "-", g.c].where[
                UcGmax[g.ucn, g.allr, "N", g.c, "N"]
            ] = (
                VAR_UC.l[g.ucn, *arg3]
                - EQ_G_UCMAX.l[g.ucn, g.allr, "N", g.c, "N", *arg3]
            )
            par_ucmax[*arg2, g.ucn, g.allr, g.p, g.c].where[
                UcGmax[g.ucn, g.allr, g.p, g.c, "EACH"]
            ] = (
                VAR_UC.l[g.ucn, *arg3]
                - EQ_G_UCMAX.l[g.ucn, g.allr, g.p, g.c, "EACH", *arg3]
            )
            par_ucmax[*arg2, g.ucn, g.r, "-", g.c].where[
                (g.UcREach[g.r, g.ucn].where[UcGmax[g.ucn, g.r, "N", g.c, "N"]])
            ] = (
                VAR_UCR.l[g.ucn, g.r, *arg3]
                - EQ_G_UCMAX.l[g.ucn, g.r, "N", g.c, "N", *arg3]
            )
            par_ucmax[*arg2, g.ucn, g.r, g.p, g.c].where[
                (g.UcREach[g.r, g.ucn].where[UcGmax[g.ucn, g.r, g.p, g.c, "EACH"]])
            ] = (
                VAR_UCR.l[g.ucn, g.r, *arg3]
                - EQ_G_UCMAX.l[g.ucn, g.r, g.p, g.c, "EACH", *arg3]
            )
    # -------------------------------------------------------------------
    # Prepare ELC supply by energy source
    if solans == "YES":
        g.rpt_opt["FLO", "5"] = 1.0
    with If(g.rpt_opt["FLO", "5"]):
        g.Trackp[g.r, g.p].where[
            Sum(g.Top[g.RpcSpg[g.r, g.p, g.c], "IN"].where[g.Nrgelc[g.r, g.c]], 1.0)
        ] = True
        g.Trackpc[g.Rpc[g.RpFlo[g.r, g.p], g.c]].where[
            (g.Top[g.Rpc, "OUT"].where[g.Nrgelc[g.r, g.c]])
        ] = True
        g.Trackpc[g.Trackp, g.c] = False
        project(source=g.Trackpc, target=g.Trackp)
        g.f_vio.setRecords(None)
        g.KeepFlof.setRecords(None)
        g.Trackpg[g.Trackp[g.r, g.p], g.c].where[
            (~(g.Nrgelc[g.r, g.c])).where[
                g.Nrg[g.r, g.c].where[g.Top[g.r, g.p, g.c, "IN"]]
            ]
        ] = True
        g.f_vio[g.RtpVintyr[*rvtp], g.io].where[g.Trackp[g.r, g.p]] = (
            Sum(
                Domain(g.Trackpc[g.r, g.p, g.c], g.s).where[(~(g.ips[g.io]))],
                f_out[*arg2, *rvtp, g.c, g.s],
            )
            + Sum(
                [g.Trackpg[g.r, g.p, g.c], g.ips[g.io], g.s],
                f_in[*arg2, *rvtp, g.c, g.s],
            )
            + 1.0
            - 1.0
        )
        par_eout[*arg2, g.RtpVintyr[*rvtp], g.c].where[
            (g.f_vio[*rvtp, "IN"].where[g.Trackpg[g.r, g.p, g.c]])
        ] = (
            g.f_vio[*rvtp, "OUT"]
            / g.f_vio[*rvtp, "IN"]
            * Sum(
                g.s.where[f_in[*arg2, *rvtp, g.c, g.s]],
                f_in[*arg2, *rvtp, g.c, g.s],
            )
        )
        g.Trackpc.setRecords(None)
        with Loop(g.TopIre[g.r, g.c, g.Nrgelc[g.r, g.Com], g.p]):
            g.Trackpc[g.r, g.p, g.c] = True
            g.Trackpc[g.r, g.p, g.Com] = True
        g.KeepFlof[g.Rpc[g.r, g.p, g.c]].where[(~(g.Trackpc[g.Rpc]))] = sparse(
            Sum(g.RpcIre[g.Rpc, g.ie], 1.0).where[g.Nrgelc[g.r, g.c]]
        )
        par_eout[*arg2, g.RtpVintyr[*rvtp], g.c].where[
            (g.KeepFlof[g.r, g.p, g.c].where[g.RpIre[g.r, g.p]])
        ] = (
            Sum(
                g.s.where[f_out[*arg2, *rvtp, g.c, g.s]],
                f_out[*arg2, *rvtp, g.c, g.s],
            ).where[g.RpcIre[g.r, g.p, g.c, "IMP"]]
            - Sum(
                g.s.where[f_in[*arg2, *rvtp, g.c, g.s]],
                f_in[*arg2, *rvtp, g.c, g.s],
            ).where[g.RpcIre[g.r, g.p, g.c, "EXP"]]
        )
        g.KeepFlof[g.RpcSpg[g.Trackp, g.c]] = True
        g.f_vio.setRecords(None)
        g.Trackp.setRecords(None)
        g.Trackpc.setRecords(None)
        g.Trackpg.setRecords(None)
    # -------------------------------------------------------------------
    # Levelized cost calculation
    # -------------------------------------------------------------------
    g.f[...] = g.rpt_opt["NCAP", "1"]
    with Loop(Domain(g.sysuc[f"{sysprefix}LEVCOST"], g.Annual[g.sl]).where[g.f]):
        g.z[...] = g.f < 0.0
        g.f[...] = 1.0 - g.z + (g.f > 1.0)
        g.NcapYes[g.r, g.t, g.p].where[
            (
                g.VAR_NCAP.l[g.r, g.t, g.p]
                * g.coef_rtp[g.r, g.t, g.p].where[
                    (g.RpInout[g.r, g.p, "OUT"] + g.PrcPkaf[g.r, g.p])
                ]
                == 0.0
            )
        ] = False
        g.pastsum[g.r, g.t, g.p].where[par_capl[*arg2, g.r, g.t, g.p]] = (
            par_capl[*arg2, g.r, g.t, g.p]
            + Sum(g.pastcv, par_pasti[*arg2, g.r, g.t, g.p, g.pastcv])
            + 1.0
            - 1.0
        )
        # Calculate ENV credit
        with Loop(g.ComLim[g.Env[g.r, g.c], "LO"].where[g.z]):
            g.Trackc[g.r, g.c] = True
            g.Trackp[g.r, g.p].where[
                (g.PrcMap[g.r, "PRE", g.p].where[g.Top[g.r, g.p, g.c, "OUT"]])
            ] = True
        g.Trackpc[g.Trackp[g.r, g.p], g.c].where[
            (g.Nrg[g.r, g.c].where[g.Top[g.r, g.p, g.c, "OUT"]])
        ] = True
        g.Trackc[g.r, g.c].where[Sum(g.Trackpc[g.r, g.p, g.c], 1.0)] = True
        g.vda_emcb[g.r, g.t, g.c, g.c].where[
            (g.Nrg[g.r, g.c].where[g.Trackc[g.r, g.c]])
        ] = Min(
            Sum(
                g.Trackc[g.Env[g.r, g.Com]],
                Min(
                    0.0,
                    g.com_agg[g.r, g.t, g.c, g.Com]
                    * par_combalem[*arg2, g.r, g.t, g.Com, g.sl],
                ),
            ),
            Sum(
                g.p.where[g.Trackpc[g.r, g.p, g.c]],
                Sum(
                    Domain(g.Vnt[g.v, g.t], g.s).where[f_out[*arg2, *rvtp, g.c, g.s]],
                    f_out[*arg2, *rvtp, g.c, g.s],
                )
                / Max(
                    g.micro,
                    Sum(
                        Domain(g.Trackpc[g.r, g.p, g.com2], g.Vnt[g.v, g.t], g.s).where[
                            f_out[*arg2, *rvtp, g.com2, g.s]
                        ],
                        f_out[*arg2, *rvtp, g.com2, g.s],
                    ),
                )
                * Sum(
                    Domain(g.Vnt[g.v, g.t], g.Trackc[g.Env[g.r, g.Com]]).where[
                        f_out[*arg2, *rvtp, g.Com, g.sl]
                    ],
                    f_out[*arg2, *rvtp, g.Com, g.sl]
                    * Min(0.0, par_combalem[*arg2, g.r, g.t, g.Com, g.sl]),
                ),
            )
            / Max(
                g.micro,
                Sum(
                    Domain(g.Vnt[g.v, g.t], g.p, g.s).where[
                        f_out[*arg2, *rvtp, g.c, g.s]
                    ],
                    f_out[*arg2, *rvtp, g.c, g.s],
                )
                + Sum(
                    g.s.where[agg_out[*arg2, *rtcs]],
                    agg_out[*arg2, *rtcs],
                ),
            ),
        )
        g.Trackp.setRecords(None)
        g.Trackpc.setRecords(None)
        g.coef_cap.setRecords(None)
        g.Trackc[g.Nrg] = False
        # Credit for aux energy ouputs (ELE+CHP+HPL)
        project(source=g.NcapYes, target=g.RpPrc)
        g.Trackp[g.RpPrc[g.Rp]] = g.Ele[g.Rp] + g.Chp[g.Rp] + g.Hpl[g.Rp]
        g.Trackpc[g.Trackp[g.r, g.p], g.c].where[
            g.Top[g.r, g.p, g.c, "OUT"].where[
                (
                    ~(
                        g.RpcPg[g.r, g.p, g.c]
                        * (g.Nrgelc[g.r, g.c] + (~(g.Chp[g.r, g.p])))
                    )
                ).where[g.Nrg[g.r, g.c]]
            ]
        ] = True
        project(source=g.Trackpc, target=g.Trackp)
        with If(g.z):
            g.coef_cap[g.RtpVintyr[*rvtp]].where[g.Trackp[g.r, g.p]] = 1.0 - 1.0 / (
                1.0
                + Sum(
                    g.RpcsVar[g.Trackpc[g.r, g.p, g.c], g.s],
                    g.par_flo[*rvtp, g.c, g.s],
                )
                / Max(
                    g.micro,
                    Sum(
                        g.RpcsVar[g.RpcPg[g.r, g.p, g.c], g.s].where[
                            (~(g.Trackpc[g.r, g.p, g.c]))
                        ],
                        g.par_flo[*rvtp, g.c, g.s],
                    ),
                )
            )
        with If(g.f == 1.0):
            g.RpGrp[g.RpcPg[g.RpPrc, g.c]].where[(~(g.Trackpc[g.RpcPg]))] = True
        # Credit for peak capacity
        with Loop(Domain(g.ComPeak[g.r, g.cg], g.ComGmap[g.r, g.cg, g.c])):
            g.Trackpg[g.RpPrc[g.r, g.p], g.c].where[g.Top[g.r, g.p, g.c, "OUT"]] = True
            g.par_rtcs[g.RtcsVarc[*rtcs]] = (
                Sum(
                    g.ComPkts[g.r, g.cg, g.ts].where[g.RsTree[g.r, g.s, g.ts]],
                    par_peakm[*arg2, g.r, g.t, g.cg, g.ts]
                    / (
                        1.0
                        + Max(
                            g.com_pkrsv[g.r, g.t, g.c],
                            Sum(g.Com[g.cg], g.com_pkrsv[g.r, g.t, g.Com]),
                        )
                    )
                    * g.rs_fr[g.r, g.ts, g.s],
                )
                * g.com_ie[*rtcs]
            )
        project(source=g.RpcPkc, target=g.RpPrc)
        g.RpPrc[g.Rp].where[(g.f < 2.0)] = False
        g.Trackpg[g.RpcPg[g.RpPrc, g.c]] = False
        # Cost ratio for vintaged
        par_ncapr[*arg2, g.NcapYes[g.r, g.tt[g.v], g.p], g.sysuc].where[
            g.PrcVint[g.r, g.p]
        ] = (
            g.coef_rtp[g.r, g.v, g.p] * g.VAR_NCAP.l[g.r, g.v, g.p]
            + Sum(
                g.RtpVintyr[*rvtp],
                g.coef_pvt[g.r, g.t]
                * (
                    Sum(g.rpm, cst_actc[*arg2, *rvtp, g.rpm])
                    + Sum(
                        g.Top[g.r, g.p, g.c, "IN"],
                        (1.0 - g.coef_cap[*rvtp])
                        * (
                            cst_floc[*arg2, *rvtp, g.c]
                            + cst_flox[*arg2, *rvtp, g.c]
                            + Sum(
                                Domain(
                                    g.ComTs[g.r, g.c, g.s], g.RsTree[g.r, g.s, g.ts]
                                ).where[f_in[*arg2, *rvtp, g.c, g.ts]],
                                (
                                    par_combalem[*arg2, *rtcs]
                                    + g.vda_emcb[g.r, g.t, g.c, g.c]
                                )
                                * f_in[*arg2, *rvtp, g.c, g.ts]
                                * g.rs_fr[g.r, g.s, g.ts],
                            ).where[(~(g.Trackc[g.r, g.c]))]
                        ),
                    )
                    + Sum(
                        g.Top[g.r, g.p, g.c, "OUT"].where[
                            (~(g.Trackpc[g.r, g.p, g.c].where[g.z]))
                        ],
                        cst_floc[*arg2, *rvtp, g.c]
                        + cst_flox[*arg2, *rvtp, g.c]
                        - Sum(
                            Domain(
                                g.ComTs[g.r, g.c, g.s], g.RsTree[g.r, g.s, g.ts]
                            ).where[f_out[*arg2, *rvtp, g.c, g.ts]],
                            (
                                par_combalem[*arg2, *rtcs] * g.com_ie[*rtcs]
                                + (
                                    g.ncap_pkcnt[g.r, g.v, g.p, g.s]
                                    ** g.rpc_pkf[g.r, g.p, g.c]
                                )
                                * g.par_rtcs[*rtcs].where[g.Trackpg[g.r, g.p, g.c]]
                            )
                            * f_out[*arg2, *rvtp, g.c, g.ts]
                            * g.rs_fr[g.r, g.s, g.ts],
                        ).where[(~(g.RpGrp[g.r, g.p, g.c])).where[g.f]],
                    )
                    - Sum(
                        [g.RpcPg[g.RpPrc[g.r, g.p], g.c], g.ComTs[g.r, g.c, g.s]],
                        g.ncap_pkcnt[g.r, g.v, g.p, g.s]
                        * g.par_rtcs[*rtcs]
                        * g.VAR_NCAP.l[g.r, g.v, g.p]
                        * g.g_yrfr[g.r, g.s]
                        * g.prc_capact[g.r, g.p]
                        * g.prc_actflo[g.r, g.v, g.p, g.c],
                    )
                ),
            )
        ) / Max(
            g.micro,
            Sum(
                g.RtpCptyr[*rvtp],
                g.coef_pvt[g.r, g.t]
                * Sum(
                    g.RpcsVar[g.RpcPg[g.r, g.p, g.c], g.s].where[
                        (~(g.Trackpc[g.r, g.p, g.c]))
                    ],
                    g.par_flo[*rvtp, g.c, g.s],
                ),
            ),
        )
        # Cost ratio for non-vintaged
        par_ncapr[*arg2, g.NcapYes[g.r, g.tt[g.v], g.p], g.sysuc].where[
            (~(g.PrcVint[g.r, g.p]))
        ] = (
            g.coef_rtp[g.r, g.v, g.p]
            + Sum(
                g.RtpCptyr[*rvtp].where[g.pastsum[g.r, g.t, g.p]],
                g.coef_pvt[g.r, g.t]
                * g.coef_cpt[*rvtp]
                / g.pastsum[g.r, g.t, g.p]
                * (
                    Sum(g.rpm, cst_actc[*arg2, g.r, g.t, g.t, g.p, g.rpm])
                    + Sum(
                        g.Top[g.r, g.p, g.c, "IN"],
                        (1.0 - g.coef_cap[g.r, g.t, g.t, g.p])
                        * (
                            cst_floc[*arg2, g.r, g.t, g.t, g.p, g.c]
                            + cst_flox[*arg2, g.r, g.t, g.t, g.p, g.c]
                            + Sum(
                                Domain(
                                    g.ComTs[g.r, g.c, g.s], g.RsTree[g.r, g.s, g.ts]
                                ).where[f_in[*arg2, g.r, g.t, g.t, g.p, g.c, g.ts]],
                                (
                                    par_combalem[*arg2, *rtcs]
                                    + g.vda_emcb[g.r, g.t, g.c, g.c]
                                )
                                * f_in[*arg2, g.r, g.t, g.t, g.p, g.c, g.ts]
                                * g.rs_fr[g.r, g.s, g.ts],
                            ).where[(~(g.Trackc[g.r, g.c]))]
                        ),
                    )
                    + Sum(
                        g.Top[g.r, g.p, g.c, "OUT"].where[
                            (~(g.Trackpc[g.r, g.p, g.c].where[g.z]))
                        ],
                        cst_floc[*arg2, g.r, g.t, g.t, g.p, g.c]
                        + cst_flox[*arg2, g.r, g.t, g.t, g.p, g.c]
                        - Sum(
                            Domain(
                                g.ComTs[g.r, g.c, g.s], g.RsTree[g.r, g.s, g.ts]
                            ).where[f_out[*arg2, g.r, g.t, g.t, g.p, g.c, g.ts]],
                            (
                                par_combalem[*arg2, *rtcs] * g.com_ie[*rtcs]
                                + (
                                    g.ncap_pkcnt[g.r, g.v, g.p, g.s]
                                    ** g.rpc_pkf[g.r, g.p, g.c]
                                )
                                * g.par_rtcs[*rtcs].where[g.Trackpg[g.r, g.p, g.c]]
                            )
                            * f_out[*arg2, g.r, g.t, g.t, g.p, g.c, g.ts]
                            * g.rs_fr[g.r, g.s, g.ts],
                        ).where[(~(g.RpGrp[g.r, g.p, g.c])).where[g.f]],
                    )
                    - Sum(
                        [g.RpcPg[g.RpPrc[g.r, g.p], g.c], g.ComTs[g.r, g.c, g.s]],
                        g.ncap_pkcnt[g.r, g.v, g.p, g.s]
                        * g.par_rtcs[*rtcs]
                        * g.pastsum[g.r, g.t, g.p]
                        * g.g_yrfr[g.r, g.s]
                        * g.prc_capact[g.r, g.p]
                        * g.prc_actflo[g.r, g.v, g.p, g.c],
                    )
                ),
            )
        ) / Max(
            g.micro,
            Sum(
                g.RtpCptyr[*rvtp].where[g.pastsum[g.r, g.t, g.p]],
                g.coef_pvt[g.r, g.t]
                * g.coef_cpt[*rvtp]
                / g.pastsum[g.r, g.t, g.p]
                * Sum(
                    g.RpcsVar[g.RpcPg[g.r, g.p, g.c], g.s].where[
                        (~(g.Trackpc[g.r, g.p, g.c]))
                    ],
                    g.par_flo[g.r, g.t, g.t, g.p, g.c, g.s],
                ),
            ),
        )
        g.Trackp.setRecords(None)
        g.Trackc.setRecords(None)
        g.Trackpc.setRecords(None)
        g.Trackpg.setRecords(None)
        g.vda_emcb.setRecords(None)
        g.pastsum.setRecords(None)
        g.par_rtcs.setRecords(None)
        g.coef_cap.setRecords(None)

    # Fallback of flows to ANNUAL level
    with Loop(g.Annual[g.ts].where[Card(g.uncd1)]):
        with Loop(g.uncd1[g.ComType[g.cg]]):
            g.Trackc[g.r, g.c].where[g.ComTmap[g.r, g.ComType, g.c]] = (
                g.rpt_opt[g.cg, "3"] < 0.0
            )
        with Loop(g.uncd1[g.nrgtype[g.u2]].where[g.rpt_opt[g.u2, "3"]]):
            g.Trackc[g.r, g.c].where[g.NrgTmap[g.r, g.nrgtype, g.c]] = (
                g.rpt_opt[g.u2, "3"] < 0.0
            )
        g.Rvtpc[*rvtp, g.c].where[g.Trackc[g.r, g.c]] = sparse(
            Sum(
                g.s.where[f_in[*arg2, *rvtp, g.c, g.s]],
                g.stoa[g.s],
            )
        )
        g.f_ios[g.Rvtpc, g.ts] = Sum(
            g.s.where[f_in[*arg2, g.Rvtpc, g.s]],
            f_in[*arg2, g.Rvtpc, g.s],
        )
        f_in[*arg2, g.Rvtpc, g.s] = 0.0
        f_in[*arg2, g.Rvtpc, g.s] = sparse(g.f_ios[g.Rvtpc, g.s])
        g.Rvtpc.setRecords(None)
        g.f_ios.setRecords(None)
        g.Rvtpc[*rvtp, g.c].where[g.Trackc[g.r, g.c]] = sparse(
            Sum(
                g.s.where[f_out[*arg2, *rvtp, g.c, g.s]],
                g.stoa[g.s],
            )
        )
        g.f_ios[g.Rvtpc, g.ts] = Sum(
            g.s.where[f_out[*arg2, g.Rvtpc, g.s]],
            f_out[*arg2, g.Rvtpc, g.s],
        )
        f_out[*arg2, g.Rvtpc, g.s] = 0.0
        f_out[*arg2, g.Rvtpc, g.s] = sparse(g.f_ios[g.Rvtpc, g.s])
        g.Trackc.setRecords(None)
        g.Rvtpc.setRecords(None)
        g.f_ios.setRecords(None)
