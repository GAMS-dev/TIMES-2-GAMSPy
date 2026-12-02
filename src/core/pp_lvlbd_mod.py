# pp_lvlbd_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * PP_LVLBD aggregate the bound attributes if finer than level
# *  arg1 - bound attribute name (ACT_BND,FLO_FR,COM_BND,IRE_BND)
# *  arg2 - 'C'ommodity/'P'rocess index
# *  arg3 - 'C,' or none
# *  arg4 - other indexes between S and BD
# *  arg5 - temp residual indexes
# *  arg6 - COM/PRC_TS-level shooting for
# *  arg7 - valid bound levels
# *  arg8 - temp set name
# *  arg9 - treat negative bouds as 0/EPS?
# *=============================================================================*
# * Questions/Comments:
# *  - New implementation (Jul-2011)
# *  - As originally, based on summing of UP/FX and LO/FX bounds from finer levels
# *-----------------------------------------------------------------------------

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gamspy import Card, Domain, Else, If, Loop, Ord, Parameter, Set, Sum, sparse

from core.base_class import GamsClass

if TYPE_CHECKING:
    from gamspy import Alias

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass(kw_only=True)
class PpLvlbdModConfig:
    """Arguments of ``$BATINCLUDE pp_lvlbd.mod``."""

    # %1 - bound attribute name (ACT_BND,FLO_FR,COM_BND,IRE_BND)
    arg1: Parameter
    # %2 - 'C'ommodity/'P'rocess index
    arg2: Alias
    # %3 - 'C,' or none
    arg3: tuple[Alias | Set, ...] | tuple[()] = ()
    # %4 - other indexes between S and BD
    arg4: tuple[Alias | Set, ...] | tuple[()] = ()
    # %5 - temp residual indexes
    arg5: tuple[str, ...] | tuple[()] = ()
    # %6 - COM/PRC_TS-level shooting for
    arg6: Set
    # %7 - valid bound levels
    arg7: Set
    # %8 - temp set name
    arg8: Set
    # %9 - treat negative bouds as 0/EPS?
    arg9: float | None = None


def level_conflict_violations(g: TimesModelClass, config: PpLvlbdModConfig) -> Set:
    """Bounds conflict: Value at target level and below, latter ignored.

    Also aggregates the finer bounds to the target level where no value is present.
    """
    r, t, s, ts, sl, bd, allts = g.r, g.t, g.s, g.ts, g.sl, g.bd, g.allts
    RsBelow, Bdneq, Bdval, ts_bd, g_yrfr, f, z = (
        g.RsBelow,
        g.Bdneq,
        g.Bdval,
        g.ts_bd,
        g.g_yrfr,
        g.f,
        g.z,
    )
    arg1, arg2, arg3, arg4 = config.arg1, config.arg2, config.arg3, config.arg4

    violations = Set(
        g.container,
        name=f"violations_{arg1.name.lower()}_levels",
        domain=[r, g.allyear, arg2, *arg3, allts, *arg4, ts],
    )
    with Loop(
        Domain(
            config.arg8[r, t, arg2, *arg3, allts, *arg4, "FX", *config.arg5],
            config.arg6[r, arg2, *arg3, ts],
        )
    ):
        ts_bd[s, bd] = arg1[r, t, arg2, *arg3, s, *arg4, bd].where[g.TsMap[r, ts, s]]
        ts_bd[s, Bdneq] = sparse(ts_bd[s, "FX"])
        z[...] = Sum(bd.where[ts_bd[ts, bd]], 1.0)
        f[...] = Card(ts_bd) - z
        with If(z > 1.0):
            z[...] = f
        with Else():
            z[...] = Sum(
                Domain(RsBelow[r, ts, s], Bdneq[bd]).where[
                    ts_bd[s, bd].where[ts_bd[ts, bd]]
                ],
                1.0,
            ).where[f]
        with If(z):
            f[...] = f > z
            violations[r, t, arg2, *arg3, allts, *arg4, ts] = True
        with If(f):
            Bdval[bd] = (~ts_bd[ts, bd]).where[Bdneq[bd]]
            # *   Clear neg bounds and those below the topmost ones
            if config.arg9 is not None:
                ts_bd[s, Bdneq].where[ts_bd[s, Bdneq] < 0.0] = config.arg9
            ts_bd[s, Bdval[bd]].where[
                Sum(RsBelow[r, sl, s].where[ts_bd[sl, bd]], 1.0)
            ] = 0.0
            # *   Check the INF default for UP bounds before summing
            Bdval[Bdval["UP"]] = (
                g_yrfr[r, ts]
                - Sum(RsBelow[r, ts, s].where[ts_bd[s, "UP"]], g_yrfr[r, s])
            ) < 1e-05
            ts_bd[ts, Bdval] = Sum(RsBelow[r, ts, s], ts_bd[s, Bdval])
            with If(
                (ts_bd[ts, "UP"] - ts_bd[ts, "LO"] < 1e-07).where[
                    Sum(bd.where[ts_bd[ts, bd]], 1.0) == 2.0
                ]
            ):
                arg1[r, t, arg2, *arg3, ts, *arg4, "FX"] = ts_bd[ts, "LO"]
            with Else():
                arg1[r, t, arg2, *arg3, ts, *arg4, Bdval] = sparse(ts_bd[ts, Bdval])
    return violations


class PpLvlbdMod(GamsClass):
    """Translation unit for pp_lvlbd.mod."""

    # Instance attributes
    module_name: str = "pp_lvlbd_mod"
    gams_source: str = "pp_lvlbd.mod"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        config: PpLvlbdModConfig,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        self.comp1()

        self.tc.enqueue(self.exec1, config=self.config)

    def comp1(self: PpLvlbdMod) -> None:
        g = self.tc
        m = g.container

        g.Bdval = Set(m, name="BDVAL", domain=[g.bd])
        g.ts_bd = Parameter(m, name="TS_BD", domain=[g.s, g.bd])

    def exec1(self: PpLvlbdMod, config: PpLvlbdModConfig) -> None:
        g = self.tc
        r, t, s, bd = g.r, g.t, g.s, g.bd
        arg1, arg2, arg3, arg4 = config.arg1, config.arg2, config.arg3, config.arg4
        RtArg2 = g.get_set(f"RT{arg2.name}")

        config.arg8[
            RtArg2[r, t, arg2],
            *arg3,
            s.lag(Ord(s), "circular"),
            *arg4,
            "FX",
            *config.arg5,
        ] = sparse(
            Sum(bd.where[arg1[RtArg2, *arg3, s, *arg4, bd]], 1.0).where[
                ~config.arg7[r, arg2, *arg3, s]
            ]
        )

        # * Aggregation only if target level value is not present
        violations = level_conflict_violations(g, config)
        g.pp_qaput_logger.log_violations(
            violations_df=violations.records,
            err_level=1,
            group_desc=(
                f"{arg1.name} Bounds conflict: Value at {config.arg6.name}"
                " level and below, latter ignored"
            ),
            message_template=(
                f"WARNING       -     {arg1.name}:  R={{R}} Y={{ALLYEAR}}"
                f" {arg2.name}={{{arg2.name}}} S={{TS}}"
            ),
        )

        arg1[r, t, arg2, *arg3, s, *arg4, g.Bdneq].where[
            arg1[r, t, arg2, *arg3, s, *arg4, "FX"]
        ] = 0.0
        config.arg8.setRecords(None)
