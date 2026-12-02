# resloadc_vda.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * ResLoadC.vda - define residual load curve equations
# *=============================================================================*

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from gamspy import (
    Card,
    Domain,
    For,
    Loop,
    Number,
    Parameter,
    Product,
    Set,
    Smax,
    Smin,
    SpecialValues,
    Sum,
    sparse,
)
from gamspy.math import Max, aggregate, diag, project, same_as

from core.base_class import GamsClass
from core.cal_red_red import CalRedRedConfig
from core.fillparm_gms import FillparmGms, FillparmGmsConfig
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from core.utils import SowGPType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class ResloadcVda(GamsClass):
    """Translation unit for resloadc.vda."""

    # Instance attributes
    module_name: str = "resloadc_vda"
    gams_source: str = "resloadc.vda"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: Literal["COEF", "EQUA", ""] = "",
    ):
        self.env = env.fork()
        self.tc = tc
        self._sub_modules = {}
        self.arg1 = arg1
        self.compile()

    def compile(self) -> None:
        g = self.tc
        m = g.container

        if not len(self.arg1):
            g.rldc = Set(m, name="RLDC", records=["RL-DISP"])
            self.add_records_to_universe_item(
                records=[
                    "RL-NDIS",
                    "RL-CHP",
                    "RL-ROR",
                    "RL-SOL",
                    "RL-WIND",
                    "RL-THMIN",
                    "RL-TP",
                ]
            )
            g.GrRldc = Set(m, name="GR_RLDC", domain=[g.r, g.ll])
            g.Rldbd = Set(m, name="RLDBD", domain=[g.lim], records=["UP"])
            g.GrRlgt = Set(m, name="GR_RLGT", domain=[g.r, g.p, g.item])
            g.gr_thbnd = Parameter(m, name="GR_THBND", domain=[g.r, g.ll, g.p, g.lim])
            g.gr_tp = Parameter(m, name="GR_TP", domain=[g.r, g.bd])
            g.gr_tp[g.r, "UP"] = SpecialValues.POSINF

            self.tc.enqueue(self.preparations)
            self.include(
                FillparmGms(
                    self.tc,
                    self.env.fork(),
                    FillparmGmsConfig(
                        arg1=g.gr_thmin,
                        arg2=(g.r,),
                        arg3=(g.p,),
                        arg4=("0",) * 5,
                        arg5=g.t,
                        arg6=g.Rtp[g.r, g.t, g.p],
                        arg7=Number(0),
                    ),
                )
            )
        elif self.arg1.upper() == "COEF":
            self.tc.enqueue(self.coef)
        elif self.arg1.upper() == "EQUA":
            self.tc.enqueue(self.equa, vas=self.env.vas, sow=self.env.sow_GP)
            if self.env.cal_red == "cal_nored.red":
                from core.cal_nored_red import cal_nored_red_GP as cal_red_func_GP
            else:
                from core.cal_red_red import cal_red_red_GP as cal_red_func_GP

            cal_red_code = cal_red_func_GP(
                g=g,
                config=CalRedRedConfig(
                    arg1=g.c,
                    arg2=g.Com,
                    arg3=g.ts,
                    arg4=g.p,
                    arg5=g.t,
                    arg10=Number(1),
                    pgprim=self.env.pgprim,
                    def_rtp_ffcs=self.tc.defined("RTP_FFCS"),
                    sow=self.env.sow_GP,
                    var=self.env.var,
                ),
            )
            rts = macro.rts_GP(s=g.s, g=self.tc, env=self.env)
            rts_ts = macro.rts_GP(s=g.ts, g=self.tc, env=self.env)

            VAR_RLD = g.get_variable(name=f"{self.env.var}_RLD")
            VAR_SOUT = g.get_variable(name=f"{self.env.var}_SOUT")
            VAR_SIN = g.get_variable(name=f"{self.env.var}_SIN")
            VAR_COMNET = g.get_variable(name=f"{self.env.var}_COMNET")
            sow = self.env.sow_GP
            r_t = self.env.r_t_GP
            swt = self.env.swt_GP
            sws = self.env.sws_GP
            varv = self.env.varv_GP
            rcapsub = self.env.rcapsub_GP

            # *-----------------------------------------------------------------------
            # * Define the residual load as the sum of dispatchable production plus net storage output
            eq_rl_load = g.get_equation(name=f"{self.env.eq}_RL_LOAD")
            eq_rl_load[g.GrRldc[*r_t], rts, *swt].where[g.Finest[g.r, g.s]] = (
                # * Dispatchable production
                Sum(
                    g.Top[g.r, g.p, g.c, "OUT"].where[
                        (
                            g.NrgTmap[g.r, "ELC", g.c].where[
                                g.gr_genmap[g.r, g.p, "RL-DISP"]
                            ]
                        )
                    ],
                    Sum(
                        Domain(
                            g.RtpVintyr[g.r, g.v, g.t, g.p],
                            g.RtpcsVarf[g.r, g.t, g.p, g.c, g.ts],
                        ).where[g.rs_fr[g.r, g.s, g.ts]],
                        cal_red_code
                        * g.rs_fr[g.r, g.s, g.ts]
                        * (
                            1.0
                            + macro.rtcs_fr.rtcs_fr_GP(g.r, g.t, g.c, g.s, g.ts, sow)
                        ),
                    ),
                )
                + Sum(
                    g.rldc["RL-THMIN"],
                    VAR_RLD[g.r, g.t, g.s, g.rldc, *sow] * g.g_yrfr[g.r, g.s],
                )
                # * Net storage input
                - Sum(
                    g.Top[g.RpcStg[g.r, g.p, g.c], g.io].where[
                        g.NrgTmap[g.r, "ELC", g.c]
                    ],
                    Sum(
                        Domain(
                            g.RtpVintyr[g.r, g.v, g.t, g.p],
                            g.RpcsVar[g.r, g.p, g.c, g.ts],
                        ).where[g.rs_fr[g.r, g.s, g.ts]],
                        (
                            VAR_SIN[g.r, g.v, g.t, g.p, g.c, g.ts, *sow].where[
                                g.ips[g.io]
                            ]
                            - VAR_SOUT[g.r, g.v, g.t, g.p, g.c, g.ts, *sow]
                            * g.stg_eff[g.r, g.v, g.p].where[(~(g.ips[g.io]))]
                        )
                        * g.rs_fr[g.r, g.s, g.ts],
                    ),
                )
                # * Curtailment
                - Sum(
                    g.RhsCombal[g.r, g.t, g.c, g.ts].where[
                        (
                            g.rs_fr[g.r, g.s, g.ts].where[
                                g.NrgTmap[g.r, "ELC", g.c].where[g.GrRldc[g.r, "0"]]
                            ]
                        )
                    ],
                    (
                        VAR_COMNET[g.r, g.t, g.c, g.ts, *sow]
                        / g.com_ie[g.r, g.t, g.c, g.ts]
                        * g.rs_fr[g.r, g.s, g.ts]
                        * (
                            1.0
                            + macro.rtcs_fr.rtcs_fr_GP(g.r, g.t, g.c, g.s, g.ts, sow)
                        )
                    ).where[
                        (~(Sum(g.Com.where[g.com_agg[g.r, g.t, g.c, g.Com]], 1.0)))
                    ],
                )
                == VAR_RLD[g.r, g.t, g.s, "RL-DISP", *sow] * g.g_yrfr[g.r, g.s]
            )

            # *-----------------------------------------------------------------------
            # * Total levels of generation by group
            eq_rl_ndis = g.get_equation(name=f"{self.env.eq}_RL_NDIS")
            eq_rl_ndis[g.GrRldc[*r_t], rts, g.rldc, *swt].where[
                (g.Finest[g.r, g.s].where[g.gr_vargen[g.r, "ANNUAL", g.rldc, "FX"]])
            ] = (
                Sum(
                    g.Top[g.r, g.p, g.c, "OUT"].where[
                        (g.NrgTmap[g.r, "ELC", g.c].where[g.GrRlgt[g.r, g.p, g.rldc]])
                    ],
                    Sum(
                        Domain(
                            g.RtpVintyr[g.r, g.v, g.t, g.p],
                            g.RtpcsVarf[g.r, g.t, g.p, g.c, g.ts],
                        ).where[g.rs_fr[g.r, g.s, g.ts]],
                        cal_red_code
                        * g.rs_fr[g.r, g.s, g.ts]
                        * (
                            1.0
                            + macro.rtcs_fr.rtcs_fr_GP(g.r, g.t, g.c, g.s, g.ts, sow)
                        ),
                    ),
                )
                == VAR_RLD[g.r, g.t, g.s, g.rldc, *sow] * g.g_yrfr[g.r, g.s]
            )
            # *-----------------------------------------------------------------------
            # * Available storage capacity must be at least thermal min minus residual load with lower variation
            eq_rl_stcap = g.get_equation(name=f"{self.env.eq}_RL_STCAP")
            eq_rl_stcap[g.GrRldc[*r_t], rts, *swt].where[g.Finest[g.r, g.s]] = (
                # * Daynite storage capacity
                Sum(
                    g.Top[g.RpcStg[g.PrcCap[g.r, g.p], g.c], "OUT"].where[
                        (g.PrcTs[g.r, g.p, g.s].where[g.NrgTmap[g.r, "ELC", g.c]])
                    ],
                    g.prc_capact[g.r, g.p]
                    * g.rs_stgprd[g.r, g.s]
                    * Sum(
                        g.RtpCptyr[g.r, g.v, g.t, g.p],
                        g.coef_cpt[g.r, g.v, g.t, g.p]
                        * g.prc_actflo[g.r, g.v, g.p, g.c]
                        * Smin(
                            g.TsMap[g.r, g.ts, g.s].where[
                                g.coef_af[g.r, g.v, g.t, g.p, g.ts, "UP"]
                            ],
                            g.coef_af[g.r, g.v, g.t, g.p, g.ts, "UP"]
                            / g.rs_fr[g.r, g.s, g.ts]
                            * Product(
                                g.TsGroup[g.r, g.tsl, g.ts].where[
                                    g.RpsCaflac[g.r, g.p, g.ts, "UP"]
                                ],
                                1.0
                                / g.rs_stgprd[g.r, g.s]
                                / g.stg_eff[g.r, g.v, g.p]
                                * (
                                    g.ncap_afcs[g.r, g.v, g.p, g.c, g.ts]
                                    + Product(
                                        g.ComTmap[g.r, g.ComType[g.cg], g.c].where[
                                            g.ncap_afcs[g.r, g.v, g.p, g.cg, g.ts]
                                        ],
                                        g.ncap_afcs[g.r, g.v, g.p, g.cg, g.ts],
                                    ).where[(~(g.ncap_afcs[g.r, g.v, g.p, g.c, g.ts]))]
                                ),
                            ),
                        )
                        * (
                            macro.VAR_NCAP_GP(varv, g.r, g.v, g.p, sws).where[
                                g.Milestonyr[g.v]
                            ]
                            + g.ncap_pasti[g.r, g.v, g.p].where[g.Pastyear[g.v]]
                            + rcapsub
                        ),
                    ),
                )
                # * Thermal min capacity - residual load
                >= VAR_RLD[g.r, g.t, g.s, "RL_THMIN", *sow]
                - VAR_RLD[g.r, g.t, g.s, "RL-DISP", *sow]
                # * Plus lower variation
                + Sum(
                    Domain(g.rldc, g.Bdneq[g.bd]).where[
                        (diag("RL-DISP", g.rldc) == diag("LO", g.bd))
                    ],
                    VAR_RLD[g.r, g.t, g.s, g.rldc, *sow]
                    * g.gr_vargen[g.r, g.s, g.rldc, g.bd],
                )
            )
            # *-----------------------------------------------------------------------
            # * Available dispatchable plus storage output capacity must be at least residual load upper variation
            eq_rl_pkcap = g.get_equation(name=f"{self.env.eq}_RL_PKCAP")
            macro_adjustments = (
                macro.VAR_NCAP_GP(varv, g.r, g.v, g.p, sws).where[g.tt[g.v]]
                + g.ncap_pasti[g.r, g.v, g.p].where[g.pyr[g.v]]
                + rcapsub
            )
            eq_rl_pkcap[g.GrRldc[*r_t], rts, *swt].where[g.Finest[g.r, g.s]] = (
                # * Dispatchable capacity
                Sum(
                    g.GrRlgt[g.PrcCap[g.r, g.p], "RL-DISP"],
                    g.prc_capact[g.r, g.p]
                    * Sum(
                        g.v.where[g.coef_cpt[g.r, g.v, g.t, g.p]],
                        g.coef_cpt[g.r, g.v, g.t, g.p]
                        * Smax(
                            g.RpcPg[g.r, g.p, g.c].where[g.NrgTmap[g.r, "ELC", g.c]],
                            g.prc_actflo[g.r, g.v, g.p, g.c],
                        )
                        * Sum(
                            g.PrcTs[g.r, g.p, g.ts].where[g.rs_fr[g.r, g.s, g.ts]],
                            g.coef_af[g.r, g.v, g.t, g.p, g.s, "UP"],
                        )
                        * macro_adjustments,
                    ),
                )
                # * Storage output capacity
                + Sum(
                    g.Top[g.RpcStg[g.PrcCap[g.r, g.p], g.c], "OUT"].where[
                        (g.PrcTs[g.r, g.p, g.s].where[g.NrgTmap[g.r, "ELC", g.c]])
                    ],
                    g.prc_capact[g.r, g.p]
                    * g.rs_stgprd[g.r, g.s]
                    * Sum(
                        g.RtpCptyr[g.r, g.v, g.t, g.p],
                        g.coef_cpt[g.r, g.v, g.t, g.p]
                        * g.coef_af[g.r, g.v, g.t, g.p, g.s, "UP"]
                        * g.prc_actflo[g.r, g.v, g.p, g.c]
                        * g.stg_eff[g.r, g.v, g.p]
                        * Product(
                            g.lA["N"],
                            Product(
                                g.TsGroup[g.r, g.tsl, g.s].where[
                                    g.RpsCaflac[g.r, g.p, g.s, "UP"]
                                ],
                                1.0
                                / g.rs_stgprd[g.r, g.s]
                                / g.stg_eff[g.r, g.v, g.p]
                                * (
                                    g.ncap_afcs[g.r, g.v, g.p, g.c, g.s]
                                    + Product(
                                        g.ComTmap[g.r, g.ComType[g.cg], g.c].where[
                                            g.ncap_afcs[g.r, g.v, g.p, g.cg, g.s]
                                        ],
                                        g.ncap_afcs[g.r, g.v, g.p, g.cg, g.s],
                                    ).where[(~(g.ncap_afcs[g.r, g.v, g.p, g.c, g.s]))]
                                ),
                            ),
                        )
                        * macro_adjustments,
                    ),
                )
                # * Residual load plus upper variation
                >= VAR_RLD[g.r, g.t, g.s, "RL-DISP", *sow]
                + Sum(
                    Domain(g.rldc, g.Bdneq[g.bd]).where[
                        (diag("RL-DISP", g.rldc) == diag("UP", g.bd))
                    ],
                    VAR_RLD[g.r, g.t, g.s, g.rldc, *sow]
                    * g.gr_vargen[g.r, g.s, g.rldc, g.bd],
                )
            )
            # *-----------------------------------------------------------------------
            # * Aggregate thermal min level
            eq_rl_thmin = g.get_equation(name=f"{self.env.eq}_RL_THMIN")
            eq_rl_thmin[g.GrRldc[*r_t], rts_ts, g.Bdneq, *swt].where[
                ((g.Bdlox[g.Bdneq] + g.rldc["RL-THMIN"]).where[g.Finest[g.r, g.ts]])
            ] = (
                VAR_RLD[g.r, g.t, g.ts, "RL_THMIN", *sow] * g.bdsig[g.Bdneq]
                + VAR_RLD[g.r, g.t, g.ts, "RL-THMIN", *sow] * g.Bdupx[g.Bdneq]
                # * Aggregate target load level according to THMIN
                >= Sum(
                    g.GrRlgt[g.PrcCap[g.r, g.p], "RL-THMIN"],
                    g.prc_capact[g.r, g.p]
                    * (
                        g.gr_thbnd[g.r, g.t, g.p, "FX"]
                        + Sum(
                            Domain(
                                g.RtpVintyr[g.r, g.v, g.t, g.p], g.PrcTs[g.r, g.p, g.s]
                            ).where[g.rs_fr[g.r, g.ts, g.s]],
                            Smax(
                                g.RpcPg[g.r, g.p, g.c].where[
                                    g.NrgTmap[g.r, "ELC", g.c]
                                ],
                                g.prc_actflo[g.r, g.v, g.p, g.c],
                            )
                            * (
                                Sum(
                                    g.bd.where[g.Bdneq[g.bd]],
                                    g.gr_thbnd[g.r, g.t, g.p, g.bd],
                                )
                                + Sum(
                                    g.TsAnn[g.s, g.sl],
                                    g.act_ups[g.r, g.v, g.p, g.sl, "FX"],
                                ).where[(~(g.gr_thmin[g.r, g.t, g.p]))]
                            )
                            * (
                                Sum(
                                    g.Modlyear[g.k].where[
                                        (
                                            g.coef_cpt[g.r, g.k, g.t, g.p].where[
                                                (
                                                    diag(g.v, g.k)
                                                    >= Number(1.0).where[
                                                        g.PrcVint[g.r, g.p]
                                                    ]
                                                )
                                            ]
                                        )
                                    ],
                                    g.coef_cpt[g.r, g.Modlyear, g.t, g.p]
                                    * (
                                        macro.VAR_NCAP_GP(
                                            self.env.varm_GP,
                                            g.r,
                                            g.k,
                                            g.p,
                                            sws,
                                        ).where[g.tt[g.k]]
                                        + g.ncap_pasti[g.r, g.k, g.p].where[g.pyr[g.k]]
                                        + self.env.rcapsbm_GP
                                    ),
                                )
                                + macro.upscaps.render_GP()
                            ),
                        )
                    ),
                ).where[g.Bdlox[g.Bdneq]]
            )

    def preparations(self: ResloadcVda) -> None:
        g = self.tc

        # * FX - constant; LO - proportional to capacity; UP - proportional to online capacity
        # * Preparations
        g.GrRldc[g.r, "0"] = sparse(
            Sum(
                Domain(g.s, g.rldc, g.bd).where[g.gr_vargen[g.r, g.s, g.rldc, g.bd]],
                1.0,
            )
        )
        g.gr_tp[g.r, g.bd] = sparse(g.gr_vargen[g.r, "ANNUAL", "RL-TP", g.bd])
        g.gr_tp[g.r, g.bd] = sparse(g.gr_tp[g.r, "FX"])
        g.gr_vargen[g.r, g.s, "RL-TP", g.bd] = 0.0
        g.uncd1.setRecords(None)
        g.GrRldc[g.r, g.t[g.tt + 1]].where[
            (
                (g.yearval[g.t] >= g.gr_tp[g.r, "LO"]).where[
                    (g.yearval[g.t] <= g.gr_tp[g.r, "UP"])
                ]
            )
        ] = sparse(g.GrRldc[g.r, "0"])
        with Loop(
            Domain(g.r, g.s, g.item, g.bd).where[g.gr_vargen[g.r, g.s, g.item, g.bd]]
        ):
            g.uncd1[g.item] = True
        g.rldc[g.uncd1] = True
        g.Rldbd[g.bd] = sparse(~(g.rldc["RL-THMIN"]))
        g.gr_vargen[g.r, g.s, "RL-THMIN", g.bd] = 0.0

    def coef(self: ResloadcVda) -> None:
        g = self.tc

        # * Preprocessing
        g.Trackpc[g.RpcPg[g.RpStd[g.r, g.p], g.c]].where[
            (g.Top[g.r, g.p, g.c, "OUT"].where[g.NrgTmap[g.r, "ELC", g.c]])
        ] = True
        project(source=g.Trackpc, target=g.Trackp)
        g.gr_thmin[g.r, g.ll, g.p].where[(~(g.Trackp[g.r, g.p]))] = 0.0
        # * Set generation types
        g.GrRlgt[g.Trackp[g.Rp], g.rldc] = sparse(g.gr_genmap[g.Rp, g.rldc])
        project(source=g.act_ups, target=g.RpUpl)
        project(source=g.gr_thmin, target=g.RpPrc)
        g.GrRlgt[g.RpPrc[g.Rp], "RL-DISP"] = True
        with Loop(g.rldc.where[(~(same_as("RL-NDIS", g.rldc)))]):
            g.GrRlgt[g.Rp, "RL-NDIS"].where[g.GrRlgt[g.Rp, g.rldc]] = False
        g.RpPrc[g.Rp].where[g.GrRlgt[g.Rp, "RL-DISP"]] = sparse(g.RpUpl[g.Rp, "FX"])
        g.GrRlgt[g.RpPrc[g.Rp], "RL-THMIN"] = True
        g.gr_genmap[g.RpPrc, "RL-DISP"] = ~(g.rldc["RL-THMIN"])
        g.RpPrc.setRecords(None)
        g.RpPrc[g.Trackp[g.r, g.p]].where[
            Sum(g.Top[g.r, g.p, g.c, "IN"].where[g.NrgTmap[g.r, "ELC", g.c]], 1.0)
        ] = True
        g.RpPrc[g.Chp] = False
        g.Trackp[g.RpPrc] = False
        g.GrRlgt[g.Trackp[g.Rp], "RL-NDIS"].where[
            (~(Sum(g.rldc.where[g.GrRlgt[g.Rp, g.rldc]], 1.0)))
        ] = True
        g.Trackp.setRecords(None)
        g.Trackpc.setRecords(None)
        g.RpPrc.setRecords(None)
        # * Process thermal minimum
        g.gr_thbnd[g.Rtp, "FX"].where[
            ((g.gr_thmin[g.Rtp] < 0.0).where[g.gr_thmin[g.Rtp]])
        ] = -g.gr_thmin[g.Rtp]
        g.gr_thbnd[g.Rtp, "LO"].where[
            ((g.gr_thmin[g.Rtp] < 1.0).where[g.gr_thmin[g.Rtp]])
        ] = Max(0.0, g.gr_thmin[g.Rtp] + 1.0 - 1.0)
        g.gr_thbnd[g.Rtp, "UP"].where[
            ((g.gr_thmin[g.Rtp] >= 1.0).where[g.gr_thmin[g.Rtp]])
        ] = 1.0 / g.gr_thmin[g.Rtp]
        # * Levelize variations
        with For(g.z, Card(g.tslvl) - 2.0, 0.0, direction="downto"):  # noqa: SIM117
            with Loop(Domain(g.Annual[g.ts[g.tsl - g.z]], g.TsGroup[g.r, g.tsl, g.sl])):
                g.gr_vargen[g.Finest[g.r, g.s], g.rldc, g.Bdneq[g.bd]].where[
                    (
                        (~(g.gr_vargen[g.r, g.s, g.rldc, g.bd])).where[
                            g.RsBelow[g.r, g.sl, g.s]
                        ]
                    )
                ] = sparse(g.gr_vargen[g.r, g.sl, g.rldc, g.bd])
        # * Ensure curtailment is accounted
        g.GrRldc[g.r, "0"].where[g.gr_vargen[g.r, "ANNUAL", "RL-DISP", "FX"]] = False
        with Loop(g.r.where[g.GrRldc[g.r, "0"]]):
            g.RhsCombal[g.RtcsVarc[g.GrRldc[g.r, g.t], g.c, g.s]].where[
                (g.ComLim[g.r, g.c, "LO"].where[g.NrgTmap[g.r, "ELC", g.c]])
            ] = True
            g.RcsCombal[g.RhsCombal[g.GrRldc[g.r, g.t], g.c, g.s], "FX"].where[
                g.NrgTmap[g.r, "ELC", g.c]
            ] = True
        g.gr_vargen[g.r, g.Annual, g.rldc, "FX"] = 1.0 - diag("RL-DISP", g.rldc)
        # * Move to ACT_UPS when needed
        with Loop(g.Rldbd[g.Bdneq[g.bd]]):
            g.act_ups[g.Rtp, g.Annual[g.s], "FX"].where[g.gr_thbnd[g.Rtp, g.bd]] = Max(
                g.gr_thbnd[g.Rtp, g.bd], g.act_ups[g.Rtp, g.s, "FX"]
            )
            g.gr_thbnd[g.r, g.ll, g.p, g.bd].where[g.RpUpl[g.r, g.p, "FX"]] = 0.0
        if ((g.Rldbd["FX"]) * 1).toValue():
            g.flo_bnd[g.Rtp[g.r, g.t, g.p], g.c, g.s, "LO"].where[
                (
                    g.RpcPg[g.r, g.p, g.c].where[
                        g.NrgTmap[g.r, "ELC", g.c].where[
                            g.PrcTs[g.r, g.p, g.s].where[g.gr_thbnd[g.Rtp, "FX"]]
                        ]
                    ]
                )
            ] = Max(
                g.flo_bnd[g.Rtp, g.c, g.s, "LO"],
                g.gr_thbnd[g.Rtp, "FX"] * g.prc_capact[g.r, g.p] * g.g_yrfr[g.r, g.s],
            )
        aggregate(source=g.gr_thbnd, target=g.gr_thmin)

    def equa(self: ResloadcVda, vas: str, sow: SowGPType) -> None:
        g = self.tc

        # * Remove cycling if lower bounds are per nominal capacity
        g.RpsUps[g.r, g.p, g.s].where[
            Sum(g.Rtp[g.r, g.v, g.p].where[g.gr_thbnd[g.Rtp, "LO"]], 1.0)
        ] = False
        # * Set bounds
        VAS_RLD = g.get_variable(name=f"{vas}_RLD")
        VAS_RLD.lo[g.r, g.t, g.s, "RL-DISP", *sow] = SpecialValues.NEGINF
