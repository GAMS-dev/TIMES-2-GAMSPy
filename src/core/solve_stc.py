# solve_stc.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * Solve.stc is the wrapper for solving stochastic problems
# *   %1 - mod or v# for the source code to be used
# *=============================================================================*

from __future__ import annotations

import logging
from functools import partial
from typing import TYPE_CHECKING

from gamspy import Domain, Loop, Number, Ord, Parameter, SpecialValues, Sum, sparse
from gamspy.math import Max, abs

from core.base_class import GamsClass
from core.bnd_ucw_mod import bnd_ucw_mod_GP
from core.par_uc_rpt import declare_par_uc_rpt_params
from core.rpt_dam_mod import rpt_dam_mod_GP
from core.rpt_par_cli import rpt_par_cli_GP
from core.rptlite_rpt import (
    SOL_FLO_RED_V_SCOPE,
    RptliteRpt,
    RptliteRptConfig,
    rptlite_rpt_GP,
)
from core.sensis_stc import sensis_stc_GP
from core.solve_mod import set_model_param, solve_mod_GP
from core.utils import apply_v_scope, gams_display

if TYPE_CHECKING:
    from gamspy import Alias, Set
    from gamspy._symbols.implicits import ImplicitSet

    from core.utils import SowGPType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class SolveStc(GamsClass):
    """Translation unit for solve.stc."""

    module_name: str = "solve_stc"
    gams_source: str = "solve.stc"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        model_name: str,
        arg1: str = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.arg1 = arg1
        self.model_name = model_name
        self.compile()

    def compile(self) -> None:
        g = self.tc
        m = g.container
        g.gdl = Parameter(m, name="GDL", records=0)
        g.whandle = Parameter(m, name="WHANDLE", domain=[g.allsow])

        self.env.set_scoped("solveda", "1")
        if self.env.mca.upper() == "YES":
            self.tc.enqueue(
                self.exec_model_number,
                model_name=self.env.model_name,
                mca1=self.env.mca1,
            )

        if self.env.stages != "YES":
            self.include(
                RptliteRpt(
                    self.tc,
                    self.env,
                    config=RptliteRptConfig(arg1="S", arg2=(self.tc.ww,)),
                )
            )

        # $IF %OBMAC%==YES
        # $IF NOT %gams.gdir%==%gams.scrdir% GDL=%solvelink.AsyncGrid%;
        # %gams.gdir% is the grid directory (GridDir), which defaults to the
        # scratch directory, so GDL stays 0 unless a grid directory is set.
        # GAMSPy runs set none; gams_gdir stands for a GridDir given to the run.
        gdl_init = self.env.obmac == "YES" and self.env.is_set("gams_gdir")

        if self.env.stages != "YES" and self.env.var_uc != "YES":
            # rptlite_rpt_GP() below runs par_uc_rpt_GP()'s assignments
            declare_par_uc_rpt_params(self.tc)

        # Snapshot V (sol_flo.red:11's SET%4 V VAR) right before the call
        # below, matching sol_flo_red.py's own SolFloRed.compile().
        apply_v_scope(self.env, SOL_FLO_RED_V_SCOPE, self.env.var)

        # $BATINCLUDE rptlite.rpt S WW, ALLSOW, NO: the arguments
        # RptliteRpt._label_report passes. They are compile-time values (env can
        # change later), but the report runs at execution time in exec_main: partial
        # saves all of them here, type-checked, except config, which exec_main gives
        # per ALLSOW.
        rptlite_report = partial(
            rptlite_rpt_GP,
            g=self.tc,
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

        # $IF %CLI%==YES $BATINCLUDE rpt_par.cli LOOP(SOW, ); (and $IFI in the OBMAC
        # part) puts its literal labels into the universe at compile time
        if self.env.stages != "YES" and (
            self.env.cli == "YES"
            or (self.env.obmac == "YES" and self.env.cli.upper() == "YES")
        ):
            self.add_records_to_universe_item(
                ["FORC+CO2", "FORC+TOT", "DELTA+ATM", "DELTA+LO"]
            )

        # solve.mod's model attributes, set once ahead of the SOW loops.
        # TODO: TOLPROJ stays raw GAMS: GAMSPy has no TOLPROJ option. The native
        # solves of the SOW loops below (solve_mod_GP) pass the option file via
        # solver_options.
        self.tc.enqueue(set_model_param, module=self, model_name=self.model_name)
        self.tc.enqueue(
            self.exec_main,
            gdl_init=gdl_init,
            stepped_yes=(self.env.stepped == "YES"),
            spines_yes=(self.env.spines.upper() == "YES"),
            stages=self.env.stages,
            swd=self.env.swd_GP,
            var=self.env.var,
            sow=self.env.sow_GP,
            bnd_ucw_defined={
                f"{self.env.var}_UC": self.tc.defined(f"{self.env.var}_UC"),
                f"{self.env.var}_UCR": self.tc.defined(f"{self.env.var}_UCR"),
                f"{self.env.var}_UCT": self.tc.defined(f"{self.env.var}_UCT"),
                f"{self.env.var}_UCRT": self.tc.defined(f"{self.env.var}_UCRT"),
                f"{self.env.var}_UCTS": self.tc.defined(f"{self.env.var}_UCTS"),
                f"{self.env.var}_UCRTS": self.tc.defined(f"{self.env.var}_UCRTS"),
            },
            rptlite_report=rptlite_report,
            dam_cost_defined=self.tc.defined("DAM_COST"),
            solveda=self.env.solveda,
            solve_now=self.env.solve_now,
            macro=self.env.macro,
            memclean=self.env.memclean,
            cufscal=self.env.cufscal,
            cucscal=self.env.cucscal,
            cli=self.env.cli,
            mca=self.env.mca,
            eq=self.env.eq,
            swt=self.env.swt_GP,
            abs_=self.env.abs,
            rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
            s_cap_bnd_declared=("S_CAP_BND" in self.tc.container.listSymbols()),
        )

        if self.env.obmac.upper() == "YES":
            self.tc.enqueue(self.exec_async_grid)

    def exec_model_number(self: SolveStc, model_name: str, mca1: str) -> None:
        # %MODEL_NAME%.number is a GAMS model attribute with no GAMSPy Model twin
        self.tc.add_gams_code(
            module=self,
            phase="run",
            code=rf"{model_name}.number={mca1}-1;",
        )

    def exec_main(
        self: SolveStc,
        gdl_init: bool,
        stepped_yes: bool,
        spines_yes: bool,
        stages: str,
        swd: tuple[Set | Alias] | tuple[()],
        var: str,
        sow: SowGPType,
        bnd_ucw_defined: dict[str, bool],
        rptlite_report: partial[None],
        dam_cost_defined: bool,
        solveda: str,
        solve_now: str,
        macro: str,
        memclean: str,
        cufscal: int,
        cucscal: int,
        cli: str,
        mca: str,
        eq: str,
        swt: tuple[Set | Alias | ImplicitSet, ...] | tuple[()],
        abs_: str,
        rtp_ffcs_defined: bool,
        s_cap_bnd_declared: bool,
    ) -> None:
        g = self.tc
        VAR_UC = g.get_variable(f"{var}_UC")

        if gdl_init:
            # GDL=%solvelink.AsyncGrid%;
            g.gdl[...] = 3
        # *------------------------------------------------------------------------------
        g.doiter[...] = (
            (Sum(g.SwT[g.Miyr1, g.ww], 1) > 1)
            | g.sw_phase
            | (Sum(Domain(g.xpt, swd[0][g.w]) if swd else g.xpt[g.w], 1) == 0)
        )
        if spines_yes:
            g.doiter[...] = 0
        if g.doiter.toValue():
            # *------------------------------------------------------------------------------
            # * Set of deterministic runs if several scenarios at stage 1
            # *------------------------------------------------------------------------------
            if stepped_yes:
                raise ValueError(
                    "Cannot use Stepped Mode with Sensitivity/Tradeoff Analysis"
                )
            g.cnt[...] = Sum(g.SwT[g.Miyr1, g.Sow], 1)
            if g.sw_phase.toValue():
                g.gdl[...] = 0
                if g.s_ucobj["OBJ1", "1"].toValue() > 0:
                    g.sw_phase[...] = 1
                    print("Phase 1 deterministic scenarios.")
                    gams_display(g, g.cnt)
                else:
                    g.sw_phase[...] = -1
                    print("Multiphase tradeoff scenarios.")
                    gams_display(g, g.cnt)
            else:
                print("Decomposed deterministic scenarios!")
                gams_display(g, g.cnt)
                if g.gdl.toValue():
                    raise NotImplementedError(
                        "%MODEL_NAME%.solvelink = GDL (solvelink.AsyncGrid): GAMSPy "
                        "Options.solve_link_type only supports 'disk' and 'memory'."
                    )
            # *  Use MERGE for stochastic, because otherwise bounds for other scenarios get cleared
            # OPTION SOLVEOPT=MERGE;
            g.solve_options.merge_strategy = "merge"

        # TODO(#646): The LOOPs over ALLSOW around $BATINCLUDE solve.mod are Python loops (like
        # solve_stp's WHILE), not GAMSPy Loops: a Model.solve recorded in a Loop
        # only keeps what GAMSPy writes as statements (model attributes such as
        # solveopt/holdfixed, execute_loadpoint). solver= and solver_options= are
        # options of the GAMS job, and the job that runs a Loop takes them from
        # the Container, so solve.mod's convert solve (DumpGDX, compared by the
        # tests) and the real solve after it would both run the default solver,
        # without option file and without writing the dump.
        # Overhead: every top-level statement of an iteration is a GAMS job of its
        # own, where a Loop would be one job. StochDemosSensi (9 SOWs) runs 30
        # jobs per iteration: the 2 solves, the reporting Loop and 27 statements
        # outside any Loop (12 pp_clean.mod, 9 sensis.stc, 6 here), about 0.16s
        # per iteration against 0.31s for the solves.
        # GAMS fixes a LOOP's set when the loop starts, so each one's members are
        # taken before its first solve.
        allsow_ord = {sw: ord_ for ord_, sw in enumerate(g.allsow.toList(), start=1)}
        miyr1 = set(g.Miyr1.toList())
        stage1 = {sw for year, sw in g.SwT.toList() if year in miyr1}
        # LOOP(ALLSOW$(SUM(SW_T(MIYR_1,ALLSOW),1)$DOITER),
        phase1 = [sw for sw in allsow_ord if sw in stage1] if g.doiter.toValue() else []
        for allsow in phase1:
            g.cnt[...] = allsow_ord[allsow]
            gams_display(g, g.cnt)
            if g.s_ucobj["OBJ1", allsow].toValue() == 4:
                # *  If no user-defined objective, skip Phase 1 copying previous VAR_UC solution if necessary
                if stages != "YES":
                    with Loop(g.Sow):
                        g.spar_ucsl[allsow, g.ucn, g.u2, g.u3, g.u4] = sparse(
                            g.spar_ucsl[g.Sow, g.ucn, g.u2, g.u3, g.u4]
                        )
            else:
                if g.sw_phase.toValue() == -1 and allsow_ord[allsow] > 1:
                    # *  Set deviation bounds in multiphase
                    if stages == "YES":
                        bnd_ucw_mod_GP(
                            g=g,
                            arg1=Number(1),
                            arg2="M",
                            var=var,
                            stages=stages,
                            swd_GP=swd,
                            sow_GP=sow,
                            defined_symbols=bnd_ucw_defined,
                        )
                    with Loop(g.Sow):
                        g.z[...] = g.s_uc_rhs["OBJ1", "N", "1", g.Sow]
                        VAR_UC.lo[g.ucn["OBJ1"], *sow].where[(g.z >= 0).where[g.z]] = (
                            VAR_UC.l[g.ucn, *sow] - abs(VAR_UC.l[g.ucn, *sow] * g.z)
                        )
                        VAR_UC.up[g.ucn["OBJ1"], *sow].where[(g.z >= 0).where[g.z]] = (
                            VAR_UC.l[g.ucn, *sow] + abs(VAR_UC.l[g.ucn, *sow] * g.z)
                        )
                    g.Auxsow[allsow] = True
                with Loop(g.Miyr1[g.t]):
                    g.Sow[g.ww] = g.SwTsw[g.ww, g.t, allsow]
                    g.sw_norm[...] = g.sw_tprob[g.t, allsow]
                if stages != "YES":
                    sensis_stc_GP(
                        g=g,
                        var=var,
                        cufscal=cufscal,
                        cucscal=cucscal,
                        cli=cli,
                        mca=mca,
                        stages=stages,
                        swd_GP=swd,
                        sow_GP=sow,
                        eq=eq,
                        swt_GP=swt,
                        abs_=abs_,
                        macro=macro,
                        rtp_ffcs_defined=rtp_ffcs_defined,
                        s_cap_bnd_declared=s_cap_bnd_declared,
                        bnd_ucw_defined=bnd_ucw_defined,
                    )
                solve_mod_GP(
                    module=self, memclean=memclean, solve_now=solve_now, macro=macro
                )
                # NOTE: WHANDLE(ALLSOW)=%MODEL_NAME%.handle: GAMSPy's Model has no
                # handle. GAMS's handle is a run-specific id, only used to collect
                # AsyncGrid solves below, which GAMSPy cannot run.
                # $IF %STAGES%==YES $GOTO ENDPHASE1
                if stages != "YES":
                    if not (g.sw_parm.toValue() or g.gdl.toValue()):
                        # The reporting runs inside this LOOP(ALLSOW, ...) body in
                        # GAMS too, which assigns Z. GAMS only turns the /Z of
                        # the reports into *(1/Z) where Z is not assigned in the
                        # enclosing LOOP, so outside a Loop the values differ in
                        # the last bit.
                        with Loop(g.allsow.where[Ord(g.allsow) == allsow_ord[allsow]]):
                            g.z[...] = 0
                            rptlite_report(
                                config=RptliteRptConfig(
                                    arg1="S", arg2=(g.ww,), arg3=(g.allsow,), arg4="NO"
                                ),
                            )
                            if dam_cost_defined:
                                rpt_dam_mod_GP(g, self.env, solveda=solveda)
                            if cli == "YES":
                                with Loop(g.Sow):
                                    rpt_par_cli_GP(g)
                    elif not g.gdl.toValue():
                        # * Save VAR_UC solution
                        g.spar_ucsl[g.Sow, g.ucn, "", "", ""] = sparse(
                            g.VAR_UC.l[g.ucn]
                        )
                        g.spar_ucsl[g.Sow, g.ucn, g.r, "", ""] = sparse(
                            g.VAR_UCR.l[g.ucn, g.r]
                        )
                        g.spar_ucsl[g.Sow, g.ucn, g.t, "", ""] = sparse(
                            g.VAR_UCT.l[g.ucn, g.t]
                        )
                        g.spar_ucsl[g.Sow, g.ucn, g.r, g.t, ""] = sparse(
                            g.VAR_UCRT.l[g.ucn, g.r, g.t]
                        )
                        g.spar_ucsl[g.Sow, g.ucn, g.t, g.s, ""] = sparse(
                            g.VAR_UCTS.l[g.ucn, g.t, g.s]
                        )
                        g.spar_ucsl[g.Sow, g.ucn, g.r, g.t, g.s] = sparse(
                            g.VAR_UCRTS.l[g.ucn, g.r, g.t, g.s]
                        )
        # * Reset SOW
        if g.doiter.toValue():
            g.Sow[g.ww].where[Ord(g.ww) <= g.sw_desc["1", "1"]] = True
            g.Auxsow[g.ww].where[Ord(g.ww) > 1] = False

        # *------------------------------------------------------------------------------
        if g.sw_parm.toValue() and g.sw_phase.toValue():
            g.sw_phase[...] = g.sw_parm
            if stages == "YES":
                bnd_ucw_mod_GP(
                    g=g,
                    arg1=Number(1),
                    arg2="I",
                    var=var,
                    stages=stages,
                    swd_GP=swd,
                    sow_GP=sow,
                    defined_symbols=bnd_ucw_defined,
                )
            if g.sw_parm.toValue() == 2:
                print("Phase 2 determinstic secnarios.")
                # LOOP(ALLSOW$(SUM(SW_T(MIYR_1,ALLSOW),1)$(S_UCOBJ('OBJ1',ALLSOW) GT 0)),
                phase2 = [
                    sw
                    for sw in allsow_ord
                    if sw in stage1 and g.s_ucobj["OBJ1", sw].toValue() > 0
                ]
                # TODO(#646): Python loop instead of a GAMSPy Loop, as in Phase 1 (see the
                # comment there): GAMSPy can't change solver/optfile inside a Loop.
                for allsow in phase2:
                    g.cnt[...] = allsow_ord[allsow]
                    gams_display(g, g.cnt)
                    with Loop(g.Miyr1):
                        g.Sow[g.ww] = g.SwTsw[g.ww, g.Miyr1, allsow]
                    if stages != "YES":
                        sensis_stc_GP(
                            g=g,
                            var=var,
                            cufscal=cufscal,
                            cucscal=cucscal,
                            cli=cli,
                            mca=mca,
                            stages=stages,
                            swd_GP=swd,
                            sow_GP=sow,
                            eq=eq,
                            swt_GP=swt,
                            abs_=abs_,
                            macro=macro,
                            rtp_ffcs_defined=rtp_ffcs_defined,
                            s_cap_bnd_declared=s_cap_bnd_declared,
                            bnd_ucw_defined=bnd_ucw_defined,
                        )
                    solve_mod_GP(
                        module=self, memclean=memclean, solve_now=solve_now, macro=macro
                    )
                    # $IF %STAGES%==YES $GOTO ENDPHASE2
                    if stages != "YES":
                        # Inside a Loop like the GAMS reporting, see Phase 1
                        with Loop(g.allsow.where[Ord(g.allsow) == allsow_ord[allsow]]):
                            rptlite_report(
                                config=RptliteRptConfig(
                                    arg1="S", arg2=(g.ww,), arg3=(g.allsow,), arg4="NO"
                                ),
                            )
                            if dam_cost_defined:
                                rpt_dam_mod_GP(g, self.env, solveda=solveda)
                            if cli == "YES":
                                with Loop(g.Sow):
                                    rpt_par_cli_GP(g)
                # * Reset SOW for reporting
                g.Sow[g.ww].where[Ord(g.ww) <= g.sw_desc["1", "1"]] = Number(1).where[
                    g.s_ucobj["OBJ1", g.ww] >= 0
                ]
            else:
                # * Set deviation bounds for OBJ1 if Single run in Phase 2
                g.f[...] = g.uc_rhs["OBJ1", "N"]
                with Loop(g.Sow):
                    g.z[...] = g.f
                    g.z[...] = sparse(g.s_uc_rhs["OBJ1", "N", "1", g.Sow])
                    VAR_UC.lo[g.ucn["OBJ1"], *sow].where[(g.z >= 0).where[g.z]] = (
                        VAR_UC.l[g.ucn, *sow] - abs(VAR_UC.l[g.ucn, *sow] * g.z)
                    )
                    VAR_UC.up[g.ucn["OBJ1"], *sow].where[(g.z >= 0).where[g.z]] = (
                        VAR_UC.l[g.ucn, *sow] + abs(VAR_UC.l[g.ucn, *sow] * g.z)
                    )
                g.Auxsow[g.ww] = g.Sow[g.ww]
                g.Sow[g.ww] = Ord(g.ww) == 1
                # OPTION SOLVEOPT=REPLACE; %MODEL_NAME%.SOLVEOPT takes precedence
                if g.model_solveopt_GP != 1:
                    g.solve_options.merge_strategy = "replace"
                solve_mod_GP(
                    module=self, memclean=memclean, solve_now=solve_now, macro=macro
                )
        if g.sw_phase.toValue():
            g.sw_prob[g.Sow] = SpecialValues.EPS
        # *------------------------------------------------------------------------------
        if not g.doiter.toValue():
            g.sw_norm[...] = 1
            solve_mod_GP(
                module=self, memclean=memclean, solve_now=solve_now, macro=macro
            )

    def exec_async_grid(self: SolveStc) -> None:
        g = self.tc
        # * Load grid solutions if asynchronous
        # DOITER=2*(%MODEL_NAME%.solvelink=GDL)$GDL: setting the solvelink to
        # AsyncGrid raises in exec_main, so the comparison is false here.
        g.doiter[...] = 0
        # * Force clear solution if Grid SENSIS Runs
        g.reg_fixt[g.r].where[g.gdl] = Max(g.reg_fixt[g.r], 1)
        if not g.doiter.toValue():
            g.whandle.setRecords(None)
        # NOTE: DUR_MAX=TIMEELAPSED has no GAMSPy function. DUR_MAX is only read
        # by the UNTIL test below.
        # TODO: Not translated: the REPEAT below can never do anything under GAMSPy (no
        # AsyncGrid solvelink, no model handles). With DOITER=0 and WHANDLE
        # cleared its LOOP is empty and the UNTIL holds after one pass, leaving
        # DONE=DOITER and F=sleep(0)=0. It is not kept as add_gams_code either: that
        # would need the raw-GAMS sensis.stc, rptlite.rpt, rpt_dam.mod and
        # rpt_par.cli text it includes. GAMS source for reference:
        #   REPEAT DONE=DOITER;
        #     LOOP(ALLSOW$(SW_PROB(ALLSOW)$DOITER),
        #       OPTION CLEAR=SOW; SOW(ALLSOW) = YES;
        #       F = handlestatus(WHANDLE(ALLSOW));
        #       IF(F<>%Handlestatus.Running%,
        #         IF(F=%handlestatus.Ready%,
        #           Z=WHANDLE(ALLSOW); %MODEL_NAME%.handle=Z;
        # $IFI %SENSIS%==YES $BATINCLUDE sensis.stc
        #           execute_loadhandle %MODEL_NAME%;
        # $IF %STAGES%==YES $GOTO ENDLD
        # $BATINCLUDE rptlite.rpt S WW, ALLSOW, NO
        # $IF DEFINED DAM_COST $BATINCLUDE rpt_dam.mod
        # $IFI %CLI%==YES $BATINCLUDE rpt_par.cli LOOP(SOW, );
        # $IFI %MCA%==YES $BATINCLUDE main_ext.mod rpt_ext MCA
        # $LABEL ENDLD
        #           F=1; DUR_MAX=TIMEELAPSED; DONE=0);
        #         IF(F, F=handledelete(WHANDLE(ALLSOW)));
        #         WHANDLE(SOW)=0));
        #     F=sleep(DONE+card(WHANDLE)*0.3);
        #   UNTIL(CARD(WHANDLE)=0 OR TIMEELAPSED-DUR_MAX>10000);
        # TODO: the loop's handlestatus()/handledelete()/execute_loadhandle
        # (%Handlestatus.Ready%, ...) have no GAMSPy equivalent.
        # TODO: the loop's $IFI %MCA%==YES $BATINCLUDE main_ext.mod rpt_ext MCA:
        # rpt_ext.mca does not exist.
        g.done[...] = g.doiter
        g.f[...] = 0
