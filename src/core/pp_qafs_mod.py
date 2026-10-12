# pp_qafs_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2024 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================
# * Other preprocessing stuff for FLO_SHAR: QA Checks
# *=============================================================================

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pandas as pd
from gamspy import (
    Alias,
    Card,
    Domain,
    If,
    Loop,
    Number,
    Ord,
    Parameter,
    Set,
    SpecialValues,
    Sum,
    sparse,
)
from gamspy.math import Max, abs, mod, project

from core.base_class import GamsClass

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)

AUTO_RELAXED = " (Auto-relaxed)"


def group_sum_violations_df(
    violations: Set, sums: Parameter, relaxed: Set | None = None
) -> pd.DataFrame | None:
    """Violating groups with their SUM (and the Auto-relaxed marker) for QLOG.

    A zero SUM is a genuine value here, so membership comes from ``violations``
    and ``sums`` only supplies the values.
    """
    records = violations.records
    if records is None or records.empty:
        return None
    keys = list(records.columns[:-1])

    violations_df = records[keys].astype(str).reset_index(drop=True)
    sum_records = sums.records
    if sum_records is not None and not sum_records.empty:
        sum_df = sum_records[keys].astype(str).assign(SUM=sum_records["value"].values)
        violations_df = violations_df.merge(sum_df, on=keys, how="left")
    relaxed_records = None if relaxed is None else relaxed.records
    if relaxed_records is not None and not relaxed_records.empty:
        relaxed_df = relaxed_records[keys].astype(str).assign(RELAX=AUTO_RELAXED)
        violations_df = violations_df.merge(relaxed_df, on=keys, how="left")
    return (
        violations_df.reindex(columns=[*keys, "SUM", "RELAX"])
        .fillna({"SUM": 0.0, "RELAX": ""})
        .astype({"SUM": float})
    )


def unsupported_share_violations(g: TimesModelClass) -> Set:
    """Unsupported FLO_SHARE: C not in RPC or CG."""
    r, p, c, cg = g.r, g.p, g.c, g.cg

    violations = Set(
        g.container, name="violations_r_p_c_cg_flo_shar", domain=[r, p, c, cg]
    )
    with Loop(g.RpCcg[r, p, c, cg].where[~g.Rpc[r, p, c].where[g.ComGmap[r, cg, c]]]):
        violations[r, p, c, cg] = True
    return violations


def fx_lo_up_conflict_violations(g: TimesModelClass) -> Set:
    """FLO_SHAR conflict: Both FX + LO/UP specified, latter ignored.

    Also marks the conflicting shares in RTPGIG.
    """
    r, v, p, c, cg, flo_shar = g.r, g.v, g.p, g.c, g.cg, g.flo_shar

    violations = Set(
        g.container,
        name="violations_r_v_p_c_cg_flo_shar_fx",
        domain=[r, g.allyear, p, c, cg],
    )
    with Loop(
        g.RtpCgc[r, v, p, c, cg].where[
            flo_shar[r, v, p, c, cg, "ANNUAL", "LO"]
            + flo_shar[r, v, p, c, cg, "ANNUAL", "UP"]
        ]
    ):
        violations[r, v, p, c, cg] = True
        g.Rtpgig[r, v, p, c, "OUT", cg] = True
    return violations


def _group_violation_symbols(g: TimesModelClass, name: str) -> tuple[Set, Parameter]:
    domain: list[Set | Alias] = [g.r, g.allyear, g.p, g.cg, g.io]
    violations = Set(g.container, name=f"violations_{name}", domain=domain)
    sums = Parameter(g.container, name=f"violations_{name}_sum", domain=domain)
    return violations, sums


def _group_relaxed_set(g: TimesModelClass, violations: Set) -> Set:
    return Set(g.container, name=f"{violations.name}_relaxed", domain=violations.domain)


def redundant_fx_share_violations(
    g: TimesModelClass, sharetol: float, notsharerelaxno: bool
) -> tuple[Set, Parameter]:
    """Inconsistent sum of fixed FLO_SHAREs in Group.

    Also marks in RTPGIG the redundant fixed shares to be removed.
    """
    r, v, p, c, cg, io, flo_shar, RpGic, f, z = (
        g.r,
        g.v,
        g.p,
        g.c,
        g.cg,
        g.io,
        g.flo_shar,
        g.RpGic,
        g.f,
        g.z,
    )
    violations, sums = _group_violation_symbols(g, "flo_shar_fx_sum")
    with Loop(g.RtpCg[r, v, p, cg, io].where[~g.RtpGrp[r, v, p, cg, io]]):
        z[...] = Sum(
            RpGic[r, p, cg, io, c], flo_shar[r, v, p, c, cg, "ANNUAL", "FX"] + 8.0
        )
        f[...] = mod(z, 8.0)
        with If(abs(f - 1.0) > 0.001):
            violations[r, v, p, cg, io] = True
            sums[r, v, p, cg, io] = f
        f[...] = Max(f - 1.0, f / z * 8.0 - sharetol)
        if notsharerelaxno:
            with (
                Loop(RpGic[r, p, cg, io, c].where[z]),
                If(flo_shar[r, v, p, c, cg, "ANNUAL", "FX"] > f),
            ):
                z[...] = 0.0
                g.Rtpgig[r, v, p, cg, io, c] = True
    return violations, sums


def defective_up_share_violations(
    g: TimesModelClass, sharetol: float, notsharerelaxno: bool
) -> tuple[Set, Parameter, Set]:
    """Defective sum of FX and UP FLO_SHAREs in Group.

    Also marks in RTPGIG the UP shares that get relaxed.
    """
    r, v, p, c, cg, io, flo_shar, RpGic, Bdupx, f, z, my_f = (
        g.r,
        g.v,
        g.p,
        g.c,
        g.cg,
        g.io,
        g.flo_shar,
        g.RpGic,
        g.Bdupx,
        g.f,
        g.z,
        g.my_f,
    )
    violations, sums = _group_violation_symbols(g, "flo_shar_up_sum")
    relaxed = _group_relaxed_set(g, violations)
    with Loop(g.RtpCg[r, v, p, cg, io].where[~g.RtpGrp[r, v, p, cg, io]]):
        f[...] = Sum(
            Domain(RpGic[r, p, cg, io, c], Bdupx),
            flo_shar[r, v, p, c, cg, "ANNUAL", Bdupx],
        )
        with If(f < 1.0 + sharetol):
            z[...] = 1.0
            if notsharerelaxno:
                with Loop(RpGic[r, p, cg, io, c].where[z]):
                    my_f[...] = flo_shar[r, v, p, c, cg, "ANNUAL", "UP"]
                    with If((my_f > f - 1.0).where[my_f]):
                        z[...] = 0.0
                        g.Rtpgig[r, v, p, cg, "OUT", c] = True
            with If(f < 1.0 - Number(sharetol).where[~z]):
                violations[r, v, p, cg, io] = True
                sums[r, v, p, cg, io] = f
                with If(~z):
                    relaxed[r, v, p, cg, io] = True
    return violations, sums, relaxed


def excessive_lo_share_violations(
    g: TimesModelClass, sharetol: float, notsharerelaxno: bool
) -> tuple[Set, Parameter, Set]:
    """Excessive sum of FX and LO FLO_SHAREs in Group.

    Also marks in RTPGIG the LO shares that get relaxed.
    """
    r, v, p, c, cg, io, flo_shar, RpGic, Bdlox, f, z, my_f = (
        g.r,
        g.v,
        g.p,
        g.c,
        g.cg,
        g.io,
        g.flo_shar,
        g.RpGic,
        g.Bdlox,
        g.f,
        g.z,
        g.my_f,
    )
    violations, sums = _group_violation_symbols(g, "flo_shar_lo_sum")
    relaxed = _group_relaxed_set(g, violations)
    with Loop(g.RtpGrp[g.RtpCg[r, v, p, cg, io]]):
        f[...] = Sum(
            Domain(RpGic[r, p, cg, io, c], Bdlox),
            flo_shar[r, v, p, c, cg, "ANNUAL", Bdlox],
        )
        with If(f > 1.0 - sharetol):
            z[...] = 1.0
            my_f[...] = 0.0
            with If(f > 1.0 + sharetol):
                my_f[...] = 1.0
                violations[r, v, p, cg, io] = True
                sums[r, v, p, cg, io] = f
            f[...] = Max(0.0, f - 1.0)
            with (
                Loop(Domain(RpGic[r, p, cg, io, c], Bdlox).where[z]),
                If(flo_shar[r, v, p, c, cg, "ANNUAL", Bdlox] > f),
            ):
                z[...] = 0.0
                if notsharerelaxno:
                    g.Rtpgig[r, v, p, cg, "OUT", c] = True
                    with If(my_f):
                        relaxed[r, v, p, cg, io] = True
    return violations, sums, relaxed


class PpQafsMod(GamsClass):
    """Translation unit for pp_qafs.mod."""

    # Instance attributes
    module_name: str = "pp_qafs_mod"
    gams_source: str = "pp_qafs.mod"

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
        r, allyear, p, cg, io, c = g.r, g.allyear, g.p, g.cg, g.io, g.c
        g.Rtpgig = Set(m, name="RTPGIG", domain=[r, allyear, p, cg, io, cg])
        g.RtpCg = Set(m, name="RTP_CG", domain=[r, allyear, p, cg, io])
        g.RtpGrp = Set(m, name="RTP_GRP", domain=[r, allyear, p, cg, io])
        g.RpGic = Set(m, name="RP_GIC", domain=[r, p, cg, io, c])

        self.tc.enqueue(self.pp_qafs_exec1)
        if not self.env.is_set("sharetol"):
            self.env.set_local("sharetol", "9E-5")
            self.env.set_local("sharetol_GP", 9e-5)
        self.tc.enqueue(
            self.pp_qafs_exec2,
            sharetol=self.env.sharetol_GP,
            notsharerelaxno=(self.env.sharelax != "NO"),
        )

    def pp_qafs_exec1(self: PpQafsMod) -> None:
        g = self.tc
        r, v, p, c, cg, io, s, ll, bd = g.r, g.v, g.p, g.c, g.cg, g.io, g.s, g.ll, g.bd
        flo_shar, RpCcg, Rtpgig, RtpCgc, RpGic, RtpCg, Top, ComGmap = (
            g.flo_shar,
            g.RpCcg,
            g.Rtpgig,
            g.RtpCgc,
            g.RpGic,
            g.RtpCg,
            g.Top,
            g.ComGmap,
        )
        # * Collect the Groups involved
        project(source=flo_shar, target=RpCcg, direction="left")
        g.putgrp[...] = 0.0
        violations = unsupported_share_violations(g)
        g.pp_qaput_logger.log_violations(
            violations_df=violations.records,
            err_level=7,
            group_desc="Unsupported FLO_SHARE: C not in RPC or CG",
            message_template="SEVERE ERROR  -     R={R} P={P} C={C} CG={CG}",
        )
        if violations.number_records:
            RpCcg[r, p, c, cg].where[~ComGmap[r, cg, c]] = False
        Rtpgig[r, "0", p, c, io, cg].where[
            Top[r, p, c, io].where[RpCcg[r, p, c, cg]]
        ] = True
        with Loop(Rtpgig[r, "0", p, c, io, cg]):
            g.RpgRed[r, p, cg, io] = True
        RtpCgc[r, v, p, c, cg] = sparse(
            Sum(bd.where[flo_shar[r, v, p, c, cg, "ANNUAL", bd]], 1.0)
        )
        RpGic[g.RpgRed[r, p, cg, io], c].where[
            Top[r, p, c, io].where[ComGmap[r, cg, c]]
        ] = True
        RtpCg[g.Rtp[r, v, p], cg, io] = sparse(
            Sum(RtpCgc[r, v, p, c, cg].where[RpGic[r, p, cg, io, c]], 1.0)
        )
        g.Uncd7.setRecords(None)
        g.Uncd7[
            r, ll.lag(Ord(ll), "circular"), p, c, cg, s.lag(Ord(s), "circular"), bd
        ] = sparse(flo_shar[r, ll, p, c, cg, s, bd].where[~g.Annual[s]])
        with Loop(Domain(g.Uncd7[r, ll, p, c, cg, s, bd], RpGic[r, p, cg, io, c])):
            RtpCg[r, v, p, cg, io] = False
        RtpCgc.setRecords(None)
        Rtpgig.setRecords(None)
        RpCcg.setRecords(None)
        # *------------------------------------------------------------------------------
        # * Check simultaneous FX+LO/UP
        RtpCgc[r, v, p, c, cg] = sparse(flo_shar[r, v, p, c, cg, "ANNUAL", "FX"])
        g.putgrp[...] = 0.0
        violations = fx_lo_up_conflict_violations(g)
        g.pp_qaput_logger.log_violations(
            violations_df=violations.records,
            err_level=1,
            group_desc="FLO_SHAR conflict: Both FX + LO/UP specified, latter ignored",
            message_template="WARNING       -     R={R} Y={ALLYEAR} P={P} CG={CG} C={C}",
        )
        flo_shar[r, v, p, c, cg, s, g.Bdneq].where[Rtpgig[r, v, p, c, "OUT", cg]] = 0.0
        Rtpgig.setRecords(None)

    def pp_qafs_exec2(
        self: PpQafsMod,
        sharetol: float,
        notsharerelaxno: bool,
    ) -> None:
        g = self.tc
        r, v, p, c, cg, io, s, bd = g.r, g.v, g.p, g.c, g.cg, g.io, g.s, g.bd
        flo_shar, Rtpgig, RtpCgc, RpGic, RtpCg, RtpGrp, Rtp = (
            g.flo_shar,
            g.Rtpgig,
            g.RtpCgc,
            g.RpGic,
            g.RtpCg,
            g.RtpGrp,
            g.Rtp,
        )
        flo_shar[Rtp[r, v, p], c, cg, s[g.tsl], bd["UP"]].where[
            (flo_shar[Rtp, c, cg, s, bd].where[g.ComGmap[r, cg, c]] >= 1.0).where[
                flo_shar[Rtp, c, cg, s, bd]
            ]
        ] = 0.0
        flo_shar[r, v, p, c, cg, s, g.Bdupx[bd]].where[
            (flo_shar[r, v, p, c, cg, s, bd] < sharetol).where[
                flo_shar[r, v, p, c, cg, s, bd]
            ]
        ] = SpecialValues.EPS
        flo_shar[r, v, p, c, cg, s, g.Bdlox[bd]].where[
            (abs(flo_shar[r, v, p, c, cg, s, bd] - 1.0) < sharetol).where[
                flo_shar[r, v, p, c, cg, s, bd]
            ]
        ] = 1.0
        # *-----------------------------------------------------------------------------
        # * Check for redundant fixed shares
        # * RTP_CGC(R,V,P,C,CG) $= FLO_SHAR(R,V,P,C,CG,'ANNUAL','FX');
        # * Get the good Groups by including those that have not been fixed
        Rtpgig[RtpCg[r, v, p, cg, io], c].where[
            (~RtpCgc[r, v, p, c, cg]).where[RpGic[r, p, cg, io, c]]
        ] = True
        with Loop(Rtpgig[r, v, p, cg, io, c]):
            RtpGrp[r, v, p, cg, io] = True
        Rtpgig.setRecords(None)
        g.putgrp[...] = 0.0
        violations, sums = redundant_fx_share_violations(g, sharetol, notsharerelaxno)
        g.pp_qaput_logger.log_violations(
            violations_df=group_sum_violations_df(violations, sums),
            err_level=7,
            group_desc="Inconsistent sum of fixed FLO_SHAREs in Group",
            message_template=(
                "SEVERE ERROR  -     R={R} P={P} V={ALLYEAR} CG={CG} SUM={SUM:.5f}"
            ),
        )
        if Rtpgig.number_records:
            with Loop(io):
                flo_shar[r, v, p, c, cg, s, bd].where[Rtpgig[r, v, p, cg, io, c]] = 0.0
            g.f[...] = Card(Rtpgig)
            print("Redundant Veda FLO_SHAR bounds removed:", Rtpgig.number_records)
        RtpGrp.setRecords(None)
        # *------------------------------------------------------------------------------
        # * Check for defective FX/UP shares
        RtpCgc[r, v, p, c, cg] = sparse(flo_shar[r, v, p, c, cg, "ANNUAL", "UP"])
        # * Get the good Groups by including those that have not been fixed
        Rtpgig[RtpCg[r, v, p, cg, io], c].where[
            (~RtpCgc[r, v, p, c, cg]).where[RpGic[r, p, cg, io, c]]
        ] = True
        with Loop(Rtpgig[r, v, p, cg, io, c]):
            RtpGrp[r, v, p, cg, io] = True
        Rtpgig.setRecords(None)
        g.putgrp[...] = 0.0
        violations, sums, relaxed = defective_up_share_violations(
            g, sharetol, notsharerelaxno
        )
        g.pp_qaput_logger.log_violations(
            violations_df=group_sum_violations_df(violations, sums, relaxed),
            err_level=7,
            group_desc="Defective sum of FX and UP FLO_SHAREs in Group",
            message_template=(
                "SEVERE ERROR  -     R={R} P={P} V={ALLYEAR} CG={CG} SUM={SUM:.5f}{RELAX}"
            ),
        )
        RtpGrp.setRecords(None)
        RtpCgc.setRecords(None)
        with Loop(io):
            with Loop(Rtpgig[r, v, p, cg, "OUT", c].where[RpGic[r, p, cg, io, c]]):
                RtpGrp[r, v, p, cg, io] = True
            RtpCgc[r, v, p, cg, c].where[
                RpGic[r, p, cg, io, c].where[RtpGrp[r, v, p, cg, io]]
            ] = True
        flo_shar[r, v, p, c, cg, "ANNUAL", "FX"].where[
            ~Rtpgig[r, v, p, cg, "OUT", c]
        ] = sparse(
            flo_shar[r, v, p, c, cg, "ANNUAL", "UP"].where[RtpCgc[r, v, p, cg, c]]
        )
        flo_shar[r, v, p, c, cg, "ANNUAL", g.Bdneq].where[RtpCgc[r, v, p, cg, c]] = 0.0
        RtpGrp.setRecords(None)
        RtpCgc.setRecords(None)
        # *------------------------------------------------------------------------------
        # * Check for excessive FX/LO shares
        RtpCgc[r, v, p, c, cg] = sparse(
            Sum(g.Bdlox.where[flo_shar[r, v, p, c, cg, "ANNUAL", g.Bdlox]], 1.0)
        )
        with Loop(Domain(RpGic[r, p, cg, io, c], RtpCgc[r, v, p, c, cg])):
            RtpGrp[r, v, p, cg, io] = True
        Rtpgig.setRecords(None)
        g.putgrp[...] = 0.0
        violations, sums, relaxed = excessive_lo_share_violations(
            g, sharetol, notsharerelaxno
        )
        g.pp_qaput_logger.log_violations(
            violations_df=group_sum_violations_df(violations, sums, relaxed),
            err_level=7,
            group_desc="Excessive sum of FX and LO FLO_SHAREs in Group",
            message_template=(
                "SEVERE ERROR  -     R={R} P={P} V={ALLYEAR} CG={CG} SUM={SUM:.5f}{RELAX}"
            ),
        )
        RtpGrp.setRecords(None)
        RtpCgc.setRecords(None)
        with Loop(io):
            with Loop(Rtpgig[r, v, p, cg, "OUT", c].where[RpGic[r, p, cg, io, c]]):
                RtpGrp[r, v, p, cg, io] = True
            RtpCgc[r, v, p, cg, c].where[
                RpGic[r, p, cg, io, c].where[RtpGrp[r, v, p, cg, io]]
            ] = True
        flo_shar[r, v, p, c, cg, "ANNUAL", "FX"].where[RtpCgc[r, v, p, cg, c]] = (
            flo_shar[r, v, p, c, cg, "ANNUAL", "LO"]
            + flo_shar[r, v, p, c, cg, "ANNUAL", "FX"]
            + SpecialValues.EPS
        )
        flo_shar[r, v, p, c, cg, "ANNUAL", bd].where[
            (g.Bdneq[bd] + Rtpgig[r, v, p, cg, "OUT", c]).where[RtpCgc[r, v, p, cg, c]]
        ] = 0.0
        RpGic.setRecords(None)
        RtpCgc.setRecords(None)
        Rtpgig.setRecords(None)
        RtpCg.setRecords(None)
        RtpGrp.setRecords(None)
        g.putgrp[...] = 0.0
