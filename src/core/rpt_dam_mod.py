# rpt_dam_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *------------------------------------------------------------------------------
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import Loop, Sum
from gamspy.math import Min

from core.utils import SowGPType, apply_sw_notags, extract_var_domain, wrap_in_sum

if TYPE_CHECKING:
    from gamspy._symbols.implicits import ImplicitParameter

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


def rpt_dam_mod_GP(
    tc: TimesModelClass,
    env: CompileEnvironment,
    *,
    solveda: str,
) -> None:
    """Translation unit for rpt_dam.mod.

    ``var``/``vart``/``cli``/``sws``/``sow``/``scum`` are read from ``env``
    (already scoped by the caller, mirroring how rpt_dam.mod relies on
    %VAR%/%VART%/... already being set by whichever tag state its own
    $BATINCLUDE was nested under) rather than being passed explicitly.
    ``solveda`` alone stays an explicit argument since callers may need to
    pass a snapshot taken before their own SOLVEDA override (see
    rptmain_mod.py's ``rpt_dam_solveda``).
    """
    g = tc
    env = env.fork()
    r, t, c, s, w, cur = g.r, g.t, g.c, g.s, g.w, g.cur

    stages_yes = env.stages.upper() == "YES"

    swp = ""
    sw1: SowGPType = ()
    if solveda == "1":
        swp = "S"
        sw1 = ("1",)
    if stages_yes:
        swp = "S"
        sw1 = (g.Sow,)

    cst_dam = g.get_parameter(f"{swp}CST_DAM")
    dam_obj = g.get_parameter(f"{swp}DAM_OBJ")

    var_obj = g.get_variable(f"{env.var}_OBJ")
    var_obj.m[r, "OBJDAM", cur, *env.sow_GP].where[g.Rdcur[r, cur]] = 0

    # Always report the accurate non-linear costs
    g.Rxx.setRecords(None)
    with Loop(g.Rdcur[r, cur]):
        g.Rxx[g.Rtc].where[g.dam_cost[g.Rtc, cur]] = True

    # If using climate module, enable damages for total emissions/concentration
    if env.cli == "YES":
        vart_id, vart_set = extract_var_domain(env.vart_GP)
        var_clitot = g.get_variable(f"{vart_id}_CLITOT")
        var_clibox = g.get_variable(f"{env.var}_CLIBOX")
        clitot_term = wrap_in_sum(
            target=var_clitot.l[g.CmVar, t, *env.sws_GP],
            domain=vart_set,
        ).where[g.CmKind[g.CmVar]]
        clibox_term = var_clibox.l[g.CmVar, "ATM", t, *env.sow_GP].where[
            ~g.CmKind[g.CmVar]
        ]
        cst_dam[*sw1, r, t, c[g.cg[g.CmVar]]].where[
            (~g.Rc[r, c]).where[g.Rxx[r, t, c]]
        ] = clitot_term + clibox_term

    vart_id, vart_set = extract_var_domain(env.vart_GP)
    var_comnet = g.get_variable(f"{vart_id}_COMNET")
    var_comprd = g.get_variable(f"{vart_id}_COMPRD")

    comnet_term = wrap_in_sum(
        target=var_comnet.l[r, t, c, s, *env.sws_GP],
        domain=vart_set,
    ).where[~g.dam_elast[r, c, "N"]]
    comprd_term = wrap_in_sum(
        target=var_comprd.l[r, t, c, s, *env.sws_GP],
        domain=vart_set,
    ).where[g.dam_elast[r, c, "N"]]
    cst_dam[*sw1, g.Rxx[r, t, c]].where[g.Rc[r, c]] = Sum(
        g.ComTs[r, c, s],
        g.dam_coef[r, t, c, s] * (comnet_term + comprd_term),
    )

    cost_term: Sum | ImplicitParameter
    if stages_yes:
        cost_term = Sum(
            g.sww[g.Sow, w].where[
                g.SwTsw[g.Sow, t, w].where[~g.wwdam[c]]
                + g.sww[w, g.Sow].where[g.wwdam[c]]
            ],
            g.s_dam_cost[r, t, c, cur, "1", w],
        )
    else:
        cost_term = g.dam_cost[r, t, c, cur]

    dam_obj[*sw1, g.Rxx[r, t, c], cur].where[g.Rdcur[r, cur]] = cost_term * (
        g.dam_tvoc[r, t, c, "N"]
        * (
            Min(cst_dam[*sw1, r, t, c], g.dam_size[r, t, c, "N"])
            + g.dam_size[r, t, c, "N"] * g.dam_elast[r, c, "N"]
        )
        + (
            (
                Min(g.dam_tqty[r, t, c], cst_dam[*sw1, r, t, c])
                ** (g.dam_elast[r, c, "LO"] + 1)
                # Subtract full LO costs if DAM_ELAST(N) = -1 (constant term)
                + g.dam_elast[r, c, "N"]
                * (
                    g.dam_tqty[r, t, c] ** (g.dam_elast[r, c, "LO"] + 1)
                    - g.dam_size[r, t, c, "N"] ** (g.dam_elast[r, c, "LO"] + 1)
                )
                - Min(g.dam_size[r, t, c, "N"], cst_dam[*sw1, r, t, c])
                ** (g.dam_elast[r, c, "LO"] + 1)
            )
            / (
                g.dam_tqty[r, t, c] ** g.dam_elast[r, c, "LO"]
                * (g.dam_elast[r, c, "LO"] + 1)
            )
        )
        + (
            (
                cst_dam[*sw1, r, t, c] ** (g.dam_elast[r, c, "UP"] + 1)
                - g.dam_tqty[r, t, c] ** (g.dam_elast[r, c, "UP"] + 1)
            )
            / (
                g.dam_tqty[r, t, c] ** g.dam_elast[r, c, "UP"]
                * (g.dam_elast[r, c, "UP"] + 1)
            )
        ).where[cst_dam[*sw1, r, t, c] > g.dam_tqty[r, t, c]]
        # Shift cost curve by DAM_ELAST(N) if applicable
        + g.dam_elast[r, c, "N"]
        * (cst_dam[*sw1, r, t, c] + g.dam_elast[r, c, "N"] * g.dam_tqty[r, t, c])
    )

    if env.scum == "1":
        apply_sw_notags(env=env)
        sw1 = ("1",)
        g.sdam_obj[*sw1, g.Rxx[r, t, c], cur].where[g.Rdcur[r, cur]] = Sum(
            w, g.sw_prob[w] * g.sdam_obj[w, r, t, c, cur]
        )

    reg_acost = g.get_parameter(f"{swp}REG_ACOST")
    cst_pvc = g.get_parameter(f"{swp}CST_PVC")
    reg_wobj = g.get_parameter(f"{swp}REG_WOBJ")
    var_obj = g.get_variable(f"{env.var}_OBJ")

    cst_dam[*sw1, g.Rxx[r, t, c]] = Sum(g.Rdcur[r, cur], dam_obj[*sw1, r, t, c, cur])
    reg_acost[*sw1, r, t, "DAM"] = Sum(g.Rxx[r, t, c], cst_dam[*sw1, r, t, c])
    cst_pvc[*sw1, "DAM", r, c].where[g.dam_step[r, c, "FX"]] = Sum(
        t, cst_dam[*sw1, r, t, c] * g.coef_pvt[r, t]
    )
    # Complete also reporting of discounted costs
    reg_wobj[*sw1, r, "DAM", cur] = Sum(
        g.Rxx[r, t, c].where[(~g.dam_elast[r, c, "N"]).where[g.dam_step[r, c, "FX"]]],
        g.obj_pvt[r, t, cur] * dam_obj[*sw1, r, t, c, cur],
    )
    reg_wobj[*sw1, r, "DAS", cur] = Sum(
        g.Rxx[r, t, c].where[g.dam_elast[r, c, "N"].where[g.dam_step[r, c, "FX"]]],
        g.obj_pvt[r, t, cur] * dam_obj[*sw1, r, t, c, cur],
    )
    reg_wobj[*sw1, r, "DAM-EXT+", cur] = (
        reg_wobj[*sw1, r, "DAM", cur] + reg_wobj[*sw1, r, "DAS", cur]
    )
    reg_wobj[*sw1, r, "DAM", cur] = (
        reg_wobj[*sw1, r, "DAM", cur]
        / reg_wobj[*sw1, r, "DAM-EXT+", cur]
        * var_obj.l[r, "OBJDAM", cur, *env.sow_GP]
    ).where[reg_wobj[*sw1, r, "DAM-EXT+", cur] > 0]
    reg_wobj[*sw1, r, "DAS", cur] = (
        var_obj.l[r, "OBJDAM", cur, *env.sow_GP] - reg_wobj[*sw1, r, "DAM", cur]
    )
    # Complete also reporting of discounted external damages
    reg_wobj[*sw1, r, "DAM-EXT+", cur] = (
        Sum(g.Rxx[r, t, c], g.obj_pvt[r, t, cur] * dam_obj[*sw1, r, t, c, cur])
        - var_obj.l[r, "OBJDAM", cur, *env.sow_GP]
    )

    # Weighted results
    if f"{env.stages}{env.scum}" == "YES":
        g.reg_wobj[r, g.damobj, cur] = Sum(
            w, g.sw_prob[w] * g.sreg_wobj[w, r, g.damobj, cur]
        )
