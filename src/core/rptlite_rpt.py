# rptlite_rpt.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * RPTLITE.rpt is the main driver for the light-weight report writer for TIMES
# *   %1 - mod or v# for the source code to be used
# *=============================================================================*

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from gamspy import Alias, If, Loop, Number, Parameter, Set, Sum, sparse
from gamspy.math import project

from core.base_class import GamsClass
from core.cost_ann_rpt import CostAnnRptConfig, cost_ann_rpt, cost_ann_rpt_GP
from core.par_uc_rpt import (
    ParUcRptConfig,
    declare_par_uc_rpt_params,
    par_uc_rpt,
    par_uc_rpt_GP,
)
from core.rpt_obj_rpt import RptObjRptConfig, rpt_obj_rpt, rpt_obj_rpt_GP
from core.rptmisc_rpt import RptmiscRptConfig, rptmisc_rpt, rptmisc_rpt_GP
from core.sol_flo_red import SolFloRedConfig, sol_flo_red, sol_flo_red_GP
from core.sol_ire_rpt import SolIreRptConfig, sol_ire_rpt, sol_ire_rpt_GP
from core.solsetv_v3 import SolsetvV3
from core.solsysd_v3 import SolsysdSysucConfig, SolsysdV3
from core.utils import (
    SET_OR_ALIAS,
    SowGPType,
    add_records,
    apply_v_scope,
    resolve_ctst,
    set_tpulse,
    set_tpulse_GP,
    str_repr_for_gms,
)
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


# rptlite.rpt:143-144: $BATINCLUDE sol_flo.red PAR_FLO '' .L / M .M - both
# calls leave sol_flo.red's %4 blank, single source of truth for every
# caller (RptliteRpt._label_report, solve_stc.py) that must resolve V
# (sol_flo.red:11's SET%4 V VAR) before reaching rptlite_rpt_part1, which
# has no env access of its own to do it.
SOL_FLO_RED_V_SCOPE = "SCOPED"


@dataclass
class RptliteRptConfig:
    # %1 - prefix for the SOW-specific parameter names, e.g. "S" ("NO" after
    #      the $SHIFT below moves %4 into %1)
    arg1: Literal["", "S", "NO"] = ""
    # %2 - leading index of the %1-prefixed declarations, e.g. (WW,)
    arg2: tuple[Alias] | tuple[()] = ()
    # %3 - leading index of the %1-prefixed references, e.g. ("1",) or (ALLSOW,)
    arg3: tuple[Set | Alias | Literal["1"], ...] | tuple[()] = ()
    # %4 - "NO" jumps straight to the REPORT block
    arg4: Literal["", "NO"] = ""


class RptliteRpt(GamsClass):
    """Translation unit for rptlite.rpt."""

    module_name: str = "rptlite_rpt"
    gams_source: str = "rptlite.rpt"

    def __init__(
        self, tc: TimesModelClass, env: CompileEnvironment, config: RptliteRptConfig
    ):
        self.env = env.fork()
        self.tc = tc
        self.config = config
        self._sub_modules = {}
        self.compile()

    def compile(self) -> None:
        g = self.tc
        m = g.container
        cc = self.config

        # $IF NOT %SOLVEDA%==1 $SHIFT SHIFT SHIFT
        if self.env.solveda != "1":
            cc.arg1 = cc.arg4
            cc.arg2 = ()
            cc.arg3 = ()
            cc.arg4 = ""

        if cc.arg4 == "NO":
            self._label_report(cc=cc)
            return

        # $BATINCLUDE solsysd.v3 SYSUC ! '%SYSPREFIX%' ...
        sysuc_mapped_labels = (
            "VAR",
            "VARX",
            "INV",
            "INVX",
            "INV+",
            "INVX+",
            "FIX",
            "FIXX",
            "IRE",
            "COM",
            "ACT",
            "FLO",
            "ELS",
            "DAM",
            "DAS",
            "DAM-EXT+",
        )
        # $BATINCLUDE solsysd.v3 SYSUC ,% '%SYSPREFIX%' ...
        sysuc_unmapped_labels = (
            "INSTCAP",
            "LUMPINV",
            "LUMPIX",
            "COST",
            "CGAP",
            "GGAP",
            "RNGLO",
            "RNGUP",
            "RATIO",
            "GRATIO",
            "LEVCOST",
        )
        self.include(
            SolsysdV3(
                self.tc,
                self.env,
                SolsysdSysucConfig(
                    map=True,
                    set_prefix=self.env.sysprefix,
                    labels=sysuc_mapped_labels,
                ),
            )
        )
        self.include(
            SolsysdV3(
                self.tc,
                self.env,
                SolsysdSysucConfig(
                    map=False,
                    set_prefix=self.env.sysprefix,
                    labels=sysuc_unmapped_labels,
                ),
            )
        )

        # ALIAS(ALLSOW,WW); rptmain_mod.py declares it earlier for its own
        # RptliteRpt, but rptmain.mod can skip that include (e.g. DEFINED VAR_NTX)
        if g.ww is None:
            g.ww = Alias(m, name="WW", alias_with=g.allsow)

        if self.env.is_set("rpt_opt"):
            if g.rpt_opt is not None:
                add_records(g.rpt_opt, self.env.rpt_opt)
            else:
                g.rpt_opt = Parameter(m, name="RPT_OPT", records=self.env.rpt_opt)

        if self.env.rpt_flots == "COM":
            self.tc.enqueue(self.exec1)

        self.tc.enqueue(self.exec2)

        (
            j,
            r,
            allyear,
            p,
            cur,
            ll,
            t,
            c,
            ts,
            reg,
            com,
            prc,
            bd,
            year,
            sysuc,
            io,
            s,
            item,
            cg,
            ie,
            allr,
            ucn,
            costagg,
            ucgrptype,
        ) = (
            g.j,
            g.r,
            g.allyear,
            g.p,
            g.cur,
            g.ll,
            g.t,
            g.c,
            g.ts,
            g.Reg,
            g.Com,
            g.prc,
            g.bd,
            g.year,
            g.sysuc,
            g.io,
            g.s,
            g.item,
            g.cg,
            g.ie,
            g.allr,
            g.ucn,
            g.costagg,
            g.ucgrptype,
        )

        g.rtp_obj = Parameter(m, name="RTP_OBJ", domain=[j, r, allyear, p, cur])
        g.rtp_npv = Parameter(m, name="RTP_NPV", domain=[j, r, allyear, p, cur])
        g.par_actc = Parameter(m, name="PAR_ACTC", domain=[j, r, ll, t, p, c, cur])
        g.par_floc = Parameter(m, name="PAR_FLOC", domain=[j, r, ll, t, p, c, cur])
        g.par_comc = Parameter(m, name="PAR_COMC", domain=[j, r, t, c, cur])
        g.par_rpmx = Parameter(m, name="PAR_RPMX", domain=[r, p, j, ll, t, c, cur])
        g.par_rcmx = Parameter(m, name="PAR_RCMX", domain=[r, c, j, t, cur])
        g.par_objcap = Parameter(m, name="PAR_OBJCAP", domain=[r, allyear, p, cur])
        g.par_xpri = Parameter(m, name="PAR_XPRI", domain=[r, t, p, c, ts, reg, com])
        g.coef_objinv = Parameter(m, name="COEF_OBJINV", domain=[r, allyear, prc])
        if not g.declared(g.coef_obinv):
            g.coef_obinv = Parameter(m, name="COEF_OBINV", domain=[r, allyear, p, cur])
        if not g.declared(g.coef_obfix):
            g.coef_obfix = Parameter(m, name="COEF_OBFIX", domain=[r, allyear, p, cur])
        if not g.declared(g.coef_crf):
            g.coef_crf = Parameter(m, name="COEF_CRF", domain=[r, allyear, p, cur])
        g.var_ncaprng = Parameter(m, name="VAR_NCAPRNG", domain=[r, allyear, p, bd])
        g.cstvnt = Parameter(m, name="CSTVNT", domain=[j, r, ll, year, p, sysuc])
        g.cstvpj = Parameter(m, name="CSTVPJ", domain=[r, ll, p, j, sysuc, year])
        g.f_vio = Parameter(m, name="F_VIO", domain=[r, allyear, t, p, io])
        g.f_ios = Parameter(m, name="F_IOS", domain=[r, allyear, t, p, c, s])
        g.f_inout = Parameter(m, name="F_INOUT", domain=[r, allyear, t, p, c, io])
        g.f_inouts = Parameter(m, name="F_INOUTS", domain=[r, allyear, t, p, c, s, io])
        g.reg_obj = Parameter(m, name="REG_OBJ", domain=[reg])
        g.bc_invact = Parameter(m, name="BC_INVACT", domain=[r, allyear, ll, prc, s])
        g.bc_invtot = Parameter(m, name="BC_INVTOT", domain=[r, allyear, prc])
        g.val_flo = Parameter(m, name="VAL_FLO", domain=[r, allyear, ll, prc, c])
        g.par_rtcs = Parameter(m, name="PAR_RTCS", domain=[r, t, c, s])
        g.par_top = Parameter(m, name="PAR_TOP", domain=[r, t, p, c, io])

        g.NcapYes = Set(m, name="NCAP_YES", domain=[r, allyear, p])
        g.FIoset = Set(m, name="F_IOSET", domain=[r, allyear, t, p, c, s, io])
        g.Rvtpc = Set(m, name="RVTPC", domain=[r, allyear, t, p, c])
        g.Rttc = Set(m, name="RTTC", domain=[r, allyear, c])
        g.pastcv = Set(m, name="PASTCV", records=["0", "€"])
        rpm = g.rpm = Set(m, name="RPM", records=["-", "+"])
        g.Rnglim = Set(m, name="RNGLIM", domain=[sysuc])
        g.Sysinv = Set(m, name="SYSINV", domain=[sysuc])
        g.Sucmap = Set(
            m,
            name="SUCMAP",
            domain=[j, sysuc],
            records=[
                ("2", f"{self.env.sysprefix}LUMPINV"),
                ("2", f"{self.env.sysprefix}INV+"),
                ("1", f"{self.env.sysprefix}LUMPIX"),
                ("1", f"{self.env.sysprefix}INVX+"),
            ],
        )
        g.Rngmap = Set(
            m,
            name="RNGMAP",
            domain=[sysuc, bd],
            records=[
                (f"{self.env.sysprefix}RNGLO", "LO"),
                (f"{self.env.sysprefix}RNGUP", "UP"),
            ],
        )

        self.tc.enqueue(self.exec3)

        g.objval_1 = Parameter(m, name="OBJVAL_1", records=0)
        g.objval_2 = Parameter(m, name="OBJVAL_2", records=0)

        g.sysone = Parameter(
            m, name="SYSONE", domain=[sysuc], records=[(f"{self.env.sysprefix}INV", 1)]
        )
        g.sysplit = Parameter(m, name="SYSPLIT", domain=[sysuc])

        arg1 = cc.arg1
        g.set_parameter(
            name=f"{arg1}CST_PVC",
            parameter=Parameter(
                m, name=f"{arg1}CST_PVC", domain=[*cc.arg2, sysuc, r, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_PVP",
            parameter=Parameter(
                m, name=f"{arg1}CST_PVP", domain=[*cc.arg2, sysuc, r, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}F_IN",
            parameter=Parameter(
                m, name=f"{arg1}F_IN", domain=[*cc.arg2, r, allyear, t, p, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}F_OUT",
            parameter=Parameter(
                m, name=f"{arg1}F_OUT", domain=[*cc.arg2, r, allyear, t, p, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}P_OUT",
            parameter=Parameter(
                m, name=f"{arg1}P_OUT", domain=[*cc.arg2, r, t, p, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}AGG_OUT",
            parameter=Parameter(
                m, name=f"{arg1}AGG_OUT", domain=[*cc.arg2, r, t, c, ts]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_ACTL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_ACTL", domain=[*cc.arg2, r, ll, ll, p, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_ACTM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_ACTM", domain=[*cc.arg2, r, ll, ll, p, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_PASTI",
            parameter=Parameter(
                m, name=f"{arg1}PAR_PASTI", domain=[*cc.arg2, r, t, p, item]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CAPL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_CAPL", domain=[*cc.arg2, r, year, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CAPM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_CAPM", domain=[*cc.arg2, r, year, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CAPBD",
            parameter=Parameter(
                m, name=f"{arg1}PAR_CAPBD", domain=[*cc.arg2, r, year, p, bd]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CUMRET",
            parameter=Parameter(
                m, name=f"{arg1}PAR_CUMRET", domain=[*cc.arg2, r, year, year, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_NCAPL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_NCAPL", domain=[*cc.arg2, r, allyear, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_NCAPM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_NCAPM", domain=[*cc.arg2, r, allyear, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_NCAPR",
            parameter=Parameter(
                m, name=f"{arg1}PAR_NCAPR", domain=[*cc.arg2, r, allyear, p, item]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_OBJSAL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_OBJSAL", domain=[*cc.arg2, r, allyear, p, cur]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_COMPRDL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_COMPRDL", domain=[*cc.arg2, r, allyear, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_COMPRDM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_COMPRDM", domain=[*cc.arg2, r, allyear, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_COMNETL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_COMNETL", domain=[*cc.arg2, r, allyear, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_COMNETM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_COMNETM", domain=[*cc.arg2, r, allyear, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_COMBALEM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_COMBALEM", domain=[*cc.arg2, r, allyear, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_COMBALGM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_COMBALGM", domain=[*cc.arg2, r, allyear, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_IPRIC",
            parameter=Parameter(
                m, name=f"{arg1}PAR_IPRIC", domain=[*cc.arg2, r, allyear, p, c, ts, ie]
            ),
        )

        g.set_parameter(
            name=f"{arg1}PAR_PEAKM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_PEAKM", domain=[*cc.arg2, r, allyear, cg, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_UCSL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_UCSL", domain=[*cc.arg2, ucn, "*", "*", "*"]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_UCSM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_UCSM", domain=[*cc.arg2, ucn, "*", "*", "*"]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_UCMRK",
            parameter=Parameter(
                m, name=f"{arg1}PAR_UCMRK", domain=[*cc.arg2, r, t, item, c, s]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_UCMAX",
            parameter=Parameter(
                m, name=f"{arg1}PAR_UCMAX", domain=[*cc.arg2, ucn, allr, item, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CUMFLOL",
            parameter=Parameter(
                m, name=f"{arg1}PAR_CUMFLOL", domain=[*cc.arg2, r, p, c, ll, ll]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CUMFLOM",
            parameter=Parameter(
                m, name=f"{arg1}PAR_CUMFLOM", domain=[*cc.arg2, r, p, c, ll, ll]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_CUMCST",
            parameter=Parameter(
                m, name=f"{arg1}PAR_CUMCST", domain=[*cc.arg2, r, ll, ll, costagg, cur]
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_UCRTP",
            parameter=Parameter(
                m, name=f"{arg1}PAR_UCRTP", domain=[*cc.arg2, ucn, r, t, p, ucgrptype]
            ),
        )
        # `//` data statements make these DEFINED for solsysd.v3's $IF DEFINED
        g.reg_wobj = Parameter(m, name="REG_WOBJ", domain=[reg, item, cur])
        g.register_assignment(g.reg_wobj)
        g.set_parameter(
            name=f"{arg1}REG_WOBJ",
            parameter=Parameter(
                m, name=f"{arg1}REG_WOBJ", domain=[*cc.arg2, reg, item, cur]
            ),
        )
        g.register_assignment(g.get_parameter(f"{arg1}REG_WOBJ"))
        g.set_parameter(
            name=f"{arg1}REG_IREC",
            parameter=Parameter(m, name=f"{arg1}REG_IREC", domain=[*cc.arg2, reg]),
        )
        g.set_parameter(
            name=f"{arg1}REG_ACOST",
            parameter=Parameter(
                m, name=f"{arg1}REG_ACOST", domain=[*cc.arg2, r, allyear, item]
            ),
        )
        g.register_assignment(g.get_parameter(f"{arg1}REG_ACOST"))
        g.set_parameter(
            name=f"{arg1}CST_INVC",
            parameter=Parameter(
                m, name=f"{arg1}CST_INVC", domain=[*cc.arg2, r, allyear, t, p, sysuc]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_INVX",
            parameter=Parameter(
                m, name=f"{arg1}CST_INVX", domain=[*cc.arg2, r, allyear, t, p, sysuc]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_DECC",
            parameter=Parameter(
                m, name=f"{arg1}CST_DECC", domain=[*cc.arg2, r, allyear, t, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_FIXC",
            parameter=Parameter(
                m, name=f"{arg1}CST_FIXC", domain=[*cc.arg2, r, allyear, t, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_FIXX",
            parameter=Parameter(
                m, name=f"{arg1}CST_FIXX", domain=[*cc.arg2, r, allyear, t, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_ACTC",
            parameter=Parameter(
                m, name=f"{arg1}CST_ACTC", domain=[*cc.arg2, r, allyear, t, p, rpm]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_FLOC",
            parameter=Parameter(
                m, name=f"{arg1}CST_FLOC", domain=[*cc.arg2, r, allyear, t, p, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_FLOX",
            parameter=Parameter(
                m, name=f"{arg1}CST_FLOX", domain=[*cc.arg2, r, allyear, t, p, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_IREC",
            parameter=Parameter(
                m, name=f"{arg1}CST_IREC", domain=[*cc.arg2, r, allyear, t, p, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_COMC",
            parameter=Parameter(
                m, name=f"{arg1}CST_COMC", domain=[*cc.arg2, r, allyear, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_COMX",
            parameter=Parameter(
                m, name=f"{arg1}CST_COMX", domain=[*cc.arg2, r, allyear, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_COME",
            parameter=Parameter(
                m, name=f"{arg1}CST_COME", domain=[*cc.arg2, r, allyear, c]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_SALV",
            parameter=Parameter(
                m, name=f"{arg1}CST_SALV", domain=[*cc.arg2, r, allyear, p]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_TIME",
            parameter=Parameter(
                m, name=f"{arg1}CST_TIME", domain=[*cc.arg2, r, allyear, s, sysuc]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CAP_NEW",
            parameter=Parameter(
                m, name=f"{arg1}CAP_NEW", domain=[*cc.arg2, r, allyear, p, t, sysuc]
            ),
        )
        # * Damage cost and custom parameters
        g.set_parameter(
            name=f"{arg1}DAM_OBJ",
            parameter=Parameter(
                m, name=f"{arg1}DAM_OBJ", domain=[*cc.arg2, r, t, c, cur]
            ),
        )
        g.set_parameter(
            name=f"{arg1}CST_DAM",
            parameter=Parameter(
                m,
                name=f"{arg1}CST_DAM",
                domain=[*cc.arg2, reg, t, com],
                description="Damage costs",
            ),
        )
        g.set_parameter(
            name=f"{arg1}PAR_EOUT",
            parameter=Parameter(
                m,
                name=f"{arg1}PAR_EOUT",
                domain=[*cc.arg2, r, allyear, t, p, c],
            ),
        )

        self.tc.enqueue(self.exec4, ctst=self.env.ctst)

        if self.env.sensis.upper() == "YES":
            self.include(SolsetvV3(self.tc, self.env))

        self.tc.enqueue(self.exec5)

        if self.env.solveda == "1":
            return

        self._label_report(cc=cc)

    def _label_report(self, cc: RptliteRptConfig) -> None:
        if self.env.var_uc != "YES":
            declare_par_uc_rpt_params(self.tc)

        # Snapshot V (sol_flo.red:11's SET%4 V VAR) right before the enqueue
        # below, matching sol_flo_red.py's own SolFloRed.compile().
        apply_v_scope(self.env, SOL_FLO_RED_V_SCOPE, self.env.var)

        self.tc.enqueue(
            self.exec_label_report,
            config=cc,
            sow=self.env.sow_GP,
            sysprefix=self.env.sysprefix,
            sensis=self.env.sensis,
            var_uc=self.env.var_uc,
            stages=self.env.stages,
            obmac=self.env.obmac,
            abs_=self.env.abs,
            var=self.env.var,
            v=self.env.v,
            pgprim=self.env.pgprim,
            rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
            etl=self.env.etl,
            capjd=self.env.capjd_GP,
            capwd=self.env.capwd_GP,
            timesed=self.env.timesed,
            obj=self.env.obj,
            varcost=self.env.varcost,
            vnret_defined=self.tc.defined("VNRET"),
            invlif=self.env.invlif,
            anncost=self.env.anncost,
            varv=self.env.varv_GP,
            sws=self.env.sws_GP,
            varm=self.env.varm_GP,
            obj_combal_defined=self.tc.defined("OBJ_COMBAL"),
            vart=self.env.vart_GP,
            micro=self.env.micro,
            mi_agc_defined=self.tc.defined("MI_AGC"),
            cufscal=self.env.cufscal,
            eq=self.env.eq,
            rpt_flots=self.env.rpt_flots,
            solans=self.env.solans,
            bencost=self.env.bencost,
            discshift=self.env.discshift,
            eqe_ucrtp_defined=self.tc.defined("EQE_UCRTP"),
            eq_g_ucmax_not_defined=not self.tc.defined(f"{self.env.eq}G_UCMAX"),
        )

    def exec_label_report(
        self: RptliteRpt,
        config: RptliteRptConfig,
        sow: SowGPType,
        sysprefix: str,
        sensis: str,
        var_uc: str,
        stages: str,
        obmac: str,
        abs_: str,
        var: str,
        v: str,
        pgprim: str,
        rtp_ffcs_defined: bool,
        etl: str,
        capjd: ImplicitParameter | Number,
        capwd: ImplicitParameter | Number,
        timesed: str,
        obj: str,
        varcost: str,
        vnret_defined: bool,
        invlif: str,
        anncost: str,
        varv: tuple[str, ImplicitSet | None],
        sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
        varm: tuple[str, ImplicitSet | None],
        obj_combal_defined: bool,
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        micro: str,
        mi_agc_defined: bool,
        cufscal: int,
        eq: str,
        rpt_flots: str,
        solans: str,
        bencost: str,
        discshift: float,
        eqe_ucrtp_defined: bool,
        eq_g_ucmax_not_defined: bool,
    ) -> None:
        rptlite_rpt_GP(
            g=self.tc,
            config=config,
            sow=sow,
            sysprefix=sysprefix,
            sensis=sensis,
            var_uc=var_uc,
            stages=stages,
            obmac=obmac,
            abs_=abs_,
            var=var,
            v=v,
            pgprim=pgprim,
            rtp_ffcs_defined=rtp_ffcs_defined,
            etl=etl,
            capjd=capjd,
            capwd=capwd,
            timesed=timesed,
            obj=obj,
            varcost=varcost,
            vnret_defined=vnret_defined,
            invlif=invlif,
            anncost=anncost,
            varv=varv,
            sws=sws,
            varm=varm,
            obj_combal_defined=obj_combal_defined,
            vart=vart,
            micro=micro,
            mi_agc_defined=mi_agc_defined,
            cufscal=cufscal,
            eq=eq,
            rpt_flots=rpt_flots,
            solans=solans,
            bencost=bencost,
            discshift=discshift,
            eqe_ucrtp_defined=eqe_ucrtp_defined,
            eq_g_ucmax_not_defined=eq_g_ucmax_not_defined,
        )

    def exec1(self: RptliteRpt) -> None:
        self.tc.rpt_opt["FLO", "1"] = 1

    def exec2(self: RptliteRpt) -> None:
        g = self.tc

        rpt_opt, item, j = g.rpt_opt, g.item, g.j

        rpt_opt[item, j].where[rpt_opt[item, j] == 0] = 0
        rpt_opt["FLO", "1"].where[rpt_opt["FLO", "3"]] = 1

    def exec3(self: RptliteRpt) -> None:
        g = self.tc
        project(source=g.Rngmap, target=g.Rnglim)

    def exec4(self: RptliteRpt, ctst: Literal["", "**EPS", "**0", "1"]) -> None:
        """
        Prepare some sets and parameters that can be used for all SOW
        """
        g = self.tc
        number = resolve_ctst(Number(0), ctst)
        # ctst = float(self.env.ctst) if self.env.ctst else 0
        p, v, r, salv_inv, cur, objVflo, c, com, ie, ts, io, t = (
            g.p,
            g.v,
            g.r,
            g.salv_inv,
            g.cur,
            g.ObjVflo,
            g.c,
            g.Com,
            g.ie,
            g.ts,
            g.io,
            g.t,
        )

        salv_inv[g.ObjSums[g.r, g.Pastmile[v], p], v] = Sum(
            g.ObjIcur[r, v, p, g.cur].where[g.obj_pasti[r, v, p, cur]],
            salv_inv[r, v, p, v]
            * (g.ncap_pasti[r, v, p] / g.obj_pasti[r, v, p, cur])
            * (1.0 - number),
        )
        # * Hold on to costs

        objVflo[r, p, c, cur, g.UcCost].where[~g.Rdcur[r, cur]] = False
        sparseExpression = objVflo[r, p, c, cur, "SUB"]
        objVflo[r, p, c, cur, "TAX"].where[sparseExpression] = sparseExpression

        g.Sysinv[g.sysuc].where[g.sysone[g.sysuc]] = g.sysone[g.sysuc]

        # * Hold on to auxliary flows and past investments
        with Loop(g.RpcIre[r, p, com, ie]):
            g.FIoset[g.RtpVintyr[r, v, t, p], c, ts, io].where[
                (
                    g.RpcsVar[r, p, com, ts].where[
                        g.ire_flosum[r, t, p, com, ts, ie, c, io]
                    ]
                )
            ] = g.Rc[r, c]

    def exec5(self: RptliteRpt) -> None:
        self.tc.coef_rtp.setRecords(None)


def rptlite_rpt(
    *,
    config: RptliteRptConfig,
    sow: str,
    sysprefix: str,
    sensis: str,
    var_uc: str,
    stages: str,
    obmac: str,
    abs_: str,
    var: str,
    v: str,
    pgprim: str,
    rtp_ffcs_defined: bool,
    etl: str,
    capjd: str,
    capwd: str,
    timesed: str,
    obj: str,
    varcost: str,
    vnret_defined: bool,
    invlif: str,
    anncost: str,
    varv: str,
    sws: str,
    varm: str,
    obj_combal_defined: bool,
    vart: str,
    micro: str,
    mi_agc_defined: bool,
    cufscal: str,
    model_status: str,
    eq: str,
    rpt_flots: str,
    solans: str,
    bencost: str,
    mx: str,
    discshift: float,
    eqe_ucrtp_defined: bool,
    eq_g_ucmax_not_defined: bool,
) -> str:
    """Legacy GAMS text of the rptlite.rpt REPORT block, cost_ann.rpt included.

    Kept for solve.stc, which embeds the whole block into a GAMS ``LOOP`` it
    builds itself. :class:`RptliteRpt` runs the native :func:`rptlite_rpt_GP`
    instead, which mirrors this function statement by statement.

    TODO: drop once solve.stc is translated.
    """
    arg1 = config.arg1
    arg3 = str_repr_for_gms(config.arg3)

    return (
        rptlite_rpt_part1(
            sow=sow,
            v=v,
            pgprim=pgprim,
            rtp_ffcs_defined=rtp_ffcs_defined,
            mx=mx,
        )
        + rpt_obj_rpt(
            arg1=arg1,
            arg2=arg3,
            arg3=sow,
            arg4=sysprefix,
            stages=stages,
            sysprefix=sysprefix,
            etl=etl,
            capjd=capjd,
            capwd=capwd,
            var=var,
            varv=varv,
            varm=varm,
            sws=sws,
            pgprim=pgprim,
            bencost=bencost,
            timesed=timesed,
            obj=obj,
            varcost=varcost,
            discshift=discshift,
            vnret_defined=vnret_defined,
        )
        + "\n* Calculation of annual costs\n"
        + cost_ann_rpt(
            arg1=arg1,
            arg2=arg3,
            stages=stages,
            etl=etl,
            invlif=invlif,
            anncost=anncost,
            sysprefix=sysprefix,
            pgprim=pgprim,
            tpulse=set_tpulse(varcost=varcost, obj=obj) + "*",
            is_vnret_defined=vnret_defined,
            varv=varv,
            sws=sws,
            varm=varm,
            is_obj_combal_defined=obj_combal_defined,
            sow=sow,
            var=var,
            vart=vart,
            micro=micro,
            is_mi_agc_defined=mi_agc_defined,
        )
        + rptlite_rpt_part2(
            config=config,
            sow=sow,
            sysprefix=sysprefix,
            sensis=sensis,
            var_uc=var_uc,
            stages=stages,
            obmac=obmac,
            abs_=abs_,
            var=var,
            vnret_defined=vnret_defined,
            sws=sws,
            vart=vart,
            cufscal=cufscal,
            model_status=model_status,
            eq=eq,
            rpt_flots=rpt_flots,
            solans=solans,
            eqe_ucrtp_defined=eqe_ucrtp_defined,
            eq_g_ucmax_not_defined=eq_g_ucmax_not_defined,
        )
    )


def rptlite_rpt_GP(
    *,
    g: TimesModelClass,
    config: RptliteRptConfig,
    sow: SowGPType,
    sysprefix: str,
    sensis: str,
    var_uc: str,
    stages: str,
    obmac: str,
    abs_: str,
    var: str,
    v: str,
    pgprim: str,
    rtp_ffcs_defined: bool,
    etl: str,
    capjd: ImplicitParameter | Number,
    capwd: ImplicitParameter | Number,
    timesed: str,
    obj: str,
    varcost: str,
    vnret_defined: bool,
    invlif: str,
    anncost: str,
    varv: tuple[str, ImplicitSet | None],
    sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
    varm: tuple[str, ImplicitSet | None],
    obj_combal_defined: bool,
    vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
    micro: str,
    mi_agc_defined: bool,
    cufscal: int,
    eq: str,
    rpt_flots: str,
    solans: str,
    bencost: str,
    discshift: float,
    eqe_ucrtp_defined: bool,
    eq_g_ucmax_not_defined: bool,
) -> None:
    """Native variant of :func:`rptlite_rpt`: the rptlite.rpt REPORT block."""
    sensis_yes = sensis.upper() == "YES"
    var_uc_yes = var_uc == "YES"
    stages_yes = stages == "YES"
    abs_yes = abs_.upper() == "YES"
    arg1 = config.arg1
    arg3 = config.arg3

    # *------------------------------------------------------------------------------
    # * Reports based on SOW-specific values
    # *------------------------------------------------------------------------------
    # * Calculation of solution values for (due to reduction) substituted flows
    # *------------------------------------------------------------------------------
    g.par_flo.setRecords(None)
    g.par_flom.setRecords(None)

    sol_flo_red_GP(
        g=g,
        config=SolFloRedConfig(arg1="PAR_FLO", arg2="", arg3=".L"),
        v=v,
        pgprim=pgprim,
        sow=sow,
        rtp_ffcs_defined=rtp_ffcs_defined,
    )
    sol_flo_red_GP(
        g=g,
        config=SolFloRedConfig(arg1="PAR_FLO", arg2="M", arg3=".M"),
        v=v,
        pgprim=pgprim,
        sow=sow,
        rtp_ffcs_defined=rtp_ffcs_defined,
    )
    sol_ire_rpt_GP(
        g=g,
        config=SolIreRptConfig(),
        v=v,
        sow=sow,
        rtp_ffcs_defined=rtp_ffcs_defined,
    )

    # *------------------------------------------------------------------------------
    # * Objective function
    # *------------------------------------------------------------------------------
    g.coef_objinv.setRecords(None)

    rpt_obj_rpt_GP(
        g=g,
        cc=RptObjRptConfig(arg1=arg1, arg2=arg3, arg3=sow, arg4=sysprefix),
        stages=stages,
        sysprefix=sysprefix,
        etl=etl,
        capjd=capjd,
        capwd=capwd,
        var=var,
        varv=varv,
        varm=varm,
        sws=sws,
        pgprim=pgprim,
        bencost=bencost,
        timesed=timesed,
        obj=obj,
        varcost=varcost,
        discshift=discshift,
        is_vnret_defined=vnret_defined,
    )

    # * Calculation of annual costs
    cost_ann_rpt_GP(
        g=g,
        cc=CostAnnRptConfig(arg1=arg1, arg2=arg3),
        stages=stages,
        etl=etl,
        invlif=invlif,
        anncost=anncost,
        sysprefix=sysprefix,
        pgprim=pgprim,
        tpulse_GP=set_tpulse_GP(g=g, varcost=varcost, obj=obj),
        is_vnret_defined=vnret_defined,
        varv=varv,
        sws=sws,
        varm=varm,
        is_obj_combal_defined=obj_combal_defined,
        sow=sow,
        var=var,
        vart=vart,
        micro=micro,
        is_mi_agc_defined=mi_agc_defined,
    )

    # * Miscellaneous reportings
    rptmisc_rpt_GP(
        g=g,
        cc=RptmiscRptConfig(arg1=arg1, arg2=arg3, arg3=sow, arg4=sws, arg5=sow),
        var=var,
        cufscal=cufscal,
        sysprefix=sysprefix,
        vart=vart,
        sws=sws,
        sow=sow,
        eq=eq,
        if_defined_vnret=vnret_defined,
        rpt_flots=rpt_flots,
        stages=stages,
        if_defined_eqe_ucrtp=eqe_ucrtp_defined,
        var_uc=var_uc,
        if_not_defined_eq_g_ucmax=eq_g_ucmax_not_defined,
        solans=solans,
    )

    # * Add aggregation levels
    if not sensis_yes:
        agg_out = g.get_parameter(f"{arg1}AGG_OUT")
        with Loop(g.nrgtype):
            g.z[...] = g.rpt_opt[g.nrgtype, "1"]
            with If(g.z):
                g.par_rtcs[g.RtcsVarc[g.r, g.t, g.c, g.s]].where[
                    g.NrgTmap[g.r, g.nrgtype, g.c]
                ] = agg_out[*arg3, g.r, g.t, g.c, g.s] / g.g_yrfr[g.r, g.s] / g.z

    if not var_uc_yes:
        for eq_prefix in ("EQE", "EQG", "EQL"):
            par_uc_rpt_GP(
                g,
                ParUcRptConfig(arg1="SM", arg2=eq_prefix, arg3=arg1, arg4=arg3),
            )

    if stages_yes:
        g.reg_wobj[g.r, g.item, g.cur] = sparse(
            Sum(
                g.w.where[g.sreg_wobj[g.w, g.r, g.item, g.cur]],
                g.sw_prob[g.w] * g.sreg_wobj[g.w, g.r, g.item, g.cur],
            )
        )
    elif stages.upper() != "YES":
        arg1_reg_wobj = g.get_parameter(f"{arg1}REG_WOBJ")
        g.reg_wobj[g.r, g.item, g.cur] = sparse(
            arg1_reg_wobj[*arg3, g.r, g.item, g.cur]
        )

    # $IFI %OBMAC%==YES $ONDOTL: GAMSPy emits $onDotL around every statement

    if abs_yes:
        p_out = g.get_parameter(f"{arg1}P_OUT")
        g.z[...] = g.rpt_opt["RATE", "1"]
        with If(g.z):
            g.Trackpc[g.BsBsc[g.r, g.p, g.c]] = True
            g.Trackpc[g.BsStgp[g.r, g.p], g.c] = sparse(g.bs_rtype[g.r, g.c])
        p_out[*arg3, g.Rtp[g.r, g.t, g.p], g.c, g.s].where[
            g.PrcTs[g.r, g.p, g.s].where[
                g.BsComts[g.r, g.c, g.s].where[g.Trackpc[g.r, g.p, g.c].where[g.z]]
            ]
        ] = (
            Sum(
                g.RtpVintyr[g.r, g.v, g.t, g.p],
                macro.var_bs.var_bsfsp_GP(g.r, g.v, g.t, g.p, g.c, g.s)
                + macro.var_bs.var_bsfnsp_GP(g.r, g.v, g.t, g.p, g.c, g.s),
            )
            * g.prc_capact[g.r, g.p]
            / g.z
        )

    g.Trackpc.setRecords(None)


def rptlite_rpt_part1(
    *,
    sow: str,
    v: str,
    pgprim: str,
    rtp_ffcs_defined: bool,
    mx: str,
) -> str:
    """rptlite.rpt REPORT block up to the $BATINCLUDE of rpt_obj.rpt."""
    return rf"""
*------------------------------------------------------------------------------
* Reports based on SOW-specific values
*------------------------------------------------------------------------------
* Calculation of solution values for (due to reduction) substituted flows
*------------------------------------------------------------------------------
  OPTION CLEAR=PAR_FLO,CLEAR=PAR_FLOM;

{
        sol_flo_red(
            arg1="PAR_FLO",
            arg2="",
            arg3=".L",
            v=v,
            pgprim=pgprim,
            sow=sow,
            rtp_ffcs_defined=rtp_ffcs_defined,
        )
    }
{
        sol_flo_red(
            arg1="PAR_FLO",
            arg2="M",
            arg3=".M",
            v=v,
            pgprim=pgprim,
            sow=sow,
            rtp_ffcs_defined=rtp_ffcs_defined,
        )
    }
{sol_ire_rpt(v=v, sow=sow, mx=mx, rtp_ffcs_defined=rtp_ffcs_defined)}

*------------------------------------------------------------------------------
* Objective function
*------------------------------------------------------------------------------
  OPTION CLEAR=COEF_OBJINV;
"""


def rptlite_rpt_part2(
    *,
    config: RptliteRptConfig,
    sow: str,
    sysprefix: str,
    sensis: str,
    var_uc: str,
    stages: str,
    obmac: str,
    abs_: str,
    var: str,
    vnret_defined: bool,
    sws: str,
    vart: str,
    cufscal: str,
    model_status: str,
    eq: str,
    rpt_flots: str,
    solans: str,
    eqe_ucrtp_defined: bool,
    eq_g_ucmax_not_defined: bool,
) -> str:
    """rptlite.rpt REPORT block from the miscellaneous reportings onwards."""
    sensis_yes = sensis.upper() == "YES"
    var_uc_yes = var_uc == "YES"
    stages_yes = stages == "YES"
    obmac_yes = obmac.upper() == "YES"
    abs_yes = abs_.upper() == "YES"
    arg1 = config.arg1
    arg3 = str_repr_for_gms(config.arg3)

    return rf"""
* Miscellaneous reportings
{
        rptmisc_rpt(
            arg1=arg1,
            arg2=arg3,
            arg3=sow,
            arg4=sws,
            arg5=sow,
            var=var,
            cufscal=cufscal,
            sysprefix=sysprefix,
            model_status=model_status,
            vart=vart,
            sws=sws,
            eq=eq,
            if_defined_vnret=vnret_defined,
            rpt_flots=rpt_flots,
            stages=stages,
            if_defined_eqe_ucrtp=eqe_ucrtp_defined,
            var_uc=var_uc,
            if_not_defined_eq_g_ucmax=eq_g_ucmax_not_defined,
            solans=solans,
        )
    }

* Add aggregation levels
{
        rf'''LOOP(NRG_TYPE,Z=RPT_OPT(NRG_TYPE,'1'); IF(Z,PAR_RTCS(RTCS_VARC(R,T,C,S))$NRG_TMAP(R,NRG_TYPE,C)={arg1}AGG_OUT({arg3}R,T,C,S)/G_YRFR(R,S)/Z));'''
        if not sensis_yes
        else ""
    }

{"" if var_uc_yes else par_uc_rpt(arg1="SM", arg2="EQE", arg3=arg1, arg4=arg3)}
{"" if var_uc_yes else par_uc_rpt(arg1="SM", arg2="EQG", arg3=arg1, arg4=arg3)}
{"" if var_uc_yes else par_uc_rpt(arg1="SM", arg2="EQL", arg3=arg1, arg4=arg3)}

{
        r'''REG_WOBJ(R,ITEM,CUR) $= SUM(W$SREG_WOBJ(W,R,ITEM,CUR),SW_PROB(W)*SREG_WOBJ(W,R,ITEM,CUR));'''
        if stages_yes
        else (
            rf'''REG_WOBJ(R,ITEM,CUR) $= {arg1}REG_WOBJ({arg3}R,ITEM,CUR);'''
            if stages.upper() != "YES"
            else ""
        )
    }

{"$ONDOTL" if obmac_yes else ""}

{
        rf'''Z=RPT_OPT('RATE','1'); IF(Z,TRACKPC(BS_BSC)=YES; TRACKPC(BS_STGP(R,P),C)$=BS_RTYPE(R,C));
{arg1}P_OUT({arg3}RTP(R,T,P),C,S)$(PRC_TS(R,P,S)$BS_COMTS(R,C,S)$TRACKPC(R,P,C)$Z)=SUM(RTP_VINTYR(R,V,T,P),{macro.var_bs.var_bsfsp("R", "V", "T", "P", "C", "S")}+{macro.var_bs.var_bsfnsp("R", "V", "T", "P", "C", "S")})*PRC_CAPACT(R,P)/Z;'''
        if abs_yes
        else ""
    }

OPTION CLEAR=TRACKPC;
"""
