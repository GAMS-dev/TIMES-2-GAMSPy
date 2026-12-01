# solve_mod.py

# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * SOLVE.MOD solver and solve controls
# *=============================================================================*
# *GaG Questions/Comments:
# *-----------------------------------------------------------------------------

# TODO: clean up this file once the translation is done

from __future__ import annotations

import logging
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from gamspy import (
    Container,
    Equation,
    Model,
    ModelStatus,
    Options,
    SpecialValues,
    set_options,
)

from core.base_class import GamsClass
from core.err_stat_mod import ErrStatMod, ErrStatModConfig
from core.pp_clean_mod import pp_clean_mod
from core.utils import model_status_symbol

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.config import OptionValue
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class SolveMod(GamsClass):
    """Translation unit for solve.mod."""

    # Instance attributes
    module_name: str = "solve_mod"
    gams_source: str = "solve.mod"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        model_name: str,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.model_name = model_name
        self.compile()

    def compile(self) -> None:
        self.tc.enqueue(set_model_param, module=self, model_name=self.model_name)
        self.tc.enqueue(
            solve_mod_GP,
            module=self,
            memclean=self.env.memclean,
            solve_now=self.env.solve_now,
            macro=self.env.macro,
        )


def solve_method(env: CompileEnvironment) -> str:
    """solve.mod's %METHOD%: LP, MIP, NLP, MINLP, ... from MIXLP/NONLP and the
    model flags.

    Every flag read here is final before mod_equa.mod (MACRO in setglobs/
    readbprice/initmty.mlf, ETL in initmty.etl, SOLMIP in init_ext.dsc/
    prepret.dsc/gasgrids.vda/eqlducs.vda), so :func:`build_model` can use it to
    declare the model at the MODEL statement already.
    """
    # $  IF NOT SET MIXLP $SETLOCAL MIXLP ''
    mixlp = env.mixlp if env.is_set("mixlp") else ""
    # $  IF NOT SET NONLP $SETLOCAL NONLP ''
    nonlp = env.nonlp if env.is_set("nonlp") else ""
    # * if ETL or DSC with binary variables use MIP
    if env.damage == "NLP":
        nonlp = "NL"
    if env.micro == "YES":
        nonlp = "NL"
    if env.macro == "YES":
        nonlp = "NL"
    if env.etl == "YES":
        mixlp = "MI"
    if env.solmip == "YES":
        mixlp = "MI"
    method = f"{mixlp}{nonlp}P"
    if method == "P":
        method = "LP"
    return method


def build_model(
    tc: TimesModelClass,
    env: CompileEnvironment,
    model_name: str,
    equations: list[Equation],
) -> None:
    """mod_equa.mod's ``MODEL %MODEL_NAME% / ... /;``, declared once at top level.

    GAMS gives the problem type and objective on each SOLVE statement, GAMSPy
    on the Model, so they are taken from solve.mod here. Building the Model
    once (rather than in every solve.mod call) keeps its declaration out of
    the LOOPs that solve.stc/solve.stp wrap around solve.mod, where GAMS
    forbids declarations.

    rpt_ext.mlf's Negishi loop computes its own METHOD (LP, or NLP for
    NONLP=NL), which differs from solve.mod's when MLF is combined with
    ETL/SOLMIP/DSC, DAMAGE=NLP or MICRO=YES. GAMS gives the problem type on
    the SOLVE statement, so that loop sets this Model's problem to its METHOD
    for its solve and restores it afterwards (as solve_msa.py does for its
    LP solve).
    """
    # $  IFI NOT '%MACRO%'==YES   $GOTO NOT_MACRO
    if env.macro.upper() == "YES":
        sense, objective = "MAX", tc.VAR_UTIL
    else:
        # * solve TIMES as an LP/MIP
        sense, objective = "MIN", tc.OBJZ
    tc.model_GP = Model(
        container=tc.container,
        name=model_name,
        problem=solve_method(env),
        equations=equations,
        sense=sense,
        objective=objective,
    )
    tc.model_status_GP = model_status_symbol(tc.model_GP)
    # GAMS gives a model that was never solved MODELSTAT = NA, GAMSPy's scalar
    # starts at 0. Read before any solve by rptmisc.rpt in an RPOINT run.
    tc.model_status_GP[...] = SpecialValues.NA


def set_model_param(module: GamsClass, model_name: str) -> None:
    """solve.mod's model attributes that GAMSPy cannot express.

    TODO: GAMSPy has no option for TOLPROJ. GAMSPy does not reset TOLPROJ before
    its solves, so each includer of solve.mod (SolveMod, solve.stc, solve.stp)
    sets it once at its top level instead of solve.mod setting it before every
    solve: inside the LOOPs that solve.stc/solve.stp wrap around solve.mod, raw
    GAMS cannot be added.

    OPTFILE only reaches raw SOLVEs, and no raw SOLVE of solve.mod is left:
    GAMSPy (>= 1.30) writes ``<model>.optFile`` before each of its own solves,
    0 unless solver_options are given, so native solves, including those of
    solve.stc's SOW loops, pass the option file via solver_options
    (write_run_solver_options) instead. Nothing changes OPTFILEID after
    eqlducs.vda, which runs before any solve.
    """
    module.tc.add_gams_code(
        module=module,
        phase="run",
        code=rf"""
*  get the optimizer directive file
{model_name}.OPTFILE = OPTFILEID;
{model_name}.TOLPROJ= 1e-8;
""",
    )


def solver_for_method(g: TimesModelClass, method: str) -> str:
    """The solver a TIMES solve with ``method`` runs: the configured
    lp_solver/nlp_solver, or GAMS' default solver for that model type if it's None.
    """
    solver = g.config.nlp_solver if "NL" in method else g.config.lp_solver
    if solver is None:
        # what model.solve() falls back to; unlike getDefaultSolvers(system_directory)
        # it honours the license (a free personal license defaults to HiGHS, SCIP, ...)
        solver = g.container._default_solvers[method]
    return solver.lower()


def write_run_solver_options(
    g: TimesModelClass, solver: str
) -> dict[str, OptionValue] | Path | None:
    """Make the run's solver option file visible to raw GAMS ``SOLVE`` statements,
    and return it for native solves to pass as ``solver_options``.

    Every native ``model.solve()`` must pass the return value: GAMSPy (>= 1.30)
    sets ``<model>.optFile = 0`` before a solve without solver_options, so the
    solver would ignore the file.

    The raw GAMS code sets ``<model>.optfile = 1``, so GAMS looks for ``<solver>.opt``
    in its own option directory -- for a GAMSPy-generated job that is a scratch
    directory, not the run's data directory the reference GAMS run receives via
    ``OptDir=``. Without this the solver silently falls back to its defaults, and on a
    degenerate LP that alone is enough to settle on a different (equally optimal)
    vertex.

    Without a ``<solver>.opt`` an empty one is written instead: the solver then runs
    with its defaults, exactly as for a missing file, but doesn't print a
    ``*** Error Cannot open parameter file`` that reads like a failed run.

    Options given in the run file (``RunConfig.solver_options``) are used instead
    of ``<solver>.opt``.

    Returns the run's solver options, or ``None`` if it has none.
    """
    run_file_options = {s.lower(): o for s, o in g.config.solver_options.items()}
    if (solver_options := run_file_options.get(solver)) is not None:
        g.container.writeSolverOptions(solver, solver_options)
        return solver_options

    option_file = Path(g.config.data_dir, f"{solver}.opt")
    target = Path(g.container.working_directory, option_file.name)
    if not option_file.is_file():
        logger.warning(
            "No solver option file %s found, so %s runs with its default settings. "
            "This is fine; create that file or set solver_options in the run file "
            "only to pass options to the solver.",
            option_file,
            solver.upper(),
        )
        target.write_text(f"* no {option_file} -- solver defaults\n")
        return None

    # Copied rather than routed through Container.writeSolverOptions(), which
    # validates entries and rejects files GAMS itself merely warns about (e.g.
    # cplex' "iis yes"). GAMS resolves optfile against its option directory, which
    # defaults to the working directory GAMSPy runs every generated job in.
    shutil.copyfile(option_file, target)
    return option_file


def solve_times(module: GamsClass, model: Model, options: Options) -> None:
    # dump the algebraic model representation before the real solve, mirroring
    # solve_times_as_lp_mip's convert step for the LP/MIP path
    model.solve(
        solver="convert",
        solver_options={"DumpGDX": module.tc.output_convert},
        output=sys.stdout,
    )

    # solve.mod's `option lp=%LPSOLVER%, nlp=%NLPSOLVER%;` for this branch
    model.solve(
        output=sys.stdout,
        options=options,
        solver_options=write_run_solver_options(
            module.tc, solver_for_method(module.tc, str(model.problem))
        ),
    )


def solve_times_as_lp_mip(module: GamsClass, model: Model, options: Options) -> None:
    """solve TIMES as an LP/MIP"""
    set_options({"VALIDATION": 0})

    # solve with convert
    model.solve(
        solver="convert",
        solver_options={
            "DumpGDX": module.tc.output_convert,
            # "dict": "dict.txt"
        },
        output=sys.stdout,
        # a model attribute in GAMS, so it also applies to the convert solve
        # (set by dynslite.vda BOUNDS)
        options=Options(
            hold_fixed_variables=module.tc.solve_options.hold_fixed_variables
        ),
    )

    # regular solve
    if module.tc.solve:
        model.solve(
            output=sys.stdout,
            options=options,
            solver_options=write_run_solver_options(
                module.tc, solver_for_method(module.tc, str(model.problem))
            ),
        )
    else:
        run_name = module.tc.config.run_name.lower()
        data_dir = module.tc.config.data_dir
        # * generate model but do not pass it to the solver
        # * load solution point and fake modelstatus from "real" solve
        model.solve(
            output=sys.stdout,
            options=Options(
                bypass_solver=True,
                loadpoint=Path(data_dir, f"times_p2_{run_name}.gdx"),
            ),
        )
        # execute_load '%SAVEPOINT_MODELSTAT%', savepointModelstat; -- the GDX
        # is a fixed input of the run, so reading it here gives the value GAMS
        # loads at execution time, also for a solve recorded inside a Loop.
        savepoint = Container(
            load_from=Path(data_dir, f"times_modelstat_{run_name}.gdx")
        )
        value = int(savepoint["savepointModelstat"].toValue())  # type: ignore[union-attr]
        module.tc.savepoint_modelstat[...] = value
        # %MODEL_NAME%.modelstat = savepointModelstat;
        module.tc.model_status_GP[...] = module.tc.savepoint_modelstat
        model._status = ModelStatus(value)


def solve_mod_GP(
    module: GamsClass,
    memclean: str,
    solve_now: str,
    macro: str,
) -> None:
    """solve.mod: solves the Model that :func:`build_model` declared."""
    g = module.tc
    model = g.model_GP
    # * Release some memory
    pp_clean_mod(g=g, memclean=memclean)
    # *  get the optimizer directive file
    # %MODEL_NAME%.OPTFILE = OPTFILEID: set once by set_model_param.
    # %MODEL_NAME%.PRIOROPT=(OPTFILEID=2); OPTFILEID is only assigned during
    # preprocessing (eqlducs.vda), so it is final by the time of any solve.
    options = g.solve_options.model_copy(
        update={"enable_prior": bool(g.optfileid.toValue() == 2)}
    )
    # * set the model solver status
    # %MODEL_NAME%.MODELSTAT = 0: GAMSPy assigns the status after every solve.
    # %MODEL_NAME%.TOLPROJ= 1e-8: set once by set_model_param.

    if solve_now != "NO":
        # * solve TIMES with appropriate METHOD
        if macro.upper() == "YES":
            solve_times(module=module, model=model, options=options)
        else:
            solve_times_as_lp_mip(module=module, model=model, options=options)

        # LABEL CHECK
        module.include(
            ErrStatMod(
                module.tc,
                module.env,
                config=ErrStatModConfig(
                    arg1="SOLVE",
                    arg2="*** ERRORS DURING SOLUTION ***",
                ),
            )
        )
        # NOTE: www_out.cgi does not exist. Skipping
        # * hook for GAMS-CGI WWW output
        # $  IF %GAMS_CGI% == WWW  $BATINCLUDE www_out.cgi
