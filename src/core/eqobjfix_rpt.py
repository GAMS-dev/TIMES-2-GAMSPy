# eqobjfix_rpt.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * EQOBJFIX the objective functions capacity fixed costs
# *   arg1 - mod or v# for the source code to be used
# *   - fixed O&M, including surveillance during decommissioning
# *   - fixed taxes and subsidies
# *=============================================================================*

# *------------------------------------------------------------------------------
# * Cases IV - Fixed O&M including surveillance during decommissioning, V - Taxes
# *------------------------------------------------------------------------------
# * Fixed O&M Cost and Taxes

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from gamspy import Domain, Else, If, Loop, Ord, Sum
from gamspy.math import project

from core.base_class import GamsClass
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class EqobjfixRpt(GamsClass):
    """Translation unit for eqobjfix.rpt."""

    # Instance attributes
    module_name: str = "eqobjfix_rpt"
    gams_source: str = "eqobjfix.rpt"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: Literal["rpt", "mod", ""] = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.arg1 = arg1
        self.compile()

    def compile(self) -> None:
        self.tc.enqueue(self.exec1, condition=(self.env.validate == "YES"))

    def exec1(self: EqobjfixRpt, condition: bool) -> None:
        g = self.tc
        r, v, t, p, cur, Y, k, ll, age, jot, life, j, jj, KEoh, YEoh, obv = (
            g.r,
            g.v,
            g.t,
            g.p,
            g.cur,
            g.Y,
            g.k,
            g.ll,
            g.age,
            g.jot,
            g.life,
            g.j,
            g.jj,
            g.KEoh,
            g.YEoh,
            g.obv,
        )

        with Loop(g.ObjFcur[g.NcapYes[r, v, p], cur]):
            if not condition:
                g.f[...] = (
                    g.VAR_NCAP.l[r, v, p].where[t[v]]
                    + g.ncap_pasti[r, v, p].where[g.pyr[v]]
                ) / g.obj_diviv[r, v, p]
            else:
                # * [UR] 07.10.2003: for validating MARKAL using VAR_CAP instead of
                # * VAR_NCAP+NCAP_PASTI, since it is possible in MARKAL to
                # * decommission capacity of demand devices (DMD)
                g.f[...] = (
                    g.VAR_CAP.l[r, v, p].where[
                        t[v].where[g.Obj1a[r, v, p] + g.Obj1b[r, v, p]]
                    ]
                    + g.f.where[g.Obj2a[r, v, p] + g.Obj2b[r, v, p]]
                )

            g.Ykage.setRecords(None)
            with Loop(
                Domain(
                    g.ObjSumiv[KEoh, r, v, p, jot, life],
                    g.Invstep[KEoh, jot, ll, jot],
                )
            ):
                g.Ykage[YEoh[ll + (Ord(age) - 1.0)], ll, age].where[
                    g.Opyear[life, age]
                ] = True

            with If(g.RtpIshpr[r, v, p]):
                shaped_costs = (
                    macro.obj_fom_GP(r, k, p, cur)
                    * (
                        1
                        + Sum(
                            g.RtpShape[r, v, p, "1", j, jj],
                            g.shape[j, age] * g.multi[jj, YEoh] - 1,
                        )
                    )
                    + macro.obj_ftx_GP(r, k, p, cur)
                    * (
                        1
                        + Sum(
                            g.RtpShape[r, v, p, "2", j, jj],
                            g.shape[j, age] * g.multi[jj, YEoh] - 1,
                        )
                    )
                    - macro.obj_fsb_GP(r, k, p, cur)
                    * (
                        1
                        + Sum(
                            g.RtpShape[r, v, p, "3", j, jj],
                            g.shape[j, age] * g.multi[jj, YEoh] - 1,
                        )
                    )
                )
                g.par_objfix[r, v, YEoh, p, cur] = (
                    g.obj_disc[r, YEoh, cur]
                    * g.f
                    * (
                        1
                        + Sum(g.Periodyr[t, YEoh], g.rtp_cpx[r, v, p, t]).where[
                            g.ncap_cpx[r, v, p]
                        ]
                    )
                    * Sum(
                        g.Ykage[YEoh, k, age],
                        shaped_costs.where[
                            g.Periodyr[v, YEoh] * t[v]
                            + g.Obj2a[r, v, p]
                            + g.Obj2b[r, v, p]
                        ]
                        if condition
                        else shaped_costs,
                    )
                )
            with Else():
                g.par_objfix[r, v, YEoh, p, cur] = (
                    g.obj_disc[r, YEoh, cur]
                    * g.f
                    * Sum(
                        g.Ykage[YEoh, k, age],
                        macro.obj_fom_GP(r, k, p, cur)
                        + macro.obj_ftx_GP(r, k, p, cur)
                        - macro.obj_fsb_GP(r, k, p, cur),
                    )
                )

        # * Decommissioning Surveillance
        with Loop(
            g.ObjFcur[g.NcapYes[r, v, p], cur].where[macro.obj_dlagc_GP(r, v, p, cur)]
        ):
            project(source=g.ObjSumivs, target=g.Yk1)
            g.par_objfix[r, v, Y, p, cur] = g.par_objfix[r, v, Y, p, cur] + Sum(
                g.Yk1[Y, k],
                g.obj_disc[r, Y, cur]
                * macro.obj_dlagc_GP(r, k, p, cur)
                * (
                    g.VAR_NCAP.l[r, v, p].where[g.Milestonyr[v]]
                    + g.ncap_pasti[r, v, p].where[g.Pastyear[v]]
                ),
            )

        g.obj_c[...] = Sum(
            Domain(r, v, Y, p, cur).where[g.par_objfix[r, v, Y, p, cur]],
            g.par_objfix[r, v, Y, p, cur],
        )
        g.obj_d[...] = Sum(
            g.Rdcur[r, cur],
            Sum(obv, g.sum_obj["OBJFIX", obv] * g.VAR_OBJ.l[r, obv, cur]),
        )
        print(g.obj_c.records)
        print(g.obj_d.records)
