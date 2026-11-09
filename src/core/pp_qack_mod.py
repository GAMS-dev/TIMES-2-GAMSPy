# pp_qack_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * PP_QACK.MOD perform the individual quality control checks
# *   %1 - mod or v# for the source code to be used
# *=============================================================================*
# *GaG Questions/Comments:
# * - Provide control mechansim to turn-off (ALL, NOFATAL, NONE) tests
# *------------------------------------------------------------------------------
# * Pending Tests:
# *   - check that each process consumes/produces a commodity
# *   - check that each commodity is both produced/consumed
# *   - TOP not violated by reference to COM not in TOP/T/X
# *   - every process has PRC_ACTUNT/CAPUNT specified?
# *   - not both COM_NETBND and COM_PRDBND (or does not matter?) + COM_PROJ
# *   - check that any commodity/ts-index attribute OK according to COM_TS
# *   - c=OCOM+NCAP_VALU+input to another process, otherwise warning
# *   - check that FLO_FUNC/SHAR/SUM cg has all elements on the same side
# *   - if PRC_ANN and non-ANNUAL attribute provided give warning
# *   - check that all attributes s-index match up with RPS and the individual commodities
# *   - warning that "NRG" used if no group matching the PG and PRC_SPG not provided
# *   - No PRC_CAPUNIT/ACTUNIT assigned and > 1 input; fatal?
# *   - Check that anticipated mapping list members that may affect matrix generation are provided (e.g., FRE/LIMRENEW)
# *   - check the TS associated with any attribute (as well as COM/PRC_TS) is OK
# *   - check that if list of peak timeslices provided by the user then actual peak is in said list
# *   - check that all FLO_* c/cg somehow relate to the PG/SPG (ouch)
# *   - if TOP_IRE to/from an external check for IRE_BND/PRICE/XBND
# *   - check that PRC_TSL=COM_TSL=COM_FR for DEM commodities
# *   - check that TS-attributes are found in TS_GROUP/MAP for the region (during Aggr/Inher)
# *     - or see what is around for TS_GROUP (TS_MAP if > 2 levels) and G_YRFR at the min!!!
# *   - check that no 0/EPS for attributes that could turn-off a flow, or cause a 0 divide
# *-----------------------------------------------------------------------------

# pp_qack_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * PP_QACK.MOD perform the individual quality control checks
# *   %1 - mod or v# for the source code to be used
# *=============================================================================*

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pandas as pd
from gamspy import (
    Domain,
    Else,
    ElseIf,
    If,
    Loop,
    Ord,
    Parameter,
    Set,
    Sum,
    UniverseAlias,
    sparse,
)
from gamspy.math import abs, aggregate, project

from core.base_class import GamsClass

if TYPE_CHECKING:
    from gamspy import Alias

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


def rpc_in_top_violations(g: TimesModelClass) -> Set:
    """RPC in TOP not found in any ACTFLO/FLO_SHAR/FLO_FUNC/FLO_SUM."""

    r, p, c, io = g.r, g.p, g.c, g.io
    Top, Rpc, Trackp, Trackpc = g.Top, g.Rpc, g.Trackp, g.Trackpc

    violations = Set(g.container, name="violations_r_p_c_io", domain=[r, p, c, io])

    with Loop(Top[Rpc[Trackp[r, p], c], io].where[~(Trackpc[r, p, c])]):
        violations[r, p, c, io] = True

    return violations


def empty_group_violations(g: TimesModelClass) -> Set:
    """Empty Group in FLO_SUM/FLO_FUNC/FLO_SHAR."""

    r, p, c, cg = g.r, g.p, g.c, g.cg
    RpGrp, Rp, Rpc, ComGmap = g.RpGrp, g.Rp, g.Rpc, g.ComGmap

    violations = Set(
        g.container, name="violations_r_p_cg_empty_group", domain=[r, p, cg]
    )
    with Loop(
        RpGrp[Rp[r, p], cg].where[~Sum(Rpc[r, p, c].where[ComGmap[r, cg, c]], 1.0)]
    ):
        violations[r, p, cg] = True
    return violations


class PpQackMod(GamsClass):
    """Translation unit for pp_qack.mod."""

    module_name: str = "pp_qack_mod"
    gams_source: str = "pp_qack.mod"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: str = "",
    ):
        self.env = env.fork()
        self.tc = tc
        self.arg1 = arg1
        self._sub_modules: dict[str, GamsClass] = {}
        self.compile()

    def compile(self) -> None:
        m = self.tc.container
        self.tc.u2 = UniverseAlias(m, name="U2")
        self.tc.u3 = UniverseAlias(m, name="U3")
        self.tc.u4 = UniverseAlias(m, name="U4")

        self.tc.enqueue(
            self.exec1,
            var_uc_yes=(self.env.var_uc.upper() == "YES"),
            pgprim=self.env.pgprim,
        )

        if self.env.timesed != "YES":
            self.env.set_local("timesed", "NO")

        self.tc.enqueue(
            self.exec2,
            timesed_yes=self.env.timesed == "YES",
            sol_bprice_defined=self.tc.defined("SOL_BPRICE"),
        )

        self.tc.Qastat = Set(
            m,
            name="QASTAT",
            domain=[self.tc.j],
            records=[("1", "Unreliable (see QA_Check.log)")],
        )

        self.tc.enqueue(self.exec2_1)

        if self.env.debug.upper() == "YES":
            self.env.set_scoped("xtqa", "YES")
        if f"{self.env.vda}{self.env.xtqa}".upper() == "YESYES":
            self.tc.enqueue(
                self.exec3,
                pgprim=self.env.pgprim,
                pgprim_is_set=self.env.is_set("pgprim"),
                rpg_ace_defined=self.tc.defined("RPG_ACE"),
            )

        self.tc.enqueue(self.exec4)

    def exec1(self: PpQackMod, var_uc_yes: bool, pgprim: str) -> None:
        g = self.tc
        # IF(YES, PUT QLOG; QLOG.AP$PUTOUT = 1;
        # *...make 2 decimals points and allow for wider page
        #   QLOG.NW=10; QLOG.ND=2; QLOG.PW=150);
        # -- the QA lines are written by g.pp_qaput_logger, see main.py
        g.putgrp[...] = 0.0
        # *-----------------------------------------------------------------------------
        # * Some important control sets are completed here
        # * Complete merely CAP dependent flow indicators
        g.RpcConly[g.Rtpc[g.r, g.t, g.p, g.c]].where[g.RpcNoflo[g.r, g.p, g.c]] = True
        # * Complete flow variable indicators
        g.RtpcsVarf[g.RpcConly, g.s] = False
        # * Remove superfluous entries from RCS_COMBAL
        g.RcsCombal[g.RhsCombal, g.Bdneq] = False
        # * Establish the RPG_RED control set
        g.Trackpc[g.r, g.p, g.c].where[
            (
                g.RpcAct[g.r, g.p, g.c]
                + g.RpcFfunc[g.r, g.p, g.c]
                + g.RpcEmis[g.r, g.p, g.c]
            )
        ] = True
        g.RpgRed[g.r, g.p, g.cg, g.io].where[
            (
                ~(
                    Sum(
                        g.Top[g.Trackpc[g.r, g.p, g.c], g.io].where[
                            g.ComGmap[g.r, g.cg, g.c]
                        ],
                        1.0,
                    )
                )
            )
        ] = False
        if var_uc_yes:
            project(source=g.uc_ucn, target=g.UcGmapU, direction="left")
        g.Rtp[g.NoRvp] = False
        # * Vintage controls for generation performance
        project(source=g.RtpVintyr, target=g.RtpVntbyr)
        aggregate(source=g.coef_cpt, target=g.coef_vnt)
        project(source=g.RpUpl, target=g.Trackp)
        g.Trackp[g.r, g.p] = sparse(Sum(g.RpPl[g.r, g.p, g.lA], 1.0))
        g.Trackp[g.RpXred] = True
        g.Trackp[g.Chp] = True
        g.RvpKmap[g.Rtp[g.r, g.v, g.p], g.v].where[
            (g.PrcVint[g.r, g.p].where[g.Trackp[g.r, g.p]])
        ] = True
        g.Trackp[g.PrcVint] = False
        g.RvpKmap[g.Rtp[g.r, g.t, g.p], g.v].where[
            (g.coef_vnt[g.Rtp, g.v].where[g.Trackp[g.r, g.p]])
        ] = True
        g.Trackpc.setRecords(None)
        g.Trackp.setRecords(None)
        g.RpXred.setRecords(None)

        # *-----------------------------------------------------------------------------
        # * Year fractions
        # *-----------------------------------------------------------------------------
        zero_yrfr = Set(g.container, name="violations_zero_yrfr", domain=[g.r, g.s])
        with Loop(g.r):
            g.ts_array[g.s] = 0.0
            with Loop(g.TsMap[g.r, g.ts, g.s].where[(g.g_yrfr[g.r, g.s] == 0.0)]):
                g.ts_array[g.s] = 1.0
            with Loop(g.s.where[g.ts_array[g.s]]):
                zero_yrfr[g.r, g.s] = True
        g.pp_qaput_logger.log_violations(
            violations_df=zero_yrfr.records,
            err_level=99,
            group_desc="Year Fraction G_YRFR is ZERO!",
            message_template="FATAL ERROR   -     R={R} S={S}",
        )
        g.putgrp[...] = 0.0
        # *-----------------------------------------------------------------------------
        # * Topology
        # *-----------------------------------------------------------------------------
        # * Check PGPRIM
        pgprim_in_top = Set(
            g.container, name="violations_pgprim_in_top", domain=[g.r, g.p, g.c]
        )
        with Loop(g.Rpc[g.r, g.p, g.c[pgprim]]):
            pgprim_in_top[g.r, g.p, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=pgprim_in_top.records,
            err_level=99,
            group_desc="Illegal system commodity in topology.",
            message_template="FATAL ERROR   -     R={R} P={P} C={C}",
        )
        g.putgrp[...] = 0.0
        # * see that components of any CG for a process in topology
        cg_not_in_top = Set(
            g.container,
            name="violations_cg_not_in_top",
            domain=[g.r, g.p, g.c, g.cg],
        )
        cg_empty = Set(g.container, name="violations_cg_empty", domain=[g.r, g.p, g.cg])
        with Loop(g.PrcCg[g.r, g.p, g.cg].where[(~(g.ComType[g.cg]))]):  # noqa: SIM117
            with If(~(Sum(g.ComGmap[g.r, g.cg, g.c].where[g.Rpc[g.r, g.p, g.c]], 1.0))):
                g.z[...] = 1.0
                with Loop(g.ComGmap[g.r, g.cg, g.c].where[(~(g.Rpc[g.r, g.p, g.c]))]):
                    g.z[...] = 0.0
                    cg_not_in_top[g.r, g.p, g.c, g.cg] = True
                with If(g.z):
                    cg_empty[g.r, g.p, g.cg] = True
        g.pp_qaput_logger.log_violations(
            violations_df=cg_not_in_top.records,
            err_level=10,
            group_desc="Commodity in CG of process P but not in topology",
            message_template="SEVERE WARNING  -   R={R} P={P} C={C} CG={CG}",
        )
        g.pp_qaput_logger.log_violations(
            violations_df=cg_empty.records,
            err_level=10,
            group_desc="No commodities in CG of process P",
            message_template="SEVERE WARNING  -   R={R} P={P} CG={CG}",
        )
        g.putgrp[...] = 0.0

    def exec2(self: PpQackMod, timesed_yes: bool, sol_bprice_defined: bool) -> None:
        g = self.tc
        # *-----------------------------------------------------------------------------
        # * Commodity description
        # *-----------------------------------------------------------------------------
        if timesed_yes:
            g.Forward[g.t] = True
            if sol_bprice_defined:
                project(source=g.sol_bprice, target=g.Forward)
            no_bprice = Set(g.container, name="violations_no_bprice", domain=[g.t])
            with Loop(g.t.where[(~(g.Forward[g.t]))]):
                no_bprice[g.t] = True
            g.pp_qaput_logger.log_violations(
                violations_df=no_bprice.records,
                err_level=9,
                group_desc=(
                    "Elastic Demand but missing BPRICE for some MILESTONYR"
                    " - using tail extrapolation"
                ),
                message_template="WARNING       -  Missing BPRICE, MILESTONYR={T}",
            )
            g.putgrp[...] = 0.0
            elast_incomplete = Set(
                g.container, name="violations_elast_incomplete", domain=[g.r, g.c]
            )
            with Loop(  # noqa: SIM117
                g.Dem[g.r, g.c].where[Sum(g.bd.where[g.com_step[g.r, g.c, g.bd]], 1.0)]
            ):
                # * Check that elastic demands fully sprecifed
                with If(
                    (
                        ~(
                            Sum(
                                Domain(g.t, g.s, g.cur).where[
                                    g.com_bprice[g.r, g.t, g.c, g.s, g.cur]
                                ],
                                1.0,
                            )
                        )
                    )
                    + (
                        ~(
                            Sum(
                                Domain(g.t, g.bd).where[g.com_voc[g.r, g.t, g.c, g.bd]],
                                1.0,
                            )
                        )
                    )
                    + (
                        ~(
                            Sum(
                                Domain(g.t, g.s, g.bd).where[
                                    g.com_elast[g.r, g.t, g.c, g.s, g.bd]
                                ],
                                1.0,
                            )
                        )
                    )
                ):
                    elast_incomplete[g.r, g.c] = True
            g.pp_qaput_logger.log_violations(
                violations_df=elast_incomplete.records,
                err_level=10,
                group_desc="Elastic Demand but either COM_BPRICE/ELAST/VOC missing",
                message_template="WARNING       -     R={R} C={C}",
            )
        g.putgrp[...] = 0.0
        comtype_is_com = Set(
            g.container, name="violations_comtype_is_com", domain=[g.r, g.c]
        )
        with Loop(g.Rc[g.r, g.c[g.ComType]]):
            comtype_is_com[g.r, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=comtype_is_com.records,
            err_level=99,
            group_desc="Commodity type is also a commodity",
            message_template="FATAL ERROR   -     R={R} C={C}",
        )
        g.putgrp[...] = 0.0
        several_types = Set(
            g.container, name="violations_several_types", domain=[g.r, g.c]
        )
        missing_type = Set(
            g.container, name="violations_missing_type", domain=[g.r, g.c]
        )
        with Loop(
            g.Rc[g.r, g.c].where[(Sum(g.ComTmap[g.r, g.ComType, g.c], 1.0) != 1.0)]
        ):
            with If(Sum(g.ComTmap[g.r, g.ComType, g.c], 1.0) > 1.0):
                several_types[g.r, g.c] = True
            with Else():
                missing_type[g.r, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=several_types.records,
            err_level=9,
            group_desc="Commodity has ambiguous base type",
            message_template="FATAL ERROR   -  Several types: R={R} C={C}",
        )
        g.pp_qaput_logger.log_violations(
            violations_df=missing_type.records,
            err_level=9,
            group_desc="Commodity has ambiguous base type",
            message_template="FATAL ERROR   -  Missing type : R={R} C={C}",
        )
        g.putgrp[...] = 0.0
        # *-----------------------------------------------------------------------------
        # * Demand description
        # *-----------------------------------------------------------------------------
        project(source=g.rd_shar, target=g.Trackc)
        with Loop(Domain(g.r, g.t, g.c).where[g.com_proj[g.r, g.t, g.c]]):
            g.Trackc[g.r, g.c] = True
        dem_no_proj = Set(g.container, name="violations_dem_no_proj", domain=[g.r, g.c])
        with Loop(g.ComGmap[g.Dem[g.r, g.c], g.c].where[(~(g.Trackc[g.r, g.c]))]):
            dem_no_proj[g.r, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=dem_no_proj.records,
            err_level=1,
            group_desc="Demand: DEM commodity with missing COM_PROJ Projection",
            message_template="WARNING       -     R={R} C={C}",
        )
        g.putgrp[...] = 0.0
        proj_no_dem = Set(g.container, name="violations_proj_no_dem", domain=[g.r, g.c])
        with Loop(g.Trackc[g.r, g.c].where[(~(g.Dem[g.r, g.c]))]):
            proj_no_dem[g.r, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=proj_no_dem.records,
            err_level=1,
            group_desc="Demand: COM_PROJ specified for non-DEM commodity",
            message_template="WARNING       -     R={R} C={C}",
        )
        g.Trackc.setRecords(None)
        g.putgrp[...] = 0.0

    def exec2_1(self: PpQackMod) -> None:
        g = self.tc
        # *-----------------------------------------------------------------------------
        # * Process description
        # *-----------------------------------------------------------------------------
        project(source=g.Rpc, target=g.Trackpc)
        g.Trackpc[g.Rp[g.r, g.prc[g.p]], g.c].where[g.Rc[g.r, g.c]] = False
        phantom = Set(g.container, name="violations_phantom", domain=[g.r, g.p, g.c])
        with Loop(g.Trackpc[g.Rpc]):
            phantom[g.Rpc] = True
        g.pp_qaput_logger.log_violations(
            violations_df=phantom.records,
            err_level=33,
            group_desc=(
                "Phantom entries found in topology (process/commodity not in SET PRC/COM)"
            ),
            message_template=(
                "FATAL ERROR   -     Phantom topology entry:   R.P.C= {R}.{P}.{C}"
            ),
        )
        g.Trackpc.setRecords(None)
        g.PrcCg.setRecords(None)
        # ERRLEV of the raw-GAMS pp_qaput call sites and of g.pp_qaput_logger
        # TODO: use only max_err_level once all pp_qaput call sites are translated
        if max(g.errlev.toValue(), g.pp_qaput_logger.max_err_level) == 33:
            g.Solvestat[g.j] = sparse(g.Qastat[g.j])
        g.putgrp[...] = 0.0
        g.prc_ymax[g.Rp] = Sum(g.RpPg[g.Rp, g.cg], 1.0) - 1.0
        no_pcg = Set(g.container, name="violations_no_pcg", domain=[g.r, g.p])
        several_pcg = Set(g.container, name="violations_several_pcg", domain=[g.r, g.p])
        with Loop(g.Rp[g.r, g.p].where[g.prc_ymax[g.r, g.p]]):
            # * Check that unambiguous PCG specified
            with If(g.prc_ymax[g.Rp] < 0.0):
                no_pcg[g.r, g.p] = True
            with Else():
                several_pcg[g.r, g.p] = True
        g.pp_qaput_logger.log_violations(
            violations_df=no_pcg.records,
            err_level=10,
            group_desc="Process with missing or mismatched CG/PRC_ACTUNIT",
            message_template="FATAL ERROR   -  No way to identify PCG:   R={R} P={P}",
        )
        g.pp_qaput_logger.log_violations(
            violations_df=several_pcg.records,
            err_level=10,
            group_desc="Process with missing or mismatched CG/PRC_ACTUNIT",
            message_template="FATAL ERROR   -  Several PCG groups:       R={R} P={P}",
        )
        # * Add PTRANS control for ACT_FLO
        g.PrcCg[g.RpPg[g.r, g.p, g.cg]] = sparse(
            Sum(g.RpcAflo[g.r, g.p, g.c].where[(~(g.RpcFfunc[g.r, g.p, g.c]))], 1.0)
        )
        g.putgrp[...] = 0.0
        # * Make a QA Complaint about invalid FS_EMIS substitution
        fs_emit = Set(
            g.container,
            name="violations_fs_emit",
            domain=[g.r, g.p, g.Com, g.cg, g.c],
        )
        with Loop(g.FsEmit[g.r, g.p, g.Com, g.cg, g.c].where[g.RpcEmis[g.r, g.p, g.c]]):
            fs_emit[g.r, g.p, g.Com, g.cg, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=fs_emit.records,
            err_level=1,
            group_desc=(
                "Illegal dependency of substituted auxiliary commodities C1 and C2"
                " in FLO_SUM"
            ),
            message_template="WARNING       -     R={R} P={P} C1={C} C2={COM}",
        )
        g.putgrp[...] = 0.0
        aggregate(source=g.prc_refit, target=g.prc_ymax)
        g.prc_ymax[g.Rp].where[(g.prc_ymax[g.Rp] == 1.0)] = 0.0
        refit_hosts = Set(g.container, name="violations_refit_hosts", domain=[g.r, g.p])
        with Loop(g.Rp[g.r, g.p].where[g.prc_ymax[g.Rp]]):
            refit_hosts[g.r, g.p] = True
        g.pp_qaput_logger.log_violations(
            violations_df=refit_hosts.records,
            err_level=1,
            group_desc="Multiple host processes for REFIT option - Not supported",
            message_template="WARNING       -     REG={R} PRC={P}",
        )
        g.putgrp[...] = 0.0
        if g.RpUpl.number_records:
            project(source=g.ncap_afx, target=g.Trackp)
            g.Trackp[g.PrcVint] = False
            afx_ignored = Set(
                g.container, name="violations_afx_ignored", domain=[g.r, g.p]
            )
            with Loop(g.RpUpl[g.Trackp[g.r, g.p], "FX"]):
                afx_ignored[g.r, g.p] = True
            g.pp_qaput_logger.log_violations(
                violations_df=afx_ignored.records,
                err_level=0,
                group_desc=(
                    "NCAP_AFX defined for NON-vintaged dispatchable process"
                    " with ACT_MINLD"
                ),
                message_template=(
                    "NOTICE        -     AFX ignored on PRC_TSL:  R={R} P={P}"
                ),
            )
            g.Trackp.setRecords(None)
            g.prc_ymax.setRecords(None)
            g.putgrp[...] = 0.0
        # *-----------------------------------------------------------------------------
        # * Possible reasons for execerror in retrospect
        # -- GAMSPy raises on execution errors itself, so EXECERROR is never set
        # here and these checks can't trigger
        #   IF(EXECERROR,
        #     OPTION CLEAR=RXX; LOOP(RDCUR(R,CUR),RXX(R,CUR,R)=YES); RXX(R,CUR,R)=NO;
        #     LOOP(RXX(R,ITEM,R),
        # $   BATINCLUDE pp_qaput.%1 PUTOUT PUTGRP 99 'Active currency but not member of set CUR'
        #     PUT QLOG ' FATAL ERROR   -     R=',%RL%,' CUR=',ITEM.TL); PUTGRP=0;
        #     LOOP(R$PROD(G_RCUR(R,CUR),0),IF(SUM(RP(R,P),1),
        # $   BATINCLUDE pp_qaput.mod PUTOUT PUTGRP 99 'Internal Region without Discount Rate'
        #     PUT QLOG ' FATAL ERROR   -     R=',%RL%)); PUTGRP=0;
        #     OPTION CLEAR=RXX; LOOP(OBJ_ICUR(R,V,P,CUR)$(NOT RDCUR(R,CUR)),RXX(R,R,CUR)=YES);
        #     LOOP(RXX(R,R,CUR),
        # $   BATINCLUDE pp_qaput.mod PUTOUT PUTGRP 99 'Active Currency without Discount Rate'
        #     PUT QLOG ' FATAL ERROR   -     R=',%RL%,' CUR =',CUR.TL);
        #     LOOP(RTPC(R,T,P,C)$((PRC_ACTFLO(R,T,P,C) EQ 0)$RPC_PG(R,P,C)),TRACKPC(R,P,C)=YES);
        #     LOOP(TRACKPC(R,P,C),
        # $   BATINCLUDE pp_qaput.mod PUTOUT PUTGRP 99 'Process with zero PRC_ACTFLO for C in PG'
        #     PUT QLOG ' FATAL ERROR   -     R=',%RL%,' P=',%PL%,' C=',%CL%);
        #     OPTION CLEAR=TRACKPC; PUTGRP = 0);

    def exec3(
        self: PpQackMod,
        pgprim: str,
        pgprim_is_set: bool,
        rpg_ace_defined: bool,
    ) -> None:
        g = self.tc
        # *-----------------------------------------------------------------------------
        # * Extended QA chacks - Activated when either DEBUG=YES or XTQA is set
        # *-----------------------------------------------------------------------------
        # * Not same commodity TOP IN/OUT
        same_in_out = Set(
            g.container, name="violations_same_in_out", domain=[g.r, g.p, g.c]
        )
        with (
            Loop(
                g.Rpc[g.r, g.p, g.c].where[
                    (g.Top[g.r, g.p, g.c, "IN"] * g.Top[g.r, g.p, g.c, "OUT"])
                ]
            ),
            If(~(g.PrcMap[g.r, "STG", g.p])),
        ):
            same_in_out[g.r, g.p, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=same_in_out.records,
            err_level=1,
            group_desc="Same Commodity IN and OUT of non-STG process",
            message_template="WARNING       -     R={R} P={P} C={C}",
        )
        g.putgrp[...] = 0.0
        # *-----------------------------------------------------------------------------
        # * IRE process parameter check
        g.Uncd7.setRecords(None)
        g.Uncd7[
            g.r,
            g.ll + (1.0 - Ord(g.ll)),
            g.p,
            g.cg1,
            g.cg2,
            g.s.lag(Ord(g.s), "circular"),
            "0",
        ] = sparse(
            g.flo_func[g.r, g.ll, g.p, g.cg1, g.cg2, g.s].where[g.RpIre[g.r, g.p]]
        )
        g.Uncd7[
            g.r,
            g.ll + (2.0 - Ord(g.ll)),
            g.p,
            g.cg1,
            g.c,
            g.cg2,
            g.s.lag(Ord(g.s), "circular"),
        ] = sparse(
            g.flo_sum[g.r, g.ll, g.p, g.cg1, g.c, g.cg2, g.s].where[g.RpIre[g.r, g.p]]
        )
        g.Uncd7[
            g.r,
            g.ll + (3.0 - Ord(g.ll)),
            g.p,
            g.c,
            g.cg,
            g.s.lag(Ord(g.s), "circular"),
            g.bd,
        ] = sparse(
            g.flo_shar[g.r, g.ll, g.p, g.c, g.cg, g.s, g.bd].where[g.RpIre[g.r, g.p]]
        )
        g.Uncd7[
            g.r,
            g.ll + (4.0 - Ord(g.ll)),
            g.p,
            g.cg,
            g.s.lag(Ord(g.s), "circular"),
            "0",
            "0",
        ] = sparse(g.act_eff[g.r, g.ll, g.p, g.cg, g.s].where[g.RpIre[g.r, g.p]])
        uncd7_domain: list[Set | Alias | UniverseAlias] = [
            g.r,
            g.ll,
            g.p,
            g.cg,
            g.u2,
            g.u3,
            g.u4,
        ]
        ire_flo_func = Set(
            g.container, name="violations_ire_flo_func", domain=uncd7_domain
        )
        ire_flo_sum = Set(
            g.container, name="violations_ire_flo_sum", domain=uncd7_domain
        )
        ire_flo_shar = Set(
            g.container, name="violations_ire_flo_shar", domain=uncd7_domain
        )
        ire_act_eff = Set(
            g.container, name="violations_ire_act_eff", domain=uncd7_domain
        )
        with Loop(g.Uncd7[g.r, g.ll, g.p, g.cg, g.u2, g.u3, g.u4]):
            g.z[...] = Ord(g.ll)
            with If(g.z == 1.0):
                ire_flo_func[g.r, g.ll, g.p, g.cg, g.u2, g.u3, g.u4] = True
            with If(g.z == 2.0):
                ire_flo_sum[g.r, g.ll, g.p, g.cg, g.u2, g.u3, g.u4] = True
            with If(g.z == 3.0):
                ire_flo_shar[g.r, g.ll, g.p, g.cg, g.u2, g.u3, g.u4] = True
            with If(g.z == 4.0):
                ire_act_eff[g.r, g.ll, g.p, g.cg, g.u2, g.u3, g.u4] = True
        # the repeated U2/U3/U4 domain names number every record column
        for violations, message_template in [
            (
                ire_flo_func,
                "WARNING       - IRE with FLO_FUNC: R={R_0} P={P_2} CG={CG_3}",
            ),
            (
                ire_flo_sum,
                "WARNING       - IRE with FLO_SUM:  R={R_0} P={P_2} CG={CG_3}",
            ),
            (
                ire_flo_shar,
                "WARNING       - IRE with FLO_SHAR: R={R_0} P={P_2} C={CG_3}",
            ),
            (
                ire_act_eff,
                "WARNING       - IRE with ACT_EFF:  R={R_0} P={P_2} CG={CG_3}",
            ),
        ]:
            g.pp_qaput_logger.log_violations(
                violations_df=violations.records,
                err_level=1,
                group_desc="IRE Process with invalid Parameters",
                message_template=message_template,
            )
        g.Rxx.setRecords(None)
        with Loop(
            g.UcQaflo["1", g.ucnA, g.side, g.r, g.p, g.c].where[
                (~(g.UcCapflo[g.ucnA, g.side, g.r, g.p, g.c]))
            ]
        ):
            g.Rxx[g.r, g.p, g.ucnA] = True
        ire_uc_flo = Set(
            g.container, name="violations_ire_uc_flo", domain=[g.r, g.p, g.ucn]
        )
        with Loop(g.Rxx[g.r, g.p, g.ucn]):
            ire_uc_flo[g.r, g.p, g.ucn] = True
        g.pp_qaput_logger.log_violations(
            violations_df=ire_uc_flo.records,
            err_level=1,
            group_desc="IRE Process with invalid Parameters",
            message_template="WARNING       - IRE with UC_FLO:   R={R} P={P} UC_N={UC_N}",
        )
        g.Rxx.setRecords(None)
        g.putgrp[...] = 0.0
        std_is_ire = Set(g.container, name="violations_std_is_ire", domain=[g.r, g.p])
        with Loop(
            g.PrcMap[g.r, "IRE", g.p].where[
                (g.Rp[g.r, g.p].where[(~(g.RpIre[g.r, g.p]))])
            ]
        ):
            std_is_ire[g.r, g.p] = True
        g.pp_qaput_logger.log_violations(
            violations_df=std_is_ire.records,
            err_level=9,
            group_desc="Standard Flow Process with invalid Attributes",
            message_template="SEVERE ERROR  - Process Group is IRE:  R={R} P={P}",
        )
        std_uc_ire = Set(
            g.container,
            name="violations_std_uc_ire",
            domain=[g.ucn, g.side, g.r, g.p, g.c],
        )
        with Loop(g.UcQaflo["2", g.ucn, g.side, g.Rpc[g.r, g.p, g.c]]):
            std_uc_ire[g.ucn, g.side, g.r, g.p, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=std_uc_ire.records,
            err_level=1,
            group_desc="Standard Flow Process with invalid Parameters",
            message_template=(
                "WARNING       - FLO flow with UC_IRE:  R={R} P={P} C={C} UC_N={UC_N}"
            ),
        )
        # *-----------------------------------------------------------------------------
        g.putgrp[...] = 0.0
        # * ACT_EFF quality tests
        if g.act_eff.number_records:
            project(source=g.act_eff, target=g.RpGrp)
            g.RpGrp[g.RpcAce] = False
            g.RpGrp[g.RpcPg] = False
            g.RpGrp[g.r, g.p, g.cg].where[Sum(g.RpgAce[g.r, g.p, g.cg, g.io], 1.0)] = (
                False
            )
            g.RpGrp[g.r, g.p, g.cg].where[Sum(g.Rpg1ace[g.r, g.p, g.cg, g.c], 1.0)] = (
                False
            )
            g.RpGrp[g.r, g.p, g.c].where[Sum(g.Rpg1ace[g.r, g.p, g.cg, g.c], 1.0)] = (
                False
            )
            act_eff_invalid = Set(
                g.container, name="violations_act_eff_invalid", domain=[g.r, g.p, g.cg]
            )
            with (
                Loop(g.RpGrp[g.r, g.p, g.cg]),
                If(
                    ~(
                        Sum(
                            Domain(
                                g.Top[g.r, g.p, g.c[g.cg], g.io],
                                g.ComGmap[g.r, g.cg2, g.c],
                            ).where[g.RpgAce[g.r, g.p, g.cg2, g.io]],
                            1.0,
                        )
                    )
                ),
            ):
                act_eff_invalid[g.r, g.p, g.cg] = True
            g.pp_qaput_logger.log_violations(
                violations_df=act_eff_invalid.records,
                err_level=1,
                group_desc=(
                    "Invalid Commodity / Group used in ACT_EFF - parameter ignored"
                ),
                message_template="WARNING       -     R={R} P={P} CG={CG}",
            )
        g.putgrp[...] = 0.0
        # * FLO_SUM quality tests
        g.Fsck.setRecords(None)
        g.Uncd7.setRecords(None)
        project(source=g.flo_sum, target=g.Fsck, direction="left")
        g.Fsck[g.RpcEmis[g.r, g.p, g.cg], g.c, g.cg].where[g.Rpc[g.r, g.p, g.c]] = False
        fsck_domain = [g.r, g.p, g.cg, g.c, g.cg2]
        flo_sum_not_rpc = Set(
            g.container, name="violations_flo_sum_not_rpc", domain=fsck_domain
        )
        with Loop(g.Fsck[g.r, g.p, g.cg, g.c, g.cg2].where[(~(g.Rpc[g.r, g.p, g.c]))]):
            flo_sum_not_rpc[g.r, g.p, g.cg, g.c, g.cg2] = True
        g.pp_qaput_logger.log_violations(
            violations_df=flo_sum_not_rpc.records,
            err_level=1,
            group_desc="FLO_SUM Commodity Not in RPC - parameter ignored",
            message_template="WARNING       -     R={R} P={P} CG={CG} C={C}",
        )
        g.putgrp[...] = 0.0
        # * FLO_SUM commodity-in-group test
        g.Fsck[g.Rpc[g.r, g.p, g.Com], g.c, g.Com].where[
            g.RpccFfunc[g.r, g.p, g.Com, g.Com]
        ] = False
        flo_sum_not_cg1 = Set(
            g.container, name="violations_flo_sum_not_cg1", domain=fsck_domain
        )
        with Loop(
            g.Fsck[g.r, g.p, g.cg, g.c, g.cg2].where[(~(g.ComGmap[g.r, g.cg, g.c]))]
        ):
            flo_sum_not_cg1[g.r, g.p, g.cg, g.c, g.cg2] = True
        g.pp_qaput_logger.log_violations(
            violations_df=flo_sum_not_cg1.records,
            err_level=1,
            group_desc="FLO_SUM Commodity Not in CG1 - parameter ignored",
            message_template="WARNING       -     R={R} P={P} CG1={CG} C={C}",
        )
        g.putgrp[...] = 0.0
        # * Two-way PTRANS equations chack
        g.CgGrp.setRecords(None)
        g.Fsck[g.Rp, g.c, g.Com, g.c] = False
        with Loop(g.Fsck[g.r, g.p, g.cg1, g.c, g.cg2]):
            g.CgGrp[g.r, g.p, g.cg1, g.cg2] = True
        with Loop(
            Domain(g.r, g.v, g.p, g.cg1, g.cg2, g.s).where[
                (
                    g.flo_func[g.r, g.v, g.p, g.cg2, g.cg1, g.s].where[
                        g.flo_func[g.r, g.v, g.p, g.cg1, g.cg2, g.s]
                    ]
                )
            ]
        ):
            g.CgGrp[g.r, g.p, g.cg1, g.cg2] = True
        two_way_ptrans = Set(
            g.container,
            name="violations_two_way_ptrans",
            domain=[g.r, g.p, g.cg1, g.cg2],
        )
        with Loop(
            g.CgGrp[g.r, g.p, g.cg1, g.cg2].where[g.CgGrp[g.r, g.p, g.cg2, g.cg1]]
        ):
            two_way_ptrans[g.r, g.p, g.cg1, g.cg2] = True
        g.pp_qaput_logger.log_violations(
            violations_df=two_way_ptrans.records,
            err_level=10,
            group_desc="PTRANS between CG1 and CG2 in both directions",
            message_template="FATAL ERROR   -     R={R} P={P} CG1={CG1} CG2={CG2}",
        )
        g.Fsck.setRecords(None)
        g.putgrp[...] = 0.0
        # * All TOPc are in some ACTFLO/FLO_SHAR/FLO_FUNC
        g.CgGrp.setRecords(None)
        project(source=g.coef_ptran, target=g.RpCcg)
        g.CgGrp[g.RpCcg] = True
        project(source=g.flo_shar, target=g.RpCcg)
        g.CgGrp[g.RpCcg] = True
        project(source=g.CgGrp, target=g.RpGrp)
        g.CgGrp[g.r, g.p, g.c, g.Com].where[
            ((~(g.Env[g.r, g.c])).where[g.Env[g.r, g.Com]])
        ] = False
        g.Trackpc[g.r, g.p, g.c] = sparse(Sum(g.CgGrp[g.r, g.p, g.c, g.cg2], 1.0))
        g.RpGrp[g.Trackpc[g.r, g.p, g.c]].where[(~(g.Rpc[g.r, g.p, g.c]))] = True
        g.Trackpc[g.RpGrp[g.Rpc[g.r, g.p, g.c]]] = True
        g.RpGrp[g.Rpc] = False
        with Loop(g.RpGrp[g.r, g.p, g.cg]):
            g.Trackpc[g.Rpc[g.r, g.p, g.c]].where[g.ComGmap[g.r, g.cg, g.c]] = True
        if rpg_ace_defined:
            with Loop(g.RpgAce[g.r, g.p, g.cg, g.io]):
                g.Trackpc[g.RpcAce[g.r, g.p, g.c]] = True
        g.Trackpc[g.RpcPg] = True
        g.Trackpc[g.Rpc[g.r, g.p, g.c]].where[g.RpIre[g.r, g.p]] = True
        g.Trackpc[g.RpcSpg[g.RpcStg]] = True
        g.Trackpc[g.RpcNoflo] = True
        g.Trackpc[g.RpcFfunc] = True
        g.Trackpc[g.Rmkc[g.r, g.p, g.c]] = sparse(
            Sum(g.ObjVflo[g.r, g.p, g.c, g.cur, g.UcCost], 1.0)
        )
        with Loop(g.t):
            g.Trackp[g.RpStd[g.r, g.p]].where[g.RtpVara[g.r, g.t, g.p]] = True

        violations = rpc_in_top_violations(g=g)
        g.pp_qaput_logger.log_violations(
            violations_df=violations.records,
            err_level=1,
            group_desc="RPC in TOP not found in any ACTFLO/FLO_SHAR/FLO_FUNC/FLO_SUM",
            message_template="WARNING       -     R={R} P={P} C={C} IO={IO}",
        )

        g.Trackp.setRecords(None)
        g.Trackpc.setRecords(None)
        g.CgGrp.setRecords(None)
        g.RpCcg.setRecords(None)
        g.putgrp[...] = 0.0

        # Empty groups check
        g.RpGrp[g.RpPg[g.r, g.p, g.cg]].where[(~(Sum(g.RpcPg[g.r, g.p, g.c], 1.0)))] = (
            True
        )
        if pgprim_is_set:
            g.RpGrp[g.r, g.p, pgprim] = False

        empty_group_violations_set = empty_group_violations(g=g)
        g.pp_qaput_logger.log_violations(
            violations_df=empty_group_violations_set.records,
            err_level=1,
            group_desc="Empty Group in FLO_SUM/FLO_FUNC/FLO_SHAR",
            message_template="WARNING       -     R={R} P={P} CG={CG}",
        )

        g.putgrp[...] = 0.0
        # * Simultaneous NCAP_AF/NCAP_AFA availability check
        g.Rvp[g.Rtp[g.r, g.v, g.p]].where[
            (
                Sum(g.bd.where[g.ncap_afa[g.Rtp, g.bd]], 1.0).where[
                    g.PrcTsl[g.r, g.p, "ANNUAL"]
                ]
            )
        ] = True
        af_and_afa = Set(
            g.container,
            name="violations_af_and_afa",
            domain=[g.r, g.allyear, g.p, g.bd],
        )
        with Loop(
            Domain(g.Rvp[g.r, g.v, g.p], g.bd).where[
                (
                    (g.ncap_af[g.r, g.v, g.p, "ANNUAL", g.bd] != 1.0).where[
                        g.ncap_af[g.r, g.v, g.p, "ANNUAL", g.bd]
                    ]
                )
            ]
        ):
            af_and_afa[g.r, g.v, g.p, g.bd] = True
        g.pp_qaput_logger.log_violations(
            violations_df=af_and_afa.records,
            err_level=1,
            group_desc="Both NCAP_AF and NCAP_AFA specified for same process",
            message_template="WARNING       -     R={R} P={P} V={ALLYEAR}",
        )
        g.Rvp.setRecords(None)
        g.RpGrp.setRecords(None)
        g.putgrp[...] = 0.0
        # * Commodity fraction check
        com_fr_sum = Set(
            g.container, name="violations_com_fr_sum", domain=[g.r, g.t, g.c]
        )
        with Loop(
            g.Rtc[g.r, g.t, g.c].where[
                (
                    abs(Sum(g.ComTs[g.r, g.c, g.s], g.com_fr[g.r, g.t, g.c, g.s]) - 1.0)
                    > 0.003
                )
            ]
        ):
            com_fr_sum[g.r, g.t, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=com_fr_sum.records,
            err_level=1,
            group_desc="Commodity fractions do not sum up to 1",
            message_template="WARNING       -     R={R} C={C} T={T}",
        )
        g.putgrp[...] = 0.0
        # * NCAP_CLED duration check
        cled_too_long = Set(
            g.container,
            name="violations_cled_too_long",
            domain=[g.r, g.allyear, g.p, g.c],
        )
        with Loop(Domain(g.r, g.v, g.p, g.c).where[g.ncap_cled[g.r, g.v, g.p, g.c]]):  # noqa: SIM117
            with If(g.ncap_cled[g.r, g.v, g.p, g.c] > g.coef_iled[g.r, g.v, g.p]):
                cled_too_long[g.r, g.v, g.p, g.c] = True
        g.pp_qaput_logger.log_violations(
            violations_df=cled_too_long.records,
            err_level=1,
            group_desc="Too Long Commodity Lead Time",
            message_template="WARNING       -     R={R} P={P} C={C}",
        )
        g.putgrp[...] = 0.0
        # * CHP parameter check
        g.Uncd7.setRecords(None)
        g.Uncd7["1", g.r, g.v, g.p, "", "", ""].where[(~(g.Chp[g.r, g.p]))] = sparse(
            g.ncap_bpme[g.r, g.v, g.p]
        )
        g.Uncd7["2", g.r, g.v, g.p, g.Bdupx, "", ""].where[(~(g.Chp[g.r, g.p]))] = (
            sparse(g.ncap_chpr[g.r, g.v, g.p, g.Bdupx])
        )
        g.Uncd7["3", g.r, g.v, g.p, "", "", ""].where[(~(g.Chp[g.r, g.p]))] = sparse(
            g.ncap_ceh[g.r, g.v, g.p]
        )
        chp_domain: list[Set | Alias | UniverseAlias] = [
            g.j,
            g.r,
            g.allyear,
            g.p,
            g.u2,
            g.u3,
            g.u4,
        ]
        non_chp_bpme = Set(
            g.container, name="violations_non_chp_bpme", domain=chp_domain
        )
        non_chp_chpr = Set(
            g.container, name="violations_non_chp_chpr", domain=chp_domain
        )
        non_chp_ceh = Set(g.container, name="violations_non_chp_ceh", domain=chp_domain)
        with Loop(g.Uncd7[g.j, g.r, g.v, g.p, g.u2, g.u3, g.u4]):
            g.z[...] = Ord(g.j)
            with If(g.z == 1.0):
                non_chp_bpme[g.j, g.r, g.v, g.p, g.u2, g.u3, g.u4] = True
            with ElseIf(g.z == 2.0):
                non_chp_chpr[g.j, g.r, g.v, g.p, g.u2, g.u3, g.u4] = True
            with Else():
                non_chp_ceh[g.j, g.r, g.v, g.p, g.u2, g.u3, g.u4] = True
        # the repeated U2/U3/U4 domain names number every record column
        for violations, message_template in [
            (
                non_chp_bpme,
                "WARNING       -     NCAP_BPME: R={R_1} P={P_3} V={ALLYEAR_2}",
            ),
            (
                non_chp_chpr,
                "WARNING       -     NCAP_CHPR: R={R_1} P={P_3} V={ALLYEAR_2}",
            ),
            (
                non_chp_ceh,
                "WARNING       -     NCAP_CEH : R={R_1} P={P_3} V={ALLYEAR_2}",
            ),
        ]:
            g.pp_qaput_logger.log_violations(
                violations_df=violations.records,
                err_level=1,
                group_desc="CHP parameter specified for Non-CHP process",
                message_template=message_template,
            )
        g.putgrp[...] = 0.0
        # * CHP primary group check
        chp_single_pg = Set(
            g.container, name="violations_chp_single_pg", domain=[g.r, g.p]
        )
        with (
            Loop(g.Chp[g.RpPgact[g.r, g.p]]),
            If(Sum(Domain(g.t, g.bd).where[g.ncap_chpr[g.r, g.t, g.p, g.bd]], 1.0)),
        ):
            chp_single_pg[g.r, g.p] = True
        g.pp_qaput_logger.log_violations(
            violations_df=chp_single_pg.records,
            err_level=1,
            group_desc=(
                "PG of CHP process consists of single commodity yet has a CHP-ratio"
            ),
            message_template="SEVERE ERROR  -     R={R} P={P}",
        )
        g.putgrp[...] = 0.0
        # * CHP ratio check, if some ratios defined
        g.Trackp[g.Chp[g.r, g.p]] = Sum(
            g.Rtp[g.r, g.t, g.p].where[
                (~(Sum(g.bd.where[g.ncap_chpr[g.r, g.t, g.p, g.bd]], 1.0)))
            ],
            1.0,
        )
        chp_no_ratio = Parameter(
            g.container, name="violations_chp_no_ratio", domain=[g.r]
        )
        with Loop(g.r):
            g.z[...] = Sum(g.Trackp[g.r, g.p].where[(~(g.RpPgact[g.r, g.p]))], 1.0)
            with If(g.z):
                chp_no_ratio[g.r] = g.z
        g.pp_qaput_logger.log_violations(
            violations_df=chp_no_ratio.records,
            err_level=1,
            group_desc="Found CHP processes without CHP-ratio defined",
            message_template=(
                "WARNING       -     R={R} Number of PRCs without ratio: {value:.0f}"
            ),
        )
        g.Trackp.setRecords(None)
        g.putgrp[...] = 0.0
        # * CHP efficiency check
        chp_pg_eff = Set(
            g.container, name="violations_chp_pg_eff", domain=[g.r, g.p, g.c, g.cg]
        )
        with Loop(Domain(g.ChpElc[g.r, g.p, g.c], g.RpgPace[g.r, g.p, g.cg])):
            chp_pg_eff[g.r, g.p, g.c, g.cg] = True
        g.pp_qaput_logger.log_violations(
            violations_df=chp_pg_eff.records,
            err_level=1,
            group_desc=(
                "Found CHP processes with PG commodity efficiencies - unsupported"
            ),
            message_template="WARNING       -     R={R} P={P}",
        )
        g.putgrp[...] = 0.0
        # * CHP electricity check
        chp_no_elc = Set(g.container, name="violations_chp_no_elc", domain=[g.r, g.p])
        with Loop(
            g.Chp[g.r, g.p].where[
                (~(Sum(g.RpcPg[g.r, g.p, g.c].where[g.NrgTmap[g.r, "ELC", g.c]], 1.0)))
            ]
        ):
            chp_no_elc[g.r, g.p] = True
        g.pp_qaput_logger.log_violations(
            violations_df=chp_no_elc.records,
            err_level=1,
            group_desc="Found CHP processes without electricity in the PG",
            message_template="WARNING       -     R={R} P={P}",
        )

    def exec4(self: PpQackMod) -> None:
        g = self.tc
        # *-----------------------------------------------------------------------------
        # * Abort if truly MAJOR ERROR
        # ERRLEV of the raw-GAMS pp_qaput call sites and of g.pp_qaput_logger
        # TODO: use only max_err_level once all pp_qaput call sites are translated
        errlev = max(g.errlev.toValue(), g.pp_qaput_logger.max_err_level)
        if errlev >= 33:
            if errlev == 33:
                g.putgrp[...] = 0.0
                g.pp_qaput_logger.log_violations(
                    violations_df=pd.DataFrame({"ERRLEV": [errlev]}),
                    err_level=33,
                    group_desc=(
                        "Found severe modeling errors (see error code 33 above) ***"
                    ),
                    message_template=(
                        "ERROR ALERT   -     Model Solution is Unreliable         "
                    ),
                )
            else:
                raise ValueError(
                    "*** FATAL QA ERROR - Check the QA_CHECK.LOG file for details ***"
                )

        # PUTOUT of the raw-GAMS pp_qaput call sites, groups of g.pp_qaput_logger
        # TODO: use only seen_groups once all pp_qaput call sites are translated
        if not (g.putout.toValue() or g.pp_qaput_logger.seen_groups):
            g.pp_qaput_logger.log_group_header("ALL QUALITY CHECKS PASSED ***")
        g.putout[...] = 0.0
        g.putgrp[...] = 0.0
        g.errlev[...] = 0.0
        g.pp_qaput_logger.max_err_level = 0
        # PUTCLOSE QLOG; -- the QA lines are written by g.pp_qaput_logger
