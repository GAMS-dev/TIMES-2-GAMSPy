# equ_ext_ecb.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * equ_ext.ecb - defines equations for the Market Share Mechanism
# *   %1 - mod
# *=============================================================================*

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import Equation, Sum, Variable
from gamspy.math import project, sign, sqrt

from core.base_class import GamsClass
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy import Number
    from gamspy._symbols.implicits import ImplicitParameter

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class EquExtEcb(GamsClass):
    """Translation unit for equ_ext.ecb."""

    # Instance attributes
    module_name: str = "equ_ext_ecb"
    gams_source: str = "equ_ext.ecb"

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
        if not self.tc.defined(self.tc.RtcMs):
            return

        self.tc.enqueue(
            self.exec1, self.env.pgprim, self.env.capjd_GP, self.env.capwd_GP
        )
        g = self.tc
        m = g.container
        eq = self.env.eq
        var = self.env.var
        varv = self.env.varv_GP
        swd = self.env.swd_GP
        r, c, p, year, item = g.r, g.c, g.p, g.year, g.item

        # Equations
        g.set_equation(
            f"{eq}_MSNCAP",
            Equation(m, name=f"{eq}_MSNCAP", domain=[r, year, c, *swd]),
        )
        g.set_equation(
            f"{eq}_MSNCAPB",
            Equation(m, name=f"{eq}_MSNCAPB", domain=[r, year, c, p, *swd]),
        )
        g.set_variable(
            f"{var}_XCAP",
            Variable(
                m,
                name=f"{var}_XCAP",
                domain=[r, year, item, *swd],
                type="POSITIVE",
            ),
        )

        r_t = self.env.r_t_GP
        swt = self.env.swt_GP
        sow = self.env.sow_GP
        sws = self.env.sws_GP
        t, v, s = g.t, g.v, g.s

        VAR_FLO = g.get_variable(f"{var}_FLO")
        eq_msncap = g.get_equation(f"{eq}_MSNCAP")
        eq_msncapb = g.get_equation(f"{eq}_MSNCAPB")

        # * Aggregate new capacity market by period
        eq_msncap[g.RtcMs[*r_t, c], *swt] = (
            # * Calculate size of market for new capacity
            Sum(
                g.Top[g.PrcCap[r, p], c, "OUT"].where[
                    g.coef_lms[r, t, c, p].where[g.RtpVara[r, t, p]]
                ],
                g.prc_capact[r, p]
                * (
                    macro.VAR_NCAP_GP(var, r, t, p, sow).where[
                        ~(g.RtpOff[r, t, p] + g.Rvpt[r, t, p, t])
                    ]
                    + Sum(
                        g.Rvpt[r, v, p, t],
                        macro.VAR_NCAP_GP(varv, r, v, p, sws)
                        * sqrt(g.coef_cpt[r, v, t, p]),
                    )
                ),
            )
            == macro.VAR_XCAP_GP(var, r, t, c, sow)
        )

        # * Maximum share in new capacity market by technology
        eq_msncapb[g.RtcMs[*r_t, c], p, *swt].where[
            g.RtpVara[r, t, p].where[g.PrcCap[r, p].where[g.coef_lms[r, t, c, p]]]
        ] = (
            g.prc_capact[r, p]
            * (
                macro.VAR_NCAP_GP(var, r, t, p, sow).where[
                    ~(g.RtpOff[r, t, p] + g.Rvpt[r, t, p, t])
                ]
                + Sum(
                    g.Rvpt[r, v, p, t],
                    macro.VAR_NCAP_GP(varv, r, v, p, sws)
                    * sqrt(g.coef_cpt[r, v, t, p]),
                )
            )
            * sign(g.coef_lms[r, t, c, p])
            # *  New capacity market multiplied by logit market share
            <= macro.VAR_XCAP_GP(var, r, t, c, sow) * g.coef_lms[r, t, c, p]
            + Sum(g.Annual[s], VAR_FLO[r, t, t, p, "_MSVIOL_", s, *sow])
        )

    def exec1(
        self,
        pgprim: str,
        capjd: ImplicitParameter | Number,
        capwd: ImplicitParameter | Number,
    ) -> None:
        g = self.tc
        r, t, p, c, s, cur = g.r, g.t, g.p, g.c, g.s, g.cur
        k, ll, jot, life, Y, KEoh, YEoh = g.k, g.ll, g.jot, g.life, g.Y, g.KEoh, g.YEoh

        project(source=g.coef_lms, target=g.Rvp)
        # * Calculate ceiling cost coefficients for dummy flow, according to NCAP_MSPRF(UP)
        g.pastsum[g.Rvp[r, t, p]] = (
            g.ncap_msprf[r, t, pgprim, p, "UP"] / g.prc_capact[r, p]
        )
        g.flo_cost[g.Rvp[r, t, p], c["_MSVIOL_"], g.Annual[s], cur].where[
            macro.obj_fcost_GP(r, t, p, c, s, cur)
        ] = Sum(
            g.ObjSumii[g.Rvp, life, KEoh, jot],
            capjd
            * g.cor_salvi[g.Rvp, cur]
            / g.obj_divi[g.Rvp]
            * Sum(
                g.Invspred[KEoh, jot, Y, k],
                (1 - g.salv_inv[g.Rvp, Y].where[g.ObjSums[g.Rvp]])
                * g.obj_disc[r, k, cur]
                * macro.obj_icost_GP(r, k, p, cur),
            ),
        )
        g.flo_deliv[g.Rvp[r, t, p], c["_MSVIOL_"], g.Annual[s], cur].where[
            macro.obj_fdelv_GP(r, t, p, c, s, cur)
        ] = Sum(
            g.ObjSumiv[KEoh, g.Rvp, jot, life],
            Sum(
                g.Invspred[KEoh, jot, ll, k],
                g.obj_life[ll, r, jot, life, cur]
                * capwd
                * macro.obj_fom_GP(r, k, p, cur),
            )
            / g.obj_diviv[g.Rvp],
        )
        macro.obj_fcost_GP(r, YEoh, p, c["_MSVIOL_"], g.Annual[s], cur).where[
            macro.obj_fcost_GP(r, YEoh, p, c, s, cur)
        ] = Sum(
            g.Periodyr[t, YEoh],
            g.flo_cost[r, t, p, c, s, cur] * g.pastsum[r, t, p] / g.obj_pvt[r, t, cur],
        )
        macro.obj_fdelv_GP(r, YEoh, p, c["_MSVIOL_"], g.Annual[s], cur).where[
            macro.obj_fdelv_GP(r, YEoh, p, c, s, cur)
        ] = Sum(
            g.Periodyr[t, YEoh],
            g.flo_deliv[r, t, p, c, s, cur] * g.pastsum[r, t, p] / g.obj_pvt[r, t, cur],
        )
        g.pastsum.setRecords(None)
        g.Rvp.setRecords(None)
