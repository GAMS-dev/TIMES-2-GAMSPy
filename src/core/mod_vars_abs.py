# mod_vars_abs.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *==================================================================*
# * MOD_VARS.EXT EXTENSION VARIABLES
# * called from MAINDRV.MOD
# *==================================================================*

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from gamspy import (
    Alias,
    Domain,
    Equation,
    Loop,
    Set,
    Smax,
    Sum,
    UniverseAlias,
    Variable,
    sparse,
)
from gamspy.math import Max

from core.base_class import GamsClass

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class ModVarsAbs(GamsClass):
    """Translation unit for mod_vars.abs."""

    # Instance attributes
    module_name: str = "mod_vars_abs"
    gams_source: str = "mod_vars.abs"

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
        m = g.container
        var = self.env.var

        g.set_variable(
            name=f"{var}_BSPRS",
            var=Variable(
                m,
                name=f"{var}_BSPRS",
                type="Positive",
                domain=[g.r, g.year, g.t, g.p, g.c, g.s, g.lA, *self.env.swd_GP],
                description="Balancing services",
            ),
        )

        g.set_variable(
            name=f"{var}_COMLV",
            var=Variable(
                m,
                name=f"{var}_COMLV",
                type="Positive",
                domain=[g.Clvt, g.r, g.year, g.c, g.s, *self.env.swd_GP],
                description="Commodity levels",
            ),
        )
        g.set_variable(
            name=f"{var}_RLD",
            var=Variable(
                m,
                name=f"{var}_RLD",
                type="Positive",
                domain=[g.r, g.t, g.s, g.item, *self.env.swd_GP],
                description="Reserve-defining load levels",
            ),
        )

        bs_equations: tuple[tuple[str, list[Alias | Set | UniverseAlias], str], ...] = (
            (
                "EQ_BS00",
                [g.r, g.t, g.c, g.s, g.allsow],
                "Overall demands for balancing services",
            ),
            (
                "EQ_BS01",
                [g.r, g.year, g.c, g.s, g.item, g.lA, g.allsow],
                "Max and Diff over stochastic & determistic demand",
            ),
            (
                "EQ_BS02",
                [g.r, g.t, g.s, g.item, g.allsow],
                "Load levels by process category",
            ),
            (
                "EQ_BS03",
                [g.r, g.t, g.c, g.s, g.allsow],
                "Stochastic demand for balancing services",
            ),
            (
                "EQ_BS04",
                [g.r, g.t, g.c, g.s, g.p, g.allsow],
                "Deterministic demand for balancing services",
            ),
            (
                "EQ_BS05",
                [g.r, g.year, g.t, g.p, g.tsl, g.lA, g.s, g.allsow],
                "Minimum online - offline times",
            ),
            (
                "EQ_BS07",
                [g.r, g.year, g.t, g.p, g.s, g.bd, g.allsow],
                "Ramping constraints",
            ),
            (
                "EQ_BS09",
                [g.r, g.year, g.t, g.p, g.s, g.lA, g.allsow],
                "Capacity margin constraints - positive",
            ),
            (
                "EQ_BS10",
                [g.r, g.year, g.t, g.p, g.s, g.allsow],
                "Capacity margin constraints - negative",
            ),
            (
                "EQ_BS11",
                [g.r, g.year, g.t, g.p, g.c, g.s, g.bd, g.allsow],
                "Limits for spinning reserve by type",
            ),
            (
                "EQ_BS18",
                [g.r, g.year, g.t, g.p, g.s, g.bd, g.allsow],
                "Lower limits for non-spinning reserve by type",
            ),
            (
                "EQ_BS19",
                [g.r, g.year, g.t, g.p, g.c, g.s, g.bd, g.allsow],
                "Upper limits for non-spinning reserve by type",
            ),
            (
                "EQ_BS22",
                [g.r, g.year, g.t, g.p, g.s, g.allsow],
                "Limit for positive reserve from storage",
            ),
            (
                "EQ_BS23",
                [g.r, g.year, g.t, g.p, g.s, g.allsow],
                "Limit for negative reserve from storage",
            ),
            (
                "EQ_BS24",
                [g.r, g.year, g.t, g.p, g.s, g.allsow],
                "Limits for negative reserve from end-use",
            ),
            (
                "EQ_BS25",
                [g.r, g.year, g.t, g.p, g.s, g.allsow],
                "Limits for positive reserve from end-use",
            ),
            (
                "EQ_BS26",
                [g.r, g.t, g.p, g.c, g.s, g.allsow],
                "Bounds for process reserves",
            ),
            ("EQ_BS27", [g.r, g.year, g.t, g.p, g.s, g.allsow], "Maintenance 1"),
            ("EQ_BS28", [g.r, g.year, g.t, g.p, g.s, g.allsow], "Maintenance 2"),
        )
        for name, domain, description in bs_equations:
            g.set_equation(
                name=name,
                eq=Equation(m, name=name, domain=domain, description=description),
            )

        self.tc.enqueue(
            self.mod_vars_abs_exec,
            var=self.env.var,
            sow=self.env.sow_GP,
        )

        if self.env.obmac.upper() == "YES":
            # Spines macros
            self.tc.Z_COMLV = self.tc.VAS_COMLV
            self.tc.Z_BSPRS = self.tc.VAS_BSPRS

    def mod_vars_abs_exec(
        self: ModVarsAbs,
        var: str,
        sow: tuple[Literal["0", "1"] | Set | Alias] | tuple[()],
    ) -> None:
        g = self.tc
        r, t, p, c, s, lA, bd = g.r, g.t, g.p, g.c, g.s, g.lA, g.bd
        VAR_COMLV = g.get_variable(f"{var}_COMLV")
        VAR_BSPRS = g.get_variable(f"{var}_BSPRS")

        # * Set minimum exogenous demand
        g.bs_capact[r].where[~g.bs_capact[r]] = Max(
            0,
            Smax(g.RpStd[r, p].where[g.gr_genmap[r, p, "SI"]], g.prc_capact[r, p]),
        )
        g.bs_capact[r].where[~g.bs_capact[r]] = Max(
            0, Smax(g.BsSupp[g.RpStd[r, p]], g.prc_capact[r, p])
        )
        VAR_COMLV.lo["DET", g.RtcsVarc[r, t, c, s], *sow] = sparse(
            g.bs_rtcs["EXOGEN", r, t, c, s] * g.bs_capact[r]
        )
        g.rpt_opt["RATE", "1"].where[g.rpt_opt["RATE", "1"] <= 0] = Smax(
            r, g.bs_capact[r]
        ).where[g.rpt_opt["RATE", "1"] == 0]

        # * Set bounds on reserve flows
        g.bs_bndprs[g.Rtp, c, s, g.Bdneq] = sparse(g.bs_bndprs[g.Rtp, c, s, "FX"])
        g.bs_bndprs[g.Rtp, c, s, "N"].where[
            Sum(g.Bdneq.where[g.bs_bndprs[g.Rtp, c, s, g.Bdneq]], 1)
        ] = 1
        with Loop(Domain(lA[g.Bdupx], bd).where[g.bdsig[lA] * g.bdsig[bd] < 0]):
            VAR_BSPRS.lo[r, t, t, p, c, s, lA, *sow].where[
                g.Rtp[r, t, p].where[g.BsComts[r, c, s]]
            ] = sparse(g.bs_bndprs[r, t, p, c, s, bd])
            VAR_BSPRS.up[r, t, t, p, c, s, lA, *sow].where[
                g.Rtp[r, t, p].where[g.BsComts[r, c, s]]
            ] = sparse(g.bs_bndprs[r, t, p, c, s, lA])
