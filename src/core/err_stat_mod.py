# err_stat_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * ERR_STAT.MOD checks/displays GAMS/Solver Errors
# *   %1 - Condition to be checked or 'SOLVE'  used
# *   %2 - Action or Condition to be checked
# *   %3 - Error Message if Not SOLVE
# *=============================================================================*
# *GaG Questions/Comments:
# *  - for %system.filesys% == UNIX file /dev/tty
# *  - does not affect stopping BAT
# *------------------------------------------------------------------------------
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import gamspy.math as gams_math
from gamspy import Set, Variable

from core.base_class import GamsClass

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class ErrStatModConfig:
    """Strongly typed data contract for err_stat.mod."""

    # %1 - Condition to be checked or 'SOLVE'  used
    arg1: str = ""
    # %2 - Action or Condition to be checked (abort message if SOLVE)
    arg2: str = ""
    # %3 - Error Message if Not SOLVE
    arg3: str = ""
    # %4 - Statement executed before the check (initmty.mod: %VAR%)
    arg4: str = ""
    # %5 - Suffix of the error message (initmty.mod only)
    arg5: str = ""


class ErrStatMod(GamsClass):
    """Translation unit for err_stat.mod."""

    # Instance attributes
    module_name: str = "err_stat_mod"
    gams_source: str = "err_stat.mod"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        config: ErrStatModConfig,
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
        # $ IFI %SHELL%==ANSWER     $SET TMP END_GAMS.STA
        if self.env.shell.upper() == "ANSWER":
            self.env.set_scoped("tmp", "END_GAMS.STA")
        # $ IFI NOT %SHELL%==ANSWER $SET TMP END_GAMS
        if self.env.shell.upper() != "ANSWER":
            self.env.set_scoped("tmp", "END_GAMS")

        # $  IF "%1" == SOLVE        $GOTO SOLVE
        if cc.arg1 == "SOLVE":
            self.queue_solve()

        # $ IF DEFINED SOLVESTAT    $GOTO ACTION
        elif self.tc.defined(g.Solvestat):
            self.queue_action()

        else:
            g.Solvestat = Set(
                m,
                name="SOLVESTAT",
                domain=[g.j],
                records=[
                    ("1", "Optimal"),
                    ("2", "Locally optimal"),
                    ("3", "Unbounded"),
                    ("4", "Infeasible"),
                    ("5", "Locally infeasible"),
                    ("6", "Intermediate infeasible"),
                    ("7", "Intermediate nonoptimal"),
                    ("8", "Integer solution"),
                    ("9", "Intermediate non-integer"),
                    ("10", "Integer infeasible"),
                    ("11", "Lic problem"),
                    ("12", "Error unknown"),
                    ("13", "Error no solution"),
                    ("14", "No solution returned"),
                    ("15", "Solved unique"),
                    ("16", "Solved locally unique"),
                    ("17", "Solved singular"),
                    ("18", "Unbnd no solution"),
                    ("19", "Infes no solution"),
                ],
            )
            # FILE SCREEN / '' /;
            # FILE END_GAMS / %TMP% /;
            # -- both PUT files are written from Python in exec_solve
            self.queue_action()

    def queue_solve(self) -> None:
        "No relevance to compilation"
        self.tc.enqueue(
            self.exec_solve,
            arg1=self.config.arg1,
            arg2=self.config.arg2,
            err_abort=self.env.err_abort,
            # %TMP%: file name of the END_GAMS put file (FILE END_GAMS / %TMP% /)
            tmp=self.env.tmp,
        )

    def exec_solve(
        self: ErrStatMod,
        arg1: str,
        arg2: str,
        err_abort: str,
        tmp: str,
    ) -> None:
        err_stat_solve(
            g=self.tc,
            arg1=arg1,
            arg2=arg2,
            err_abort=err_abort,
            tmp=tmp,
        )

    def queue_action(self) -> None:
        """
        Only %4 is GAMSPy relevant: GAMSPy raises on any compile/execution
        error itself, so execerror is never set when the checks below run.

        * compile or GAMS execute error
        $IF NOT ERRORFREE $ECHO %3%5 > %TMP%
        -- never true: GAMSPy already raised on any compile error in an earlier block
        IF(execerror,PUT END_GAMS "%3%5"; PUTCLOSE);
        %1 $%2  "%3"
        -- expands to one of two no-op aborts under GAMSPy:
           $IF NOT ERRORFREE $ABORT "%3": compile-time abort if any compile error so
           far; never true, GAMSPy already raised on any compile error
           ABORT $EXECERROR "%3": run-time abort if any execution error so far;
           execerror is always 0, GAMSPy raises on the first execution error
        """
        g = self.tc
        cc = self.config
        # $ IF %ERR_ABORT%==NO  $GOTO DONE
        if self.env.err_abort == "NO":
            return
        # %4;  -- initmty.mod passes %VAR%: 'VARIABLE OBJZ' or '*' (a comment),
        # all other callers leave it empty
        if cc.arg4 not in ("", "*"):
            g.OBJZ = Variable(g.container, name="OBJZ")


def err_stat_solve(
    *,
    g: TimesModelClass,
    arg1: str = "",  # unused
    arg2: str,
    err_abort: str,
    tmp: str,
) -> None:
    z, ms = g.z, g.model_status_GP
    z[...] = gams_math.Min(14, ms) - 1
    if z.toValue() > 18:
        z[...] = 11
    if z.toValue() >= 0:
        # LOOP(SAMEAS(J,'1'), PUT SOLVESTAT.TE(J+Z));
        # J is a static set, so the position of J+Z can be computed in Python
        j = g.j.toList()
        j_z = j[j.index("1") + int(z.toValue())]
        solvestat_te = dict(g.Solvestat.toList(include_element_text=True))
        status = solvestat_te.get(j_z, "")
        # PUT SCREEN /"--- TIMES Solve status: " SOLVESTAT.TE(J+Z); PUTCLOSE;
        logger.info(f"--- TIMES Solve status: {status}")
        # PUT END_GAMS "Solve status: " SOLVESTAT.TE(J+Z) /; PUTCLOSE;
        Path(tmp).write_text(f"Solve status: {status}\n")
        z[...] = gams_math.abs(gams_math.abs(2 * ms - 9) - 6)
    # IF(Z>1.5 OR %MODEL_NAME%.MODELSTAT=7,execerror=1);
    # -- not translated: execerror is only raised here to be reset by the closing
    # IF(execerror,execerror=0) unless the ABORT below fires first
    # $IF %ERR_ABORT%==NO  Z=0;
    if err_abort == "NO":
        z[...] = 0
    # * [UR] allow solution "optimal with unscaled infeasibilities"
    # * -- allow even "intermediate non-optimal" for investigation
    # *ABORT$((%MODEL_NAME%.MODELSTAT GT 1) OR (%MODEL_NAME%.SOLVESTAT GT 1)) '*** ERRORS IN OPTIMIZATION ***'
    if z.toValue() > 1.5:
        raise ValueError(arg2)
    # IF(execerror,execerror=0);
