# eqobsalv_rpt.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * EQOBJSALV the objective functions for salvaging
# *   - Investment Costs
# *   - Taxes and subsidies on investments
# *   - Decommissioning
# *=============================================================================*
# *
# *==============================================================================
# * Generate Investment equation summing over all active indexes by region and currency
# *==============================================================================
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from gamspy import Domain, Parameter, Sum, sparse

from core.base_class import GamsClass
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy import Expression, Number
    from gamspy._symbols.implicits import ImplicitParameter

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class EqobsalvRpt(GamsClass):
    """Translation unit for eqobsalv.rpt."""

    # Instance attributes
    module_name: str = "eqobsalv_rpt"
    gams_source: str = "eqobsalv.rpt"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: Literal["rpt", "mod"],
    ):
        self.env = env.fork()
        self.arg1 = arg1
        self._sub_modules: dict[str, GamsClass] = {}
        self.tc = tc
        self.compile()

    def compile(self) -> None:
        g = self.tc
        m = g.container

        self.tc.enqueue(self.exec1, etl=self.env.etl)

        if not g.declared("PAR_OBJCAP"):
            g.par_objcap = Parameter(
                m, name="PAR_OBJCAP", domain=[g.r, g.allyear, g.prc, g.cur]
            )
        if not g.declared("COEF_OBJINV"):
            g.coef_objinv = Parameter(
                m, name="COEF_OBJINV", domain=[g.r, g.allyear, g.prc]
            )

        self.tc.enqueue(self.exec2, capjd=self.env.capjd_GP)

    def exec1(self: EqobsalvRpt, etl: str) -> None:
        g = self.tc

        if etl == "YES":
            case_etl: Expression | int = (
                Sum(
                    g.ObjSums[g.r, g.t[g.v], g.p].where[g.Teg[g.p]],
                    g.objsic[g.r, g.t, g.p] * g.VAR_IC.l[g.r, g.t, g.p],
                )
                * g.obj_dceoh[g.r, g.cur]
            )
        else:
            case_etl = 0

        g.par_objsal[g.Rtp[g.r, g.v, g.p], g.cur].where[g.Rdcur[g.r, g.cur]] = (
            # *------------------------------------------------------------------------------
            # * Cases I - Investment Cost and II - Taxes/Subsidies
            # *------------------------------------------------------------------------------
            # * [AL] Note that discounting to EOH+1 is imbedded in OBJSCC and OBJSIC
            Sum(
                g.ObjSums[g.r, g.t[g.v], g.p],
                g.objscc[g.r, g.t, g.p, g.cur] * g.VAR_NCAP.l[g.r, g.t, g.p],
            )
            * g.obj_dceoh[g.r, g.cur]
            + Sum(
                g.ObjSums[g.r, g.pyr[g.v], g.p],
                g.objscc[g.r, g.v, g.p, g.cur] * g.ncap_pasti[g.r, g.v, g.p],
            )
            * g.obj_dceoh[g.r, g.cur]
            + case_etl
            # *------------------------------------------------------------------------------
            # * Cases III - Decommissioning
            # *------------------------------------------------------------------------------
            # * [AL] Note that discounting to EOH+1 is imbedded in SALV_DEC
            + Sum(
                g.ObjSums3[g.r, g.t[g.v], g.p],
                g.VAR_NCAP.l[g.r, g.t, g.p] * g.salv_dec[g.r, g.t, g.p, g.cur],
            )
            * g.obj_dceoh[g.r, g.cur]
            + Sum(
                g.ObjSums3[g.r, g.pyr[g.v], g.p],
                g.ncap_pasti[g.r, g.v, g.p] * g.salv_dec[g.r, g.v, g.p, g.cur],
            )
            * g.obj_dceoh[g.r, g.cur]
            # *------------------------------------------------------------------------------
            # * Cases IV - Decommissioning Surveillance
            # *------------------------------------------------------------------------------
            # * The same proportion SALV_INV is salvaged from investments and surveillance costs
            + Sum(
                g.ObjSumivs[g.r, g.t[g.v], g.p, g.k, g.Y].where[
                    g.salv_inv[g.r, g.t, g.p, g.k]
                ],
                g.obj_disc[g.r, g.Y, g.cur]
                * macro.obj_dlagc_GP(g.r, g.k, g.p, g.cur)
                * g.salv_inv[g.r, g.t, g.p, g.k]
                * g.VAR_NCAP.l[g.r, g.t, g.p],
            )
            + Sum(
                g.ObjSumivs[g.r, g.pyr[g.v], g.p, g.k, g.Y].where[
                    g.salv_inv[g.r, g.v, g.p, g.k]
                ],
                g.obj_disc[g.r, g.Y, g.cur]
                * macro.obj_dlagc_GP(g.r, g.k, g.p, g.cur)
                * g.salv_inv[g.r, g.v, g.p, g.k]
                * g.ncap_pasti[g.r, g.v, g.p],
            )
        )

        # *------------------------------------------------------------------------------
        # * LATE REVENUES
        # *------------------------------------------------------------------------------
        # * [AL] LATEREVENUES identical to decommissioning, with DCOST replaced by OCOM*VALU
        # * Revenues are obtained in the proportion 1-SALV_INV of the total revenues
        g.par_objlat[g.r, g.Y, g.p, g.cur].where[g.yearval[g.Y] > g.miyr_vl] = Sum(
            Domain(g.ObjSumiii[g.r, g.v, g.p, g.ll, g.k, g.Y], g.Com).where[
                g.ncap_ocom[g.r, g.v, g.p, g.Com]
                * g.ncap_valu[g.r, g.k, g.p, g.Com, g.cur]
            ],
            (1.0 - g.salv_inv[g.r, g.v, g.p, g.ll])
            * g.obj_disc[g.r, g.Y, g.cur]
            * (
                g.VAR_NCAP.l[g.r, g.v, g.p].where[g.Milestonyr[g.v]]
                + g.ncap_pasti[g.r, g.v, g.p].where[g.Pastyear[g.v]]
            )
            * g.ncap_valu[g.r, g.k, g.p, g.Com, g.cur]
            * g.ncap_ocom[g.r, g.v, g.p, g.Com]
            / g.obj_diviii[g.r, g.v, g.p],
        )

    def exec2(self: EqobsalvRpt, capjd: ImplicitParameter | Number) -> None:
        g = self.tc

        # * Calculate the effect of a one unit of investment costs to the objective.
        # * The average undiscounted investment cost equivalent to the reduced cost can be
        # * calculated for each period by dividing the reduced cost by COEF_OBJINV
        g.par_objcap.setRecords(None)
        g.par_objcap[g.ObjIcur[g.r, g.t, g.p, g.cur]] = (
            g.cor_salvi[g.r, g.t, g.p, g.cur]
            / g.obj_divi[g.r, g.t, g.p]
            * Sum(
                g.ObjSumii[g.r, g.t, g.p, g.life, g.KEoh, g.jot],
                capjd
                * Sum(
                    g.Invspred[g.KEoh, g.jot, g.Y, g.k],
                    (
                        1.0
                        - g.salv_inv[g.r, g.t, g.p, g.Y].where[g.ObjSums[g.r, g.t, g.p]]
                    )
                    * g.obj_disc[g.r, g.k, g.cur],
                ),
            )
        )
        g.coef_objinv[g.Rtp[g.r, g.t, g.p]] = sparse(
            Sum(g.Rdcur[g.r, g.cur], g.par_objcap[g.Rtp, g.cur])
        )

        g.ObjSumiv.setRecords(None)
        g.ObjSumivs.setRecords(None)
        g.ObjSumiii.setRecords(None)
        g.obj_divi.setRecords(None)
        g.obj_diviv.setRecords(None)
        g.obj_diviii.setRecords(None)
