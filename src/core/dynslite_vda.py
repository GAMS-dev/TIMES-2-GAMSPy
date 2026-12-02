# dynslite_vda.py

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from gamspy import Domain, Else, If, Loop, Number, Ord, Set, Sum, sparse
from gamspy.math import project

from core.base_class import GamsClass
from core.fillparm_gms import FillparmGmsConfig, fillparm

if TYPE_CHECKING:
    from gamspy import Alias, Expression
    from gamspy._algebra.condition import Condition
    from gamspy._symbols.implicits import ImplicitParameter

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


def shared_branches_violations(g: TimesModelClass) -> Set:
    """Unsupported dynamic timeslice trees with overlap -- Fatal."""
    violations = Set(
        g.container, name="violations_r_t_shared_branches", domain=[g.r, g.t]
    )
    violations[g.RtPp[g.r, g.t]].where[
        Sum(
            Domain(
                g.RsBelow1[g.r, g.Annual, g.ts],
                g.s[g.ts.lag(g.rs_stg[g.r, g.ts], "circular")],
            ).where[((~(g.norts[g.r, g.t, g.ts])).where[g.norts[g.r, g.t, g.s]])],
            1.0,
        )
    ] = True
    return violations


class DynsliteVda(GamsClass):
    """Translation unit for dynslite.vda."""

    # Instance attributes
    module_name: str = "dynslite_vda"
    gams_source: str = "dynslite.vda"

    def __init__(
        self: DynsliteVda,
        tc: TimesModelClass,
        env: CompileEnvironment,
        arg1: Literal["PRELEV", "CLEAR", "REDUCE", "POSTLEV"],
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.arg1 = arg1
        self.compile()

    def compile(self: DynsliteVda) -> None:
        g = self.tc
        if self.env.rts() == "S":
            return
        tmp = g.norts[g.r, g.t, g.s]
        rts = g.norts[g.r, g.v, g.s] + g.norts[g.r, g.t, g.s].where[g.Pastmile[g.v]]
        if self.arg1.upper() == "PRELEV":
            self.tc.enqueue(
                self.prelev_exec, ducyes=self.env.duc.upper() == "YES", tmp=tmp
            )
        if self.arg1.upper() in ["PRELEV", "CLEAR"]:
            self.tc.enqueue(self.clear_exec, tmp=tmp, rts=rts)
        elif self.arg1.upper() == "REDUCE":
            self.tc.enqueue(self.reduce_exec, tmp=tmp)
        elif self.arg1.upper() == "POSTLEV":
            self.env.set_scoped("reset", 0)
            self.tc.enqueue(
                self.postlev_exec, dflbl=self.env.dflbl, reset=self.env.reset
            )
            self.tc.enqueue(self.clear_exec, tmp=tmp, rts=rts)

    def prelev_exec(self: DynsliteVda, ducyes: bool, tmp: ImplicitParameter) -> None:
        g = self.tc

        if g.norts.number_records > 0:
            if ducyes:
                raise ValueError("TS_OFF cannot be used with DUC")

            # * Re-calculate the leads for the SEASON timeslice cycle
            with Loop(Domain(g.r, g.Annual[g.s], g.t)):
                g.f[...] = 0.0
                with Loop(
                    g.RsBelow1[g.r, g.s, g.ts].where[(~(g.norts[g.r, g.t, g.ts]))]
                ):
                    with If(g.f):
                        g.rs_stg[g.r, g.ts] = Ord(g.ts) - g.z
                        g.z[...] = Ord(g.ts)
                    with Else():
                        g.z[...] = Ord(g.ts)
                        g.f[...] = g.z
                g.rs_stg[g.r, g.s + (g.f - Ord(g.s))].where[g.f] = g.f - g.z
            # * Re-calculate average residence time for storage activity for SEASON
            with Loop(
                Domain(
                    g.TsGroup[g.r, "SEASON", g.s],
                    g.ts[g.s.lag(g.rs_stg[g.r, g.s], "circular")],
                ).where[g.rs_stgprd[g.r, g.s]]
            ):
                g.rs_stgav[g.r, g.s] = (
                    (g.g_yrfr[g.r, g.s] + g.g_yrfr[g.r, g.ts])
                    / 2.0
                    / g.rs_stgprd[g.r, g.s]
                )
            # * QA Check
            g.putgrp[...] = 0.0
            violations = shared_branches_violations(g)
            g.pp_qaput_logger.log_violations(
                violations_df=violations.records,
                err_level=99,
                group_desc="Unsupported dynamic timeslice trees with overlap -- Fatal",
                message_template=(
                    "FATAL ERROR   - Timeslice trees have shared branches (R.T)={R}.{T}"
                ),
            )
            # *------------------------------
            # * Remove timeslices turned off
            # * Bounds+varcosts pre-cleared only
            g.act_bnd[g.r, g.t, g.p, g.s, g.bd].where[tmp] = 0.0
            g.com_bndnet[g.r, g.t, g.c, g.s, g.bd].where[tmp] = 0.0
            g.com_bndprd[g.r, g.t, g.c, g.s, g.bd].where[tmp] = 0.0
            g.flo_bnd[g.r, g.t, g.p, g.cg, g.s, g.bd].where[tmp] = 0.0
            g.flo_fr[g.r, g.t, g.p, g.c, g.s, g.lA].where[tmp] = 0.0
            g.ire_bnd[g.r, g.t, g.c, g.s, g.allr, g.ie, g.bd].where[tmp] = 0.0
            g.ire_xbnd[g.r, g.t, g.c, g.s, g.ie, g.bd].where[tmp] = 0.0
            g.stgin_bnd[g.r, g.t, g.p, g.c, g.s, g.bd].where[tmp] = 0.0
            g.stgout_bnd[g.r, g.t, g.p, g.c, g.s, g.bd].where[tmp] = 0.0
            g.com_bprice[g.r, g.t, g.c, g.s, g.cur].where[tmp] = 0.0

    def clear_exec(self: DynsliteVda, tmp: ImplicitParameter, rts: Expression) -> None:
        g = self.tc

        if g.norts.number_records > 0:
            # * Vintage-based cleared selectively
            g.Rvp[g.Rtp[g.r, g.t, g.p]].where[(~(g.PrcVint[g.r, g.p]))] = True
            g.act_flo[g.Rvp[g.r, g.t, g.p], g.cg, g.s].where[tmp] = 0.0
            g.flo_func[g.Rvp[g.r, g.t, g.p], g.cg, g.cg2, g.s].where[tmp] = 0.0
            g.flo_sum[g.Rvp[g.r, g.t, g.p], g.cg, g.c, g.cg2, g.s].where[tmp] = 0.0
            g.ncap_af[g.Rvp[g.r, g.t, g.p], g.s, g.bd].where[tmp] = 0.0
            g.flo_shar[g.Rvp[g.r, g.t, g.p], g.c, g.cg, g.s, g.bd].where[tmp] = 0.0
            g.flo_ashar[g.Rvp[g.r, g.t, g.p], g.c, g.cg, g.s, g.bd].where[tmp] = 0.0
            g.stg_loss[g.Rvp[g.r, g.t, g.p], g.s].where[tmp] = 0.0
            g.ire_flo[g.Rvp[g.r, g.t, g.p], g.c, g.allr, g.Com, g.s].where[tmp] = 0.0
            g.act_eff[g.Rvp[g.r, g.t, g.p], g.cg, g.s].where[tmp] = 0.0
            g.Rvp.setRecords(None)
            # * Vintaged ANNUAL
            g.Rvp[g.Rtp[g.r, g.v, g.p]].where[g.PrcVint[g.r, g.p]] = sparse(
                g.PrcTsl[g.r, g.p, "ANNUAL"]
            )
            with Loop(g.Miyr1[g.t]):
                g.act_flo[g.Rvp[g.r, g.v, g.p], g.cg, g.s].where[
                    g.RpsS1[g.r, g.p, "ANNUAL"].where[rts]
                ] = 0.0
                g.flo_func[g.Rvp[g.r, g.v, g.p], g.cg, g.cg2, g.s].where[rts] = 0.0
                g.flo_sum[g.Rvp[g.r, g.v, g.p], g.cg, g.c, g.cg2, g.s].where[
                    g.RpcsVar[g.r, g.p, g.c, "ANNUAL"].where[rts]
                ] = 0.0
                g.ncap_af[g.Rvp[g.r, g.v, g.p], g.s, g.bd].where[rts] = 0.0
                g.flo_shar[g.Rvp[g.r, g.v, g.p], g.c, g.cg, g.s, g.bd].where[
                    g.RpcsVar[g.r, g.p, g.c, "ANNUAL"].where[rts]
                ] = 0.0
                g.flo_ashar[g.Rvp[g.r, g.v, g.p], g.c, g.cg, g.s, g.bd].where[
                    g.RpsS2[g.r, g.p, "ANNUAL"].where[rts]
                ] = 0.0
                g.stg_loss[g.Rvp[g.r, g.v, g.p], g.s].where[rts] = 0.0
                g.ire_flo[g.Rvp[g.r, g.v, g.p], g.c, g.allr, g.Com, g.s].where[rts] = (
                    0.0
                )
            g.Rvp.setRecords(None)
            # * Milestonyr-based all cleared
            g.com_ie[g.r, g.t, g.c, g.s].where[tmp] = 0.0
            g.com_pkflx[g.r, g.t, g.c, g.s].where[tmp] = 0.0
            g.com_elast[g.r, g.t, g.c, g.s, g.lA].where[tmp] = 0.0
            g.flo_pkcoi[g.r, g.t, g.p, g.c, g.s].where[tmp] = 0.0
            g.stg_sift[g.r, g.t, g.p, g.c, g.s].where[tmp] = 0.0
            g.ire_flosum[g.r, g.t, g.p, g.c, g.s, g.ie, g.Com, g.io].where[tmp] = 0.0
            g.uc_act[g.ucn, g.side, g.r, g.t, g.p, g.s].where[tmp] = 0.0
            g.uc_flo[g.ucn, g.side, g.r, g.t, g.p, g.c, g.s].where[tmp] = 0.0
            g.uc_ire[g.ucn, g.side, g.r, g.t, g.p, g.c, g.s, g.ie].where[tmp] = 0.0
            g.uc_com[g.ucn, g.comvar, g.side, g.r, g.t, g.c, g.s, g.ucgrptype].where[
                tmp
            ] = 0.0
            g.uc_rhsrts[g.r, g.ucn, g.t, g.s, g.lA].where[tmp] = 0.0

    def reduce_exec(self: DynsliteVda, tmp: ImplicitParameter) -> None:
        g = self.tc

        if g.norts.number_records > 0:
            # * Remove from sets timeslices turned off
            g.RtpsOff[g.Rtp[g.r, g.t, g.p], g.s].where[g.PrcTs[g.r, g.p, g.s]] = sparse(
                g.norts[g.r, g.t, g.s]
            )
            g.RtpcsOut[g.Rtp[g.r, g.t, g.p], g.c, g.s].where[
                g.RpcsVar[g.r, g.p, g.c, g.s]
            ] = sparse(g.norts[g.r, g.t, g.s])
            g.RtcsVarc[g.r, g.t, g.c, g.s].where[tmp] = False
            g.RcsCombal[g.r, g.t, g.c, g.s, g.bd].where[tmp] = False
            g.RcsComprd[g.r, g.t, g.c, g.s, g.bd].where[tmp] = False
            g.RhsCombal[g.r, g.t, g.c, g.s].where[tmp] = False
            g.RhsComprd[g.r, g.t, g.c, g.s].where[tmp] = False
            g.RtxMark[g.r, g.t, g.item, g.c, g.bd, g.s].where[tmp] = False

    def run_fillparm(
        self: DynsliteVda, config: FillparmGmsConfig, dflbl: str, reset: int
    ) -> None:
        """$BATINCLUDE fillparm with the work parameter %8 (== %9), set up as in
        FillparmGms.compile; called directly since it runs inside IF(CARD(NORTS))."""
        g = self.tc
        cc = config
        assert isinstance(cc.arg8, str)
        work = g.get_parameter(cc.arg8)
        fillparm(
            module=self,
            dflbl=dflbl,
            item=g.my_fil2[cc.arg5],
            data=work[*cc.arg2, *cc.arg3, cc.arg5],
            add=g.my_fil2[cc.arg5],
            reset=reset,
            config=replace(cc, arg8=work, arg9=cc.arg8),
        )

    def postlev_exec(self: DynsliteVda, dflbl: str, reset: int) -> None:
        g = self.tc

        if g.norts.number_records > 0:
            g.Rvp[g.Rtp[g.r, g.v, g.p]].where[g.PrcVint[g.r, g.p]] = sparse(
                g.PrcTsl[g.r, g.p, "ANNUAL"]
            )
            project(source=g.Datayear, target=g.Fil)
            g.Datayear[g.ll] = g.Lastll[g.ll]
            g.flo_func[
                g.r, g.ll.lag(Ord(g.ll), "circular"), g.p, g.cg, g.cg2, g.Annual
            ].where[
                (
                    g.flo_func[g.r, g.ll, g.p, g.cg, g.cg2, g.Annual].where[
                        g.Rvp[g.r, g.ll, g.p]
                    ]
                )
            ] = 3.0
            # fmt: off
            batincludes: list[FillparmGmsConfig] = [
                FillparmGmsConfig(arg1=g.flo_func, arg2=(g.r,), arg3=(g.p, g.cg, g.cg2, g.Annual),       arg4=("",) * 2,    arg5=g.v, arg6=g.Rvp[g.r, g.v, g.p], arg7=Number(0), arg7_op=">", arg8="X_RPGGS",   arg9="X_RPGGS"  ),
                FillparmGmsConfig(arg1=g.act_eff,  arg2=(g.r,), arg3=(g.p, g.cg, g.Annual),              arg4=("",) * 3,    arg5=g.v, arg6=g.Rvp[g.r, g.v, g.p], arg7=Number(0), arg7_op=">", arg8="X_RPGS",    arg9="X_RPGS"   ),
                FillparmGmsConfig(arg1=g.act_flo,  arg2=(g.r,), arg3=(g.p, g.cg, g.Annual),              arg4=("",) * 3,    arg5=g.v, arg6=g.Rvp[g.r, g.v, g.p], arg7=Number(0), arg7_op=">", arg8="X_RPGS",    arg9="X_RPGS"   ),
                FillparmGmsConfig(arg1=g.flo_sum,  arg2=(g.r,), arg3=(g.p, g.cg1, g.c, g.cg2, g.Annual), arg4=("",) * 1,    arg5=g.v, arg6=g.Rvp[g.r, g.v, g.p], arg7=Number(0), arg7_op=">", arg8="X_RPGCGS",  arg9="X_RPGCGS" )
            ]
            # fmt: on
            # FLO_FUNC first, the others after RVP is reduced to ANNUAL processes
            self.run_fillparm(batincludes.pop(0), dflbl=dflbl, reset=reset)
            g.Rvp[g.r, g.v, g.p].where[(~(g.RpsS1[g.r, g.p, "ANNUAL"]))] = False
            g.act_eff[g.r, g.ll.lag(Ord(g.ll), "circular"), g.p, g.cg, g.Annual].where[
                (g.act_eff[g.r, g.ll, g.p, g.cg, g.Annual].where[g.Rvp[g.r, g.ll, g.p]])
            ] = 3.0
            g.act_flo[g.r, g.ll.lag(Ord(g.ll), "circular"), g.p, g.cg, g.Annual].where[
                (g.act_flo[g.r, g.ll, g.p, g.cg, g.Annual].where[g.Rvp[g.r, g.ll, g.p]])
            ] = 3.0
            g.flo_sum[
                g.r, g.ll.lag(Ord(g.ll), "circular"), g.p, g.cg, g.c, g.cg2, g.Annual
            ].where[
                (
                    g.flo_sum[g.r, g.ll, g.p, g.cg, g.c, g.cg2, g.Annual].where[
                        g.Rvp[g.r, g.ll, g.p]
                    ]
                )
            ] = 3.0
            for config in batincludes:
                self.run_fillparm(config, dflbl=dflbl, reset=reset)
            project(source=g.Fil, target=g.Datayear)


def dynslite_vda_bounds_GP(
    *,
    g: TimesModelClass,
    swd_GP: tuple[Set | Alias] | tuple[()],
    stages: str,
    var: str,
    var_uc_yes: bool,
) -> None:
    """Native translation of `$BATINCLUDE dynslite.vda BOUNDS`.

    The model attributes HOLDFIXED/SOLVEOPT go to the solve options
    (`tc.solve_options`) used by the following solves of the model.
    """
    if g.norts.number_records == 0:
        return

    r, v, t, p, c, s, ie, lA, upt, bd = (
        g.r,
        g.v,
        g.t,
        g.p,
        g.c,
        g.s,
        g.ie,
        g.lA,
        g.upt,
        g.bd,
    )

    # swt = f"{swd})$({swt}RT_PP(R,T){tmp}"
    # {swd})$ moves into the use later
    tmp = g.norts[r, t, s]
    swt: Expression | Condition = g.RtPp[r, t].where[tmp]
    if stages == "YES":
        swt = g.SwT[t, *swd_GP] * swt

    # OPTION RTC_NET<RHS_COMBAL,RTC_PRD<RHS_COMPRD;
    project(source=g.RhsCombal, target=g.RtcNet)
    project(source=g.RhsComprd, target=g.RtcPrd)

    # %MODEL_NAME%.HOLDFIXED=1; %MODEL_NAME%.SOLVEOPT=1;
    g.solve_options.hold_fixed_variables = True
    g.solve_options.merge_strategy = "merge"
    g.model_solveopt_GP = 1

    VAR_ACT = g.get_variable(f"{var}_ACT")
    VAR_FLO = g.get_variable(f"{var}_FLO")
    VAR_IRE = g.get_variable(f"{var}_IRE")
    VAR_SIN = g.get_variable(f"{var}_SIN")
    VAR_SOUT = g.get_variable(f"{var}_SOUT")
    VAR_UPS = g.get_variable(f"{var}_UPS")
    VAR_UPT = g.get_variable(f"{var}_UPT")
    VAR_UDP = g.get_variable(f"{var}_UDP")
    VAR_COMNET = g.get_variable(f"{var}_COMNET")
    VAR_COMPRD = g.get_variable(f"{var}_COMPRD")

    VAR_ACT.fx[g.RtpVintyr[r, v, t, p], s, *swd_GP].where[
        # nned to multiply here, since swt is a condition
        swt * g.PrcTs[r, p, s]
    ] = 0
    VAR_FLO.fx[g.RtpVintyr[r, v, t, p], c, s, *swd_GP].where[
        swt * g.RpcsVar[r, p, c, s]
    ] = 0
    VAR_IRE.fx[g.RtpVintyr[r, v, t, p], c, s, ie, *swd_GP].where[
        swt * g.RpcsVar[r, p, c, s]
    ] = 0
    VAR_SIN.fx[g.RtpVintyr[r, v, t, p], c, s, *swd_GP].where[
        swt * g.RpcsVar[r, p, c, s]
    ] = 0
    VAR_SOUT.fx[g.RtpVintyr[r, v, t, p], c, s, *swd_GP].where[
        swt * g.RpcsVar[r, p, c, s]
    ] = 0
    VAR_UPS.fx[g.RtpVintyr[r, v, t, p], s, lA, *swd_GP].where[
        swt * g.RpsUps[r, p, s]
    ] = 0
    VAR_UPT.fx[g.RtpVintyr[r, v, t, p], s, upt, *swd_GP].where[
        swt * g.RpsUps[r, p, s] * g.RpDp[r, p]
    ] = 0
    VAR_UDP.fx[g.RtpVintyr[r, v, t, p], s, bd, *swd_GP].where[
        swt * g.PrcTs[r, p, s] * g.RpUpr[r, p, bd]
    ] = 0
    VAR_COMNET.fx[g.RtcNet[r, t, c], s, *swd_GP].where[swt * g.ComTs[r, c, s]] = 0
    VAR_COMPRD.fx[g.RtcPrd[r, t, c], s, *swd_GP].where[swt * g.ComTs[r, c, s]] = 0

    if var_uc_yes:
        g.UcRhsmap[r, t, g.ucn, g.ucnumber, s].where[tmp] = False
