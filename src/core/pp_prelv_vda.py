# pp_prelv_vda.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * pp_prelvl.vda - Auxiliary preprocessing before levelizing
# *=============================================================================*
# * Called AFTER establishing RTCS_VARC and RPCS_VAR.
# *-----------------------------------------------------------------------------

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import Card, Loop, Number, Set, SpecialValues, Sum, sparse
from gamspy.math import Min, project, sign

from core.base_class import GamsClass
from core.dynslite_vda import DynsliteVda
from core.powerflo_vda import PowerfloVda, PowerfloVdaConfig
from core.pp_lvlfc_mod import PpLvlfcMod, PpLvlfcModConfig
from core.utils import scalar_value

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


def flo_emis_source_group_violations(g: TimesModelClass) -> Set:
    """FLO_EMIS with no members of source group in process - ignored."""
    r, p, cg, Com = g.r, g.p, g.cg, g.Com

    violations = Set(
        g.container, name="violations_r_p_cg_com_flo_emis", domain=[r, p, cg, Com]
    )
    with Loop(g.RpCgc[r, p, cg, Com].where[g.RpcEmis[r, p, Com]]):
        violations[r, p, cg, Com] = True
    return violations


class PpPrelvVda(GamsClass):
    """Translation unit for pp_prelv.vda."""

    # Instance attributes
    module_name: str = "pp_prelv_vda"
    gams_source: str = "pp_prelv.vda"

    def __init__(
        self, tc: TimesModelClass, env: CompileEnvironment, arg1: str, arg2: str
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.arg1 = arg1
        self.arg2 = arg2
        self.compile()

    def compile(self: PpPrelvVda) -> None:
        g = self.tc
        self.tc.enqueue(self.restore_ncap_tlife, dflbl=self.env.dflbl)
        self.tc.enqueue(
            self.filter_vda_flop, pgprim=self.env.pgprim, shell=self.env.shell
        )
        self.tc.enqueue(self.exec1)
        self.tc.enqueue(self.preprocess_vda_flop)
        self.tc.enqueue(self.partition_groups)

        self.tc.enqueue(self.process_trackp)
        self.tc.enqueue(self.update_trackp)
        self.tc.enqueue(self.vda_flop_direction)
        self.tc.enqueue(self.set_flo_sum)
        self.tc.enqueue(self.distribute_ire_flosum, pgprim=self.env.pgprim)
        self.tc.enqueue(self.preprocess_flo_emis)
        self.tc.enqueue(self.update_src_commodities)
        self.tc.enqueue(self.add_activity_src, pgprim=self.env.pgprim)
        self.tc.enqueue(self.add_single_src_commodity, pgprim=self.env.pgprim)
        self.tc.enqueue(self.preprocessing_for_veda_interface_before_include)
        self.include(
            PpLvlfcMod(
                self.tc,
                self.env,
                config=PpLvlfcModConfig(
                    arg1=g.flo_fr,
                    arg2=(g.p, g.c),
                    arg3=g.RpcsVar,
                    arg4=(g.bd,),
                    arg5=("0", "0"),
                    arg6=g.allts,
                    arg7=(g.t,),
                    arg8=g.RpcConly[g.r, g.t, g.p, g.c],
                ),
            )
        )

        self.tc.enqueue(self.preprocessing_for_veda_interface_after_include)
        if self.env.powerflo.upper() == "YES":
            self.include(PowerfloVda(self.tc, self.env, config=PowerfloVdaConfig()))
        self.tc.enqueue(self.set_com_var_def_bounds)
        if self.env.rts() != "S":
            self.include(DynsliteVda(self.tc, self.env, arg1="PRELEV"))

    def restore_ncap_tlife(self: PpPrelvVda, dflbl: str) -> None:
        g = self.tc
        # * Restore NCAP_TLIFE for RESID
        with Loop(g.PyrS[g.v]):
            g.ncap_tlife[g.r, g.v, g.p].where[g.prc_resid[g.r, dflbl, g.p]] = (
                g.prc_resid[g.r, dflbl, g.p]
            )

    def filter_vda_flop(self: PpPrelvVda, pgprim: str, shell: str) -> None:
        g = self.tc
        r, p, c = g.r, g.p, g.c
        # * For filtering VDA_FLOP, check ACT_EFF groups
        g.Trackpc[g.RpcSpg[r, p, c]].where[
            (~g.Rpg1ace[r, p, c, c]).where[g.RpcAce[r, p, pgprim]]
        ] = True
        g.z[...] = Card(g.vda_flop)
        g.vda_flop[r, g.ll, p, c, g.s].where[
            (~g.KeepFlof[r, p, c]).where[g.Trackpc[r, p, c]]
        ] = 0.0
        if shell.upper() == "ANSWER":
            g.prc_actflo[r, g.v, p, c].where[
                (~g.KeepFlof[r, p, c]).where[g.Trackpc[r, p, c]]
            ] = 0.0

    def exec1(self: PpPrelvVda) -> None:
        g = self.tc
        r, v, p, c, s = g.r, g.v, g.p, g.c, g.s
        Trackpc, RpGrp, RpXred, RpcAflo, act_flo, vda_flop = (
            g.Trackpc,
            g.RpGrp,
            g.RpXred,
            g.RpcAflo,
            g.act_flo,
            g.vda_flop,
        )
        g.z[...] = g.z - Card(vda_flop)
        if z := scalar_value(g.z):
            print("Deleted FLOPS for SPG:", z)
        # * Residual values
        act_flo[r, g.ll, p, c, s].where[g.RpsPrcts[r, p, s]] = 0.0
        project(source=act_flo, target=RpcAflo)
        project(source=vda_flop, target=RpGrp)
        project(source=RpGrp, target=g.PrcAct)
        act_flo.setRecords(None)
        g.KeepFlof.setRecords(None)
        Trackpc.setRecords(None)
        Trackpc[RpGrp[g.Rpc]] = True
        RpGrp[Trackpc] = False
        RpXred[g.PrcAct[r, p]] = (
            ~(g.RpPgflo[r, p] + g.RpPgact[r, p] + g.RpSgs[r, p])
        ).where[(~g.Chp[r, p]) | RpXred[r, p]]
        RpcAflo[Trackpc[g.RpStd[RpXred], c]] = True
        RpcAflo[r, p, c].where[(~Trackpc[r, p, c]) | g.RpcPg[r, p, c]] = False
        act_flo[r, v, p, c, s].where[RpcAflo[r, p, c]] = sparse(vda_flop[r, v, p, c, s])
        vda_flop[g.Rtp, c, s].where[act_flo[g.Rtp, c, s]] = 1.0

    def preprocess_vda_flop(self: PpPrelvVda) -> None:
        g = self.tc
        r, v, p, c = g.r, g.v, g.p, g.c
        Trackpc, RpcPg = g.Trackpc, g.RpcPg
        # *-----------------------------------------------------------------------------
        # * Preprocessing of VDA_FLOP after establishing PRC_SPG
        # * RP_GRP contains only CGs not in topology, but including some C in RPC
        g.RpGrp[r, p, g.cg].where[
            ~Sum(g.Rpc[r, p, c].where[g.ComGmap[r, g.cg, c]], 1.0)
        ] = False
        # * Set PRC_CG now automatically
        g.PrcCg[g.RpGrp] = True
        # * Identify processes with PG-based FLO_SUMs
        with Loop(Trackpc[RpcPg[r, p, c]]):
            g.Trackp[r, p] = True
        # * Add default value for PG commodities not in TRACKPC
        g.vda_flop[g.Rtp[r, v, p], c, g.Annual].where[
            (RpcPg[r, p, c] * (~Trackpc[r, p, c])).where[g.Trackp[r, p]]
        ] = 1.0
        # * Remove all PG commodities from TRACKPC:
        Trackpc[RpcPg] = False

    def partition_groups(self: PpPrelvVda) -> None:
        g = self.tc
        r, p, cg, cg2 = g.r, g.p, g.cg, g.cg2
        CgGrp, RpccFfunc = g.CgGrp, g.RpccFfunc
        # *-----------------------------------------------------------------------------
        # * Partition the groups into direct/PG based ones
        CgGrp[g.RpPg[r, p, cg2], cg].where[g.RpGrp[r, p, cg]] = True
        RpccFfunc[CgGrp[g.Trackp[r, p], cg2, cg]].where[
            Sum(g.RpcSpg[r, p, g.c].where[g.ComGmap[r, cg, g.c]], 1.0)
        ] = True
        CgGrp[RpccFfunc] = False
        g.RpGrp.setRecords(None)
        g.PrcAct.setRecords(None)

    def process_trackp(self: PpPrelvVda) -> None:
        g = self.tc
        # *-----------------------------------------------------------------------------
        # * Remove from TRACKP those processes for which CG has been defined:
        with Loop(g.RpccFfunc[g.r, g.p, g.cg2, g.cg]):
            g.Trackp[g.r, g.p] = False

    def update_trackp(self: PpPrelvVda) -> None:
        g = self.tc
        Rp, Trackp, Trackpc, RpcSpg = g.Rp, g.Trackp, g.Trackpc, g.RpcSpg
        # * Add into FFUNC single SPG commodities for remaining TRACKP:
        Trackp[Rp].where[Sum(RpcSpg[Trackpc[Rp, g.c]], 1.0) != 1.0] = False
        g.RpccFfunc[g.RpPg[Trackp[Rp], g.cg], g.c] = sparse(
            Sum(RpcSpg[Trackpc[Rp, g.c]], 1.0)
        )
        Trackpc[RpcSpg[Trackp, g.c]] = False

    def vda_flop_direction(self: PpPrelvVda) -> None:
        g = self.tc
        # *-----------------------------------------------------------------------------
        # * VDA_FLOP is in the direction from the PG to the CG:
        g.flo_func[g.Rtp[g.r, g.v, g.p], g.cg2, g.cg, g.s].where[
            g.RpccFfunc[g.r, g.p, g.cg2, g.cg]
        ] = g.vda_flop[g.Rtp, g.cg, g.s]

    def set_flo_sum(self: PpPrelvVda) -> None:
        g = self.tc
        r, v, p, c, cg, cg2, s, Com = g.r, g.v, g.p, g.c, g.cg, g.cg2, g.s, g.Com
        Rtp, RpcPg, Trackpc, flo_sum, vda_flop, prc_actflo = (
            g.Rtp,
            g.RpcPg,
            g.Trackpc,
            g.flo_sum,
            g.vda_flop,
            g.prc_actflo,
        )
        # *-----------------------------------------------------------------------------
        # * Set FLO_SUM for individual commodities in PG:
        flo_sum[Rtp[r, v, p], cg2, c, cg, s].where[
            RpcPg[r, p, c].where[g.RpccFfunc[r, p, cg2, cg]]
        ] = vda_flop[Rtp, c, s] * (1.0 / prc_actflo[Rtp, c])
        # * Set FLO_SUM for groups of commodities:
        flo_sum[Rtp[r, v, p], cg2, c, cg, s].where[
            RpcPg[r, p, c].where[g.CgGrp[r, p, cg2, cg]]
        ] = vda_flop[Rtp, cg, s] * (1.0 / prc_actflo[Rtp, c])
        # * Finally, handle single commodities without a group (and not in PG either)
        flo_sum[Rtp[r, v, p], cg, c, Com, s].where[
            g.RpPg[r, p, cg] * RpcPg[r, p, c] * Trackpc[r, p, Com]
        ] = sparse(vda_flop[Rtp, Com, s] * (1.0 / prc_actflo[Rtp, c]))
        g.flo_func[Rtp[r, v, p], g.Actcg, c, g.Annual[s]].where[
            (g.flo_funcx[Rtp, g.Actcg, c] < 0.0).where[Trackpc[r, p, c]]
        ] = sparse(vda_flop[Rtp, c, s])
        g.Trackp.setRecords(None)
        Trackpc.setRecords(None)
        vda_flop.setRecords(None)
        g.CgGrp.setRecords(None)
        g.RpccFfunc.setRecords(None)

    def distribute_ire_flosum(self: PpPrelvVda, pgprim: str) -> None:
        g = self.tc
        r, v, p, c = g.r, g.v, g.p, g.c
        # *-----------------------------------------------------------------------------
        # * Distribute IRE_FLOSUM for ACT; Ignore possible overwriting for now
        g.prc_actflo[r, v, p, c] = sparse(
            g.flo_emis[r, v, p, pgprim, c, "ANNUAL"].where[g.PrcMap[r, "STG", p]]
        )
        g.ire_flosum[r, v, p, c[g.Actcg], g.s, g.ie, g.Com, "OUT"] = sparse(
            g.flo_emis[r, v, p, c, g.Com, g.s].where[g.RpAire[r, p, g.ie]]
        )

    def preprocess_flo_emis(self: PpPrelvVda) -> None:
        g = self.tc
        r, v, p, c, s, Com = g.r, g.v, g.p, g.c, g.s, g.Com
        RpCgc, RpccFfunc, Rtp, flo_emis = g.RpCgc, g.RpccFfunc, g.Rtp, g.flo_emis
        # * Preprocessing of FLO_EMIS
        project(source=flo_emis, target=RpCgc, direction="left")
        flo_emis[Rtp[r, v, p], c, c, s].where[
            RpCgc[r, p, c, c].where[g.RpcPg[r, p, c]]
        ] = 1.0 + (flo_emis[Rtp, c, c, s] - 1.0) / g.prc_actflo[Rtp, c]
        RpCgc[g.RpIre[r, p], g.cg, c] = False
        RpCgc[g.RpcStg, c] = False
        RpccFfunc[RpCgc[g.Rpc, Com]] = True
        RpCgc[RpccFfunc[g.Rpc, Com]] = False
        g.RpcEmis[r, p, c].where[Sum(RpccFfunc[r, p, Com, c], 1.0)] = False

    def update_src_commodities(self: PpPrelvVda) -> None:
        g = self.tc
        r, p, c, cg, Com, Fsck = g.r, g.p, g.c, g.cg, g.Com, g.Fsck
        # * Add groups of source commodities
        Fsck[g.RpCgc[r, p, cg, Com], c].where[
            g.ComGmap[r, cg, c].where[g.Rpc[r, p, c]]
        ] = True
        with Loop(Fsck[r, p, cg, Com, c]):
            g.flo_sum[r, g.v, p, Com, c, Com, g.s] = sparse(
                g.flo_emis[r, g.v, p, cg, Com, g.s]
            )
        g.RpcEmis[r, p, Com].where[Sum(Fsck[r, p, cg, Com, c], 1.0)] = False

    def add_activity_src(self: PpPrelvVda, pgprim: str) -> None:
        g = self.tc
        r, v, p, c, cg, Com = g.r, g.v, g.p, g.c, g.cg, g.Com
        Rtp, RpCgc, RpcEmis, flo_sum = g.Rtp, g.RpCgc, g.RpcEmis, g.flo_sum
        # * Add activity sources
        flo_sum[Rtp[r, v, p], Com, c, Com, g.s].where[
            g.RpcPg[r, p, c].where[RpCgc[r, p, pgprim, Com]]
        ] = g.flo_emis[Rtp, pgprim, Com, g.s] / g.prc_actflo[Rtp, c]
        RpCgc[r, p, pgprim, c] = False
        g.putgrp[...] = 0.0
        violations = flo_emis_source_group_violations(g)
        g.pp_qaput_logger.log_violations(
            violations_df=violations.records,
            err_level=1,
            group_desc="FLO_EMIS with no members of source group in process - ignored",
            message_template="WARNING       -     R={R} P={P} CG={CG} COM={COM}",
        )
        flo_sum[Rtp[r, v, p], Com, c, Com, g.Annual].where[g.RpcPg[r, p, c]] = sparse(
            Sum(RpCgc[r, p, cg, Com].where[RpcEmis[r, p, Com]], SpecialValues.EPS)
        )

    def add_single_src_commodity(self: PpPrelvVda, pgprim: str) -> None:
        g = self.tc
        r, v, p, c, s, Com = g.r, g.v, g.p, g.c, g.s, g.Com
        CgGrp, Rtp, flo_emis = g.CgGrp, g.Rtp, g.flo_emis
        # * Add single source commodities
        g.RpCgc.setRecords(None)
        g.Fsck.setRecords(None)
        g.RpcEmis.setRecords(None)
        project(source=g.RpccFfunc, target=CgGrp)
        g.flo_sum[Rtp[r, v, p], c, Com, c, s].where[CgGrp[r, p, c, Com]] = flo_emis[
            Rtp, Com, c, s
        ]
        g.flo_eff[Rtp[r, v, p], c, Com, s].where[
            (~CgGrp[r, p, c, Com]).where[g.RpcPg[r, p, Com].where[g.Chp[r, p]]]
        ] = sparse(flo_emis[Rtp, pgprim, c, s])
        project(source=g.ire_bnd, target=g.Ne)
        CgGrp.setRecords(None)
        g.RpccFfunc.setRecords(None)
        flo_emis.setRecords(None)

    def preprocessing_for_veda_interface_before_include(self: PpPrelvVda) -> None:
        g = self.tc
        r, p, c, cg, s, bd = g.r, g.p, g.c, g.cg, g.s, g.bd
        flo_shar, flo_ashar = g.flo_shar, g.flo_ashar
        # *-----------------------------------------------------------------------------
        # * Remove non-standard shares from FLO_SHAR
        flo_ashar[r, g.DmYear, p, c, cg, s, bd] = sparse(
            flo_shar[r, g.DmYear, p, c, cg, s, bd].where[~g.RpStd[r, p]]
        )
        flo_shar[r, g.ll, p, c, cg, s, bd].where[
            flo_ashar[r, g.ll, p, c, cg, s, bd]
        ] = 0.0
        g.ncap_chpr[g.Rtp[r, g.v, p], "N"] = sparse(g.ncap_chpr[r, "0", p, "N"])
        # * Support for levelised FLO_FR
        g.RpcConly[g.Rtp, c] = sparse(
            Sum(g.lA.where[g.flo_fr[g.Rtp, c, "ANNUAL", g.lA]], 1.0)
        )

    def preprocessing_for_veda_interface_after_include(self: PpPrelvVda) -> None:
        g = self.tc
        r, t, p, c, s, ts, bd = g.r, g.t, g.p, g.c, g.s, g.ts, g.bd
        RpcConly, RpcsVar, Rtpc, Rvpcsl, flo_fr = (
            g.RpcConly,
            g.RpcsVar,
            g.Rtpc,
            g.Rvpcsl,
            g.flo_fr,
        )
        flo_fr[RpcConly[r, t, p, c], s, "N"] = Min(
            1.0,
            Sum(g.RsBelow1[r, s, ts].where[RpcsVar[r, p, c, ts]], g.g_yrfr[r, ts]),
        ).where[g.ts_cycle[r, s]]
        flo_fr[RpcConly[r, t, p, c], s, bd].where[flo_fr[r, t, p, c, s, bd]] = (
            flo_fr[r, t, p, c, s, bd] * g.g_yrfr[r, s].where[RpcsVar[r, p, c, s]]
        )
        # * Support using aggregated ANNUAL variable for FLO_FR fractions
        if flo_fr.number_records:
            Rvpcsl[Rtpc[r, t, p, c], ts[s + g.stoa[s]], bd].where[
                flo_fr[r, "0", p, c, ts, bd].where[flo_fr[Rtpc, s, bd]]
            ] = True
            Rvpcsl[Rtpc[r, t, p, c], s + g.stoa[s], bd].where[flo_fr[Rtpc, s, "N"]] = (
                False
            )
            Rvpcsl[Rtpc[r, t, p, c], s, "N"].where[g.ts_cycle[r, s]] = sparse(
                Sum(Rvpcsl[Rtpc, ts, bd], 1.0)
            )
        flo_fr[Rvpcsl[r, t, p, c, s, "N"]].where[~RpcsVar[r, p, c, s]] = (
            SpecialValues.EPS + Number(1.0).where[g.Annual[s]]
        )
        # * Cleanup some dummies
        g.TopIre["IMPEXP", c, r, c, p[g.dumimp]].where[~g.Ne[r, c]] = False
        g.Ne.setRecords(None)
        Rvpcsl.setRecords(None)
        RpcConly.setRecords(None)

    def set_com_var_def_bounds(self: PpPrelvVda) -> None:
        g = self.tc
        r, t, c, s, bd = g.r, g.t, g.c, g.s, g.bd
        Rtc, RtcsVarc, Bdlox, Bdneq = g.Rtc, g.RtcsVarc, g.Bdlox, g.Bdneq
        # * Set COM_VAR default bounds
        for com_bnd in (g.com_bndnet, g.com_bndprd):
            com_bnd[r, t, c, g.Annual[s], "N"].where[~com_bnd[r, t, c, s, "N"]] = (
                sparse(com_bnd[r, "0", c, s, "N"])
            )
            com_bnd[RtcsVarc[Rtc, s], Bdlox[bd]].where[
                (~com_bnd[Rtc, s, bd]).where[com_bnd[Rtc, "ANNUAL", "N"]]
            ] = (
                SpecialValues.EPS - Number(SpecialValues.POSINF).where[Bdneq[bd]]
            ).where[-sign(com_bnd[Rtc, "ANNUAL", "N"]) == Number(1.0).where[Bdneq[bd]]]
