# solputta_ans.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2025 IEA-ETSAP.  Licensed under GPLv3 (see file NOTICE-GPLv3.txt).
# *---------------------------------------------------------------------
# * SOLPUTTA.ANS
# *
# * Output routine for ANSWER
# *    - creating table for TIMES Analyst within ANSWER
# *    - seperate calls for primal/dual values
# *---------------------------------------------------------------------
# * placeholder for stochastic scenario
# * SET SOW / EMPTY /;

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from gamspy import Domain, Loop, Number, Ord, Parameter, Set, Smin, Sum, sparse
from gamspy.math import Max, abs, project

from core.base_class import GamsClass
from core.solsubta_ans import SolsubtaAns, SolsubtaAnsConfig
from core.utils import extract_var_domain, wrap_in_sum

if TYPE_CHECKING:
    from gamspy import Alias, UniverseAlias
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class SolputtaAnsConfig:
    # %1 - prefix for the SOW-specific parameter names, e.g. "S"
    arg1: Literal["", "S"] = ""
    # %2 - leading index of the %1-prefixed declarations, e.g. (WW,)
    arg2: tuple[Alias | Set, ...] = ()
    # %3 - leading index of the %1-prefixed references, e.g. (SOW,)
    arg3: tuple[Alias | Set, ...] = ()


class SolputtaAns(GamsClass):
    """Translation unit for solputta.ans."""

    # Instance attributes
    module_name: str = "solputta_ans"
    gams_source: str = "solputta.ans"

    def __init__(
        self, tc: TimesModelClass, env: CompileEnvironment, config: SolputtaAnsConfig
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        g = self.tc
        m = g.container
        cc = self.config
        r, t, tt, p, c, s, v, allyear = g.r, g.t, g.tt, g.p, g.c, g.s, g.v, g.allyear
        ts, ucn, item, ll, year, Annual = g.ts, g.ucn, g.item, g.ll, g.year, g.Annual
        # TT(T--ORD(T)) is the last T: assigned to it, a row of the control set
        # is put only once, with the values of all T
        tt_once = tt[t.lag(Ord(t), "circular")]

        if self.env.scum == "1":
            self.tc.enqueue(self.exec1)

        # *---------------------------------------------------------------------
        arg1, arg2, arg3 = cc.arg1, cc.arg2, cc.arg3
        if self.env.solveda != "1" and self.env.stages.upper() != "YES":
            # with only three args $SHIFT SHIFT SHIFT removes all
            arg1, arg2, arg3 = "", (), ()

        # $SETLOCAL ITEM2 ',ITEM'
        item2: tuple[UniverseAlias] | tuple[()] = (item,)
        if arg1 == "S":
            item2 = ()

        # *---------------------------------------------------------------------
        # * reconstruct variable levels and marginals for those eliminated by the REDUCE option

        # * Scenario name for run coming from $SET RUN_NAME in *.DD or .RUN file
        self.tc.enqueue(self.exec2, run_name=self.env.run_name, title=self.env.title)

        g.Putit = Set(m, name="PUTIT", domain=[*arg2, r, t, p])
        g.Puti1 = Set(m, name="PUTI1", domain=[*arg2, r, allyear, t, p])
        g.Puti2 = Set(m, name="PUTI2", domain=[*arg2, r, allyear, t, p, ts])
        g.Puti3 = Set(m, name="PUTI3", domain=[*arg2, r, allyear, t, p, c, s])
        g.Puti4 = Set(m, name="PUTI4", domain=[*arg2, r, t, c, ts])
        g.Puti5 = Set(m, name="PUTI5", domain=[*arg2, r, t, p, ts])
        g.Puti6 = Set(m, name="PUTI6", domain=[*arg2, r, t, p, c, s])
        g.Puti7 = Set(m, name="PUTI7", domain=[*arg2, r, t, p, c])
        g.Ucitem3 = Set(m, name="UCITEM3", domain=[*arg2, ucn, item, item, item])
        g.Cumitem4 = Set(m, name="CUMITEM4", domain=[*arg2, r, item, item, item, item])
        # * --- Retirement results ---
        g.set_parameter(
            name=f"{arg1}PAR_RET",
            parameter=Parameter(
                m, name=f"{arg1}PAR_RET", domain=[*arg2, r, allyear, t, p]
            ),
        )
        # * --- CumCom results ---
        g.set_parameter(
            name=f"{arg1}PAR_CUMCOML",
            parameter=Parameter(
                m,
                name=f"{arg1}PAR_CUMCOML",
                domain=[*arg2, r, c, g.comvar, allyear, allyear],
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CUMCOMM",
            parameter=Parameter(
                m,
                name=f"{arg1}PAR_CUMCOMM",
                domain=[*arg2, r, c, g.comvar, allyear, allyear],
            ),
        )

        # *---------------------------------------------------------------------
        # * Output of VAR_NCAP, units of capacity
        # *---------------------------------------------------------------------
        # *                                              ATTR       R     P     COM     V        TS    P/D
        batincludes = [
            SolsubtaAnsConfig(
                control_set=g.Putit,
                qualifier=g.Rtp[r, t, p],
                attribute="VAR_NCAP",
                region=r,
                process=p,
                commodity=" ",
                vintage="  ",
                timeslice="  ",
                suffix=".L",
                result=g.get_parameter(f"{arg1}PAR_NCAPL")[*arg3, r, t, p],
                loop=(*arg3, r, tt, p),
                assigned=(*arg3, r, tt_once, p),
            ),
            SolsubtaAnsConfig(
                control_set=g.Putit,
                qualifier=g.Rtp[r, t, p],
                attribute="VAR_NCAP",
                region=r,
                process=p,
                commodity=" ",
                vintage="  ",
                timeslice="  ",
                suffix=".M",
                result=g.get_parameter(f"{arg1}PAR_NCAPM")[*arg3, r, t, p],
                loop=(*arg3, r, tt, p),
                assigned=(*arg3, r, tt_once, p),
            ),
        ]
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # *---------------------------------------------------------------------
        # * Output of VAR_ACT, units of activity
        # *---------------------------------------------------------------------
        # * split out non/vintage processes
        g.aparrtp = Parameter(m, name="APARRTP", domain=[*arg2, r, t, p])
        g.nv_actl = Parameter(m, name="NV_ACTL", domain=[*arg2, r, t, p, s])
        g.nv_actm = Parameter(m, name="NV_ACTM", domain=[*arg2, r, t, p, s])

        self.tc.enqueue(self.exec3, arg1=arg1, arg3=arg3)

        batincludes = [
            # * ALL-vintage
            SolsubtaAnsConfig(
                control_set=g.Puti5,
                qualifier=g.RtpVara[r, t, p] * g.PrcTs[r, p, s],
                attribute="VAR_ACT",
                region=r,
                process=p,
                commodity=" ",
                vintage=" ",
                timeslice=s,
                suffix=".L",
                result=g.nv_actl[*arg3, r, t, p, s],
                loop=(*arg3, r, tt, p, s),
                assigned=(*arg3, r, tt_once, p, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti5,
                qualifier=g.RtpVara[r, t, p] * g.PrcTs[r, p, s],
                attribute="VAR_ACT",
                region=r,
                process=p,
                commodity=" ",
                vintage=" ",
                timeslice=s,
                suffix=".M",
                result=g.nv_actm[*arg3, r, t, p, s],
                loop=(*arg3, r, tt, p, s),
                assigned=(*arg3, r, tt_once, p, s),
            ),
            # * by vintage for PRC_VINT
            SolsubtaAnsConfig(
                control_set=g.Puti2,
                qualifier=(g.RtpVintyr[r, v, t, p] * g.PrcTs[r, p, s]).where[
                    g.PrcVint[r, p]
                ],
                attribute="VAR_ACTV",
                region=r,
                process=p,
                commodity=" ",
                vintage=v,
                timeslice=s,
                suffix=".L",
                result=g.get_parameter(f"{arg1}PAR_ACTL")[*arg3, r, v, t, p, s],
                loop=(*arg3, r, v, tt, p, s),
                assigned=(*arg3, r, v, tt_once, p, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti2,
                qualifier=(g.RtpVintyr[r, v, t, p] * g.PrcTs[r, p, s]).where[
                    g.PrcVint[r, p]
                ],
                attribute="VAR_ACTV",
                region=r,
                process=p,
                commodity=" ",
                vintage=v,
                timeslice=s,
                suffix=".M",
                result=g.get_parameter(f"{arg1}PAR_ACTM")[*arg3, r, v, t, p, s],
                loop=(*arg3, r, v, tt, p, s),
                assigned=(*arg3, r, v, tt_once, p, s),
            ),
        ]
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # * For retirements
        if self.tc.defined("VNRET"):
            par_ret = g.get_parameter(f"{arg1}PAR_RET")
            self.tc.enqueue(
                self.exec4,
                arg1=arg1,
                arg3=arg3,
                vart=self.env.vart_GP,
                sws=self.env.sws_GP,
            )
            self.include(
                SolsubtaAns(
                    self.tc,
                    self.env,
                    config=SolsubtaAnsConfig(
                        control_set=g.Puti1,
                        qualifier=g.RtpCptyr[r, v, t, p].where[g.PrcRcap[r, p]],
                        attribute="VAR_RCAPGV",
                        region=r,
                        process=p,
                        commodity=" ",
                        vintage=v,
                        timeslice=" ",
                        suffix=".L",
                        result=par_ret[*arg3, r, v, t, p],
                        loop=(*arg3, r, v, tt, p),
                        assigned=(*arg3, r, v, tt_once, p),
                    ),
                )
            )
            self.tc.enqueue(
                self.exec5,
                arg1=arg1,
                arg3=arg3,
                vart=self.env.vart_GP,
                sws=self.env.sws_GP,
            )
            self.include(
                SolsubtaAns(
                    self.tc,
                    self.env,
                    config=SolsubtaAnsConfig(
                        control_set=g.Puti1,
                        qualifier=g.RtpCptyr[r, v, t, p].where[
                            g.Vnret[v, t].where[g.PrcRcap[r, p]]
                        ],
                        attribute="VAR_RCAPV",
                        region=r,
                        process=p,
                        commodity=" ",
                        vintage=v,
                        timeslice=" ",
                        suffix=".L",
                        result=par_ret[*arg3, r, v, t, p],
                        loop=(*arg3, r, v, tt, p),
                        assigned=(*arg3, r, v, tt_once, p),
                    ),
                )
            )
            self.tc.enqueue(
                self.exec6,
                arg1=arg1,
                arg3=arg3,
                vart=self.env.vart_GP,
                sws=self.env.sws_GP,
            )
            self.include(
                SolsubtaAns(
                    self.tc,
                    self.env,
                    config=SolsubtaAnsConfig(
                        control_set=g.Puti1,
                        qualifier=g.RtpCptyr[r, v, t, p].where[
                            g.Vnret[v, t].where[g.PrcRcap[r, p]]
                        ],
                        attribute="VAR_RCAPV",
                        region=r,
                        process=p,
                        commodity=" ",
                        vintage=v,
                        timeslice=" ",
                        suffix=".M",
                        result=par_ret[*arg3, r, v, t, p],
                        loop=(*arg3, r, v, tt, p),
                        assigned=(*arg3, r, v, tt_once, p),
                    ),
                )
            )

        # *---------------------------------------------------------------------
        # * Output of VAR_FLO, units of activity
        # *---------------------------------------------------------------------
        flots: ImplicitSet = g.RpcsVar[r, p, c, s]
        if self.env.rpt_flots.upper() == "ANNUAL":
            flots = Annual[s]
        if self.env.rpt_flots.upper() == "COM":
            flots = g.ComTs[r, c, s]

        # * split in/out
        g.nv_flol = Parameter(m, name="NV_FLOL", domain=[*arg2, r, t, p, c, s])
        nv_flol = g.nv_flol[*arg3, r, t, p, c, s]
        # *                                                                           ATTR       R      P     COM     V      TS   L/M   DATA                  LOOP         ASSIGN
        # * VAR_FLO: ALL-vintage
        self.tc.enqueue(self.exec7, arg1=arg1, arg3=arg3)
        batincludes = [
            SolsubtaAnsConfig(
                control_set=g.Puti6,
                qualifier=g.Top[r, p, c, "IN"] * flots,
                attribute="VAR_FIN",
                region=r,
                process=p,
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".L",
                result=nv_flol,
                loop=(*arg3, r, tt, p, c, s),
                assigned=(*arg3, r, tt_once, p, c, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti6,
                qualifier=(~(g.Top[r, p, c, "IN"] + g.RpcIre[r, p, c, "EXP"])).where[
                    nv_flol
                ],
                attribute="VAR_FIN",
                region=r,
                process=p,
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".L",
                result=nv_flol,
                loop=(*arg3, r, tt, p, c, s),
                assigned=(*arg3, r, tt_once, p, c, s),
            ),
        ]
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        self.tc.enqueue(self.exec8, arg1=arg1, arg3=arg3)
        batincludes = [
            SolsubtaAnsConfig(
                control_set=g.Puti6,
                qualifier=g.Top[r, p, c, "OUT"] * flots,
                attribute="VAR_FOUT",
                region=r,
                process=p,
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".L",
                result=nv_flol,
                loop=(*arg3, r, tt, p, c, s),
                assigned=(*arg3, r, tt_once, p, c, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti6,
                qualifier=(~(g.Top[r, p, c, "OUT"] + g.RpcIre[r, p, c, "IMP"])).where[
                    nv_flol
                ],
                attribute="VAR_FOUT",
                region=r,
                process=p,
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".L",
                result=nv_flol,
                loop=(*arg3, r, tt, p, c, s),
                assigned=(*arg3, r, tt_once, p, c, s),
            ),
        ]
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # * VAR_FLO marginals: ALL-vintage (only non-substituted and PG flows)
        if arg1.upper() != "S":
            self.tc.enqueue(self.exec9, arg1=arg1, arg3=arg3)
            batincludes = [
                SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.Top[r, p, c, "IN"] * flots,
                    attribute="VAR_FIN",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".M",
                    result=nv_flol,
                    loop=(*arg3, r, tt, p, c, s),
                    assigned=(*arg3, r, tt_once, p, c, s),
                ),
                SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.Top[r, p, c, "OUT"] * flots,
                    attribute="VAR_FOUT",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".M",
                    result=nv_flol,
                    loop=(*arg3, r, tt, p, c, s),
                    assigned=(*arg3, r, tt_once, p, c, s),
                ),
            ]
            for config in batincludes:
                self.include(SolsubtaAns(self.tc, self.env, config=config))
            self.tc.enqueue(self.exec10)

        # * VAR_IRE: ALL-vintage
        self.tc.enqueue(self.exec11, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.RpcIre[r, p, c, "EXP"] * flots,
                    attribute="VAR_XEXP",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".L",
                    result=nv_flol,
                    loop=(*arg3, r, tt, p, c, s),
                    assigned=(*arg3, r, tt_once, p, c, s),
                ),
            )
        )
        self.tc.enqueue(self.exec12, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.RpcIre[r, p, c, "IMP"] * flots,
                    attribute="VAR_XIMP",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".L",
                    result=nv_flol,
                    loop=(*arg3, r, tt, p, c, s),
                    assigned=(*arg3, r, tt_once, p, c, s),
                ),
            )
        )

        if arg1.upper() != "S":
            # * VAR_IRE marginals: All vintage
            self.tc.enqueue(self.exec13)
            self.include(
                SolsubtaAns(
                    self.tc,
                    self.env,
                    config=SolsubtaAnsConfig(
                        control_set=g.Puti6,
                        qualifier=g.RpcIre[r, p, c, "EXP"] * g.RpcsVar[r, p, c, s],
                        attribute="VAR_XEXP",
                        region=r,
                        process=p,
                        commodity=c,
                        vintage=" ",
                        timeslice=s,
                        suffix=".M",
                        result=g.nv_flol[r, t, p, c, s],
                        loop=(r, tt, p, c, s),
                        assigned=(r, tt_once, p, c, s),
                    ),
                )
            )
            self.tc.enqueue(self.exec14)
            self.include(
                SolsubtaAns(
                    self.tc,
                    self.env,
                    config=SolsubtaAnsConfig(
                        control_set=g.Puti6,
                        qualifier=g.RpcIre[r, p, c, "IMP"] * g.RpcsVar[r, p, c, s],
                        attribute="VAR_XIMP",
                        region=r,
                        process=p,
                        commodity=c,
                        vintage=" ",
                        timeslice=s,
                        suffix=".M",
                        result=g.nv_flol[r, t, p, c, s],
                        loop=(r, tt, p, c, s),
                        assigned=(r, tt_once, p, c, s),
                    ),
                )
            )

        # * EQIRE marginals: ALL-vintage
        self.tc.enqueue(self.exec15, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.RpcIre[r, p, c, "EXP"] * g.RpcsVar[r, p, c, s],
                    attribute="EQIRE_EXP",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".M",
                    result=nv_flol,
                    loop=(*arg3, r, tt, p, c, s),
                    assigned=(*arg3, r, tt_once, p, c, s),
                ),
            )
        )
        self.tc.enqueue(self.exec16, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.RpcIre[r, p, c, "IMP"] * g.RpcsVar[r, p, c, s],
                    attribute="EQIRE_IMP",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".M",
                    result=nv_flol,
                    loop=(*arg3, r, tt, p, c, s),
                    assigned=(*arg3, r, tt_once, p, c, s),
                ),
            )
        )

        # * ELC supply by source
        self.tc.enqueue(self.exec17, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.KeepFlof[r, p, c],
                    attribute="ELC-",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage="",
                    timeslice="",
                    suffix="BY-SRC",
                    result=g.nv_flol[*arg3, r, t, p, c, "ANNUAL"],
                    loop=(*arg3, r, tt, p, c, Annual),
                    assigned=(*arg3, r, tt_once, p, c, Annual),
                ),
            )
        )

        # *---------------------------------------------------------------------
        # * Output of VAR_CAP, units of capacity
        # *---------------------------------------------------------------------
        # *                                                                   ATTR      R      P     COM    V    TS   L/M
        self.tc.enqueue(self.exec18, arg1=arg1, arg3=arg3)
        par_capm = g.get_parameter(f"{arg1}PAR_CAPM")[*arg3, r, t, p]
        batincludes = [
            SolsubtaAnsConfig(
                control_set=g.Putit,
                qualifier=g.Rtp[r, t, p] * g.PrcCap[r, p],
                attribute="VAR_CAP",
                region=r,
                process=p,
                commodity=" ",
                vintage=" ",
                timeslice=" ",
                suffix=".L",
                result=g.aparrtp[*arg3, r, t, p],
                loop=(*arg3, r, tt, p),
                assigned=(*arg3, r, tt_once, p),
            ),
            SolsubtaAnsConfig(
                control_set=g.Putit,
                qualifier=g.Rtp[r, t, p] * par_capm,
                attribute="VAR_CAP",
                region=r,
                process=p,
                commodity=" ",
                vintage=" ",
                timeslice=" ",
                suffix=".M",
                result=par_capm,
                loop=(*arg3, r, tt, p),
                assigned=(*arg3, r, tt_once, p),
            ),
        ]
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # *---------------------------------------------------------------------
        # * Output of Commodity and peaking balance, commodity units
        # *---------------------------------------------------------------------
        # *                                                                       ATTR       R    P    COM     V    TS    L/M
        if f"{self.env.stages}{self.env.scum}".upper() != "YES":
            batincludes = [
                SolsubtaAnsConfig(
                    control_set=g.Puti4,
                    qualifier=g.RcsCombal[r, t, c, s, "LO"],
                    attribute="EQ_COMBAL",
                    region=r,
                    process=" ",
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".L",
                    result=g.eqg_combal.l[r, t, c, s],
                    loop=(*arg3, r, tt, c, s),
                    assigned=(*arg3, r, tt_once, c, s),
                ),
                SolsubtaAnsConfig(
                    control_set=g.Puti4,
                    qualifier=g.RcsCombal[r, t, c, s, "FX"],
                    attribute="EQ_COMBAL",
                    region=r,
                    process=" ",
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".L",
                    result=g.eqe_combal.l[r, t, c, s],
                    loop=(*arg3, r, tt, c, s),
                    assigned=(*arg3, r, tt_once, c, s),
                ),
                SolsubtaAnsConfig(
                    control_set=g.Puti4,
                    qualifier=g.RtcsVarc[r, t, c, s].where[g.ComPkts[r, c, s]],
                    attribute="EQ_PEAK",
                    region=r,
                    process=" ",
                    commodity=c,
                    vintage=" ",
                    timeslice=s,
                    suffix=".L",
                    result=g.eq_peak.l[r, t, c, s],
                    loop=(*arg3, r, tt, c, s),
                    assigned=(*arg3, r, tt_once, c, s),
                ),
            ]
            for config in batincludes:
                self.include(SolsubtaAns(self.tc, self.env, config=config))

        batincludes = [
            SolsubtaAnsConfig(
                control_set=g.Puti4,
                qualifier=g.RtcsVarc[r, t, c, s],
                attribute="EQ_COMBAL",
                region=r,
                process=" ",
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".M",
                result=g.get_parameter(f"{arg1}PAR_COMBALEM")[*arg3, r, t, c, s],
                loop=(*arg3, r, tt, c, s),
                assigned=(*arg3, r, tt_once, c, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti4,
                qualifier=g.RtcsVarc[r, t, c, s].where[g.ComPkts[r, c, s]],
                attribute="EQ_PEAK",
                region=r,
                process=" ",
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".M",
                result=g.get_parameter(f"{arg1}PAR_PEAKM")[*arg3, r, t, c, s],
                loop=(*arg3, r, tt, c, s),
                assigned=(*arg3, r, tt_once, c, s),
            ),
        ]
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # * Balance variables
        self.tc.enqueue(self.exec19, arg1=arg1, arg3=arg3)
        batincludes = [
            SolsubtaAnsConfig(
                control_set=g.Puti4,
                qualifier=g.RhsCombal[r, t, c, s],
                attribute="VAR_COMNET",
                region=r,
                process=" ",
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".L",
                result=g.get_parameter(f"{arg1}PAR_COMNETL")[*arg3, r, t, c, s],
                loop=(*arg3, r, tt, c, s),
                assigned=(*arg3, r, tt_once, c, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti4,
                qualifier=g.RhsCombal[r, t, c, s],
                attribute="VAR_COMNET",
                region=r,
                process=" ",
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".M",
                result=g.get_parameter(f"{arg1}PAR_COMNETM")[*arg3, r, t, c, s],
                loop=(*arg3, r, tt, c, s),
                assigned=(*arg3, r, tt_once, c, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti4,
                qualifier=g.RhsComprd[r, t, c, s],
                attribute="VAR_COMPRD",
                region=r,
                process=" ",
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".L",
                result=g.get_parameter(f"{arg1}PAR_COMPRDL")[*arg3, r, t, c, s],
                loop=(*arg3, r, tt, c, s),
                assigned=(*arg3, r, tt_once, c, s),
            ),
            SolsubtaAnsConfig(
                control_set=g.Puti4,
                qualifier=g.RhsComprd[r, t, c, s],
                attribute="VAR_COMPRD",
                region=r,
                process=" ",
                commodity=c,
                vintage=" ",
                timeslice=s,
                suffix=".M",
                result=g.get_parameter(f"{arg1}PAR_COMPRDM")[*arg3, r, t, c, s],
                loop=(*arg3, r, tt, c, s),
                assigned=(*arg3, r, tt_once, c, s),
            ),
        ]
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # *---------------------------------------------------------------------
        # * Output of user constraints
        # *---------------------------------------------------------------------
        par_ucsl = g.get_parameter(f"{arg1}PAR_UCSL")
        par_ucsm = g.get_parameter(f"{arg1}PAR_UCSM")
        par_ucmrk = g.get_parameter(f"{arg1}PAR_UCMRK")[*arg3, r, t, item, c, s]
        # fmt: off
        batincludes = [
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsl[*arg3, ucn, "NONE", "NONE", "NONE"], attribute="UC.L", region="", process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix="", result=par_ucsl[*arg3, ucn, "NONE", "NONE", "NONE"], loop=(*arg3, ucn, item, item, item), assigned=(*arg3, ucn, "", "", "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsl[*arg3, ucn, r, "NONE", "NONE"], attribute="UCR.L", region=r, process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix="", result=par_ucsl[*arg3, ucn, r, "NONE", "NONE"], loop=(*arg3, ucn, r, item, item), assigned=(*arg3, ucn, r, "", "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsl[*arg3, ucn, "NONE", t, "NONE"], attribute="UCT", region="", process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix=".L", result=par_ucsl[*arg3, ucn, "NONE", t, "NONE"], loop=(*arg3, ucn, item, tt, item), assigned=(*arg3, ucn, "", tt_once, "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsl[*arg3, ucn, r, t, "NONE"], attribute="UCRT", region=r, process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix=".L", result=par_ucsl[*arg3, ucn, r, t, "NONE"], loop=(*arg3, ucn, r, tt, item), assigned=(*arg3, ucn, r, tt_once, "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsl[*arg3, ucn, "NONE", t, s], attribute="UCTS", region="", process=ucn, commodity=" ", vintage=" ", timeslice=s, suffix=".L", result=par_ucsl[*arg3, ucn, "NONE", t, s], loop=(*arg3, ucn, item, tt, s), assigned=(*arg3, ucn, "", tt_once, s)),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsl[*arg3, ucn, r, t, s], attribute="UCRTS", region=r, process=ucn, commodity=" ", vintage=" ", timeslice=s, suffix=".L", result=par_ucsl[*arg3, ucn, r, t, s], loop=(*arg3, ucn, r, tt, s), assigned=(*arg3, ucn, r, tt_once, s)),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsm[*arg3, ucn, "NONE", "NONE", "NONE"], attribute="UC.M", region="", process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix="", result=par_ucsm[*arg3, ucn, "NONE", "NONE", "NONE"], loop=(*arg3, ucn, item, item, item), assigned=(*arg3, ucn, "", "", "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsm[*arg3, ucn, r, "NONE", "NONE"], attribute="UCR.M", region=r, process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix="", result=par_ucsm[*arg3, ucn, r, "NONE", "NONE"], loop=(*arg3, ucn, r, item, item), assigned=(*arg3, ucn, r, "", "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsm[*arg3, ucn, "NONE", t, "NONE"], attribute="UCT", region="", process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix=".M", result=par_ucsm[*arg3, ucn, "NONE", t, "NONE"], loop=(*arg3, ucn, item, tt, item), assigned=(*arg3, ucn, "", tt_once, "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsm[*arg3, ucn, r, t, "NONE"], attribute="UCRT", region=r, process=ucn, commodity=" ", vintage=" ", timeslice=" ", suffix=".M", result=par_ucsm[*arg3, ucn, r, t, "NONE"], loop=(*arg3, ucn, r, tt, item), assigned=(*arg3, ucn, r, tt_once, "")),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsm[*arg3, ucn, "NONE", t, s], attribute="UCTS", region="", process=ucn, commodity=" ", vintage=" ", timeslice=s, suffix=".M", result=par_ucsm[*arg3, ucn, "NONE", t, s], loop=(*arg3, ucn, item, tt, s), assigned=(*arg3, ucn, "", tt_once, s)),
            SolsubtaAnsConfig(control_set=g.Ucitem3, qualifier=par_ucsm[*arg3, ucn, r, t, s], attribute="UCRTS", region=r, process=ucn, commodity=" ", vintage=" ", timeslice=s, suffix=".M", result=par_ucsm[*arg3, ucn, r, t, s], loop=(*arg3, ucn, r, tt, s), assigned=(*arg3, ucn, r, tt_once, s)),
            SolsubtaAnsConfig(control_set=g.Cumitem4, qualifier=par_ucmrk, attribute="UC_MARK", region=r, process=item, commodity=c, vintage=" ", timeslice=s, suffix=".M", result=par_ucmrk, loop=(*arg3, r, tt, item, c, s), assigned=(*arg3, r, tt_once, item, c, s)),
        ]
        # fmt: on
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # *---------------------------------------------------------------------
        # * Output of cumulatives
        # *---------------------------------------------------------------------
        self.tc.enqueue(
            self.exec20,
            arg1=arg1,
            arg3=arg3,
            var=self.env.var,
            sow=self.env.sow_GP,
            cucscal=self.env.cucscal,
        )
        par_cumcoml = g.get_parameter(f"{arg1}PAR_CUMCOML")
        par_cumcomm = g.get_parameter(f"{arg1}PAR_CUMCOMM")
        par_cumflol = g.get_parameter(f"{arg1}PAR_CUMFLOL")[*arg3, r, p, c, year, ll]
        par_cumflom = g.get_parameter(f"{arg1}PAR_CUMFLOM")[*arg3, r, p, c, year, ll]
        # fmt: off
        batincludes = [
            SolsubtaAnsConfig(control_set=g.Cumitem4, qualifier=g.RcCumcom[r, g.comvar, year, ll, c], attribute="VAR_CUMNET.L", region=r, process=" ", commodity=c, vintage=(year, "-", ll), timeslice=" ", suffix="", result=par_cumcoml[*arg3, r, c, "NET", year, ll], loop=(*arg3, r, c, g.comvar, year, ll), assigned=(*arg3, r, c, g.comvar["NET"], year, ll)),
            SolsubtaAnsConfig(control_set=g.Cumitem4, qualifier=g.RcCumcom[r, g.comvar, year, ll, c], attribute="VAR_CUMNET.M", region=r, process=" ", commodity=c, vintage=(year, "-", ll), timeslice=" ", suffix="", result=par_cumcomm[*arg3, r, c, "NET", year, ll], loop=(*arg3, r, c, g.comvar, year, ll), assigned=(*arg3, r, c, g.comvar["NET"], year, ll)),
            SolsubtaAnsConfig(control_set=g.Cumitem4, qualifier=g.RcCumcom[r, g.comvar, year, ll, c], attribute="VAR_CUMPRD.L", region=r, process=" ", commodity=c, vintage=(year, "-", ll), timeslice=" ", suffix="", result=par_cumcoml[*arg3, r, c, "PRD", year, ll], loop=(*arg3, r, c, g.comvar, year, ll), assigned=(*arg3, r, c, g.comvar["PRD"], year, ll)),
            SolsubtaAnsConfig(control_set=g.Cumitem4, qualifier=g.RcCumcom[r, g.comvar, year, ll, c], attribute="VAR_CUMPRD.M", region=r, process=" ", commodity=c, vintage=(year, "-", ll), timeslice=" ", suffix="", result=par_cumcomm[*arg3, r, c, "PRD", year, ll], loop=(*arg3, r, c, g.comvar, year, ll), assigned=(*arg3, r, c, g.comvar["PRD"], year, ll)),
            SolsubtaAnsConfig(control_set=g.Cumitem4, qualifier=g.RpcCumflo[r, p, c, year, ll], attribute="VAR_CUMFLO.L", region=r, process=p, commodity=c, vintage=(year, "-", ll), timeslice=" ", suffix="", result=par_cumflol, loop=(*arg3, r, p, c, year, ll), assigned=(*arg3, r, p, c, year, ll)),
            SolsubtaAnsConfig(control_set=g.Cumitem4, qualifier=g.RpcCumflo[r, p, c, year, ll], attribute="VAR_CUMFLO.M", region=r, process=p, commodity=c, vintage=(year, "-", ll), timeslice=" ", suffix="", result=par_cumflom, loop=(*arg3, r, p, c, year, ll), assigned=(*arg3, r, p, c, year, ll)),
        ]
        # fmt: on
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # *---------------------------------------------------------------------
        # * Output of various cost components - only non-zero series
        # *---------------------------------------------------------------------
        self.env.set_scoped("supzero", "YES")
        # *---------------------------------------------------------------------
        # * Objective by component
        g.reg_obj2 = Parameter(m, name="REG_OBJ2", domain=[*arg2, g.Reg, item])
        self.tc.enqueue(self.exec21, arg1=arg1, arg3=arg3)
        if self.env.stages.upper() != "YES":
            self.include(
                SolsubtaAns(
                    self.tc,
                    self.env,
                    config=SolsubtaAnsConfig(
                        control_set=g.uncd1,
                        qualifier=Number(1),
                        attribute="OBJZ",
                        region=" ",
                        process=" ",
                        commodity=" ",
                        vintage=" ",
                        timeslice="",
                        suffix="",
                        result=g.OBJZ.l,
                        loop=(Annual,),
                        assigned=(Annual,),
                    ),
                )
            )
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Rxx,
                    qualifier=g.reg_obj2[*arg3, r, item],
                    attribute="REG_OBJ",
                    region=r,
                    process=" ",
                    commodity=item,
                    vintage=" ",
                    timeslice="",
                    suffix="",
                    result=g.reg_obj2[*arg3, r, item],
                    loop=(r, *arg3, item, *item2),
                    assigned=(r, *arg3, item, *item2),
                ),
            )
        )

        # *                                                            ATTR       R      P     COM    V     TS    L/M
        # * Annualized investment costs
        self.tc.enqueue(self.exec22, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Putit,
                    qualifier=g.Rtp[r, t, p],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=" ",
                    vintage=" ",
                    timeslice="",
                    suffix="INV",
                    result=g.nv_actl[*arg3, r, t, p, "ANNUAL"],
                    loop=(*arg3, r, tt, p),
                    assigned=(*arg3, r, tt_once, p),
                ),
            )
        )
        # * Annualized investment taxes/subsidies
        self.tc.enqueue(self.exec23, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Putit,
                    qualifier=g.Rtp[r, t, p],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=" ",
                    vintage=" ",
                    timeslice="",
                    suffix="INVX",
                    result=g.nv_actl[*arg3, r, t, p, "ANNUAL"],
                    loop=(*arg3, r, tt, p),
                    assigned=(*arg3, r, tt_once, p),
                ),
            )
        )
        # * Total salvage value at EOH+1
        self.tc.enqueue(self.exec24, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Putit,
                    qualifier=g.Rp[r, p],
                    attribute="COST_SALV",
                    region=r,
                    process=p,
                    commodity=" ",
                    vintage=" ",
                    timeslice="",
                    suffix="",
                    result=g.nv_actl[*arg3, r, t, p, "ANNUAL"],
                    loop=(*arg3, r, t, p),
                    assigned=(*arg3, r, t[g.Miyr1], p),
                ),
            )
        )
        # * Annualized decommissioning costs
        self.tc.enqueue(self.exec25, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Putit,
                    qualifier=g.Rtp[r, t, p],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=" ",
                    vintage=" ",
                    timeslice="",
                    suffix="DEC",
                    result=g.nv_actl[*arg3, r, t, p, "ANNUAL"],
                    loop=(*arg3, r, tt, p),
                    assigned=(*arg3, r, tt_once, p),
                ),
            )
        )
        # * Annualized fixed costs
        self.tc.enqueue(self.exec26, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Putit,
                    qualifier=g.Rtp[r, t, p],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=" ",
                    vintage=" ",
                    timeslice="",
                    suffix="FOM",
                    result=g.nv_actl[*arg3, r, t, p, "ANNUAL"],
                    loop=(*arg3, r, tt, p),
                    assigned=(*arg3, r, tt_once, p),
                ),
            )
        )
        # * Annualized fixed taxes/subsidies
        self.tc.enqueue(self.exec27, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Putit,
                    qualifier=g.Rtp[r, t, p],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=" ",
                    vintage=" ",
                    timeslice="",
                    suffix="FIXX",
                    result=g.nv_actl[*arg3, r, t, p, "ANNUAL"],
                    loop=(*arg3, r, tt, p),
                    assigned=(*arg3, r, tt_once, p),
                ),
            )
        )
        # * Annualized activity costs
        self.tc.enqueue(self.exec28, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Putit,
                    qualifier=g.Rtp[r, t, p],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=" ",
                    vintage=" ",
                    timeslice="",
                    suffix="ACT",
                    result=g.nv_actl[*arg3, r, t, p, "ANNUAL"],
                    loop=(*arg3, r, tt, p),
                    assigned=(*arg3, r, tt_once, p),
                ),
            )
        )
        # * Annualized flow costs
        self.tc.enqueue(self.exec29, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.Rpc[r, p, c],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice="",
                    suffix="FLO",
                    result=g.nv_flol[*arg3, r, t, p, c, "ANNUAL"],
                    loop=(*arg3, r, tt, p, c, Annual),
                    assigned=(*arg3, r, tt_once, p, c, Annual),
                ),
            )
        )
        # * Annualized flow taxes/subsidies
        self.tc.enqueue(self.exec30, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.Rpc[r, p, c],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice="",
                    suffix="FLOX",
                    result=g.nv_flol[*arg3, r, t, p, c, "ANNUAL"],
                    loop=(*arg3, r, tt, p, c, Annual),
                    assigned=(*arg3, r, tt_once, p, c, Annual),
                ),
            )
        )
        # * Annualized implied trade costs
        self.tc.enqueue(self.exec31, arg1=arg1, arg3=arg3)
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Puti6,
                    qualifier=g.Rpc[r, p, c],
                    attribute="COST_",
                    region=r,
                    process=p,
                    commodity=c,
                    vintage=" ",
                    timeslice="",
                    suffix="IRE",
                    result=g.nv_flol[*arg3, r, t, p, c, "ANNUAL"],
                    loop=(*arg3, r, tt, p, c, Annual),
                    assigned=(*arg3, r, tt_once, p, c, Annual),
                ),
            )
        )
        # fmt: off
        batincludes = [
            # * Annualized commodity costs
            SolsubtaAnsConfig(control_set=g.Puti4, qualifier=g.Rtc[r, t, c], attribute="COST_", region=r, process=c, commodity=" ", vintage=" ", timeslice="", suffix="COM", result=g.get_parameter(f"{arg1}CST_COMC")[*arg3, r, t, c], loop=(*arg3, r, tt, c, Annual), assigned=(*arg3, r, tt_once, c, Annual)),
            # * Annualized commodity taxes/subsidies
            SolsubtaAnsConfig(control_set=g.Puti4, qualifier=g.Rtc[r, t, c], attribute="COST_", region=r, process=c, commodity=" ", vintage=" ", timeslice="", suffix="COMX", result=g.get_parameter(f"{arg1}CST_COMX")[*arg3, r, t, c], loop=(*arg3, r, tt, c, Annual), assigned=(*arg3, r, tt_once, c, Annual)),
            # * Annualized demand elasticity costs
            SolsubtaAnsConfig(control_set=g.Puti4, qualifier=g.Rtc[r, t, c], attribute="COST_", region=r, process=c, commodity=" ", vintage=" ", timeslice="", suffix="ELS", result=g.get_parameter(f"{arg1}CST_COME")[*arg3, r, t, c], loop=(*arg3, r, tt, c, Annual), assigned=(*arg3, r, tt_once, c, Annual)),
            # * Annualized commodity costs
            SolsubtaAnsConfig(control_set=g.Puti4, qualifier=g.Rtc[r, t, c], attribute="COST_", region=r, process=c, commodity=" ", vintage=" ", timeslice="", suffix="DAM", result=g.get_parameter(f"{arg1}CST_DAM")[*arg3, r, t, c], loop=(*arg3, r, tt, c, Annual), assigned=(*arg3, r, tt_once, c, Annual)),
        ]
        # fmt: on
        for config in batincludes:
            self.include(SolsubtaAns(self.tc, self.env, config=config))

        # * MACRO
        g.Xrt = Set(m, name="XRT", domain=[*arg2, item, g.u2, t])
        if arg1 == "":
            self.include(
                SolsubtaAns(
                    self.tc,
                    self.env,
                    config=SolsubtaAnsConfig(
                        control_set=g.Xrt,
                        qualifier=g.tm_result[item, r, t],
                        attribute="",
                        region=r,
                        process="",
                        commodity="",
                        vintage="",
                        timeslice="",
                        suffix="_",
                        result=g.tm_result[item, r, t],
                        loop=(item, r, tt),
                        assigned=(item, r, tt_once),
                        extra=(item,),
                        overwrite=True,
                    ),
                )
            )

        cm_result = g.get_parameter(f"CM_{arg1}RESULT")[*arg3, item, g.u2, t]
        self.include(
            SolsubtaAns(
                self.tc,
                self.env,
                config=SolsubtaAnsConfig(
                    control_set=g.Xrt,
                    qualifier=cm_result,
                    attribute="CM",
                    region="",
                    process="",
                    commodity="",
                    vintage="",
                    timeslice="",
                    suffix="_",
                    result=cm_result,
                    loop=(*arg3, item, g.u2, tt),
                    assigned=(*arg3, item, g.u2, tt_once),
                    extra=(item,),
                ),
            )
        )
        # *---------------------------------------------------------------------
        # PUTCLOSE sola; -- each SolsubtaAns closes the file after appending

    def exec1(self: SolputtaAns) -> None:
        g = self.tc
        g.Sow[g.w] = g.Auxsow[g.w]

    def exec2(self: SolputtaAns, run_name: str, title: str) -> None:
        # FILE sola / %RUN_NAME%.ANT /;
        # sola.PW=1000; sola.ND=4; sola.NW=15; sola.LW=0;
        # PUT sola;
        # PUT '*** ' SYSTEM.TITLE
        # PUT / '*** Case  %RUN_NAME%' /
        Path(f"{run_name}.ANT").write_text(
            f"*** {title}\n*** Case  {run_name}\n", encoding="utf-8"
        )

    def exec3(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, s, v = g.r, g.t, g.p, g.s, g.v
        par_actl = g.get_parameter(f"{arg1}PAR_ACTL")
        par_actm = g.get_parameter(f"{arg1}PAR_ACTM")

        g.nv_actl[*arg3, g.RtpVara[r, t, p], s].where[g.PrcTs[r, p, s]] = Sum(
            g.Yk[t, v].where[par_actl[*arg3, r, v, t, p, s]],
            par_actl[*arg3, r, v, t, p, s],
        )
        g.nv_actm[*arg3, r, t, p, s].where[~g.PrcVint[r, p]] = sparse(
            abs(par_actm[*arg3, r, t, t, p, s])
        )
        g.nv_actm[*arg3, g.RtpVara[r, t, p], s].where[
            g.PrcTs[r, p, s].where[g.PrcVint[r, p]]
        ] = Smin(g.RtpVintyr[r, v, t, p], abs(par_actm[*arg3, r, v, t, p, s]))

    def exec4(
        self: SolputtaAns,
        arg1: str,
        arg3: tuple[Alias | Set, ...],
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        sws: tuple[Set | Alias | ImplicitSet, ...] | tuple[()],
    ) -> None:
        g = self.tc
        r, t, tt, p, v = g.r, g.t, g.tt, g.p, g.v
        par_ret = g.get_parameter(f"{arg1}PAR_RET")
        vart_id, vart_set = extract_var_domain(vart)
        VART_SCAP = g.get_variable(f"{vart_id}_SCAP")

        with Loop(tt[t.lag(1, "circular")]):
            g.z[...] = Ord(t) - 1
            par_ret[*arg3, g.RtpCptyr[r, v, t, p]].where[g.PrcRcap[r, p]] = Max(
                0,
                wrap_in_sum(VART_SCAP.l[r, v, t, p, *sws], vart_set)
                - g.rtforc[r, v, t, p]
                - (
                    wrap_in_sum(VART_SCAP.l[r, v, tt, p, *sws], vart_set)
                    - g.rtforc[r, v, tt, p]
                ).where[g.z],
            )

    def exec5(
        self: SolputtaAns,
        arg1: str,
        arg3: tuple[Alias | Set, ...],
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        sws: tuple[Set | Alias | ImplicitSet, ...] | tuple[()],
    ) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v
        par_ret = g.get_parameter(f"{arg1}PAR_RET")
        vart_id, vart_set = extract_var_domain(vart)
        VART_SCAP = g.get_variable(f"{vart_id}_SCAP")
        VART_RCAP = g.get_variable(f"{vart_id}_RCAP")

        par_ret.setRecords(None)
        with Loop(g.Rtp[r, v, p].where[g.PrcRcap[r, p]]):
            g.z[...] = 1
            with Loop(g.RtpCptyr[r, g.Vnret[v, t], p].where[g.z]):
                g.z[...] = 0
                par_ret[*arg3, r, v, t, p] = sparse(
                    wrap_in_sum(VART_SCAP.l[r, v, t, p, *sws], vart_set)
                )
        par_ret[*arg3, r, v, t, p] = sparse(
            wrap_in_sum(VART_RCAP.l[r, v, t, p, *sws], vart_set)
        )

    def exec6(
        self: SolputtaAns,
        arg1: str,
        arg3: tuple[Alias | Set, ...],
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        sws: tuple[Set | Alias | ImplicitSet, ...] | tuple[()],
    ) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v
        par_ret = g.get_parameter(f"{arg1}PAR_RET")
        vart_id, vart_set = extract_var_domain(vart)
        VART_RCAP = g.get_variable(f"{vart_id}_RCAP")

        par_ret.setRecords(None)
        par_ret[*arg3, r, v, t, p] = sparse(
            wrap_in_sum(VART_RCAP.m[r, v, t, p, *sws], vart_set)
        )

    def exec7(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, s, v = g.r, g.t, g.p, g.c, g.s, g.v
        f_in = g.get_parameter(f"{arg1}F_IN")

        g.nv_flol.setRecords(None)
        project(source=f_in, target=g.Puti6)
        g.nv_flol[g.Puti6[*arg3, r, t, p, c, s]] = Sum(
            g.Yk[t, v].where[f_in[*arg3, r, v, t, p, c, s]],
            f_in[*arg3, r, v, t, p, c, s],
        )

    def exec8(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, s, v = g.r, g.t, g.p, g.c, g.s, g.v
        f_out = g.get_parameter(f"{arg1}F_OUT")

        g.nv_flol.setRecords(None)
        project(source=f_out, target=g.Puti6)
        g.nv_flol[g.Puti6[*arg3, r, t, p, c, s]] = Sum(
            g.Yk[t, v].where[f_out[*arg3, r, v, t, p, c, s]],
            f_out[*arg3, r, v, t, p, c, s],
        )

    def exec9(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, s, v = g.r, g.t, g.p, g.c, g.s, g.v
        par_flom = g.get_parameter(f"{arg1}PAR_FLOM")

        g.nv_flol.setRecords(None)
        g.Trackpc[g.Rpc[r, p, c]].where[~(g.RpcFfunc[r, p, c] + g.RpcEmis[r, p, c])] = (
            True
        )
        g.nv_flol[*arg3, r, t, p, c, s].where[
            g.Trackpc[r, p, c].where[~g.PrcVint[r, p]]
        ] = sparse(abs(par_flom[*arg3, r, t, t, p, c, s]) * (1 / g.coef_pvt[r, t]))
        g.nv_flol[g.RtpcsVarf[*arg3, r, t, p, c, s]].where[
            g.Trackpc[r, p, c].where[g.PrcVint[r, p]]
        ] = (
            Smin(g.RtpVintyr[r, v, t, p], abs(par_flom[*arg3, r, v, t, p, c, s]))
            / g.coef_pvt[r, t]
        )

    def exec10(self: SolputtaAns) -> None:
        self.tc.Trackpc.setRecords(None)

    def exec11(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, s, v, ll = g.r, g.t, g.p, g.c, g.s, g.v, g.ll
        f_in = g.get_parameter(f"{arg1}F_IN")

        g.nv_flol.setRecords(None)
        g.Puti3.setRecords(None)
        g.Puti3[*arg3, r, ll.lag(Ord(ll), "circular"), t, p, c, s].where[
            g.RpIre[r, p]
        ] = sparse(f_in[*arg3, r, ll, t, p, c, s])
        project(source=g.Puti3, target=g.Puti6)
        g.nv_flol[g.Puti6[*arg3, r, t, p, c, s]] = Sum(
            g.Yk[t, v].where[f_in[*arg3, r, v, t, p, c, s]],
            f_in[*arg3, r, v, t, p, c, s],
        )

    def exec12(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, s, v, ll = g.r, g.t, g.p, g.c, g.s, g.v, g.ll
        f_out = g.get_parameter(f"{arg1}F_OUT")

        g.nv_flol.setRecords(None)
        g.Puti3.setRecords(None)
        g.Puti3[*arg3, r, ll.lag(Ord(ll), "circular"), t, p, c, s].where[
            g.RpIre[r, p]
        ] = sparse(f_out[*arg3, r, ll, t, p, c, s])
        project(source=g.Puti3, target=g.Puti6)
        g.nv_flol[g.Puti6[*arg3, r, t, p, c, s]] = Sum(
            g.Yk[t, v].where[f_out[*arg3, r, v, t, p, c, s]],
            f_out[*arg3, r, v, t, p, c, s],
        )

    def exec13(self: SolputtaAns) -> None:
        g = self.tc
        r, t, p, c, s, v = g.r, g.t, g.p, g.c, g.s, g.v

        g.nv_flol.setRecords(None)
        g.nv_flol[g.RtpcsVarf[r, t, p, c, s]].where[g.RpcIre[r, p, c, "EXP"]] = (
            Smin(g.RtpVintyr[r, v, t, p], abs(g.par_irem[r, v, t, p, c, s, "EXP"]))
            / g.coef_pvt[r, t]
        )

    def exec14(self: SolputtaAns) -> None:
        g = self.tc
        r, t, p, c, s, v = g.r, g.t, g.p, g.c, g.s, g.v

        g.nv_flol.setRecords(None)
        g.nv_flol[g.RtpcsVarf[r, t, p, c, s]].where[g.RpcIre[r, p, c, "IMP"]] = (
            Smin(g.RtpVintyr[r, v, t, p], abs(g.par_irem[r, v, t, p, c, s, "IMP"]))
            / g.coef_pvt[r, t]
        )

    def exec15(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, s = g.r, g.t, g.p, g.c, g.s

        g.nv_flol.setRecords(None)
        g.nv_flol[*arg3, r, t, p, c, s].where[g.RpIre[r, p]] = sparse(
            g.get_parameter(f"{arg1}PAR_IPRIC")[*arg3, r, t, p, c, s, "EXP"]
        )

    def exec16(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, s = g.r, g.t, g.p, g.c, g.s

        g.nv_flol.setRecords(None)
        g.nv_flol[*arg3, r, t, p, c, s].where[g.RpIre[r, p]] = sparse(
            g.get_parameter(f"{arg1}PAR_IPRIC")[*arg3, r, t, p, c, s, "IMP"]
        )

    def exec17(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, v = g.r, g.t, g.p, g.c, g.v
        par_eout = g.get_parameter(f"{arg1}PAR_EOUT")

        g.nv_flol.setRecords(None)
        project(source=par_eout, target=g.Puti7)
        g.nv_flol[*arg3, r, t, p, c, g.Annual].where[g.Puti7[*arg3, r, t, p, c]] = Sum(
            g.Yk[t, v].where[par_eout[*arg3, r, v, t, p, c]],
            par_eout[*arg3, r, v, t, p, c],
        )

    def exec18(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p = g.r, g.t, g.p

        g.aparrtp[*arg3, g.Rtp[r, t, p]] = g.get_parameter(f"{arg1}PAR_CAPL")[
            *arg3, r, t, p
        ] + Sum(g.pastcv, g.get_parameter(f"{arg1}PAR_PASTI")[*arg3, r, t, p, g.pastcv])

    def exec19(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, c, s = g.r, g.t, g.c, g.s
        par_comnetl = g.get_parameter(f"{arg1}PAR_COMNETL")
        par_comprdl = g.get_parameter(f"{arg1}PAR_COMPRDL")

        # $IFI %1==S LOOP(%3
        if arg1.upper() == "S":
            with Loop(arg3):
                g.RhsCombal[r, t, c, s] = sparse(par_comnetl[*arg3, r, t, c, s])
                g.RhsComprd[r, t, c, s] = sparse(par_comprdl[*arg3, r, t, c, s])
        else:
            g.RhsCombal[r, t, c, s] = sparse(par_comnetl[*arg3, r, t, c, s])
            g.RhsComprd[r, t, c, s] = sparse(par_comprdl[*arg3, r, t, c, s])

    def exec20(
        self: SolputtaAns,
        arg1: str,
        arg3: tuple[Alias | Set, ...],
        var: str,
        sow: tuple[Literal["0", "1"] | Set | Alias] | tuple[()],
        cucscal: int,
    ) -> None:
        g = self.tc
        r, c, comvar, allyear, ll = g.r, g.c, g.comvar, g.allyear, g.ll
        VAR_CUMCOM = g.get_variable(f"{var}_CUMCOM")

        # * Cumcom results (unscaling)
        g.get_parameter(f"{arg1}PAR_CUMCOML")[*arg3, r, c, comvar, allyear, ll] = (
            sparse(VAR_CUMCOM.l[r, c, comvar, allyear, ll, *sow] * cucscal)
        )
        g.get_parameter(f"{arg1}PAR_CUMCOMM")[*arg3, r, c, comvar, allyear, ll] = (
            sparse(VAR_CUMCOM.m[r, c, comvar, allyear, ll, *sow] * (1 / cucscal))
        )

    def exec21(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, item, cur = g.r, g.item, g.cur
        reg_wobj = g.get_parameter(f"{arg1}REG_WOBJ")

        g.reg_obj2[*arg3, r, item] = sparse(
            Sum(
                g.Rdcur[r, cur].where[reg_wobj[*arg3, r, item, cur]],
                reg_wobj[*arg3, r, item, cur],
            )
        )
        g.reg_obj2[*arg3, r, "IRE"] = g.get_parameter(f"{arg1}REG_IREC")[*arg3, r]

    def exec22(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v
        cst_invc = g.get_parameter(f"{arg1}CST_INVC")

        # * Annualized investment costs
        g.nv_actl.setRecords(None)
        project(source=cst_invc, target=g.Putit)
        g.nv_actl[*arg3, r, t, p, g.Annual].where[g.Putit[*arg3, r, t, p]] = Sum(
            Domain(g.Yk[t, v], g.Sysinv).where[cst_invc[*arg3, r, v, t, p, g.Sysinv]],
            cst_invc[*arg3, r, v, t, p, g.Sysinv],
        )

    def exec23(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v
        cst_invx = g.get_parameter(f"{arg1}CST_INVX")

        # * Annualized investment taxes/subsidies
        g.nv_actl.setRecords(None)
        project(source=cst_invx, target=g.Putit)
        g.nv_actl[*arg3, r, t, p, g.Annual].where[g.Putit[*arg3, r, t, p]] = Sum(
            Domain(g.Yk[t, v], g.Sysinv).where[cst_invx[*arg3, r, v, t, p, g.Sysinv]],
            cst_invx[*arg3, r, v, t, p, g.Sysinv],
        )

    def exec24(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, cur = g.r, g.t, g.p, g.cur

        # * Total salvage value at EOH+1
        g.nv_actl.setRecords(None)
        g.nv_actl[*arg3, r, g.tt[g.Miyr1], p, g.Annual] = sparse(
            Sum(
                [g.Rtp[r, t, p], g.Rdcur[r, cur]],
                g.get_parameter(f"{arg1}PAR_OBJSAL")[*arg3, r, t, p, cur]
                * (1 / g.obj_dceoh[r, cur]),
            )
        )

    def exec25(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v

        # * Annualized decommissioning costs
        g.nv_actl.setRecords(None)
        g.nv_actl[*arg3, r, t, p, g.Annual] = sparse(
            Sum(
                g.RtpCptyr[r, v, t, p],
                g.get_parameter(f"{arg1}CST_DECC")[*arg3, r, v, t, p],
            )
        )

    def exec26(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v
        cst_fixc = g.get_parameter(f"{arg1}CST_FIXC")

        # * Annualized fixed costs
        g.nv_actl.setRecords(None)
        project(source=cst_fixc, target=g.Putit)
        g.nv_actl[*arg3, r, t, p, g.Annual].where[g.Putit[*arg3, r, t, p]] = Sum(
            g.Yk[t, v].where[cst_fixc[*arg3, r, v, t, p]],
            cst_fixc[*arg3, r, v, t, p],
        )

    def exec27(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v
        cst_fixx = g.get_parameter(f"{arg1}CST_FIXX")

        # * Annualized fixed taxes/subsidies
        g.nv_actl.setRecords(None)
        project(source=cst_fixx, target=g.Putit)
        g.nv_actl[*arg3, r, t, p, g.Annual].where[g.Putit[*arg3, r, t, p]] = Sum(
            g.Yk[t, v].where[cst_fixx[*arg3, r, v, t, p]],
            cst_fixx[*arg3, r, v, t, p],
        )

    def exec28(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, v = g.r, g.t, g.p, g.v
        cst_actc = g.get_parameter(f"{arg1}CST_ACTC")

        # * Annualized activity costs
        g.nv_actl.setRecords(None)
        project(source=cst_actc, target=g.Putit)
        g.nv_actl[*arg3, r, t, p, g.Annual].where[g.Putit[*arg3, r, t, p]] = Sum(
            Domain(g.Yk[t, v], g.rpm).where[cst_actc[*arg3, r, v, t, p, g.rpm]],
            cst_actc[*arg3, r, v, t, p, g.rpm],
        )

    def exec29(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, v = g.r, g.t, g.p, g.c, g.v
        cst_floc = g.get_parameter(f"{arg1}CST_FLOC")

        # * Annualized flow costs
        g.nv_flol.setRecords(None)
        project(source=cst_floc, target=g.Puti7)
        g.nv_flol[*arg3, r, t, p, c, g.Annual].where[g.Puti7[*arg3, r, t, p, c]] = Sum(
            g.Yk[t, v].where[cst_floc[*arg3, r, v, t, p, c]],
            cst_floc[*arg3, r, v, t, p, c],
        )

    def exec30(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, v = g.r, g.t, g.p, g.c, g.v
        cst_flox = g.get_parameter(f"{arg1}CST_FLOX")

        # * Annualized flow taxes/subsidies
        g.nv_flol.setRecords(None)
        project(source=cst_flox, target=g.Puti7)
        g.nv_flol[*arg3, r, t, p, c, g.Annual].where[g.Puti7[*arg3, r, t, p, c]] = Sum(
            g.Yk[t, v].where[cst_flox[*arg3, r, v, t, p, c]],
            cst_flox[*arg3, r, v, t, p, c],
        )

    def exec31(self: SolputtaAns, arg1: str, arg3: tuple[Alias | Set, ...]) -> None:
        g = self.tc
        r, t, p, c, v = g.r, g.t, g.p, g.c, g.v
        cst_irec = g.get_parameter(f"{arg1}CST_IREC")

        # * Annualized implied trade costs
        g.nv_flol.setRecords(None)
        project(source=cst_irec, target=g.Puti7)
        g.nv_flol[*arg3, r, t, p, c, g.Annual].where[g.Puti7[*arg3, r, t, p, c]] = Sum(
            g.Yk[t, v].where[cst_irec[*arg3, r, v, t, p, c]],
            cst_irec[*arg3, r, v, t, p, c],
        )
