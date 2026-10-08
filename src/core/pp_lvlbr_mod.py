# pp_lvlbr_mod.py

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gamspy import Domain, Else, ElseIf, If, Loop, Set, SpecialValues, Sum, sparse

from core.base_class import GamsClass

if TYPE_CHECKING:
    from gamspy import Alias, Number, Parameter

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class PpLvlbrModConfig:
    """Arguments of ``$BATINCLUDE pp_lvlbr.mod``."""

    # %1 - timeslice-dependent bound attribute (NCAP_AF, FLO_SHAR)
    arg1: Parameter
    # %2 - attribute indexes between P and the timeslice
    arg2: tuple[Alias | Set, ...] | tuple[()]
    # %3 - set of the target timeslice level (PRC_TS, RPCS_VAR)
    arg3: Set
    # %4 - labels filling UNCD7 up to seven dimensions
    arg4: tuple[str, ...] | tuple[()]
    # %5 - also mark target timeslices for leveling when a value is missing there
    arg5: Number
    # %6 - check for FX together with LO/UP at the same timeslice
    arg6: bool
    # %7 - level set indexes between P and the timeslice
    arg7: tuple[Alias | Set, ...] | tuple[()] = ()


def below_target_violations(g: TimesModelClass, config: PpLvlbrModConfig) -> Set:
    """Bounds conflict: Bound at target level and below, lower ignored.

    Also marks in UNCD7 the bounds to be aggregated/inherited to the target level.
    """
    r, v, p, s, ts, bd = g.r, g.v, g.p, g.s, g.ts, g.bd
    RsBelow, Uncd7, f, z = g.RsBelow, g.Uncd7, g.f, g.z
    arg1, arg2 = config.arg1, config.arg2
    arg3, arg7, arg4 = config.arg3, config.arg7, config.arg4

    violations = Set(
        g.container,
        name=f"violations_{arg1.name.lower()}_below_target",
        domain=[r, p, *arg2, ts, bd],
    )
    with Loop(
        Domain(g.Rtp[r, v, p], *arg2, s, bd).where[
            (~arg3[r, p, *arg7, s]).where[arg1[r, v, p, *arg2, s, bd]]
        ]
    ):
        f[...] = 0.0
        z[...] = 1.0
        with Loop(RsBelow[r, ts, s].where[z]):
            # * If value is below target level, aggregate only if value not found at target level
            with If(arg1[r, v, p, *arg2, ts, bd]):
                f[...] = 1.0
                with If(arg3[r, p, *arg7, ts]):
                    z[...] = 0.0
                    with If(~Uncd7[r, ts, p, *arg2, ts, bd, *arg4]):
                        violations[r, p, *arg2, ts, bd] = True
                        Uncd7[r, ts, p, *arg2, ts, bd, *arg4] = True
            with ElseIf(arg3[r, p, *arg7, ts]):
                z[...] = 0.0
                Uncd7[r, v, p, *arg2, ts, bd, *arg4] = True
        with If(z):
            z[...] = Sum(
                RsBelow[r, s, ts].where[arg1[r, v, p, *arg2, ts, bd]],
                SpecialValues.EPS
                + (arg1[r, v, p, *arg2, ts, bd] > SpecialValues.EPS).where[
                    arg3[r, p, *arg7, ts]
                ],
            )
            # * If value above target level and no values found below or above, mark to be inherited down:
            with If(~(f + z)):
                Uncd7[r, v, p, *arg2, s, bd, *arg4] = True
            # * If value is above targets and all other values in the subtree are at non-target slices, mark to be leveled:
            with Else():
                z[...] = z < 1.0
                Uncd7[r, v, p, *arg2, ts, bd, *arg4].where[
                    RsBelow[r, s, ts]
                    * arg3[r, p, *arg7, ts]
                    * (z + (~arg1[r, v, p, *arg2, ts, bd])).where[config.arg5]
                ] = True
    return violations


def fx_conflict_violations(g: TimesModelClass, config: PpLvlbrModConfig) -> Set:
    """Bounds conflict: FX + LO/UP at same TS-level, latter ignored.

    Also marks the conflicting timeslices in UNCD7.
    """
    r, v, p, s = g.r, g.v, g.p, g.s
    arg1, arg2 = config.arg1, config.arg2
    arg3, arg7, arg4 = config.arg3, config.arg7, config.arg4

    violations = Set(
        g.container,
        name=f"violations_{arg1.name.lower()}_fx_conflict",
        domain=[r, g.allyear, p, *arg2, s],
    )
    with Loop(  # noqa: SIM117
        Domain(r, v, p, *arg2, s).where[arg1[r, v, p, *arg2, s, "FX"]]
    ):
        # * check to see if both LO/FX and UP/FX at same S
        with If(
            arg3[r, p, *arg7, s]
            & (arg1[r, v, p, *arg2, s, "UP"] + arg1[r, v, p, *arg2, s, "LO"])
        ):
            violations[r, v, p, *arg2, s] = True
            g.Uncd7[r, v, p, *arg2, s, "0", *arg4] = True
    return violations


class PpLvlbrMod(GamsClass):
    """Translation unit for pp_lvlbr.mod."""

    # Instance attributes
    module_name: str = "pp_lvlbr_mod"
    gams_source: str = "pp_lvlbr.mod"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        config: PpLvlbrModConfig,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        self.tc.enqueue(self.pp_lvlbr_exec, config=self.config)

    def pp_lvlbr_exec(self: PpLvlbrMod, config: PpLvlbrModConfig) -> None:
        g = self.tc
        r, v, p, s, ts, sl, bd = g.r, g.v, g.p, g.s, g.ts, g.sl, g.bd
        allts, RsBelow, Uncd7, ts_array, g_yrfr = (
            g.allts,
            g.RsBelow,
            g.Uncd7,
            g.ts_array,
            g.g_yrfr,
        )
        arg1, arg2 = config.arg1, config.arg2
        arg3, arg7, arg4 = config.arg3, config.arg7, config.arg4

        Uncd7.setRecords(None)
        # *-----------------------------------------------------------------------------
        violations = below_target_violations(g, config)
        g.pp_qaput_logger.log_violations(
            violations_df=violations.records,
            err_level=1,
            group_desc=(
                f"{arg1.name} Bounds conflict: Bound at {arg3.name} level and below,"
                " lower ignored"
            ),
            message_template="WARNING       -     R={R} P={P} TS={TS}",
        )
        # *-----------------------------------------------------------------------------
        # * Aggregation/inheritance to target timeslices
        # *-----------------------------------------------------------------------------
        with Loop(Uncd7[r, v, p, *arg2, ts, bd, *arg4]):
            with If(arg3[r, p, *arg7, ts]):
                # * Leveling by simultaneous aggregation/inheritance
                ts_array[allts] = arg1[r, v, p, *arg2, allts, bd]
                arg1[r, v, p, *arg2, ts, bd] = sparse(
                    Sum(
                        g.RsTree[g.Finest[r, s], ts],
                        g_yrfr[r, s]
                        * (
                            ts_array[s]
                            + Sum(
                                RsBelow[r, allts, s].where[
                                    (
                                        ~Sum(
                                            g.TsMap[r, sl, s].where[
                                                RsBelow[r, allts, sl]
                                            ],
                                            ts_array[sl],
                                        )
                                    ).where[ts_array[allts]]
                                ],
                                ts_array[allts],
                            )
                        ),
                    )
                    / g_yrfr[r, ts]
                )
            # * Otherwise just simple direct inheritance down
            with Else():
                g.z[...] = arg1[r, v, p, *arg2, ts, bd]
                arg1[r, v, p, *arg2, s, bd].where[
                    RsBelow[r, ts, s].where[arg3[r, p, *arg7, s]]
                ] = g.z
        # *-----------------------------------------------------------------------------
        Uncd7.setRecords(None)
        if config.arg6:
            g.putgrp[...] = 0.0
            violations = fx_conflict_violations(g, config)
            g.pp_qaput_logger.log_violations(
                violations_df=violations.records,
                err_level=1,
                group_desc=(
                    f"{arg1.name} Bounds conflict: FX + LO/UP at same TS-level,"
                    " latter ignored"
                ),
                message_template="WARNING       -     R={R} Y={ALLYEAR} P={P} S={S}",
            )
            if violations.number_records:
                arg1[r, v, p, *arg2, s, g.Bdneq].where[
                    Uncd7[r, v, p, *arg2, s, "0", *arg4]
                ] = 0.0
                Uncd7.setRecords(None)
