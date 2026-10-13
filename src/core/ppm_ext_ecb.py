# ppm_ext_ecb.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * ppm_ext.ecb - coefficients for market sharing (economic choice behavior)
# *-----------------------------------------------------------------------------

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import If, Loop, Number, Ord, Parameter, Set, Smax, Sum, sparse
from gamspy.math import Max, Round, project

from core.base_class import GamsClass
from core.fillparm_gms import FillparmGms, FillparmGmsConfig
from core.utils import expand_set

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class PpmExtEcb(GamsClass):
    """Translation unit for ppm_ext.ecb."""

    # Instance attributes
    module_name: str = "ppm_ext_ecb"
    gams_source: str = "ppm_ext.ecb"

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
        self.comp1()
        if (
            self.env.stages.upper() == "YES"
            or self.env.macro == "YES"
            or self.env.macro.upper() in ["CSA", "MSA"]
            or self.env.stepped == "+"
        ):
            return

        self.env.set_global("ecb", "YES")
        self.comp2()
        self.env.set_scoped("reset", 0)

        # fmt: off
        batincludes: list[FillparmGmsConfig] = [
            FillparmGmsConfig(g.com_mshgv,  (g.r,), (g.c,),             ("",) * 5, g.t, g.Rtc[g.r, g.t, g.c], Number(0)),
            FillparmGmsConfig(g.ncap_msprf, (g.r,), (g.c, g.p, g.lA),   ("",) * 3, g.t, g.Rtp[g.r, g.t, g.p], Number(0)),
        ]
        # fmt: on
        for config in batincludes:
            self.include(FillparmGms(self.tc, self.env, config=config))

        self.tc.enqueue(self.init_probing_shares)

    def comp1(self: PpmExtEcb) -> None:
        g = self.tc
        expand_set(g.comgrp, ["_MSVIOL_"])
        expand_set(g.Com, ["_MSVIOL_"])

    def comp2(self: PpmExtEcb) -> None:
        g = self.tc
        m = g.container
        # (SET.REG) also copies each REG element's text
        regs = g.Reg.toList(include_element_text=True)
        expand_set(g.ComTmap, [(reg, "FIN", "_MSVIOL_", text) for reg, text in regs])
        expand_set(g.ComLim, [(reg, "_MSVIOL_", "N", text) for reg, text in regs])
        g.RtcMs = Set(
            m,
            name="RTC_MS",
            domain=[g.r, g.year, g.c],
            description="Commodities with market sharing",
        )
        # GAMS counts RTC_MS's empty '//' data statement as DEFINED, which
        # equ_ext.ecb/rpt_ext.ecb/mod_ext.vda check with $IF DEFINED RTC_MS
        g.register_assignment(g.RtcMs)
        g.coef_lms = Parameter(
            m,
            name="COEF_LMS",
            domain=[g.r, g.allyear, g.c, g.p],
            description="Logit Market Share coefficients",
        )
        g.ecb_ncapr = Parameter(
            m,
            name="ECB_NCAPR",
            domain=[g.r, g.allyear, g.p],
            description="First pass LEC results",
        )

    def init_probing_shares(self: PpmExtEcb) -> None:
        g = self.tc
        # * Initialize probing shares
        g.RtcMs[g.Rtc[g.r, g.t, g.c]].where[
            (
                Sum(
                    g.Top[g.RpcPg[g.r, g.p, g.c], "OUT"].where[
                        (~(g.RtpOff[g.r, g.t, g.p]))
                    ],
                    Ord(g.t) > 1.0,
                ).where[g.com_mshgv[g.r, g.t, g.c]]
            )
        ] = True
        with Loop(g.RtcMs[g.r, g.t, g.c]):
            g.prc_ymax.setRecords(None)
            g.prc_ymax[g.RpFlo[g.PrcCap[g.r, g.p]]].where[
                g.Top[g.r, g.p, g.c, "OUT"]
            ] = g.RpcPg[g.r, g.p, g.c].where[(~(g.RtpOff[g.r, g.t, g.p]))]
            g.z[...] = Sum(g.p.where[g.prc_ymax[g.r, g.p]], 1.0)
            with If(g.z):
                g.coef_lms[g.r, g.t, g.c, g.p].where[g.prc_ymax[g.r, g.p]] = -0.05 / g.z
        # * Complete flow controls for dummy
        project(source=g.coef_lms, target=g.Trackpc)
        project(source=g.coef_lms, target=g.Rvp)
        project(source=g.Trackpc, target=g.Trackp)
        g.Top[g.Trackp[g.r, g.p], "_MSVIOL_", "IN"] = True
        g.RpcNoflo[g.Trackp, "_MSVIOL_"] = True
        g.RpcsVar[g.Trackp[g.r, g.p], "_MSVIOL_", g.Annual] = True
        g.RtpcsVarf[g.RtpVara[g.r, g.t, g.p], "_MSVIOL_", g.Annual] = True
        if ((g.rpt_opt["NCAP", "1"] != 1.0) * 1).toValue():
            g.rpt_opt["NCAP", "101"] = Round(g.rpt_opt["NCAP", "1"])
            g.rpt_opt["NCAP", "1"] = 1.0
        # * Default values
        g.ncap_msprf[g.r, g.t, g.c, g.p, g.lA["N"]].where[
            (
                (~(g.ncap_msprf[g.r, g.t, g.c, g.p, g.lA])).where[
                    g.coef_lms[g.r, g.t, g.c, g.p]
                ]
            )
        ] = 1.0
        g.ncap_msprf[g.r, g.t, g.c[g.Actcg], g.p, g.lA["UP"]].where[
            ((~(g.ncap_msprf[g.r, g.t, g.c, g.p, g.lA])).where[g.Rvp[g.r, g.t, g.p]])
        ] = Max(
            0.0,
            Smax(g.Trackpc[g.r, g.p, g.Com], g.ncap_msprf[g.r, g.t, g.Com, g.p, g.lA]),
        )
        g.ncap_msprf[g.r, g.t, g.c[g.Actcg], g.p, g.lA["UP"]].where[
            ((~(g.ncap_msprf[g.r, g.t, g.c, g.p, g.lA])).where[g.Rvp[g.r, g.t, g.p]])
        ] = 2.0
        # * Initialize ceiling costs
        g.flo_cost[g.r, g.Datayear, g.p, g.c["_MSVIOL_"], g.Annual, g.cur].where[
            g.Trackp[g.r, g.p]
        ] = sparse(g.ncap_cost[g.r, g.Datayear, g.p, g.cur])
        g.flo_deliv[g.r, g.Datayear, g.p, g.c["_MSVIOL_"], g.Annual, g.cur].where[
            g.Trackp[g.r, g.p]
        ] = sparse(g.ncap_fom[g.r, g.Datayear, g.p, g.cur])
        g.Trackp.setRecords(None)
        g.Trackpc.setRecords(None)
        g.prc_ymax.setRecords(None)
        g.Rvp.setRecords(None)
