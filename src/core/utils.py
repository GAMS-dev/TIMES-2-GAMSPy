from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import pandas as pd
from gamspy import (
    Alias,
    Domain,
    Expression,
    For,
    If,
    Model,
    Parameter,
    Set,
    SpecialValues,
    Sum,
    Variable,
)
from gamspy._algebra.condition import Condition
from gamspy._algebra.expression import ShiftExpression
from gamspy._internals import MODEL_ATTRIBUTE_MAP
from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet, ImplicitVariable
from gamspy.math import MathOp

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from gamspy._types import ConditionType

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

# %TPULSE% always expands to "<sum domain>,<multiplier of the summand>"
TpulseType = tuple[
    Condition | Domain | ImplicitSet,
    Expression | ImplicitParameter | MathOp | Sum,
]

SET_OR_ALIAS = Set | ImplicitSet | Alias
# %RTS%(S): S, or the lead S+NORTS(R,T,S) with dynamic timeslice trees (timslice.mod)
RTS_TYPE = SET_OR_ALIAS | ShiftExpression
EquationSenseTypes = Literal["E", "N", "L", "G"]
TargetType = (
    Expression
    | Sum
    | Variable
    | ImplicitVariable
    | ImplicitParameter
    | MathOp
    | Condition
)
DomainType = SET_OR_ALIAS | TpulseType | Condition | Domain | tuple[()] | None
SowGPType = tuple[Literal["0", "1"] | Set | Alias] | tuple[()]


class EscapeStack(Exception):
    """Helper function to safely return back to surface while testing."""


@dataclass(kw_only=True)
class BaseUcModConfig:
    """Base config containing the fields shared across all 7 variations."""

    arg1: Domain | ImplicitSet | None
    arg2: (
        SET_OR_ALIAS
        | Condition
        | tuple[Condition | ImplicitSet, ImplicitParameter]
        | None
    )
    arg3: Domain | ImplicitSet | None
    arg4: SET_OR_ALIAS  # TT or T
    arg5: SET_OR_ALIAS | str  # SIDE, "LHS"
    arg6: Literal["S", 1, 2, 0]
    arg7: SET_OR_ALIAS | tuple[()] = ()


def expand_set(symbol: Set | Alias, elements: Sequence[str | tuple[str, ...]]) -> None:
    """
    Expands a GAMSPy Set with additional elements,
    preserving existing records (and their text) and avoiding duplicates.
    Accepts elements as a Sequence of strings (1D only) or tuples of the
    element's labels, optionally followed by its text: (element, text) for 1D,
    (label1, label2) or (label1, label2, text) for 2D, and so on.
    """
    dim = symbol.dimension
    updated_records = []
    existing_keys = set()

    # 1. Extract existing elements AND their text
    if symbol.records is not None and not symbol.records.empty:
        data = symbol.records.astype(object).fillna("")

        for row in data.values.tolist():  # noqa: PD011
            key = tuple(row[:dim])
            text = row[dim] if len(row) > dim else ""

            updated_records.append((*key, text))
            existing_keys.add(key)

    # 2. Append the new elements (Handles strings or tuples dynamically)
    for item in elements:
        labels = item if isinstance(item, tuple) else (item,)
        key = tuple(labels[:dim])
        new_text = labels[dim] if len(labels) > dim else ""

        # Avoid duplicates
        if key not in existing_keys:
            updated_records.append((*key, new_text))
            existing_keys.add(key)

    # 3. Update the GAMSPy symbol with the combined list of tuples
    symbol.setRecords(updated_records)


def add_records(symbol: Parameter, elements: pd.DataFrame) -> None:
    assert symbol.records is not None
    existing_records = symbol.records
    elements.columns = existing_records.columns

    merged_records = pd.concat(
        [existing_records, elements], ignore_index=True
    ).drop_duplicates()
    symbol.setRecords(merged_records)


def records_frame(symbol: Set | Parameter, names: list[str]) -> pd.DataFrame:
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


def put_label(label: str) -> str:
    # PUT writes a label (.TL) left-justified in the default label width .lw=12,
    # cutting longer labels off; write a label with ":0" (no padding) as is
    return f"{label:<12.12}"


def put_number(value: float, *, nr: int, nw: int, nd: int, nz: float) -> str:
    """Format a number as PUT does for the file attributes .nr/.nw/.nd/.nz.

    nr=1 (the default) is fixed-point, nr=2 is E-format; values with
    abs < nz print as zero without sign. A fixed-point value too wide for
    nw (> 1e9 for the defaults) would make GAMS switch to E-format, which
    is not replicated here.
    """
    if SpecialValues.isNA(value):
        text = "NA"
    elif SpecialValues.isUndef(value):
        text = "UNDF"
    elif SpecialValues.isPosInf(value):
        text = "+INF"
    elif SpecialValues.isNegInf(value):
        text = "-INF"
    else:
        # EPS is a zero to PUT
        if SpecialValues.isEps(value) or abs(value) < nz:
            value = 0.0
        text = f"{value:.{nd}E}" if nr == 2 else f"{value:.{nd}f}"
    return f"{text:>{nw}}"


def put_values(param: Parameter) -> dict[tuple[str, ...], float]:
    """The values of param keyed by label tuple; a missing key is a zero."""
    names = [f"d{i}" for i in range(param.dimension)]
    frame = records_frame(param, [*names, "value"])
    return {
        tuple(row[:-1]): row[-1] for row in frame.itertuples(index=False, name=None)
    }


def resolve_ctst(exp: Any, val: Literal["", "**EPS", "**0", "1"]) -> Any:
    match val:
        case "":
            return exp
        case "**EPS":
            return exp**SpecialValues.EPS
        case "**0":
            return exp**0
        case "1":
            raise ValueError(f"Unexpected value {val} for CTST.")


def apply_sw_tags(env: CompileEnvironment, g: TimesModelClass) -> None:
    if (
        env.sw_tags
        == "SET EQ 'ES' SET VAR 'VAS' SET SWD ',WW' SET SWTD ',T,WW' SET SWS ',W)' SET SOW ',SOW' SET SWT ',SW_T(T,SOW)' SET VART 'SUM(SW_TSW(SOW,T,W),VAS' SET VARV 'SUM(SW_TSW(SOW,V,W),VAS' SET VARM 'SUM(SW_TSW(SOW,MODLYEAR,W),VAS'"
    ):
        env.set_scoped("eq", "ES")
        env.set_scoped("var", "VAS")
        env.set_scoped("swd", ",WW")
        env.set_scoped("swd_GP", (g.ww,))
        env.set_scoped("swtd", ",T,WW")
        env.set_scoped("swtd_GP", (g.t, g.ww))
        env.set_scoped("sws", ",W)")
        env.set_scoped("sws_GP", (g.w,))
        env.set_scoped("sow", ",SOW")
        env.set_scoped("sow_GP", (g.Sow,))
        env.set_scoped("swt", ",SW_T(T,SOW)")
        env.set_scoped("swt_GP", (g.SwT[g.t, g.Sow],))
        env.set_scoped("vart", "SUM(SW_TSW(SOW,T,W),VAS")
        env.set_scoped("vart_GP", ("VAS", g.SwTsw[g.Sow, g.t, g.w]))
        env.set_scoped("varv", "SUM(SW_TSW(SOW,V,W),VAS")
        env.set_scoped("varv_GP", ("VAS", g.SwTsw[g.Sow, g.v, g.w]))
        env.set_scoped("varm", "SUM(SW_TSW(SOW,MODLYEAR,W),VAS")
        env.set_scoped("varm_GP", ("VAS", g.SwTsw[g.Sow, g.Modlyear, g.w]))
    else:
        raise ValueError(f"Unknown value in sw_tags: {env.sw_tags}")


def apply_sw_notags(env: CompileEnvironment) -> None:
    """Applies a list of compile time variable changes"""
    if (
        env.sw_notags
        == "SET EQ 'EQ' SET VAR 'VAR' SET SWS '' SET SOW '' SET SWT '' SET SWD '' SET SWTD '' SET SWSW '' SET VART 'VAR' SET VARV 'VAR' SET VARM 'VAR' SET VARTT VAR"
    ):
        env.set_scoped("eq", "EQ")
        env.set_scoped("var", "VAR")
        env.set_scoped("sws", "")
        env.set_scoped("sws_GP", ())
        env.set_scoped("sow", "")
        env.set_scoped("sow_GP", ())
        env.set_scoped("swt", "")
        env.set_scoped("swt_GP", ())
        env.set_scoped("swd", "")
        env.set_scoped("swd_GP", ())
        env.set_scoped("swtd", "")
        env.set_scoped("swtd_GP", ())
        env.set_scoped("swsw", "")
        env.set_scoped("swsw_GP", ())
        env.set_scoped("vart", "VAR")
        env.set_scoped("vart_GP", ("VAR", None))
        env.set_scoped("varv", "VAR")
        env.set_scoped("varv_GP", ("VAR", None))
        env.set_scoped("varm", "VAR")
        env.set_scoped("varm_GP", ("VAR", None))
        env.set_scoped("vartt", "VAR")
        env.set_scoped("vartt_GP", ("VAR", None))
    else:
        raise ValueError(f"Unknown value in sw_notags: {env.sw_notags}")


def apply_witspine(env: CompileEnvironment) -> None:
    # rf"SET EQS '{self.env.eq}' SET EQ 'Q'")
    env.set_scoped("eqs", env.eq)
    env.set_scoped("eq", "Q")


def apply_ewispine(env: CompileEnvironment) -> None:
    # $SETGLOBAL EWISPINE SET EQ %EQ% of recurrin.stc: %EQ% there is resolved
    # at $SETGLOBAL-definition time (while %EQ%=='Q', from apply_witspine), so
    # invoking %EWISPINE% later restores EQ to its pre-witspine value, i.e. EQS.
    env.set_scoped("eq", env.eqs)


def apply_v_scope(env: CompileEnvironment, scope: str, value: str) -> None:
    """sol_flo.red:11: SET%4 V VAR"""
    scope_upper = scope.upper()
    if scope_upper == "LOCAL":
        env.set_local("v", value)
    elif scope_upper == "GLOBAL":
        env.set_global("v", value)
    else:
        env.set_scoped("v", value)


def apply_sw_stvars(
    env: CompileEnvironment, g: TimesModelClass, witspine: bool = False
) -> None:
    if witspine:
        apply_witspine(env=env)

    if (
        env.sw_stvars
        == "SET VARTT 'SUM(SW_TSW(SOW,TT,W),VAS' SET SWSW SW_TSW(SOW,T,WW),"
    ):
        env.set_scoped("vartt", "SUM(SW_TSW(SOW,TT,W),VAS")
        env.set_scoped("vartt_GP", ("VAS", g.SwTsw[g.Sow, g.tt, g.w]))
        env.set_scoped("swsw", "SW_TSW(SOW,T,WW),")
        env.set_scoped("swsw_GP", (g.SwTsw[g.Sow, g.t, g.ww],))
    elif (
        env.sw_stvars
        == "SET VAR 'Z' SET VART 'SUM(SW_TSW(SOW,T,W),Z' SET VARM 'SUM(SW_TSW(SOW,MODLYEAR,W),Z' SET VARV 'SUM(SW_TSW(SOW,V,W),Z'"
    ):
        env.set_scoped("var", "Z")
        env.set_scoped("vart", "SUM(SW_TSW(SOW,T,W),Z")
        env.set_scoped("vart_GP", ("Z", g.SwTsw[g.Sow, g.t, g.w]))
        env.set_scoped("varm", "SUM(SW_TSW(SOW,MODLYEAR,W),Z")
        env.set_scoped("varm_GP", ("Z", g.SwTsw[g.Sow, g.Modlyear, g.w]))
        env.set_scoped("varv", "SUM(SW_TSW(SOW,V,W),Z")
        env.set_scoped("varv_GP", ("Z", g.SwTsw[g.Sow, g.v, g.w]))
    elif (
        env.sw_stvars
        == "SET VAR 'Z' SET VART 'SUM(SW_TSW(SOW,T,W),Z' SET VARM 'SUM(SW_TSW(SOW,MODLYEAR,W),Z' SET VARV 'SUM(SW_TSW(SOW,V,W),Z' SET VARTT 'SUM(SW_TSW(W,TT,W),SW_TPROB(TT,W)*Z' SET SWSW SW_TSW(SOW(WW),T,WW),SW_TPROB(T,WW)*"
    ):
        env.set_scoped("var", "Z")
        env.set_scoped("vart", "SUM(SW_TSW(SOW,T,W),Z")
        env.set_scoped("vart_GP", ("Z", g.SwTsw[g.Sow, g.t, g.w]))
        env.set_scoped("varm", "SUM(SW_TSW(SOW,MODLYEAR,W),Z")
        env.set_scoped("varm_GP", ("Z", g.SwTsw[g.Sow, g.Modlyear, g.w]))
        env.set_scoped("varv", "SUM(SW_TSW(SOW,V,W),Z")
        env.set_scoped("varv_GP", ("Z", g.SwTsw[g.Sow, g.v, g.w]))
        env.set_scoped("vartt", "SUM(SW_TSW(W,TT,W),SW_TPROB(TT,W)*Z")
        env.set_scoped(
            "vartt_GP",
            ("Z", (g.SwTsw[g.w, g.tt, g.w], g.sw_tprob[g.tt, g.w])),
        )
        env.set_scoped("swsw", "SW_TSW(SOW(WW),T,WW),SW_TPROB(T,WW)*")
        env.set_scoped(
            "swsw_GP", (g.SwTsw[g.Sow[g.ww], g.t, g.ww], g.sw_tprob[g.t, g.ww])
        )
    else:
        raise ValueError(f"Unknown value in sw_stvars: {env.sw_stvars}")


def generate_equation(lhs: Any, type: EquationSenseTypes, rhs: Any) -> Any:
    match type:
        case "E" | "N":
            return lhs == rhs
        case "L":
            return lhs <= rhs
        case "G":
            return lhs >= rhs
        case _:
            raise ValueError(
                f"CRITICAL: Unrecognized compilation operator type flag: '{type}'"
            )


def wrap_in_sum[T: TargetType](target: T, domain: DomainType) -> T | Sum:
    """
    Wraps a target expression or variable in a Sum based on the provided domain/condition.
    Returns the unmodified target if the domain is None or blank ().
    """
    match domain:
        # TODO: consider moving the ~44 callers passing None to the blank () and dropping None here
        case None | ():
            return target
        case (condition, imp_param) if imp_param is not None:
            return Sum(condition, imp_param * target)
        case (condition,) if isinstance(condition, SET_OR_ALIAS | Condition):
            return Sum(condition, target)
        case condition if isinstance(condition, SET_OR_ALIAS | Condition):
            return Sum(condition, target)
        case _:
            raise TypeError(
                f"Unexpected argument type: {type(domain).__name__} for {domain}"
            )


def model_status_symbol(model: Model) -> Parameter:
    """
    Returns a symbolic handle on %MODEL_NAME%.MODELSTAT that tracks the live
    value at GAMS execution time, including for solves queued inside a
    GAMSPy Loop/For (where model.status in Python is still the pre-solve
    value). Must be called outside any Loop, since it emits a declaration.

    Stopgap: relies on GAMSPy internals (MODEL_ATTRIBUTE_MAP and
    Model._attr_symbol_names). GAMSPy declares one autogenerated scalar per
    model attribute on Model construction and assigns it after every solve;
    this re-declares that scalar as a Parameter we can reference. Replace once
    GAMSPy exposes model attributes as symbols publicly.

    GAMSPy only assigns that scalar after its own model.solve(); a raw-GAMS
    ``SOLVE %MODEL_NAME% ...`` emitted via add_gams_code() leaves it stale.
    Any such raw solve must be followed by
    ``{tc.model_status_GP.name} = %MODEL_NAME%.MODELSTAT;`` in the same raw
    block. A native re-solve of the same Model (e.g. rpt_ext_mlf.py's Negishi
    loop on tc.model_GP) keeps it current on its own.
    """
    attr_symbols = dict(zip(MODEL_ATTRIBUTE_MAP, model._attr_symbol_names, strict=True))
    return Parameter(model.container, name=attr_symbols["modelStat"])


def scalar_value(param: Parameter) -> float:
    """Read a GAMS scalar the way GAMS does.

    ``Parameter.toValue()`` raises ``ValidationError`` while the scalar has never
    been assigned; GAMS reads that state as ``0``.
    """
    if param.records is None:
        return 0.0
    return float(param.toValue())


# The name predates this shared helper (it was rptmisc_rpt.py's own counter);
# kept so the gdxdiff SkipID in tests/test_symbols.py still matches.
_ONCE_COUNTER_NAME = "RPTMISC_ONCE"


def once_counter(tc: TimesModelClass) -> Parameter:
    """A dedicated scalar counter used only to give a one-pass ``For()`` loop
    something to iterate over -- not a TIMES model parameter, not referenced
    anywhere else. Used by :func:`gams_if` to host a ``gp.If`` at top level.

    A numeric ``Parameter`` never adds an element to the shared GAMS universe
    (``*``) the way a driver ``Set`` with a literal record would -- that
    leaked into every other universal-alias symbol (``ITEM``, ``U2``, ``U3``,
    ``U4``, ...), since they're all aliases of the same universe. Created
    lazily so repeated callers share the same symbol instead of colliding on
    the name. Must be called outside any Loop, since it emits a declaration.
    """
    if tc.declared(_ONCE_COUNTER_NAME):
        once = tc.container.getParameter(_ONCE_COUNTER_NAME)
    else:
        once = Parameter(
            tc.container,
            name=_ONCE_COUNTER_NAME,
            description="Singleton driver counter; forces exactly one For pass.",
        )
    return once


@contextmanager
def gams_if(tc: TimesModelClass, condition: ConditionType) -> Generator[None]:
    """Translate a GAMS runtime ``IF(condition, ...)``.

    ``gp.If`` is only allowed inside a ``gp.Loop``/``gp.For``, and
    ``x.toValue()`` is not allowed inside one. A ``*_GP`` function that may be
    called both at top level and from within a GAMS loop (e.g. cost_ann.rpt
    inside the Negishi/SOW loops) therefore uses ``with gams_if(tc, cond):``:
    inside a loop it is a plain ``gp.If``; at top level the ``gp.If`` is
    wrapped in a one-pass ``For`` over :func:`once_counter`.

    A following ``gp.Else``/``gp.ElseIf`` only works when already inside a
    loop (e.g. nested in another ``gams_if``); at top level the one-pass
    ``For`` is closed before it.

    Stopgap: relies on GAMSPy internals (``Container._in_loop``). Replace with
    ``gp.If`` once GAMSPy allows it at top level.
    """
    if tc.container._in_loop:
        with If(condition):
            yield
    else:
        with For(once_counter(tc), 1, 1), If(condition):
            yield


def gams_display(tc: TimesModelClass, *symbols: Parameter) -> None:
    """Translate a GAMS ``DISPLAY``.

    Prints each symbol's records at top level. A *_GP function may also be
    called from within a GAMS loop (e.g. rpt_obj.rpt inside the Negishi loop),
    where reading records is not allowed and a per-iteration display has no
    GAMSPy equivalent, so it is skipped there.

    Stopgap: relies on GAMSPy internals (``Container._in_loop``), like gams_if.
    """
    if tc.container._in_loop:
        return
    for symbol in symbols:
        print(symbol.records)


def extract_var_domain(var: str | tuple[str, Any]) -> tuple[str, ImplicitSet | None]:
    if isinstance(var, tuple) and len(var) > 1:
        var_id, var_set = var
    else:
        var_id = var
        var_set = None
    return var_id, var_set


def str_repr_for_gms(arg2: tuple[Set | Alias | str, ...] | tuple[()]) -> str:
    """GAMS text of the %2 index prefix, e.g. ('1',) -> "'1'," and (SOW,) -> "SOW,".
    NOTE: Use of this should be removed eventually."""
    return "".join(f"'{a}'," if isinstance(a, str) else f"{a.name}," for a in arg2)


def set_tpulse(varcost: str, obj: str) -> str:
    if varcost.upper() == "LIN":
        return "Y_EOH$OBJ_LINT(R,T,Y_EOH,CUR),OBJ_LINT(R,T,Y_EOH,CUR)"
    if obj.upper() == "LIN":
        return "TPULSEYR(T,Y_EOH),TPULSE(T,Y_EOH)*OBJ_DISC(R,Y_EOH,CUR)"
    if obj.upper() == "ALT":
        return "PERIODYR(T,Y_EOH),OBJ_ALTV(R,T)*OBJ_DISC(R,Y_EOH,CUR)"
    return "PERIODYR(T,Y_EOH),OBJ_DISC(R,Y_EOH,CUR)"


def set_tpulse_GP(g: TimesModelClass, varcost: str, obj: str) -> TpulseType:
    """GAMSPy counterpart of set_tpulse(): a <sum domain, multiplier> pair."""
    r, t, cur = g.r, g.t, g.cur

    if varcost.upper() == "LIN":
        return (
            g.YEoh.where[g.obj_lint[r, t, g.YEoh, cur]],
            g.obj_lint[r, t, g.YEoh, cur],
        )
    if obj.upper() == "LIN":
        return (
            g.Tpulseyr[t, g.YEoh],
            g.tpulse[t, g.YEoh] * g.obj_disc[r, g.YEoh, cur],
        )
    if obj.upper() == "ALT":
        return (
            g.Periodyr[t, g.YEoh],
            g.obj_altv[r, t] * g.obj_disc[r, g.YEoh, cur],
        )
    return (g.Periodyr[t, g.YEoh], g.obj_disc[r, g.YEoh, cur])
