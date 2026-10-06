# readbprice_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * Importing sol_bprice and assigning it to parameter COM_BPRICE
# *=============================================================================*

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from gamspy import Domain, Loop, Number, Ord, Parameter, Product, SpecialValues, sparse
from gamspy.math import project

from core.base_class import GamsClass

if TYPE_CHECKING:
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class ReadbpriceMod(GamsClass):
    """Translation unit for readbprice.mod."""

    module_name: str = "readbprice_mod"
    gams_source: str = "readbprice.mod"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.compile()

    def compile(self) -> None:
        g = self.tc

        if not g.defined("SOL_BPRICE"):
            g.sol_bprice = Parameter(
                g.container, name="SOL_BPRICE", domain=[g.r, g.year, g.c, g.ts, g.cur]
            )

        # $KILL DAM_TVOC
        self.tc.kill(g.dam_tvoc)

        self.env.set_scoped("tmp", "com_bprice")

        if self.env.timesed.upper() != "YES":
            self.env.set_local("tmp", f"{self.env.gdxpath}{self.env.timesed}")

            current_tmp = self.env.tmp
            if Path(f"{current_tmp}_DP.gdx").exists():
                self.env.set_local("tmp", f"{current_tmp}_DP")

            current_tmp = self.env.tmp
            if not Path(f"{current_tmp}.gdx").exists():
                self.env.drop_local("tmp")

        # Mirrors GAMS's `$IF NOT ERRORFREE $GOTO FINISH` right after `$GDXIN %TMP%`:
        # a missing bprice save file is tolerated (e.g. a cold-start run with no
        # prior elastic-demand solve), so we skip the load instead of letting
        # loadRecordsFromGdx raise on the missing file. In addition to the
        # cwd-relative path GAMS itself would check, we also check the instance's
        # data directory, since fixture copies of com_bprice.gdx are distributed
        # there (Nextcloud) rather than left lying around in the working directory.
        cwd_gdx = Path(f"{self.env.tmp}.gdx")
        data_dir_gdx = Path(self.tc.config.data_dir, f"{self.env.tmp}.gdx")
        if cwd_gdx.exists():
            gdxin_path = cwd_gdx
        elif data_dir_gdx.exists():
            gdxin_path = data_dir_gdx
        else:
            logger.warning(
                "%s.gdx not found (checked %s and %s); skipping SOL_BPRICE load, "
                "same as vanilla GAMS's $IF NOT ERRORFREE $GOTO FINISH fallback.",
                self.env.tmp,
                cwd_gdx,
                data_dir_gdx,
            )
            return

        # $GDXIN %TMP% / $LOAD ... / $GDXIN
        load_symbols = ["SOL_BPRICE"]
        # $IF NOT ERRORFREE $GOTO FINISH omitted: only reachable with a non-TIMES GDX
        # lacking/mis-shaping sol_bprice; loadRecordsFromGdx raises instead.

        # $IFI %MACRO%==MLF $SET MX SET MACRO 'Yes'
        # mx_GP carries the deferred switch reassignment as flat (name, value) pairs,
        # e.g. ("macro", "Yes", "timesed", "YES"), replayed by maindrv_mod.py.
        mx_gp_pairs: tuple[str, ...] = ()
        if self.env.macro.upper() == "MLF":
            self.env.set_scoped("mx", "SET MACRO 'Yes'")
            mx_gp_pairs = ("macro", "Yes")

        self.env.set_global("mx", f"{self.env.mx} SET TIMESED 'YES'")
        self.env.set_global("mx_GP", (*mx_gp_pairs, "timesed", "YES"))

        if self.tc.defined("DAM_ELAST"):
            load_symbols += ["DAM_COEF", "DAM_TVOC"]
        if self.env.macro.upper() == "MLF":
            load_symbols.append("SOL_ACFR")
        self.tc.container.loadRecordsFromGdx(gdxin_path, load_symbols)

        self.tc.enqueue(self.exec1)

        # $IF NOT DEFINED DAM_ELAST $GOTO FINISH
        if self.tc.defined("DAM_ELAST"):
            self.tc.enqueue(self.exec2)

            # $IF DEFINED DAM_COST ...
            if self.tc.defined("DAM_COST"):
                self.tc.enqueue(self.exec3)

            self.tc.enqueue(self.exec4)

        # TODO: $clearerror, see https://git.gams.com/consulting/times-2-gamspy/-/issues/253#note_303881
        if self.env.macro.upper() != "MLF":
            pass

    def exec1(self: ReadbpriceMod) -> None:
        g = self.tc
        project(source=g.com_proj, target=g.Dem)
        g.Dem[g.r, g.c].where[g.ComTmap[g.r, "DEM", g.c]] = True
        # * Fill in missing tail milestoneyrs to reduce abruption
        project(source=g.sol_bprice, target=g.Forward)
        g.Fil[g.t] = Product(g.Forward[g.tt], Ord(g.tt) < Ord(g.t))
        with Loop(g.Fil[g.tt[g.t + 1]]):
            g.com_bprice[g.r, g.tt, g.c, g.s, g.cur] = sparse(
                g.sol_bprice[g.r, g.t, g.c, g.s, g.cur]
            )
        g.com_bprice[g.r, g.t, g.c, g.s, g.cur].where[g.Dem[g.r, g.c]] = sparse(
            g.sol_bprice[g.r, g.t, g.c, g.s, g.cur]
        )
        g.Dem.setRecords(None)

    def exec2(self: ReadbpriceMod) -> None:
        g = self.tc
        # * Apply elastic supply curves if requested
        with Loop(Domain(g.r, g.t, g.c).where[g.dam_tvoc[g.r, g.t, g.c, "N"]]):
            g.Trackc[g.r, g.c] = True
        g.Trackc[g.r, g.c].where[g.dam_bqty[g.r, g.c]] = False
        g.Trackc[g.r, g.c].where[(~(g.dam_elast[g.r, g.c, "N"]))] = False

    def exec3(self: ReadbpriceMod) -> None:
        g = self.tc
        with Loop(Domain(g.r, g.t, g.c, g.cur).where[g.dam_cost[g.r, g.t, g.c, g.cur]]):
            g.Trackc[g.r, g.c] = False

    def exec4(self: ReadbpriceMod) -> None:
        g = self.tc
        g.dam_cost[g.r, g.t, g.c, g.cur].where[g.Trackc[g.r, g.c]] = (
            Number(1.0).where[(g.dam_tvoc[g.r, g.t, g.c, "N"] > 0.0)]
            + SpecialValues.EPS
        )
        g.dam_tqty[g.r, g.t, g.c].where[g.Trackc[g.r, g.c]] = sparse(
            g.dam_tvoc[g.r, g.t, g.c, "N"]
        )
        g.dam_tvoc.setRecords(None)
        g.Trackc.setRecords(None)
