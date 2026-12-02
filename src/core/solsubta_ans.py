# solsubta_ans.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2023 IEA-ETSAP.  Licensed under GPLv3 (see file NOTICE-GPLv3.txt).
# *---------------------------------------------------------------------
# * SOLSUB_TA.ANS
# *
# * Sub routine for SOLPUTTA.ANS to ouput ANSWER dumps
# *   %1  - control set
# *   %2  - qualifier
# *   %3  - parameter name
# *   %4  - region
# *   %5  - process
# *   %6  - commodity
# *   %7  - vintage
# *   %8  - timeslice
# *   %9  - .Level/.Marginal indicator
# *   %10 - result values
# *   %11 - loop indices
# *   %12 - assigned indices
# *   - Looping over all rows and filling cells
# *
# *---------------------------------------------------------------------
#
# GAMSPy has no PUT: the cells of the report are computed natively (a
# GAMSPy-side ant_* parameter over the loop indices and T) and its records are
# written row by row in the label columns of the PUT, the values with 4
# decimals. Not PUT's number format: a wide value takes more room instead of
# E-format, infinities are Python's (inf).

from __future__ import annotations

import logging
from dataclasses import dataclass
from math import isnan
from pathlib import Path
from typing import TYPE_CHECKING

from gamspy import Parameter, SpecialValues, sparse

from core.base_class import GamsClass

if TYPE_CHECKING:
    from gamspy import Alias, Expression, Number, Set, UniverseAlias
    from gamspy._algebra.condition import Condition
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)

# An item PUT into a row: a loop index, written as its label (.TL), or a text
type PutItem = Set | Alias | UniverseAlias | str

# the label columns of a row, between the @'s of the PUT (@1, @17, @21, @32,
# @57, @82, @91; values from @116): a longer label is cut off, as the next @
# overwrites it
COLUMN_WIDTHS = (16, 4, 11, 25, 25, 9, 25)


@dataclass
class SolsubtaAnsConfig:
    # %1 - control set
    control_set: Set
    # %2 - qualifier
    qualifier: Condition | Expression | ImplicitSet | ImplicitParameter | Number
    # %3 - parameter name
    attribute: str
    # %4 - region
    region: PutItem
    # %5 - process
    process: PutItem
    # %6 - commodity
    commodity: PutItem
    # %7 - vintage
    vintage: PutItem | tuple[PutItem, ...]
    # %8 - timeslice
    timeslice: PutItem
    # %9 - .Level/.Marginal indicator; "" puts one value instead of one per T
    suffix: str
    # %10 - result values
    result: ImplicitParameter
    # %11 - loop indices
    loop: tuple[Set | Alias | UniverseAlias, ...]
    # %12 - assigned indices
    assigned: tuple[Set | Alias | UniverseAlias | ImplicitSet | str, ...]
    # %13 - put after the indicator
    extra: tuple[PutItem, ...] = ()
    # %13 starts with @1 (TM_RESULT's @1,ITEM.TL): it overwrites %3%9 instead
    overwrite: bool = False


class SolsubtaAns(GamsClass):
    """Translation unit for solsubta.ans."""

    # Instance attributes
    module_name: str = "solsubta_ans"
    gams_source: str = "solsubta.ans"

    def __init__(
        self, tc: TimesModelClass, env: CompileEnvironment, config: SolsubtaAnsConfig
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        # $SET SOW "'1'"
        # $IFI %STAGES%==YES $SET SOW 'SOW.TL'
        sow: PutItem = "1"
        if self.env.stages.upper() == "YES":
            sow = self.tc.Sow

        # the cells of the PUT rows: %10 by the loop indices %11 and, unless %9
        # is '', T. Over the universe: a dynamic set such as V (MODLYEAR) can't
        # be assigned anymore once it is a domain (error 188). GAMSPy only, so
        # test_symbols skips its ant_* prefix. Numbered by the batincludes so
        # far in this model, so each run names them the same
        cc = self.config
        number = sum(
            name.startswith("ant_") for name in self.tc.container.listSymbols()
        )
        cells = Parameter(
            self.tc.container,
            name=f"ant_{cc.control_set.name}_{number}",
            domain=["*"] * (len(cc.loop) + (1 if cc.suffix else 0)),
        )

        self.tc.enqueue(
            self.exec1,
            config=self.config,
            cells=cells,
            supzero=self.env.supzero,
            sow=sow,
            run_name=self.env.run_name,
        )

    def exec1(
        self: SolsubtaAns,
        config: SolsubtaAnsConfig,
        cells: Parameter,
        supzero: str,
        sow: PutItem,
        run_name: str,
    ) -> None:
        g = self.tc
        cc = config
        # *---------------------------------------------------------------------
        # *PUT                     @1,  'ATTRIB',
        # ****                     @17, 'SCENARIO',
        # *                        @21, 'REG',
        # *                        @32, 'PRC',
        # *                        @57, 'COM'
        # *                        @82, 'VIN'
        # *                        @91, 'TS'
        # *                        @:1, 'P/D'
        cc.control_set.setRecords(None)
        if supzero != "NO":
            cc.control_set[cc.assigned].where[cc.qualifier] = sparse(cc.result)
        if supzero == "NO":
            cc.control_set[cc.assigned].where[cc.qualifier] = True

        # LOOP((%1%11), ... $IF NOT %9=='' LOOP(T, PUT (%10):12 ...)), natively:
        # + EPS keeps a zero cell, which PUT writes as 0.0000
        if cc.suffix:
            cells[*cc.loop, g.t].where[cc.control_set[*cc.loop]] = (
                cc.result + SpecialValues.EPS
            )
        else:
            cells[*cc.loop].where[cc.control_set[*cc.loop]] = (
                cc.result + SpecialValues.EPS
            )

        # * print trigger so that only output once
        attribute = cc.extra if cc.overwrite else (cc.attribute, cc.suffix, *cc.extra)
        columns = (
            attribute,
            sow,
            cc.region,
            cc.process,
            cc.commodity,
            cc.vintage,
            cc.timeslice,
        )
        names = [index.name for index in cc.loop]
        records = cells.records
        lines = []
        if records is not None:
            # a row per loop labels, its cells in T order, as GAMS loops
            rows = records.groupby(
                list(records.columns[: len(names)]), sort=False, observed=True
            )
            for labels, row in rows:
                bound = dict(zip(names, map(str, labels), strict=True))
                text = "".join(
                    f"{_label(item, bound):<{width}.{width}}"
                    for item, width in zip(columns, COLUMN_WIDTHS, strict=True)
                )
                # sola.ND=4, :12; + 0.0 turns EPS (-0.0) into 0, NA as GAMS
                values = " ".join(
                    f"{'NA':>12}" if isnan(value) else f"{value + 0.0:12.4f}"
                    for value in row["value"]
                )
                lines.append(f"{text}{values}".rstrip() + "\n")
        # );
        with Path(f"{run_name}.ANT").open("a", encoding="utf-8") as sola:
            sola.writelines(lines)
        # OPTION CLEAR=%1;
        cc.control_set.setRecords(None)


def _label(items: PutItem | tuple[PutItem, ...], bound: dict[str, str]) -> str:
    """The text PUT writes for items: a loop index as the label of the row
    (.TL), a text as is."""
    parts = items if isinstance(items, tuple) else (items,)
    return "".join(
        part if isinstance(part, str) else bound[part.name] for part in parts
    )
