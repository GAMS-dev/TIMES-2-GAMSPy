# stages_stc.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * STAGES.stc - Preprocessing for multi-stage stochastics
# *   arg1 - mod or v# for the source code to be used
# *=============================================================================*

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import (
    Card,
    Domain,
    Else,
    ElseIf,
    For,
    If,
    Loop,
    Number,
    Ord,
    Parameter,
    Product,
    Set,
    Smax,
    SpecialValues,
    Sum,
    sparse,
)
from gamspy.math import Max, Round, abs, aggregate, power, project, same_as

from core.base_class import GamsClass
from core.fillsow_stc import FillsowStc, FillsowStcConfig
from core.pp_lvlfc_mod import PpLvlfcMod, PpLvlfcModConfig
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class StagesStc(GamsClass):
    """Translation unit for stages.stc."""

    # Instance attributes
    module_name: str = "stages_stc"
    gams_source: str = "stages.stc"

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
        g = self.tc
        m = g.container

        if self.env.macro == "YES":
            raise NotImplementedError("Stochastic MACRO Not Implemented - aborted.")
        if self.arg1 == "MCA":  # L10: GOTO POST
            pass
        else:
            self.env.set_global(
                "sw_tags",
                r"""SET EQ 'ES' SET VAR 'VAS' SET SWD ',WW' SET SWTD ',T,WW' SET SWS ',W)' SET SOW ',SOW' SET SWT ',SW_T(T,SOW)' SET VART 'SUM(SW_TSW(SOW,T,W),VAS' SET VARV 'SUM(SW_TSW(SOW,V,W),VAS' SET VARM 'SUM(SW_TSW(SOW,MODLYEAR,W),VAS'""",
            )
            if self.env.stages == "YES":
                self.env.set_global(
                    "sw_stvars",
                    r"""SET VARTT 'SUM(SW_TSW(SOW,TT,W),VAS' SET SWSW SW_TSW(SOW,T,WW),""",
                )
            self.env.set_global("swd", ",WW")
            self.env.set_global("swd_GP", (g.ww,))
            self.env.set_global("witspine", False)
            if self.env.stages == "YES":
                self.env.set_global("swx", ",SOW")
                self.env.set_global("swx_GP", (g.Sow,))
                self.env.set_global("swtx", "SW_T(T,SOW)$")
                self.env.set_global("swtx_GP", g.SwT[g.t, g.Sow])
            if self.env.sensis == "YES":
                self.env.set_global("swd", "")
                self.env.set_global("swd_GP", ())

            g.Auxsow = Set(m, name="AUXSOW", domain=[g.allsow], records=["1"])

            self.env.set_global("var_uc", "YES")
            if not self.env.var_uc == "YES":
                raise ValueError("Invalid VAR_UC setting in stochastic mode - abort")
            self.tc.enqueue(self.preprocess_inputs)
            self.tc.enqueue(self.check_parameters)
            self.tc.enqueue(self.construct_spanning_tree)
            if self.env.is_set_local("DEBUG"):
                self.tc.enqueue(self.display_probabilities)
            self.tc.enqueue(self.normalize_probability_distribution)
            if self.env.is_set_local("DEBUG"):
                self.tc.enqueue(self.display_sow_mappings)
            self.tc.enqueue(self.construct_sw_uct)
            self.tc.enqueue(self.preprocess_cumulative_bounds)
            fillsow_batincludes1: list[FillsowStcConfig] = [
                FillsowStcConfig(
                    arg1="COM_PROJ",
                    arg2=(g.r,),
                    arg3=(g.c,),
                    arg4=(g.t,),
                    arg5=False,
                ),
                FillsowStcConfig(
                    arg1="COM_TAX",
                    arg2=(g.r,),
                    arg3=(g.c, g.s, g.comvar, g.cur),
                    arg4=(g.t,),
                    arg5=True,
                    arg6=g.SwT[g.t, g.ww],
                ),
                FillsowStcConfig(
                    arg1="NCAP_COST",
                    arg2=(g.r,),
                    arg3=(g.p,),
                    arg4=(g.t,),
                    arg5=False,
                ),
            ]
            for config in fillsow_batincludes1:
                self.include(FillsowStc(self.tc, self.env, config=config))

            if self.tc.defined("S_FLO_FUNC"):
                self.include(
                    FillsowStc(
                        self.tc,
                        self.env,
                        config=FillsowStcConfig(
                            arg1="FLO_FUNC",
                            arg2=(g.r,),
                            arg3=(g.p, g.cg, g.cg2),
                            arg4=(g.t,),
                            arg5=False,
                        ),
                    )
                )

            if self.tc.defined("S_NCAP_AFS"):
                self.include(
                    FillsowStc(
                        self.tc,
                        self.env,
                        config=FillsowStcConfig(
                            arg1="NCAP_AFS",
                            arg2=(g.r,),
                            arg3=(g.p, g.s),
                            arg4=(g.t,),
                            arg5=False,
                        ),
                    )
                )

            if self.tc.defined("S_COM_FR"):
                self.include(
                    FillsowStc(
                        self.tc,
                        self.env,
                        config=FillsowStcConfig(
                            arg1="COM_FR",
                            arg2=(g.r,),
                            arg3=(g.c, g.s),
                            arg4=(g.t,),
                            arg5=False,
                        ),
                    )
                )

            fillsow_batincludes2: list[FillsowStcConfig] = [
                FillsowStcConfig(
                    arg1="CAP_BND",
                    arg2=(g.r,),
                    arg3=(g.p, g.bd),
                    arg4=(g.t,),
                    arg5=True,
                    arg6=g.SwT[g.t, g.ww],
                ),
                FillsowStcConfig(
                    arg1="COM_CUM",
                    arg2=(g.r, g.comvar, g.allyear),
                    arg3=(g.c, g.bd),
                    arg4=(g.ll,),
                    arg5=True,
                    arg6=g.Superyr[g.t, g.ll],
                    arg7=True,
                ),
                FillsowStcConfig(
                    arg1="FLO_CUM",
                    arg2=(g.r, g.p, g.c, g.allyear),
                    arg3=(g.bd,),
                    arg4=(g.ll,),
                    arg5=True,
                    arg6=g.Superyr[g.t, g.ll],
                    arg7=True,
                ),
                FillsowStcConfig(
                    arg1="UC_RHST",
                    arg2=(g.ucn,),
                    arg3=(g.lim,),
                    arg4=(g.t,),
                    arg5=True,
                    arg6=g.SwT[g.t, g.ww],
                ),
                FillsowStcConfig(
                    arg1="UC_RHSRT",
                    arg2=(g.r, g.ucn),
                    arg3=(g.lim,),
                    arg4=(g.t,),
                    arg5=True,
                    arg6=g.SwT[g.t, g.ww],
                ),
                FillsowStcConfig(
                    arg1="UC_RHSTS",
                    arg2=(g.ucn,),
                    arg3=(g.ts, g.lim),
                    arg4=(g.t,),
                    arg5=True,
                    arg6=g.SwT[g.t, g.ww],
                ),
                FillsowStcConfig(
                    arg1="UC_RHSRTS",
                    arg2=(g.r, g.ucn),
                    arg3=(g.ts, g.lim),
                    arg4=(g.t,),
                    arg5=True,
                    arg6=g.SwT[g.t, g.ww],
                ),
            ]
            for config in fillsow_batincludes2:
                self.include(FillsowStc(self.tc, self.env, config=config))

            if self.tc.defined("S_DAM_COST"):
                self.include(
                    FillsowStc(
                        self.tc,
                        self.env,
                        config=FillsowStcConfig(
                            arg1="DAM_COST",
                            arg2=(g.r,),
                            arg3=(g.Com, g.cur),
                            arg4=(g.t,),
                            arg5=True,
                            arg6=g.SwT[g.t, g.ww],
                            arg7=True,
                        ),
                    )
                )

            fillsow_batincludes3: list[FillsowStcConfig] = [
                FillsowStcConfig(
                    arg1="UC_RHS",
                    arg2=(g.ucn, g.lim),
                    arg3=(),
                    arg4=(),
                    arg5=True,
                    arg6=Number(1),
                    arg7=True,
                ),
                FillsowStcConfig(
                    arg1="UC_RHSR",
                    arg2=(g.r, g.ucn, g.lim),
                    arg3=(),
                    arg4=(),
                    arg5=True,
                    arg6=Number(1),
                    arg7=True,
                ),
            ]
            for config in fillsow_batincludes3:
                self.include(FillsowStc(self.tc, self.env, config=config))

            self.tc.enqueue(self.clear_superyr)
            if self.env.mca == "YES":
                return
        self.post()
        self.tc.enqueue(self.s_com_tax)

        if self.tc.defined("S_FLO_FUNC"):
            g.rtp_ffcs = Parameter(
                m,
                name="RTP_FFCS",
                domain=[g.r, g.allyear, g.p, g.cg, g.cg, *self.env.swd_GP],
            )
            # OPTION CLEAR of a symbol also defines that symbol
            self.tc.register_assignment(self.tc.rtp_ffcs)
            self.tc.enqueue(self.preprocess_flo_func)
            if self.env.sensis != "YES":
                self.tc.enqueue(self.remap_reduced_func_flows)

        self.tc.enqueue(self.didfunc)

        if self.tc.defined("S_NCAP_AFS"):
            self.tc.enqueue(self.process_ncap_afs)

        if self.tc.defined("S_COM_FR"):
            self.tc.enqueue(self.process_com_fr)

    def clear_superyr(self) -> None:
        self.tc.Superyr.setRecords(None)

    def post(self: StagesStc) -> None:
        g = self.tc

        # LABLE POST
        # * Levelize & merge
        self.include(
            PpLvlfcMod(
                self.tc,
                self.env,
                config=PpLvlfcModConfig(
                    arg1=g.s_com_tax,
                    arg2=(g.c,),
                    arg3=g.ComTs,
                    arg4=(g.comvar, g.cur, g.j, g.ww),
                    arg5=(),
                    arg6=g.allts,
                    arg7=(g.t,),
                    arg8=g.Rc[g.r, g.c].where[Ord(g.j) == 1],
                ),
            )
        )

    def didfunc(self: StagesStc) -> None:
        g = self.tc

        # * Pre-process uncertain NCAP_COST
        project(source=g.s_ncap_cost, target=g.Rvp)
        g.obj_sic[g.Rvp[g.r, g.t, g.p], g.Sow].where[g.SwT[g.t, g.Sow]] = (
            Product(
                g.SwMap[g.t, g.Sow, g.j, g.ww].where[
                    g.s_ncap_cost[g.r, g.t, g.p, g.j, g.ww]
                ],
                g.s_ncap_cost[g.r, g.t, g.p, g.j, g.ww],
            )
            - 1.0
        )
        g.Rvp.setRecords(None)
        g.Trackp.setRecords(None)
        g.s_ncap_cost.setRecords(None)

    def preprocess_inputs(self: StagesStc) -> None:
        g = self.tc

        aggregate(source=g.UcTSucc, target=g.suc_l)
        g.suc_l[g.UcOn].where[g.suc_l[g.UcOn]] = ~(g.UcDyndir[g.UcOn, "RHS"])
        # *$SETLOCAL DEBUG YES
        # *-----------------------------------------------------------------------------
        # * Pre-preprocessing of inputs to internal mappings
        g.sw_subs["1", g.ww].where[(Ord(g.ww) > 1.0)] = 0.0
        if ((g.sw_subs["1", "1"] == 0.0) * 1).toValue():
            if ((Card(g.sw_subs) + Card(g.sw_sprob) == 0.0) * 1).toValue():
                g.sw_subs["1", "1"] = Max(
                    1.0, Smax(g.ww.where[g.sw_prob[g.ww]], Ord(g.ww))
                )
            else:
                g.sw_subs["1", "1"] = Max(
                    1.0,
                    Smax(
                        g.ww.where[(g.sw_sprob["2", g.ww] + g.sw_subs["2", g.ww])],
                        Ord(g.ww),
                    ),
                )
        # * Copy number of childs from first parent to others when missing
        g.last_val[...] = Smax(Domain(g.j, g.ww).where[g.sw_subs[g.j, g.ww]], Ord(g.j))
        with Loop(g.jj[g.j - 1].where[(Ord(g.j) <= g.last_val)]):
            g.f[...] = Max(1.0, g.sw_subs[g.j, "1"])
            g.z[...] = Sum(g.ww.where[g.sw_subs[g.jj, g.ww]], g.sw_subs[g.jj, g.ww])
            with Loop(g.ww.where[(Ord(g.ww) <= g.z)]):  # noqa: SIM117
                with If(~(g.sw_subs[g.j, g.ww])):
                    g.SwCopy[g.j, g.ww].where[(Ord(g.ww) > 1.0)] = True
                    g.sw_subs[g.j, g.ww] = g.f
        # * Construch SW_CHILD
        with Loop(Domain(g.j, g.allsow).where[g.sw_subs[g.j, g.allsow]]):
            with If(Ord(g.allsow) == 1.0):
                g.f[...] = 0.0
            g.z[...] = g.sw_subs[g.j, g.allsow] + g.f
            g.SwChild[g.j, g.allsow, g.ww].where[
                ((Ord(g.ww) <= g.z) * (Ord(g.ww) > g.f))
            ] = True
            g.f[...] = g.z
        # * Construct sow:
        with Loop(g.SwChild[g.j, g.allsow, g.ww]):
            g.Sow[g.ww] = True

    def check_parameters(self: StagesStc) -> None:
        g = self.tc

        # *-----------------------------------------------------------------------------
        g.sw_phase[...] = 0.0
        # * Make sure OBJZ will not be generated
        g.UcTsSum[g.r, "OBJZ", g.s] = False
        g.UcTsEach[g.r, "OBJZ", g.s] = False
        if (
            (Sum(Domain(g.ucn, g.Sow).where[g.s_ucobj[g.ucn, g.Sow]], 1.0)) * 1
        ).toValue():
            g.sw_start["1"] = 9999.0
            g.sw_lambda[...] = 0.0
            g.sw_phase[...] = -9.0
            # * Make sure OBJ1 will not be generated
            g.UcTsSum[g.r, "OBJ1", g.s] = False
            g.UcTsEach[g.r, "OBJ1", g.s] = False
            g.UcTSum[g.r, "OBJ1", g.t] = False
            # * Complete checking for uncertain parameters
            g.cnt[...] = g.sw_parm
            g.cnt[...].where[(~(g.cnt))] = Sum(
                Domain(g.ucn, g.bd, g.j, g.w).where[g.s_uc_rhs[g.ucn, g.bd, g.j, g.w]],
                1.0,
            )
            g.cnt[...].where[(~(g.cnt))] = Sum(
                Domain(g.r, g.ucn, g.bd, g.j, g.w).where[
                    g.s_uc_rhsr[g.r, g.ucn, g.bd, g.j, g.w]
                ],
                1.0,
            )
            g.cnt[...].where[(~(g.cnt))] = Sum(
                Domain(g.ucn, g.t, g.bd, g.j, g.w).where[
                    g.s_uc_rhst[g.ucn, g.t, g.bd, g.j, g.w]
                ],
                1.0,
            )
            g.cnt[...].where[(~(g.cnt))] = Sum(
                Domain(g.r, g.ucn, g.t, g.bd, g.j, g.w).where[
                    g.s_uc_rhsrt[g.r, g.ucn, g.t, g.bd, g.j, g.w]
                ],
                1.0,
            )
            g.cnt[...].where[(~(g.cnt))] = Sum(
                Domain(g.ucn, g.t, g.s, g.bd, g.j, g.w).where[
                    g.s_uc_rhsts[g.ucn, g.t, g.s, g.bd, g.j, g.w]
                ],
                1.0,
            )
            g.cnt[...].where[(~(g.cnt))] = Sum(
                Domain(g.r, g.ucn, g.t, g.s, g.bd, g.j, g.w).where[
                    g.s_uc_rhsrts[g.r, g.ucn, g.t, g.s, g.bd, g.j, g.w]
                ],
                1.0,
            )
            # * Reset UCOBJ(OBJ1) flags to either 1 or 2:
            g.first_val[...] = g.s_ucobj["OBJ1", "1"]
            g.s_ucobj["OBJ1", g.Sow] = (
                1.0 + Number(1.0).where[(g.s_ucobj["OBJ1", g.Sow] >= 0.0)]
            )
            # * Copy UCOBJ from previous if missing and uncertain parameters defined
            with Loop(Domain(g.Sow[g.ww], g.w[g.ww - 1])):  # noqa: SIM117
                with If(Sum(g.ucn.where[g.s_ucobj[g.ucn, g.Sow]], 1.0) == 1.0):
                    g.s_ucobj[g.ucn, g.Sow] = sparse(g.s_ucobj[g.ucn, g.w])
                    g.s_ucobj["OBJ1", g.Sow] = 4.0 + Number(2.0).where[g.cnt]
            # * Check setups with single terminal SOW:
            # IF(FIRST_VAL, ...) also holds for EPS, which toValue() reads as -0.0
            first_val = g.first_val.toValue()
            if first_val or SpecialValues.isEps(first_val):
                if self.env.stages == "YES":
                    if (((g.first_val == 0.0).where[(~(g.sw_parm))]) * 1).toValue():
                        g.sw_parm[...] = 1.0
                    else:
                        g.s_ucobj["OBJ1", g.Sow] = g.s_ucobj["OBJ1", g.Sow] - abs(
                            g.s_ucobj["OBJ1", g.Sow] - 4.0
                        )
                        g.sw_parm[...] = -1.0
            else:
                g.sw_parm[...] = 0.0
            g.s_ucobj["OBJ1", g.Sow[g.ww]].where[(Ord(g.ww) == Card(g.Sow))] = Max(
                0.0, g.s_ucobj["OBJ1", g.ww]
            )
        elif (
            (Sum(Domain(g.j, g.Sow).where[g.s_uc_rhs["OBJ1", "FX", g.j, g.Sow]], 1.0))
            * 1
        ).toValue():
            # * Check MinMax Regret option
            g.UcTSum[g.r, "OBJ1", g.t] = False
            g.sw_lambda[...] = -1.0
        if self.env.stages != "YES":
            g.sw_start["1"] = 9999.0
            g.sw_lambda[...] = 0.0
            g.sw_parm[...] = 0.0

    def construct_spanning_tree(self: StagesStc) -> None:
        g = self.tc

        with For(g.z, g.last_val - 1.0, 0.0, direction="downto"):  # noqa: SIM117
            with Loop(Domain(g.j, g.jj[g.j + 1]).where[same_as(g.j - g.z, "1")]):
                with If(g.z == g.last_val - 1.0):
                    g.SwTree[g.j, g.allsow, g.Sow].where[
                        g.SwChild[g.j, g.allsow, g.Sow]
                    ] = True
                with Else():  # noqa: SIM117
                    with Loop(g.SwChild[g.j, g.allsow, g.ww]):
                        g.SwTree[g.j, g.allsow, g.Sow].where[
                            g.SwTree[g.jj, g.ww, g.Sow]
                        ] = True
        # * Adjust SW_START to period years
        g.my_fyear[...] = g.sw_start["1"]
        g.z[...] = 0.0
        g.sw_start["1"] = 0.0
        g.sw_start[g.j].where[(Ord(g.j) > g.last_val + 1.0)] = 0.0
        with Loop(g.Miyr1[g.tt]):
            g.f[...] = -1.0
            with Loop(g.j.where[(Ord(g.j) <= g.last_val + 1.0)]):
                g.my_f[...] = g.sw_start[g.j]
                with If(~(g.my_f)):
                    g.f[...] = g.f + 1.0
                    g.z[...] = Max(g.z + 1.0, g.yearval[g.tt + g.f])
                    g.sw_start[g.j] = g.z
                with ElseIf(g.my_f > g.z):
                    g.z[...] = g.my_f
                    g.f[...] = Max(
                        1.0, g.f, Sum(g.t.where[(g.yearval[g.t] < g.my_f)], 1.0)
                    )
                    g.sw_start[g.j] = Max(g.yearval[g.tt + (g.f - 1.0)] + 1.0, g.z)
                with Else():
                    g.sw_start[g.j] = g.sw_start[g.j - 1]
        # * Construct mapping of valid data stages for each T
        with Loop(g.j.where[g.sw_start[g.j]]):
            g.SwTstg[g.t, g.j].where[(g.sw_start[g.j] <= g.yearval[g.t])] = True
        # * Reset SW_START if first year is large
        if ((g.my_fyear >= g.sw_start["2"]) * 1).toValue():
            g.sw_start[g.j].where[
                ((g.sw_start[g.j] <= g.my_fyear).where[g.sw_start[g.j]])
            ] = g.miyr_v1
        # * Construct SW_STAGE for internal SOWs
        g.sw_desc[g.j, g.ww] = Sum(g.SwTree[g.j, g.ww, g.Sow], 1.0)
        with Loop(g.ww.where[same_as(g.ww, "1")]):
            g.f[...] = 0.0
            with Loop(Domain(g.j, g.Sow).where[g.sw_subs[g.j, g.Sow]]):
                with If(Ord(g.j) != g.f):
                    g.z[...] = 0.0
                    g.f[...] = Ord(g.j)
                g.SwStage[g.j, g.ww + g.z] = True
                g.z[...] = g.z + g.sw_desc[g.j, g.Sow]
        # * Copy probabilities when missing
        with Loop(Domain(g.jj[g.j - 1], g.allsow).where[g.sw_subs[g.jj, g.allsow]]):
            g.z[...] = 0.0
            g.my_f[...] = 0.0
            with If(Ord(g.allsow) == 1.0):
                g.f[...] = 0.0
            with Else():
                g.f[...] = g.f + g.cnt
            g.cnt[...] = g.sw_subs[g.jj, g.allsow]
            with Loop(g.SwChild[g.jj, g.allsow, g.ww].where[g.sw_sprob[g.j, g.ww]]):
                g.z[...] = g.z + g.sw_sprob[g.j, g.ww]
                g.my_f[...] = g.my_f + 1.0
            with If(g.SwCopy[g.jj, g.allsow].where[(~(g.my_f))]):
                g.sw_sprob[g.j, g.ww].where[g.SwChild[g.jj, g.allsow, g.ww]] = (
                    g.sw_sprob[g.j, g.ww - g.f]
                )
            with Else():
                g.sw_sprob[g.j, g.ww].where[
                    ((~(g.sw_sprob[g.j, g.ww])) * g.SwChild[g.jj, g.allsow, g.ww])
                ] = Max(0.0, 1.0 - g.z) / (g.cnt - g.my_f)
        # * Set map for copying attributes
        with Loop(g.SwCopy[g.jj[g.j - 1], g.w]):
            g.f[...] = 0.0
            with Loop(g.SwChild[g.jj, g.w, g.ww]):
                with If(g.f == 0.0):
                    g.f[...] = Ord(g.ww) - 1.0
                g.SwCpmap[g.j, g.ww, g.ww - g.f] = True
        # * Normalize probabilities under each parent
        g.sw_sprob["1", "1"] = 1.0
        with Loop(Domain(g.j, g.ww).where[g.sw_subs[g.j, g.ww]]):
            g.z[...] = Sum(
                g.Sow.where[g.SwChild[g.j, g.ww, g.Sow]], g.sw_sprob[g.j + 1, g.Sow]
            )
            with If(g.z != 1.0):
                g.sw_sprob[g.j + 1, g.Sow].where[g.SwChild[g.j, g.ww, g.Sow]] = (
                    g.sw_sprob[g.j + 1, g.Sow] / g.z
                )
        # * Add final stage to SW_TREE
        with Loop(same_as(g.j - g.last_val, "1")):
            g.SwTree[g.j, g.Sow, g.Sow] = True
        project(source=g.SwTree, target=g.SwRev)
        # * Calculate final stage probabilities
        g.sw_prob[g.Sow].where[(~(g.sw_prob[g.Sow]))] = Product(
            g.SwTree[g.jj, g.allsow, g.Sow], g.sw_sprob[g.jj, g.allsow]
        )

    def display_probabilities(self: StagesStc) -> None:
        g = self.tc
        print(g.sw_prob.records)
        print(g.sw_sprob.records)

    def normalize_probability_distribution(self: StagesStc) -> None:
        g = self.tc

        g.sw_prob[g.allsow].where[(g.sw_prob[g.allsow] <= 0.0)] = 0.0
        g.z[...] = Sum(g.allsow, g.sw_prob[g.allsow])
        if ((g.z == 0.0) * 1).toValue():
            g.z[...] = 1.0
            g.sw_prob["1"] = g.z
        g.sw_prob[g.Sow] = g.sw_prob[g.Sow] / g.z
        # * Set all SOWs into the last stage and Cumulate SOW from each stage to next:
        with Loop(g.j.where[same_as(g.j, "1")]):
            g.SwStage[g.j + g.last_val, g.Sow] = True
        with Loop(g.j.where[(Ord(g.j) <= g.last_val)]):
            g.SwStage[g.j + 1, g.Sow].where[g.SwStage[g.j, g.Sow]] = True
        # * Convert stages to periods
        with Loop(g.SwStage[g.j, g.Sow]):
            g.SwT[g.t, g.Sow].where[(g.sw_start[g.j] <= g.yearval[g.t])] = True
        # * Map SOWs to unique SOW at each period:
        with Loop(g.t):
            g.f[...] = 0.0
            with Loop(g.SwT[g.t, g.ww]):
                g.z[...] = Ord(g.ww)
                g.SwTsw[g.Sow[g.allsow], g.t, g.ww + (g.f - g.z)].where[
                    ((Ord(g.allsow) >= g.f) * (Ord(g.allsow) < g.z))
                ] = True
                g.f[...] = g.z
            g.SwTsw[g.Sow[g.allsow], g.t, g.ww].where[
                ((Ord(g.ww) == g.f) * (Ord(g.allsow) >= g.f))
            ] = True
        # * Calculate aggregate probablilities; remove from maps all SOWs with zero PROB
        g.sw_tprob[g.t, g.w] = Sum(g.SwTsw[g.Sow, g.t, g.w], g.sw_prob[g.Sow])
        g.SwT[g.t, g.allsow].where[(g.sw_tprob[g.t, g.allsow] == 0.0)] = False
        g.SwTsw[g.Sow, g.t, g.ww].where[(~(g.SwT[g.t, g.ww]))] = False
        # * Construct mapping between internal (T,SOW) and original (J,SOW)
        g.SwMap[g.SwT[g.t, g.ww], g.j, g.Sow].where[
            (g.SwTstg[g.t, g.j] * g.SwTree[g.j, g.Sow, g.ww])
        ] = True

    def display_sow_mappings(self: StagesStc) -> None:
        g = self.tc
        print(g.sw_start.records)
        print(g.sw_subs.records)
        print(g.SwChild.records)
        print(g.SwTree.records)
        print(g.SwMap.records)
        print(g.SwStage.records)
        print(g.SwT.records)
        print(g.SwTsw.records)
        print(g.sw_tprob.records)
        print(g.SwTstg.records)

    def construct_sw_uct(self: StagesStc) -> None:
        g = self.tc

        # * Construct SW_UCT (needed to control dynamic stochastic UC-constraints)
        with Loop(g.r):
            g.SwUct[g.ucn, g.SwT[g.t, g.Sow]].where[
                (g.UcTSucc[g.r, g.ucn, g.t].where[g.UcDyndir[g.r, g.ucn, "RHS"]])
            ] = True
            with Loop(g.SwT[g.t + 1, g.Sow]):
                g.SwUct[g.ucn, g.t, g.Sow].where[
                    (g.UcTSucc[g.r, g.ucn, g.t] * (~(g.UcDyndir[g.r, g.ucn, "RHS"])))
                ] = True

    def preprocess_cumulative_bounds(self: StagesStc) -> None:
        g = self.tc

        # * Pre-Process cumulative bounds
        g.s_flo_cum[
            g.r,
            g.p,
            g.c,
            g.bohyear + g.beoh[g.bohyear],
            g.eohyear + g.beoh[g.eohyear],
            g.bd,
            g.j,
            g.Sow,
        ] = sparse(g.s_flo_cum[g.r, g.p, g.c, g.bohyear, g.eohyear, g.bd, g.j, g.Sow])
        g.s_flo_cum[g.r, g.p, g.c, g.bohyear, g.eohyear, g.bd, g.j, g.Sow].where[
            (~(g.ll[g.bohyear] * g.ll[g.eohyear]))
        ] = 0.0
        g.RpcCumflo[g.Rp[g.r, g.p], g.c, g.allyear, g.ll] = sparse(
            Sum(
                Domain(g.bd, g.j, g.Sow).where[
                    g.s_flo_cum[g.r, g.p, g.c, g.allyear, g.ll, g.bd, g.j, g.Sow]
                ],
                True,
            )
        )
        # *-----------------------------------------------------------------------------
        # * Construct SUPERYR (needed in cumulative constraints)
        g.Superyr[g.Periodyr[g.t, g.ll]] = True
        with Loop(g.Miyr1[g.t]):
            g.Superyr[g.t.lag(1, "circular"), g.ll].where[
                (g.yearval[g.ll] > g.miyr_vl)
            ] = True

    def s_com_tax(self: StagesStc) -> None:
        g = self.tc

        g.s_com_tax[g.Rtc[g.r, g.t, g.c], g.s, g.comvar, g.cur, "1", g.w].where[
            (~(g.SwT[g.t, g.w]))
        ] = sparse(
            Sum(
                g.SwTsw[g.w, g.t, g.ww],
                g.s_com_tax[g.Rtc, g.s, g.comvar, g.cur, "1", g.ww],
            )
        )

    def preprocess_flo_func(self: StagesStc) -> None:
        g = self.tc

        g.rtp_ffcs.setRecords(None)
        g.RpFfsgg[g.r, g.p, g.Actcg[g.cg], g.cg] = False
        g.RpFfsggm[g.RpPg[g.Rp, g.cg1], g.cg, g.Actcg, g.cg].where[
            g.RpFfsgg[g.Rp, g.Actcg, g.cg]
        ] = True
        g.RpFfsggm[g.RpFfsgg[g.Rp, g.cg, g.cg2], g.cg, g.cg2].where[
            (~(g.Actcg[g.cg]))
        ] = True
        project(source=g.RpFfsggm, target=g.RpFfsgg, direction="left")
        project(source=g.RpFfsgg, target=g.Trackp)

    def remap_reduced_func_flows(self: StagesStc) -> None:
        g = self.tc

        g.Uncd7.setRecords(None)
        g.Uncd7[
            g.r, g.tt, g.t.lag(Ord(g.t), type="circular"), g.p, g.Sow, "", ""
        ].where[g.Trackp[g.r, g.p]] = sparse(
            g.RtpVintyr[g.r, g.tt, g.t, g.p].where[g.SwT[g.t, g.Sow]]
        )
        with Loop(g.Uncd7[g.r, g.t, g.tt, g.p, g.Sow, "", ""]):
            g.Rtpw[g.r, g.t, g.p, g.Sow] = True

        g.rtp_ffcs[g.r, g.t, g.p, g.cg, g.comgrp, g.Sow].where[
            (g.Rtpw[g.r, g.t, g.p, g.Sow] * g.RpFfsgg[g.r, g.p, g.cg, g.comgrp])
        ] = Sum(
            [
                g.RpFfsggm[g.r, g.p, g.cg, g.comgrp, g.cg1, g.cg2],
                g.SwTsw[g.Sow, g.t, g.w],
            ],
            Product(
                g.SwMap[g.t, g.w, g.j, g.ww].where[
                    g.s_flo_func[g.r, g.t, g.p, g.cg1, g.cg2, g.j, g.ww]
                ],
                g.s_flo_func[g.r, g.t, g.p, g.cg1, g.cg2, g.j, g.ww],
            )
            - 1.0,
        )
        # * Remap reduced FUNC flows
        with Loop(
            g.RpcgPtran[g.Rp, g.c, g.Com, g.cg, g.cg2].where[
                g.RpFfsgg[g.Rp, g.cg, g.cg2]
            ]
        ):
            with If(g.RpcFfunc[g.Rp, g.c]):
                g.RpDcgg[g.Rp, g.c, g.cg, g.cg2, "UP"] = True
            with Else():
                g.RpDcgg[g.Rp, g.Com, g.cg, g.cg2, "LO"] = True
        g.RpDcgg[g.RpcFfunc[g.Rp, g.Com], g.cg, g.c, "UP"].where[
            (g.Rpg1ace[g.Rp, g.cg, g.Com].where[g.RpcAct[g.Rp, g.c]])
        ] = sparse(g.RpFfsgg[g.Rp, g.cg, g.c])
        g.rtp_ffcs[g.Rtp[g.r, g.t, g.p], g.Actcg, g.c, g.w].where[
            g.RpcFfunc[g.r, g.p, g.c]
        ] = sparse(
            Sum(
                g.RpDcgg[g.r, g.p, g.c, g.cg, g.cg2, g.lA],
                (
                    power(g.rtp_ffcs[g.Rtp, g.cg, g.cg2, g.w] + 1.0, g.bdsig[g.lA])
                    - 1.0
                ).where[(g.rtp_ffcs[g.Rtp, g.cg, g.cg2, g.w] + 1.0)],
            )
        )
        with Loop(g.RpDcgg[g.r, g.p, g.c, g.cg, g.cg2, g.lA]):
            g.rtp_ffcs[g.r, g.t, g.p, g.cg, g.cg2, g.w] = 0.0
        g.s_flo_func.setRecords(None)
        g.Rtpw.setRecords(None)
        g.RpDcgg.setRecords(None)
        g.RpFfsgg.setRecords(None)
        g.RpFfsggm.setRecords(None)

    def process_ncap_afs(self: StagesStc) -> None:
        g = self.tc

        with Loop(g.j):
            g.rtp_safs[g.r, g.t, g.p, g.s, g.w] = sparse(
                Sum(
                    g.SwMap[g.t, g.w, g.j, g.ww],
                    g.s_ncap_afs[g.r, g.t, g.p, g.s, g.j, g.ww],
                )
            )
        g.s_ncap_afs.setRecords(None)
        with Loop(g.Bdupx[g.bd]):
            g.s_ncap_afs[g.r, g.t, g.p, g.s, "1", g.w].where[
                (
                    (g.ncap_af[g.r, g.t, g.p, g.s, g.bd] > 0.0).where[
                        g.rtp_safs[g.r, g.t, g.p, g.s, g.w]
                    ]
                )
            ] = (
                g.rtp_safs[g.r, g.t, g.p, g.s, g.w]
                / g.ncap_af[g.r, g.t, g.p, g.s, g.bd]
            )
            g.s_ncap_afs[g.r, g.t, g.p, g.s, "1", g.w].where[
                (
                    (g.ncap_afs[g.r, g.t, g.p, g.s, g.bd] > 0.0).where[
                        g.rtp_safs[g.r, g.t, g.p, g.s, g.w]
                    ]
                )
            ] = (
                g.rtp_safs[g.r, g.t, g.p, g.s, g.w]
                / g.ncap_afs[g.r, g.t, g.p, g.s, g.bd]
            )
            g.s_ncap_afs[g.r, g.t, g.p, g.Annual[g.s], "1", g.w].where[
                (
                    (g.ncap_afa[g.r, g.t, g.p, g.bd] > 0.0).where[
                        g.rtp_safs[g.r, g.t, g.p, g.s, g.w]
                    ]
                )
            ] = g.rtp_safs[g.r, g.t, g.p, g.s, g.w] / g.ncap_afa[g.r, g.t, g.p, g.bd]
        g.rtp_safs.setRecords(None)
        g.rtp_safs[g.r, g.t, g.p, g.s, g.w].where[
            g.s_ncap_afs[g.r, g.t, g.p, g.s, "1", g.w]
        ] = Round(g.s_ncap_afs[g.r, g.t, g.p, g.s, "1", g.w] - 1.0, 8)
        g.s_ncap_afs.setRecords(None)

    def process_com_fr(self: StagesStc) -> None:
        g = self.tc

        g.T0[g.t] = True
        g.T0["0"] = True
        g.SwT2w[g.SwTsw[g.Sow, g.t, g.ww], g.t] = True
        g.SwT2w[g.SwTsw[g.Sow, g.t, g.ww], "0"].where[g.SwTstg[g.t, "2"]] = True
        with Loop(g.j):
            g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.s] = sparse(
                Sum(
                    g.SwMap[g.t, g.w, g.j, g.ww],
                    g.s_com_fr[g.r, g.t, g.c, g.s, g.j, g.ww],
                )
            )
        g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.s].where[
            g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.s]
        ] = g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.s] - 1.0
        g.s_com_fr.setRecords(None)
        # * Fill down the multipliers
        g.Rtcsw[g.r, g.t, g.c, g.s + g.stoa[g.s], g.w].where[
            g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.s]
        ] = True
        g.Rtcsw[g.r, g.t, g.c, g.s, g.w].where[
            (
                (g.com_fr[g.r, g.t, g.c, g.s] > 0.0).where[
                    g.Rtcsw[g.r, g.t, g.c, "ANNUAL", g.w]
                ]
            )
        ] = True
        g.rtcs_sfr[g.Rtcsw[g.r, g.t, g.c, g.s, g.w], g.s].where[
            ((~(g.rtcs_sfr[g.Rtcsw, g.s])).where[g.TsGroup[g.r, "WEEKLY", g.s]])
        ] = Sum(g.RsBelow1[g.r, g.ts, g.s], g.rtcs_sfr[g.r, g.t, g.c, g.ts, g.w, g.ts])
        g.rtcs_sfr[g.Rtcsw[g.r, g.t, g.c, g.s, g.w], g.s].where[
            ((~(g.rtcs_sfr[g.Rtcsw, g.s])).where[g.TsGroup[g.r, "DAYNITE", g.s]])
        ] = Sum(g.RsBelow1[g.r, g.ts, g.s], g.rtcs_sfr[g.r, g.t, g.c, g.ts, g.w, g.ts])
        # * Sum up COM_FR for all commodities that have it defined
        with For(g.z, 3.0, 1.0, direction="downto"):  # noqa: SIM117
            with Loop(g.tslvl.where[(Ord(g.tslvl) == g.z)]):
                g.rtcs_sfr[g.Rtcsw[g.r, g.t, g.c, g.s, g.w], g.s].where[
                    g.TsGroup[g.r, g.tslvl, g.s]
                ] = (
                    Sum(
                        g.RsBelow1[g.r, g.s, g.ts],
                        (1.0 + g.rtcs_sfr[g.r, g.t, g.c, g.ts, g.w, g.ts])
                        * g.com_fr[g.r, g.t, g.c, g.ts],
                    )
                    / g.com_fr[g.r, g.t, g.c, g.s]
                    - 1.0
                )
        g.s_com_fr[g.r, g.t, g.c, g.s, "1", g.w].where[
            g.Rtcsw[g.r, g.t, g.c, g.s, g.w]
        ] = (1.0 + g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.s]) / (
            1.0 + g.rtcs_sfr[g.r, g.t, g.c, "ANNUAL", g.w, "ANNUAL"]
        ) - 1.0
        g.rtcs_sfr.setRecords(None)
        g.rtcs_sfr[g.Rtcsw[g.r, g.t, g.c, g.s, g.w], g.ts].where[
            g.RsBelow[g.r, g.ts, g.s]
        ] = (1.0 + macro.rtcs_fr.rtcs_frmx_GP(g.r, g.t, g.c, g.s, g.ts)) * (
            (
                (1.0 + g.s_com_fr[g.r, g.t, g.c, g.s, "1", g.w])
                / Max(1e-09, 1.0 + g.s_com_fr[g.r, g.t, g.c, g.ts, "1", g.w])
            )
            - 1.0
        )
        g.rtcs_sfr[g.Rtcsw[g.r, g.t, g.c, g.s, g.w], g.ts].where[
            (abs(g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.ts]) < 1e-09)
        ] = 0.0
        g.rtcs_sfr[g.r, g.ll.lag(Ord(g.ll), "circular"), g.c, g.s, g.w, g.ts].where[
            g.SwTstg[g.ll, "2"]
        ] = sparse(g.rtcs_sfr[g.r, g.ll, g.c, g.s, g.w, g.ts])
        g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.ts].where[
            (g.SwTstg[g.t, "2"].where[g.rtcs_sfr[g.r, "0", g.c, g.s, g.w, g.ts]])
        ] = (
            g.rtcs_sfr[g.r, g.t, g.c, g.s, g.w, g.ts]
            - g.rtcs_sfr[g.r, "0", g.c, g.s, g.w, g.ts]
        )
        aggregate(source=g.rtcs_sfr, target=g.rcs_ssfr, direction="left")
        g.Rtcsw.setRecords(None)
        g.rtcs_sfr.setRecords(None)
