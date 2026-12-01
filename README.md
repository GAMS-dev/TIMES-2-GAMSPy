# TIMES for GAMSPy

[![Release](https://img.shields.io/github/v/release/GAMS-dev/TIMES-2-GAMSPy?include_prereleases&sort=semver)](https://github.com/GAMS-dev/TIMES-2-GAMSPy/releases)
[![Native GAMSPy 99.8%](https://img.shields.io/badge/native%20GAMSPy-99.8%25-brightgreen)](#status)
[![Coverage 92%](https://img.shields.io/badge/coverage-92%25-brightgreen)](#test-coverage)
[![License: GPLv3](https://img.shields.io/badge/license-GPLv3-blue)](TIMES_source/source/NOTICE-GPLv3.txt)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org)
[![GAMSPy ≥1.28](https://img.shields.io/badge/GAMSPy-%E2%89%A51.28-blue)](https://gamspy.readthedocs.io)
[![TIMES 4.9.2](https://img.shields.io/badge/TIMES-4.9.2-blue)](https://github.com/etsap-TIMES/TIMES_model)

**The same TIMES, in Python: translated file by file, identical results, every feature.**

This repository is a translation of the [IEA-ETSAP TIMES](https://github.com/etsap-TIMES/TIMES_model) model generator from GAMS to [GAMSPy](https://gamspy.readthedocs.io), the Python interface to GAMS. It reads the same `.dd` files that VEDA writes, builds the same model as GAMS TIMES, and writes results that match those of GAMS TIMES symbol by symbol.

## Status

> [!NOTE]
> **Status on 3 December 2026 (v0.6)**
>
> - **Today:** 99.8% of the TIMES code runs as native GAMSPy; 12 small blocks still run as embedded GAMS code. Based on TIMES 4.9.2.
> - **Licenses:** runs with every maintained GAMS license (GAMSPy++ included) and with the free Personal license.
> - **Next:** by the end of December 2026, all of the TIMES code in native GAMSPy. The `.dd` input files are still read by GAMS, so a GAMSPy++ license stays necessary. Before the hand-off, the move to the latest TIMES release (4.9.8 today), with a version migration guide. End of January 2027: hand-off to ETSAP.
>
> Interfaces, file names and internals may still change.

The translation happens in two phases:

1. **Phase 1 (done): Structure.** Every upstream GAMS file has a Python counterpart. GAMS compile-time logic (`$IF`, `$SET`, `$BATINCLUDE`, `%MACRO%` substitution, …) is implemented in Python. Execution-time GAMS code was first carried over verbatim inside `add_gams_code(...)` blocks. The result already reproduced the GAMS results for all instances in our test suite.
2. **Phase 2 (nearly done): Native GAMSPy.** The embedded GAMS code is replaced step by step with native GAMSPy (`Set`, `Parameter`, `Equation`, `Sum`, `.where[...]`, …) while keeping the results identical. Today 234 of the 245 files in `src/core/` contain no embedded GAMS code at all.

## What this enables

- **A step towards a modern code base.** TIMES in Python may make the model more approachable for a younger and broader group of modellers.
- **Works with your GAMS license.** Included in every maintained GAMS license, and free with the Personal license.
- **Knowledge of the GAMS code carries over.** Every Python file maps one to one to its GAMS file, so what you know about the GAMS code still applies.
- **TIMES in your Python workflow.** Run a model from Python and work with its results as pandas DataFrames.

---

## Quick Start

### What you need

| | |
|:--|:--|
| Python | 3.12 or newer, with [uv](https://docs.astral.sh/uv/) (recommended; plain `pip` also works) |
| GAMSPy | installed with the other dependencies from [`pyproject.toml`](pyproject.toml) |
| License | a GAMSPy license that allows `Container.addGamsCode()` (GAMSPy++), because the `.dd` input files are read by GAMS. Every maintained GAMS license includes it, and so does the free Personal license from the [GAMS Portal](https://portal.gams.com) |
| Solver | HiGHS (open source) works with any license. Commercial solvers such as CPLEX need a license that includes them |
| Optional | a GAMS installation, to run the original GAMS TIMES for comparison |

You do not need a separate GAMS installation or VEDA to run a model: GAMSPy brings the GAMS it needs, and the model data comes from the `.dd` files.

### Installation

```bash
git clone https://github.com/GAMS-dev/TIMES-2-GAMSPy.git
cd TIMES-2-GAMSPy
uv sync --no-dev                     # creates .venv with the tested versions from uv.lock
source .venv/bin/activate            # Windows: .venv\Scripts\activate
gamspy install license <your-license> --use-uv   # also installs the solvers it includes, e.g. HiGHS
```

See the [GAMSPy installation guide](https://gamspy.readthedocs.io/en/latest/user/installation.html) for more on licenses. Without uv, create and activate a virtual environment, run `pip install -e .`, and drop `--use-uv` from the license install. This installs the latest compatible dependency versions instead of the tested ones from `uv.lock`.

To work with a specific release, check out its tag, e.g. `git checkout v0.6.0`. The package version is derived from these tags, so install from a git clone rather than from a downloaded ZIP archive; without git data the version shows up as `0.0.0`.

### Run the demo model

The TIMES Demo model data ships with the repository in [`TIMES_source/model`](TIMES_source/model) and [`TIMES_source/model-ge`](TIMES_source/model-ge), so the following run files in [`examples`](examples) run without any extra downloads:

| Run file                                                  | Data directory          | Description                                           |
|:----------------------------------------------------------|:------------------------|:------------------------------------------------------|
| [`demo12.toml`](examples/demo12.toml)                     | `TIMES_source/model`    | TIMES Demo12 model                                    |
| [`demo12Base.toml`](examples/demo12Base.toml)             | `TIMES_source/model-ge` | Demo12 base scenario (model-ge variant)               |
| [`demo12Base_ucbet.toml`](examples/demo12Base_ucbet.toml) | `TIMES_source/model-ge` | Demo12 base with extra user constraints (`ucbet.vda`) |

```bash
python src/main.py --run examples/demo12.toml --lp-solver HIGHS
```

This builds and solves the model with the open-source solver HiGHS. The run prints the GAMS and HiGHS logs; shortened:

```text
INFO - Starting TIMES Run: demo12
...
Model status        : Optimal
Simplex   iterations: 2573
Objective value     :  2.3960685737e+07
...
INFO - --- TIMES Solve status: Optimal
GAMSPy Performance: 6.83s
```

GAMS TIMES gives the same objective for the same model and solver (23960685.7370). The run writes `demo12.lst` and `demo12.log`, and GDX files of the compile, execution and solution state, to the working directory. Without `--lp-solver`, the default solver CPLEX is used, which needs a license that includes it (see [Choosing the solver](#choosing-the-solver)).

A run file is the counterpart of a TIMES `.run` file: milestone years, data files and the `%SWITCH%` settings (see [Running your own model](#running-your-own-model)). The test suite runs the same models from [`src/utils/run_registry.py`](src/utils/run_registry.py), where every instance is a `RunConfig` object; `--run` also accepts their names, e.g. `--run demo12`. The other registry instances use data sets that are not part of this repository.

### Running your own model

VEDA writes a scenario's `.run` file and its `.dd` files into its GAMS work folder (`GAMS_WrkTIMES` or similar). The `.dd` files are used as they are. The `.run` file becomes a TOML run file, which you write once per scenario next to the `.dd` files (see the next section), and pass to `--run`:

```bash
python src/main.py --run path/to/GAMS_WrkTIMES/mymodel.toml --lp-solver HIGHS
```

[`examples/demo12.toml`](examples/demo12.toml) is [`demo12.run`](TIMES_source/model/demo12.run) translated line by line. [`examples/template.toml`](examples/template.toml) lists every key a run file accepts, with its allowed values and default; copy it and uncomment what you need. In short:

```toml
# mymodel.toml, next to the .dd files
run_name = "mymodel"              # default: the file name
time_slices = "mymodel_ts.dd"
data_modules = ["base.dd", "newtechs.dd", "syssettings.dd"]
milestone_years = [2005, 2010, 2015, 2020]
lp_solver = "CPLEX"               # optional, as is nlp_solver

[env_vars]                        # the $SET switches
reduce = "YES"
vda = "YES"
obj = "MOD"
botime = 1960
rpt_opt = [["NCAP", "1", 1]]      # $SET RPT_OPT NCAP.1 1

[options]                         # OPTION statements, by their GAMS names
reslim = 1000

[solver_options.cplex]            # instead of cplex.opt next to the .dd files
lpmethod = 4
```

`data_dir`, the folder with the `.dd` files, is relative to the run file and defaults to the run file's folder. A run file placed next to its `.dd` files therefore needs no `data_dir`. Unknown keys and invalid switch values are reported when the file is loaded, unknown `[options]` names when the run starts.

#### From a GAMS `.run` file to a TOML run file

A GAMS `.run` file sets compile-time switches, includes the data files and calls the TIMES driver. The driver calls are the same for every model and are made by [`src/main.py`](src/main.py), so a GAMSPy run file (`.toml`) keeps only the parts that differ between models:

| GAMS `.run` file | TOML run file |
|:--|:--|
| `$SET RUN_NAME demo12` | `run_name = "demo12"` (default: the file name) |
| `$SET <SWITCH> <value>`, e.g. `$SET REDUCE YES` | `reduce = "YES"` under `[env_vars]`: the switch name in lower case, the value as in the `.run` file |
| `$SET RPT_OPT NCAP.1 1` | `rpt_opt = [["NCAP", "1", 1]]` under `[env_vars]`, one `[item, j, value]` row per entry |
| `$BATINCLUDE initmty.mod IER` | `ier = "YES"` under `[env_vars]` |
| `$BATINCLUDE demo12_ts.dd` (the time slices, before `initsys.mod`) | `time_slices = "demo12_ts.dd"` |
| `$BATINCLUDE <file>.dd` (after `initmty.mod`) | `data_modules = ["base.dd", ...]`, in the same order |
| `SET MILESTONYR /2005,2010,2015/;` | `milestone_years = [2005, 2010, 2015]` |
| `OPTION LP=CPLEX;` | `lp_solver = "CPLEX"` (`nlp_solver` for NLP models) |
| `OPTION RESLIM=50000, ITERLIM=999999;` | `reslim = 50000` and `iterlim = 999999` under `[options]`: the option name in lower case. Without them, the `OPTION` settings of the demo `.run` files are used (see `DEFAULT_OPTIONS` in [`src/utils/config.py`](src/utils/config.py)) |
| `<solver>.opt` solver option file | the same file next to the `.dd` files, or its lines as `key = value` under `[solver_options.<solver>]`, e.g. `[solver_options.cplex]` |
| `idir` folder with the `.dd` files | `data_dir = "..."`, relative to the run file (default: its folder) |
| `$ONMULTI`, `$BATINCLUDE initsys.mod`, `initmty.mod`, `maindrv.mod mod` | nothing: [`src/main.py`](src/main.py) does this for every run |

Step by step:

1. Copy [`examples/demo12.toml`](examples/demo12.toml) next to your `.run` file and rename it, e.g. `mymodel.run` → `mymodel.toml`. Delete its `data_dir` line.
2. Replace the keys under `[env_vars]` with your `$SET` switches. Leave out any switch your `.run` file does not set; it keeps its TIMES default. [`examples/template.toml`](examples/template.toml) describes every supported switch and its allowed values.
3. Set `time_slices` to the time-slice file included before `initsys.mod`. List the remaining `$BATINCLUDE`d `.dd` files in `data_modules`, in the order of the `.run` file.
4. Copy the years of `SET MILESTONYR` to `milestone_years`, then set `run_name` and the solvers. These top-level keys must come before the first table such as `[env_vars]`, because TOML puts every key after a table header into that table.
5. Put `OPTION` statements that differ from the defaults under `[options]`. Leave a `<solver>.opt` file next to the `.dd` files, or move its lines to `[solver_options.<solver>]`.
6. Run `python src/main.py --run path/to/mymodel.toml` and compare the result with the GAMS run (see [Compare with the original GAMS TIMES](#compare-with-the-original-gams-times)).

Other GAMS statements in a `.run` file, such as extra data assignments, have no counterpart in a run file yet.

#### Choosing the solver

Select the solver with `--lp-solver` (LP and MIP models) and `--nlp-solver` (NLP models); without them the installation's default solver is used:

```bash
python src/main.py --run examples/demo12Base.toml --lp-solver CPLEX
python src/main.py --run examples/demo12.toml --lp-solver default --nlp-solver CONOPT4
```

Any solver installed for GAMSPy can be used: `gamspy list solvers` shows the installed ones, `gamspy install solver <name>` adds one. Commercial solvers such as CPLEX also need a license that includes them. Pass `default` to use the installation's default solver again.

### Using TIMES from Python

`run_times` runs a model from Python and returns the model with all its sets, parameters, variables and equations. Their `.records` are pandas DataFrames:

```python
from pathlib import Path

from main import run_times
from utils.run_registry import load_run_file

config = load_run_file(Path("examples/demo12.toml"))
config.lp_solver = "HIGHS"
model = run_times(config)

activity = model.VAR_ACT.records  # process activity
print(activity.groupby("ALLYEAR_2")["level"].sum())  # per period
```

The import works in any Python session of the environment set up in [Installation](#installation). `run_times` writes the same files as `src/main.py` to the working directory.

### Compare with the original GAMS TIMES

The GAMS source of TIMES 4.9.2 is in [`TIMES_source/source`](TIMES_source/source), with small additions for the test pipeline such as the solver switches below. To run the same demo with GAMS:

```bash
gams TIMES_source/model/demo12.run idir1=TIMES_source/source idir2=TIMES_source/model filecase=4 optdir=. --SOLVEMODE=SOLVE --COMPILE_GDX=compile_gams.gdx --EXECUTE_GDX=execute_gams.gdx --CONVERT_GDX=convert_gams.gdx --LPSOLVER=HIGHS
```

`--LPSOLVER` and `--NLPSOLVER` select the solvers (default: the installation's default solver); an `OPTION LP=...` in the `.run` file has no effect on the TIMES solve. `--COMPILE_GDX`, `--EXECUTE_GDX` and `--CONVERT_GDX` name the GDX files of the compile state, the execution state and the model instance, the files the test suite compares (see [Identical to GAMS TIMES](#identical-to-gams-times)).

---

## Identical to GAMS TIMES

Every change to the code is checked against GAMS TIMES. The test suite runs each instance in GAMS and in GAMSPy and compares the results exactly, with no tolerance:

| What is compared | How |
|:--|:--|
| Every set and parameter after compile time, and every symbol after execution | the GDX files of both runs, compared with `gdxdiff` |
| The model instance: every row, column, coefficient and bound | GAMS CONVERT (`DumpGDX`) on both sides, compared with `gdxdiff` |
| The solution: levels and marginals of every variable and equation | part of the execution GDX files |

The test suite has 131 instances: the demo models and variants of them that switch on each TIMES feature, and larger models, among them:

| Model | Region | Size (non-zeros) | Data |
|:--|:--|--:|:--|
| TIMES-GEO | world | 50 M | – |
| OTCGEN | New York City | 5.6 M | public: [esma-ie/OTCGEN](https://github.com/esma-ie/OTCGEN) (CC-BY-SA-4.0) |
| TIMES-Ireland | Ireland | 4.2 M | – |
| OTNYC | New York City | 1.9 M | public: [esma-ie/OTNYC](https://github.com/esma-ie/OTNYC) (CC-BY-SA-4.0) |
| TIMES-NZ | New Zealand | 1.9 M | – |

<!-- feature-table:start (generated by tools/feature_coverage/feature_table.py) -->

The translation covers all of Upstream TIMES: every GAMS file is translated, so every TIMES feature is available. **Tested** means that at least one instance of the test suite switches the feature on and its results match GAMS TIMES.

| Feature | Switch | Tested |
|---|---|:-:|
| Core TIMES (no extension) | – | ✓ |
| Endogenous elastic demands | `TIMESED=YES` | ✓ |
| General equilibrium (MACRO) | `MACRO=YES/MSA/CSA/MLF` | ✓ |
| Damage costs | `DAMAGE=LP/NLP` | ✓ |
| Stochastics | `STAGES=YES` | ✓ |
| Sensitivity | `SENSIS=YES` | ✓ |
| Hedging recurring uncertainties | `SPINES=YES` | ✓ |
| Fixing initial periods | `FIXBOH=<year>` | ✓ |
| Limit foresight stepwise solving | `TIMESTEP=<years>` | ✓ |
| Ancillary balancing services | `ABS=YES` | ✓ |
| Climate module | `CLI=YES` | ✓ |
| Lumpy investment | `DSC=YES` | ✓ |
| Discrete unit commitment | `DUC=YES` | ✓ |
| Economic choice behavior (logit market sharing) | `ECB=YES` | ✓ |
| Endogenous technology learning | `ETL=YES` | ✓ |
| Non-linear elastic demand | `MICRO=YES` | ✓ |
| Early and lumpy retirements | `RETIRE=LP/MIP/YES` | ✓ |
| VDA pre-processor | `VDA=YES` | ✓ |
| IER user extension | `IER=YES` | ✓ |

✓ tested · (✓) tested for the switch values shown without parentheses · – not tested yet

Features, names and switch values as in *Documentation for the TIMES Model, Part III*, [Section 3](https://github.com/etsap-TIMES/TIMES_Documentation/blob/ae3b6eee0d785cbf30d20ec66c1d33b632693d10/Documentation_for_the_TIMES_Model-Part-III.pdf) (Sections 3.2–3.5, Table 8 and Section 3.6.2).

<!-- feature-table:end -->

### Test coverage

The statement and branch coverage of `src/` by these tests is currently **92%**: 27,437 statements and 3,390 branches across 254 files. 110 files are fully covered, and 7 translated TIMES files are below 50%:

| File | Coverage |
|---|---|
| `src/core/timesrng_gms.py` | 0% |
| `src/core/gdxfilter_gms.py` | 0% |
| `src/core/rptmain_rpt.py` | 12% |
| `src/core/forcupd_cli.py` | 21% |
| `src/core/eqobjinv_rpt.py` | 23% |
| `src/core/eqobsalv_rpt.py` | 29% |
| `src/core/eqobjfix_rpt.py` | 33% |

## Performance

Time to build the model (no solve) for large models, GAMS and GAMSPy on the same machine, median of three runs:

| Model | Non-zeros | GAMS | GAMSPy | GAMSPy / GAMS |
|---|--:|--:|--:|--:|
| TIMES-GEO | 50 M | 299.1 s | 273.2 s | 0.91 |
| OTCGEN | 5.6 M | 55.9 s | 57.1 s | 1.02 |
| TIMES-Ireland | 4.2 M | 24.3 s | 23.8 s | 0.98 |
| OTNYC | 1.9 M | 16.9 s | 18.8 s | 1.11 |
| TIMES-NZ | 1.9 M | 11.9 s | 13.4 s | 1.12 |

GAMSPy adds a fixed start-up time of about 1.5 to 2 seconds, which dominates on small models such as the demo models, where GAMS needs well under a second.

Benchmark by the GAMS team, 29 and 30 November 2026: GAMS 55.0.0 (beta) and GAMSPy 1.30.1 with the GAMS backend, AMD Ryzen 7 PRO 7840U, Linux, files on tmpfs.

## Timeline and releases

| Date | Milestone |
|:--|:--|
| 2025 | IEA-ETSAP commissions the translation |
| 6 January 2026 | Start |
| 23–25 March 2026 | Hackathon 1: the structure (phase 1) |
| 10 June 2026 | Phase 1 done |
| 7–10 July 2026 | Hackathon 2: start of native GAMSPy (phase 2) |
| 29 September 2026 | Public on GitHub |
| 3 December 2026 | v0.6 |
| End of December 2026 | All of the TIMES code in native GAMSPy *(planned)* |
| End of January 2027 | Hand-off to ETSAP *(planned)* |

Every update of this repository is published as a [GitHub release](https://github.com/GAMS-dev/TIMES-2-GAMSPy/releases). Version numbers follow the progress of the translation:

| Versions                     | Stage                                                                  |
|:-----------------------------|:-----------------------------------------------------------------------|
| `v0.1.0`                     | Phase 1 complete: full Python structure, results identical to GAMS     |
| `v0.2.0`, `v0.3.0`, …        | Alpha: Phase 2 in progress, a new minor version for every update       |
| `v1.0.0b1`, `v1.0.0b2`, …    | Beta: translation complete, testing and polishing                      |
| `v1.0.0`                     | First stable release                                                   |

All `0.x` and beta versions are marked as pre-releases. If you write training material, please refer to a specific release so readers can reproduce your examples.

---

## How the Code Is Organized

The translation is done **file by file**, with a clear 1:1 mapping between the upstream GAMS code and the Python code. This makes it easy to audit the translation and lets TIMES modelers find their way around the Python version.

- Every GAMS file has a Python counterpart: `foo.mod` becomes `src/core/foo_mod.py`, `foo.gms` becomes `foo_gms.py`, `foo.vda` becomes `foo_vda.py`, and so on.
- Every GAMS file is represented as a Python class (a subclass of `GamsClass`).
- The original GAMS header comments are kept, so both versions are easy to put side by side.

```text
src/
  main.py                    entry point: python src/main.py --run <instance or run file>
  core/                      one module per upstream TIMES file (e.g. eqactflo_mod.py, ppmain_mod.py)
  utils/
    times_model_class.py     the model context ("tc"): the GAMSPy Container, symbols and helpers
    compile_environment.py   Python replacement for GAMS compile-time variables (%REDUCE%, %VAR%, ...)
    run_registry.py          instance definitions (Python counterpart of .run files)
TIMES_source/
  source/                    original TIMES 4.9.2 GAMS source (GPLv3)
  model/, model-ge/          TIMES Demo model data (CC-BY-4.0)
examples/                    TOML run files for the demo models and a template
```

### A side-by-side example

[`TIMES_source/source/eqactflo.mod`](TIMES_source/source/eqactflo.mod), which ties process activity to its primary commodity flows:

```gams
%EQ%_ACTFLO(RTP_VINTYR(%R_V_T%,P),S %SWT%)$(PRC_TS(R,P,S) *
$IF %REDUCE% == 'YES'                     (NOT RTPS_OFF(R,T,P,S)) *
                                          PRC_ACT(R,P)) ..
    %VAR%_ACT(R,V,T,P,S %SOW%)$RTP_VARA(R,T,P)
  =E=
    SUM(RPC_PG(R,P,C)$RTPCS_VARF(R,T,P,C,S),
        (%VAR%_FLO(R,V,T,P,C,S %SOW%)$RP_FLO(R,P) +
         SUM(RPC_IRE(R,P,C,IE)$RP_AIRE(R,P,IE),
             %VAR%_IRE(R,V,T,P,C,S,IE %SOW%))$RP_IRE(R,P)
        ) / PRC_ACTFLO(R,V,P,C));
```

and its translation in [`src/core/eqactflo_mod.py`](src/core/eqactflo_mod.py):

```python
VAR_ACT = g.get_variable(f"{self.env.var}_ACT")
VAR_FLO = g.get_variable(f"{self.env.var}_FLO")
VAR_IRE = g.get_variable(f"{self.env.var}_IRE")

reduce_con = (~g.RtpsOff[r, t, p, s]) if self.env.reduce == "YES" else 1

eq = g.get_equation(f"{self.env.eq}_ACTFLO")
eq[g.RtpVintyr[*r_v_t, p], s, *swt].where[
    g.PrcTs[r, p, s] * (reduce_con) * g.PrcAct[r, p]
] = VAR_ACT[r, v, t, p, s, *sow].where[g.RtpVara[r, t, p]] == (
    Sum(
        c.where[g.RpcPg[r, p, c].where[g.RtpcsVarf[r, t, p, c, s]]],
        (
            VAR_FLO[r, v, t, p, c, s, *sow].where[g.RpFlo[r, p]]
            + Sum(
                g.RpcIre[r, p, c, ie].where[g.RpAire[r, p, ie]],
                VAR_IRE[r, v, t, p, c, s, ie, *sow],
            ).where[g.RpIre[r, p]]
        )
        / g.prc_actflo[r, v, p, c],
    )
)
```

GAMS compile-time switches such as `$IF %REDUCE% == 'YES'` become plain Python `if` statements. Macros such as `%VAR%` and `%SOW%` become fields of the compile environment (`self.env`).

### Compile time vs. execution time

GAMS separates compile time (`$`-directives, macros) from execution time (assignments, solves). GAMSPy does not. To preserve the original execution order, the Python modules process all compile-time logic first and defer execution-time code with an `enqueue()` mechanism.

## How It Is Built

The translation is built by a team of 10 GAMS developers since January 2026. The structure was translated by hand, before we used any AI. Since the summer, AI is one of our tools: for reviews, for investigating how GAMS behaves, and for building test instances. The native code comes from our own GAMS-to-GAMSPy translator, not from AI, and every change is reviewed by a person and has to match GAMS exactly.

---

## Feedback and Contact

**Try it on your own model, and tell us what you find.** Feedback, bugs and questions are welcome:

- by email to [times@gams.com](mailto:times@gams.com), for anything about TIMES and GAMS, including models that cannot be shared publicly;
- as a [GitHub issue](https://github.com/GAMS-dev/TIMES-2-GAMSPy/issues), for bug reports, questions, or places where the GAMSPy translation behaves differently from GAMS TIMES.

Training material, notebooks and examples built on top of this code are welcome too; let us know about them.

Development happens in an internal repository at GAMS. Its `main` branch is published here as a new release whenever we complete a step (see [Timeline and releases](#timeline-and-releases)), so this repository contains only the `main` branch.

### Further documentation

| Document | What it covers |
|:--|:--|
| [`examples/template.toml`](examples/template.toml) | Every key a run file accepts, with allowed values and defaults |
| [TIMES Documentation](https://github.com/etsap-TIMES/TIMES_Documentation) | The TIMES model: concepts, attributes, equations, switches |
| [GAMSPy documentation](https://gamspy.readthedocs.io) | GAMSPy itself: installation, licenses, solvers, the Python API |
| [Releases](https://github.com/GAMS-dev/TIMES-2-GAMSPy/releases) | Every published version |

## Known Limitations

- A small part of the execution-time code (12 blocks, 36 lines of GAMS) still runs as embedded GAMS code through `add_gams_code()`, and the `.dd` input files are read by GAMS. Both need a GAMSPy++ license (see [What you need](#what-you-need)).
- Text files that TIMES writes with GAMS `PUT` statements (e.g. `QA_CHECK.LOG` and the VEDA result files) are written by Python. They are not compared with the GAMS output character by character, so their layout can differ.
- Whether VEDA opens the result files of the GAMSPy version has not been checked yet.
- A GAMS `.run` file has to be translated into a TOML run file by hand (see [From a GAMS `.run` file to a TOML run file](#from-a-gams-run-file-to-a-toml-run-file)).
- The translation is based on TIMES 4.9.2, not on the latest TIMES release (4.9.8). The move to the latest release is planned before the hand-off to ETSAP.
- Only the data sets listed in [Run the demo model](#run-the-demo-model) are part of this repository.
- The test suite depends on internal test data and CI tooling, so it is not part of this repository. To check results, compare a GAMSPy run with the [original GAMS run](#compare-with-the-original-gams-times).

---

## License and Citation

- The GAMSPy translation in `src/` is derived from the TIMES model generator and, like it, is licensed under the **GNU General Public License v3.0** (see [`TIMES_source/source/NOTICE-GPLv3.txt`](TIMES_source/source/NOTICE-GPLv3.txt)).
- The original TIMES source in [`TIMES_source/source`](TIMES_source/source) is © ETSAP, licensed under GPLv3.
- The TIMES Demo model data in [`TIMES_source/model`](TIMES_source/model) and [`TIMES_source/model-ge`](TIMES_source/model-ge) is licensed under [CC-BY-4.0](TIMES_source/NOTICE-CC-BY-4.0.txt).

To cite this work, use [`CITATION.cff`](CITATION.cff) (GitHub's "Cite this repository" button reads it).

## Acknowledgements

TIMES is developed and maintained by the [Energy Technology Systems Analysis Programme (ETSAP)](https://iea-etsap.org) of the International Energy Agency, which commissioned this translation. Documentation of the model is available in the [TIMES Documentation](https://github.com/etsap-TIMES/TIMES_Documentation) repository.
