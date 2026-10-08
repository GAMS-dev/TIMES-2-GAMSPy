# pp_lvlif_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2024 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * PP_LVLIF set the level of a IRE_FLO attribute using aggregation/inheritance
# *   arg1 - mod or v# for the source code to be used
# *=============================================================================*
# *GaG Questions/Comments:
# *  - Assumption is that values can be at any level
# *-----------------------------------------------------------------------------

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import Domain, Else, If, Loop, Set, Sum, sparse

from core.base_class import GamsClass

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


def ire_flo_import_violations(g: TimesModelClass) -> Set:
    """IRE_FLO import commodity not in TOP_IRE."""
    r, p, c = g.r, g.p, g.c

    violations = Set(g.container, name="violations_r_p_c_ire_flo", domain=[r, p, c])
    with Loop(g.Trackpc[r, p, c]):
        violations[r, p, c] = True
    return violations


class PpLvlifMod(GamsClass):
    """Translation unit for pp_lvlif.mod."""

    # Instance attributes
    module_name: str = "pp_lvlif_mod"
    gams_source: str = "pp_lvlif.mod"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: str = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.arg1 = arg1
        self.compile()

    def compile(self) -> None:
        self.tc.enqueue(self.exec1)

    def exec1(self: PpLvlifMod) -> None:
        g = self.tc
        Reg, v, p, Com, r, c, s, ts, sl, lA = (
            g.Reg,
            g.v,
            g.p,
            g.Com,
            g.r,
            g.c,
            g.s,
            g.ts,
            g.sl,
            g.lA,
        )
        allts, ire_flo, ts_array, Uncd7 = g.allts, g.ire_flo, g.ts_array, g.Uncd7

        Uncd7.setRecords(None)
        g.putgrp[...] = 0.0
        # *-----------------------------------------------------------------------------
        with Loop(  # noqa: SIM117
            Domain(Reg, v, p, Com, r, c, s).where[ire_flo[Reg, v, p, Com, r, c, s]]
        ):
            with If((~g.RpcsVar[r, p, c, s]).where[g.stoa[s]]):
                with If(~Uncd7[Reg, v, p, Com, r, c, "N"]):
                    with If(~g.RpcIre[r, p, c, "IMP"]):
                        g.Trackpc[r, p, c] = True
                    with Else():
                        Uncd7[Reg, v, p, Com, r, c, "N"] = True

        violations = ire_flo_import_violations(g)
        g.pp_qaput_logger.log_violations(
            violations_df=violations.records,
            err_level=2,
            group_desc="IRE_FLO import commodity not in TOP_IRE",
            message_template="WARNING        -    R={R} P={P} C={C}",
        )
        # *-----------------------------------------------------------------------------
        # * Aggregation/inheritance to target timeslices
        # *-----------------------------------------------------------------------------
        with Loop(Uncd7[Reg, v, p, Com, r, c, lA]):
            # * Leveling by simultaneous aggregation/inheritance; but only if target level value not present
            ts_array[s] = ire_flo[Reg, v, p, Com, r, c, s]
            ire_flo[Reg, v, p, Com, r, c, ts].where[
                (~ts_array[ts]).where[g.PrcTs[r, p, ts]]
            ] = sparse(
                Sum(
                    g.RsTree[g.Finest[r, s], ts],
                    g.g_yrfr[r, s]
                    * (
                        ts_array[s]
                        + Sum(
                            g.RsBelow[r, allts, s].where[
                                (
                                    ~Sum(
                                        g.TsMap[r, sl, s].where[
                                            g.RsBelow[r, allts, sl]
                                        ],
                                        ts_array[sl],
                                    )
                                ).where[ts_array[allts]]
                            ],
                            ts_array[allts],
                        )
                    ),
                )
                / g.g_yrfr[r, ts]
            )
        # *-----------------------------------------------------------------------------
        # * Simple direct inheritance down
        ire_flo[g.Rtp[Reg, v, p], Com, r, c, s].where[
            (~ire_flo[Reg, v, p, Com, r, c, s]).where[g.PrcTs[r, p, s]]
        ] = sparse(ire_flo[Reg, v, p, Com, r, c, "ANNUAL"])
        g.Trackpc.setRecords(None)
        Uncd7.setRecords(None)
