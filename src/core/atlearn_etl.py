# atlearn_etl.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * File      : ATLEARN.ETL
# * Language  : GAMS
# * Programmer: Ad Seebregts, adaped by Gary Goldstein for TIMES
# * Origin    : 02-06-98
# * Last edit : 07-27-01
# * Warning   :
# * Purpose   : Write specific LEARNing output to output file, resembling standard
# *             MARKAL analysis table output
# * Location  : TIMES directory
# * Called    : at the end of RPTMAIN.MOD
# * Output    : <case>.ETL
# *=============================================================================*
# The GAMS source writes the report with PUT statements (also in its includes
# atlearn1.etl, atsc.etl, atlearn8.etl and atlearn9.etl). GAMSPy has no PUT, so
# the report values are computed into the reporting parameters
# ETL_REPORT_BY_PERIOD and ETL_REPORT_BY_COLUMN, which are then written to the
# .ETL file; it keeps the content but not the exact PUT layout. The statements
# that assign TIMES symbols are translated one-to-one.

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import pandas as pd
from gamspy import (
    Card,
    Domain,
    If,
    Loop,
    Ord,
    Parameter,
    Set,
    SpecialValues,
    Sum,
    sparse,
)
from gamspy.math import log, rpower

from core.base_class import GamsClass
from core.mod_vars_etl import ModVarsEtl
from core.utils import apply_sw_notags, apply_sw_tags
from utils.macros import macro_config as macro

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class AtlearnEtl(GamsClass):
    """Translation unit for atlearn.etl."""

    # Instance attributes
    module_name: str = "atlearn_etl"
    gams_source: str = "atlearn.etl"

    def __init__(self, tc: TimesModelClass, env: CompileEnvironment):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.compile()

    def compile(self) -> None:
        g = self.tc

        declare_etl_report(g)
        if self.env.stages == "YES":
            apply_sw_notags(env=self.env)
            self.include(ModVarsEtl(self.tc, self.env))
            apply_sw_tags(env=self.env, g=g)

        self.tc.enqueue(
            self.atlearn_etl_GP,
            self.env.stages,
            self.env.var,
            self.env.run_name,
        )

        if self.env.stages == "YES":
            return

        self.tc.enqueue(self.exec_export_capital_cost)

    def atlearn_etl_GP(self: AtlearnEtl, stages: str, var: str, run_name: str) -> None:
        g = self.tc

        if stages != "YES":
            prepare_etl_report_GP(g)
            write_etl_report(g, Path(f"{run_name}.ETL"))
            return

        # *-----------------------------------------------------------------------
        # * If running stochastics, loop over SOW and write results for each
        # * For now, no stochastic reporting parameters for ETL are available
        # *-----------------------------------------------------------------------
        r, t, p, w, SwTsw = g.r, g.t, g.p, g.w, g.SwTsw
        for sow in g.Sow.toList():
            # * Get levels
            for VAR, name in (
                (g.VAR_CCAP, "CCAP"),
                (g.VAR_CCOST, "CCOST"),
                (g.VAR_IC, "IC"),
                (g.VAR_CAP, "CAP"),
                (g.VAR_NCAP, "NCAP"),
            ):
                VAR.setRecords(None)
                VAR.l[r, t, p] = sparse(
                    Sum(SwTsw[sow, t, w], g.get_variable(f"{var}_{name}").l[r, t, p, w])
                )
            prepare_etl_report_GP(g)
            write_etl_report(g, Path(f"{run_name}-{sow}.ETL"))

    def exec_export_capital_cost(self: AtlearnEtl) -> None:
        # * Exporting capital cost data for clustered technologies
        g = self.tc

        r, p, prc, cur, Reg, Milestonyr = g.r, g.p, g.prc, g.cur, g.Reg, g.Milestonyr
        Rp, cluster, invc_unit, tl_mrclust = (
            g.Rp,
            g.cluster,
            g.invc_unit,
            g.tl_mrclust,
        )
        tl_ct_cost, tl_rp_ct, tl_rp_kc = g.tl_ct_cost, g.tl_rp_ct, g.tl_rp_kc

        # * Create a set of all key components
        # * Create a set of all clustered technologies
        with Loop(
            Domain(Rp[r, p], prc).where[(cluster[r, p, prc] > 0.0) & cluster[r, p, prc]]
        ):
            tl_rp_kc[r, p] = True
            tl_rp_ct[r, prc] = True

        tl_ct_cost[Reg, Milestonyr, prc, cur].where[tl_rp_ct[Reg, prc]] = (
            macro.obj_icost_GP(Reg, Milestonyr, prc, cur)
            + invc_unit[Reg, Milestonyr, prc]
            # * Costs of key components in same region
            + Sum(
                p.where[cluster[Reg, p, prc]],
                (
                    macro.obj_icost_GP(Reg, Milestonyr, p, cur)
                    + invc_unit[Reg, Milestonyr, p]
                )
                * cluster[Reg, p, prc],
            )
            # * Costs of multi-regional key components
            + Sum(
                Rp[r, p].where[tl_mrclust[r, p, Reg, prc]],
                (
                    macro.obj_icost_GP(r, Milestonyr, p, cur)
                    + invc_unit[r, Milestonyr, p]
                )
                * tl_mrclust[r, p, Reg, prc],
            )
        )


@dataclass(frozen=True)
class EtlTable:
    """How a table of the .ETL report is written, with the GAMS report's texts."""

    title: str
    # key TEG rows, the cluster PRC rows it has values for, or both
    rows: Literal["key", "cluster", "all"]
    # label -> column header, for the columns before / after the periods
    before: dict[str, str] = field(default_factory=dict)
    after: dict[str, str] = field(default_factory=dict)
    periods: bool = True
    # GAMS does not store zeros, so a missing value is 0 unless it is undefined
    zero_if_missing: bool = True
    description: bool = False


# The tables of the .ETL report, by their label in ETL_REPORT_LABELS
ETL_REPORT_TABLES = {
    "LEARNING_PARAMETERS": EtlTable(
        title="Input learning PARAMETERS",
        rows="key",
        periods=False,
        description=True,
        after={
            "PROGRESS_RATIO": "Pr",
            "START_COST": "SC0",
            "INITIAL_CUM_CAPACITY": "CCAP0",
            "MAX_CUM_CAPACITY": "CCAPM",
            "FLOOR_COST": "FLOOR",
            "FLOOR_COST_PCT": "perc.",
            "MAX_DOUBLINGS": "n",
            "SEGMENTS": "#seg",
            "CLUSTER_TECHNOLOGIES": "#tch",
        },
    ),
    "CLUSTER_PRCS": EtlTable(
        title="Cluster input info: PRC's per cluster and coupling factor",
        rows="cluster",
        periods=False,
        description=True,
        after={"COUPLING_FACTOR": "CLUSTER"},
    ),
    "CUMULATIVE_CAPACITY": EtlTable(
        title="Cumulative capacity VAR_CCAP",
        rows="key",
        after={
            "MAX_CUM_CAPACITY": "CCAPM",
            "PCT_MAX_CUM_CAPACITY_REACHED": "% reached",
        },
    ),
    "SPECIFIC_COST_LINEARIZED": EtlTable(
        title="SCU: Specific Cost (per Unit) for key: linearized",
        rows="key",
        before={"START_COST": "Start (SC0)"},
    ),
    "SPECIFIC_COST_FORMULA": EtlTable(
        title="FOR: specific cost for key: end of T according to exact FORmula: "
        "sc = a * ccap ** (-b)",
        rows="key",
        before={"START_COST": "Start (SC0)"},
        after={"PCT_OF_START_COST": "% of SC0"},
    ),
    "CLUSTER_INVESTMENT_COST": EtlTable(
        title="INC: INvesment cost (per unit) for PRC in cluster key "
        "(exogenous, input value, equals INVCOST)",
        rows="cluster",
    ),
    "INVESTMENT": EtlTable(title="INV: investment levels VAR_NCAP", rows="all"),
    "CAPACITY": EtlTable(title="CAP: capacity levels VAR_CAP", rows="all"),
    "GROWTH_PER_PERIOD": EtlTable(
        title="GRP: growth in capacity in one period (CAP(T)/CAP(T-1))",
        rows="all",
        zero_if_missing=False,
    ),
    "GROWTH_ANNUAL_AVG": EtlTable(
        title="GRA: average annual growth in NYEARS of period T",
        rows="all",
        zero_if_missing=False,
    ),
}
# The column labels other than periods
ETL_REPORT_COLUMNS = list(
    dict.fromkeys(
        label
        for table in ETL_REPORT_TABLES.values()
        for label in (*table.before, *table.after)
    )
)


def declare_etl_report(g: TimesModelClass) -> None:
    m = g.container
    # also declared in TIMES_source/source/atlearn.etl, so that both runs have
    # the same label universe
    g.etlreportlabels = Set(
        m,
        name="ETL_REPORT_LABELS",
        records=[*ETL_REPORT_TABLES, *ETL_REPORT_COLUMNS],
        description="Table and column labels of the .ETL report",
    )
    g.EtlReportRows = Set(
        m,
        name="ETL_REPORT_ROWS",
        domain=[g.r, g.prc, g.prc],
        description="Rows of the .ETL report: key TEG and the PRCs in its cluster",
    )
    g.etl_report_by_period = Parameter(
        m,
        name="ETL_REPORT_BY_PERIOD",
        domain=[g.etlreportlabels, g.r, g.prc, g.prc, g.allyear],
        description="The .ETL report values by period: table, REG, TEG, PRC, T",
    )
    g.etl_report_by_column = Parameter(
        m,
        name="ETL_REPORT_BY_COLUMN",
        domain=[g.etlreportlabels, g.r, g.prc, g.prc, g.etlreportlabels],
        description="The other .ETL report values: table, REG, TEG, PRC, column",
    )


def prepare_etl_report_GP(g: TimesModelClass) -> None:
    """Compute the .ETL report (and INVC_UNIT/PREV, as GAMS)."""
    r, t, prc, cur, Reg, Teg, Rtp, Rp = (
        g.r,
        g.t,
        g.prc,
        g.cur,
        g.Reg,
        g.Teg,
        g.Rtp,
        g.Rp,
    )
    VAR_CCAP, VAR_IC, VAR_NCAP, VAR_CAP = g.VAR_CCAP, g.VAR_IC, g.VAR_NCAP, g.VAR_CAP
    seg, sc0, ccap0, ccapm, pat, pbt = g.seg, g.sc0, g.ccap0, g.ccapm, g.pat, g.pbt
    cluster, invc_unit, prev = g.cluster, g.invc_unit, g.prev
    rows, by_period, by_column = (
        g.EtlReportRows,
        g.etl_report_by_period,
        g.etl_report_by_column,
    )
    rows.setRecords(None)
    by_period.setRecords(None)
    by_column.setRecords(None)

    key = seg[Reg, Teg]
    last_t = Ord(t) == Card(t)
    rows[Reg, Teg, Teg].where[key] = True
    rows[Reg, Teg, prc].where[key & cluster[Reg, Teg, prc]] = True

    # * Input learning PARAMETERS
    floor_cost = pat[Reg, Teg] * rpower(ccapm[Reg, Teg], -pbt[Reg, Teg])
    for column, value in (
        ("PROGRESS_RATIO", g.prat[Reg, Teg]),
        ("START_COST", sc0[Reg, Teg]),
        ("INITIAL_CUM_CAPACITY", ccap0[Reg, Teg]),
        ("MAX_CUM_CAPACITY", ccapm[Reg, Teg]),
        # * floor cost implied
        ("FLOOR_COST", floor_cost),
        ("FLOOR_COST_PCT", floor_cost / sc0[Reg, Teg] * 100),
        ("MAX_DOUBLINGS", log(ccapm[Reg, Teg] / ccap0[Reg, Teg]) / log(2)),
        ("SEGMENTS", seg[Reg, Teg]),
        ("CLUSTER_TECHNOLOGIES", g.ntchteg[Reg, Teg]),
    ):
        by_column["LEARNING_PARAMETERS", Reg, Teg, Teg, column].where[key] = value

    # * cluster PRC's and coupling factors
    by_column["CLUSTER_PRCS", Reg, Teg, prc, "COUPLING_FACTOR"].where[
        key & (cluster[Reg, Teg, prc] > 0)
    ] = cluster[Reg, Teg, prc]

    # Levels of learning variables: Cum. Cap. (CCAP) and Specific Cost
    by_period["CUMULATIVE_CAPACITY", Reg, Teg, Teg, t].where[key] = VAR_CCAP.l[
        Reg, t, Teg
    ]
    by_column["CUMULATIVE_CAPACITY", Reg, Teg, Teg, "MAX_CUM_CAPACITY"].where[key] = (
        ccapm[Reg, Teg]
    )
    by_column[
        "CUMULATIVE_CAPACITY", Reg, Teg, Teg, "PCT_MAX_CUM_CAPACITY_REACHED"
    ].where[key] = Sum(
        t.where[last_t],
        100
        - 100
        * (ccapm[Reg, Teg] - VAR_CCAP.l[Reg, t, Teg])
        / (ccapm[Reg, Teg] - ccap0[Reg, Teg]),
    )

    # atsc.etl: specific investment cost
    with Loop(Rtp[r, t, Teg].where[(VAR_NCAP.l[r, t, Teg] != 0).where[seg[r, Teg]]]):
        invc_unit[r, t, Teg] = sparse(VAR_IC.l[r, t, Teg] / VAR_NCAP.l[r, t, Teg])

    prev[Rp[r, Teg]] = sc0[r, Teg]
    # *    specific cost for key: linearized
    by_column["SPECIFIC_COST_LINEARIZED", Reg, Teg, Teg, "START_COST"].where[key] = sc0[
        Reg, Teg
    ]
    with Loop(Domain(Teg, Reg).where[seg[Reg, Teg]]):  # noqa: SIM117
        with Loop(t):
            with If(invc_unit[Reg, t, Teg] > 0):
                prev[Reg, Teg] = invc_unit[Reg, t, Teg]
            by_period["SPECIFIC_COST_LINEARIZED", Reg, Teg, Teg, t] = prev[Reg, Teg]

    # *    specific cost for key: end of T according to exact formula
    # *formula: sc = a * ccap ** (-b)
    formula = pat[Reg, Teg] * rpower(VAR_CCAP.l[Reg, t, Teg], -pbt[Reg, Teg])
    by_column["SPECIFIC_COST_FORMULA", Reg, Teg, Teg, "START_COST"].where[key] = sc0[
        Reg, Teg
    ]
    by_period["SPECIFIC_COST_FORMULA", Reg, Teg, Teg, t].where[key] = sc0[Reg, Teg]
    # * TEG may have START>1
    by_period["SPECIFIC_COST_FORMULA", Reg, Teg, Teg, t].where[
        key & Rtp[Reg, t, Teg]
    ] = formula
    by_column["SPECIFIC_COST_FORMULA", Reg, Teg, Teg, "PCT_OF_START_COST"].where[
        key
    ] = Sum(t.where[last_t & Rtp[Reg, t, Teg]], 100 * (formula / sc0[Reg, Teg]))

    # *    specific cost for PRC in cluster key: input value
    by_period["CLUSTER_INVESTMENT_COST", Reg, Teg, prc, t].where[
        key & (cluster[Reg, Teg, prc] > 0)
    ] = Sum(cur, g.ncap_cost[Reg, t, prc, cur])

    # Levels of TEG and PRC INV, CAP variables plus CAP growth factors
    row = rows[Reg, Teg, prc]
    cap_prev = VAR_CAP.l[Reg, t.lag(1), prc]
    by_period["INVESTMENT", Reg, Teg, prc, t].where[row] = VAR_NCAP.l[Reg, t, prc]
    by_period["CAPACITY", Reg, Teg, prc, t].where[row] = VAR_CAP.l[Reg, t, prc]
    # The growth factors are undefined without CAP(T-1); EPS keeps a growth
    # factor of 0 apart from that
    # * period growth factor CAP(T)/CAP(T-1)
    by_period["GROWTH_PER_PERIOD", Reg, Teg, prc, t].where[row & (cap_prev > 0)] = (
        VAR_CAP.l[Reg, t, prc] / cap_prev + SpecialValues.EPS
    )
    # * average annual growth factor in period T compared to T-1
    by_period["GROWTH_ANNUAL_AVG", Reg, Teg, prc, t].where[row & (cap_prev > 0)] = (
        rpower(VAR_CAP.l[Reg, t, prc] / cap_prev, 1 / g.d[t]) + SpecialValues.EPS
    )


def write_etl_report(g: TimesModelClass, path: Path) -> None:
    periods = [str(tt) for tt in g.t.toList()]
    names = ["REG", "TEG", "PRC"]
    values = pd.concat(
        [
            _frame(g.etl_report_by_period, ["table", *names, "column", "value"]),
            _frame(g.etl_report_by_column, ["table", *names, "column", "value"]),
        ]
    )
    # each key TEG followed by the PRCs in its cluster, as in the GAMS report
    report_rows = sorted(
        _frame(g.EtlReportRows, names).itertuples(index=False, name=None),
        key=lambda row: (row[0], row[1], row[2] != row[1], row[2]),
    )
    all_rows = pd.MultiIndex.from_tuples(report_rows, names=names)
    key_rows = all_rows[[teg == prc for _, teg, prc in report_rows]]
    clusters = values[values.table == "CLUSTER_PRCS"]
    cluster_rows = pd.MultiIndex.from_frame(clusters[names].drop_duplicates())
    prc = _frame(g.prc, ["PRC", "text"])
    texts = dict(zip(prc.PRC, prc.text, strict=True))

    model = getattr(g, "model_GP", None)
    with path.open("w", encoding="utf-8") as etl:
        now = datetime.now().astimezone()
        etl.write(f"Generated by ATLEARN.ETL ({now:%Y-%m-%d %H:%M:%S})\n")
        # model statistics, if this GAMSPy run solved the model (core.solve_mod)
        if model is not None:
            etl.write(
                f"Modelstat            : {model.status.value}\n"
                f"Solvestat            : {model.solve_status.value}\n"
                f"Number of iterations : {int(model.num_iterations)}\n"
                f"Number of variables  : {int(model.num_variables)}\n"
                f"Number of equations  : {int(model.num_equations)}\n"
            )
        etl.write(
            f"Maximum number of segments: {g.kp.number_records - 1}"
            " (SET KP defined in MMINIT.INC)\n"
            f"Number of periods T      : {len(periods)}\n"
        )

        for label, table in ETL_REPORT_TABLES.items():
            part = values[values.table == label]
            rows = {
                "key": key_rows,
                "cluster": cluster_rows,
                "all": all_rows,
            }[table.rows]
            headers = {**table.before, **table.after}
            columns = [*table.before, *(periods if table.periods else []), *table.after]
            frame = (
                part.pivot_table(
                    index=names, columns="column", values="value", aggfunc="first"
                )
                if len(part)
                else pd.DataFrame()
            ).reindex(index=rows, columns=columns)
            if table.zero_if_missing:
                frame = frame.fillna(0.0)
            frame = frame.rename(columns=headers).rename_axis(columns=None)
            if table.description:
                prcs = frame.index.get_level_values("PRC")
                frame.insert(0, "Description", [texts.get(p) or p for p in prcs])
            if table.rows == "key":
                frame = frame.droplevel("PRC")
            body = (
                "(none)"
                if frame.empty
                else frame.to_string(
                    float_format="{:.2f}".format, na_rep="-", sparsify=False
                )
            )
            etl.write(f"\n{table.title}\n{body}\n")


def _frame(symbol: Set | Parameter, names: list[str]) -> pd.DataFrame:
    """The records of symbol with the given column names and string labels."""
    records = symbol.records
    if records is None:
        return pd.DataFrame(columns=names)
    frame = records.iloc[:, : len(names)].set_axis(names, axis=1)
    labels = [name for name in names if name != "value"]
    frame[labels] = frame[labels].astype(str)
    if "value" in names:
        # EPS is stored as -0.0
        frame["value"] = frame["value"] + 0.0
    return frame
