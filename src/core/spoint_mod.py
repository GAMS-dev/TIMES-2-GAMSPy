# spoint_mod.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * SPOINT.mod is the code for handling solution point saving/loading
# *   %1 - 1 or 0 (1: before solve, 0: renaming after solve)
# * Note: Using Posix utility mv for renaming for portability
# *=============================================================================*

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from gamspy import Domain, Loop, Number, Ord, Set, Smax, SpecialValues, Sum, sparse
from gamspy.math import Max, project

from core.base_class import GamsClass
from core.clearsol_stc import ClearsolStc
from core.eqobsalv_mod import EqobsalvMod, EqobsalvModConfig
from core.pp_clean_mod import PpCleanMod

if TYPE_CHECKING:
    from gamspy import Alias
    from gamspy._symbols.implicits import ImplicitSet

    from core.utils import SowGPType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class SpointMod(GamsClass):
    """Translation unit for spoint.mod."""

    module_name: str = "spoint_mod"
    gams_source: str = "spoint.mod"

    def __init__(self, tc: TimesModelClass, env: CompileEnvironment, arg1: bool):
        self.env = env.fork()
        self.tc = tc
        self.arg1 = arg1
        self._sub_modules = {}
        self.compile()

    def compile(self) -> None:
        path = self.env.gdxpath
        pnt1 = "_p"
        pnt2 = ""
        if self.env.is_set("fixboh"):
            pnt1 = ""
            pnt2 = "_p"

        if self.env.is_set("spoint"):
            if self.env.spoint.upper() == "YES":
                self.env.set_scoped("spoint", "1")

            self.tc.enqueue(
                self.exec1,
                arg1=self.arg1,
                spoint=self.env.spoint,
                model_name=self.env.model_name,
                path=path,
                run_name=self.env.run_name,
                gdxcompress=self.env.gdxcompress == "1",
            )

        if not self.arg1:
            return

        if self.env.stages == "YES":
            self.include(ClearsolStc(self.tc, self.env, arg1="ALL"))

        if self.env.rpoint != "NO":
            if self.env.rpoint.upper() != "YES":
                self.env.set_scoped("lpoint", self.env.rpoint)

            g = self.tc
            g.eq_ire.setRecords(None)
            g.eqe_cpt.setRecords(None)
            g.eq_peak.setRecords(None)
            g.eqe_ucrtp.setRecords(None)
            g.eqe_combal.setRecords(None)
            g.eqg_combal.setRecords(None)
            g.eqe_comprd.setRecords(None)
            g.VAR_UPS.setRecords(None)
            g.VAR_UPT.setRecords(None)
            g.VAR_UDP.setRecords(None)
            g.eqe_uc.setRecords(None)
            g.eqe_ucr.setRecords(None)
            g.eqe_uct.setRecords(None)
            g.eqe_ucrt.setRecords(None)
            g.eqe_ucts.setRecords(None)
            g.eqe_ucrts.setRecords(None)
            g.eqe_ucrs.setRecords(None)
            g.eqe_ucsu.setRecords(None)
            g.eqe_ucsus.setRecords(None)
            g.eqe_ucrsu.setRecords(None)
            g.eqe_ucrsus.setRecords(None)

            if self.env.var_uc != "YES":
                g.eqg_uc.setRecords(None)
                g.eqg_ucr.setRecords(None)
                g.eqg_uct.setRecords(None)
                g.eqg_ucrt.setRecords(None)
                g.eqg_ucts.setRecords(None)
                g.eqg_ucrts.setRecords(None)
                g.eqg_ucrs.setRecords(None)
                g.eqg_ucsu.setRecords(None)
                g.eqg_ucsus.setRecords(None)
                g.eqg_ucrsu.setRecords(None)
                g.eqg_ucrsus.setRecords(None)
                g.eql_uc.setRecords(None)
                g.eql_ucr.setRecords(None)
                g.eql_uct.setRecords(None)
                g.eql_ucrt.setRecords(None)
                g.eql_ucts.setRecords(None)
                g.eql_ucrts.setRecords(None)
                g.eql_ucrs.setRecords(None)
                g.eql_ucsu.setRecords(None)
                g.eql_ucsus.setRecords(None)
                g.eql_ucrsu.setRecords(None)
                g.eql_ucrsus.setRecords(None)

            self.tc.enqueue(
                self.exec2,
                eq_clitot_defined=self.tc.defined("EQ_CLITOT"),
                timesed_yes=(self.env.timesed == "YES"),
            )

            if self.env.merge.upper() == "YES":
                raise FileNotFoundError("clears.mrg does not exist in TIMES source.")
                # self.include(ClearsMrg(self.tc, self.env))

            if self.env.is_set("timestep"):
                self.include(
                    EqobsalvMod(
                        self.tc,
                        self.env,
                        config=EqobsalvModConfig(arg1="STP", arg2="EXIT"),
                    )
                )

            self.include(PpCleanMod(self.tc, self.env))

        load = 0
        if self.env.is_set("lpoint"):
            if Path(f"{path}{self.env.lpoint}{pnt1}.gdx").exists():
                load = 2

            if load == 2:
                self.tc.enqueue(
                    self.exec3,
                    file=f"{path}{self.env.lpoint}{pnt1}.gdx",
                )
                self._label_finish(load)
                return

            if Path(f"{path}{self.env.lpoint}{pnt2}.gdx").exists():
                load = 2
            if load == 2:
                self.tc.enqueue(
                    self.exec3,
                    file=f"{path}{self.env.lpoint}{pnt2}.gdx",
                )
                self._label_finish(load)
                return

            if self.env.is_set("fixboh"):
                raise ValueError(f"Could not load gdx file {self.env.lpoint}")

        if (
            not self.env.is_set("spoint")
        ) or self.env.lpoint.upper() == self.env.run_name.upper():
            self._label_finish(load)
            return

        if self.env.spoint == "2" or self.env.spoint == "3":
            load = 1
        if load == 0:
            self._label_finish(load)
            return

        if Path(f"{path}{self.env.run_name}_P.gdx").exists():
            load = 2

        if load == 2:
            self.tc.enqueue(self.exec3, file=f"{path}{self.env.run_name}_p.gdx")
            self._label_finish(load)
            return

        if Path(f"{path}{self.env.run_name}.gdx").exists():
            load = 2
        if load == 2:
            self.tc.enqueue(self.exec3, file=f"{path}{self.env.run_name}.gdx")
        self._label_finish(load)

    def exec1(
        self: SpointMod,
        arg1: bool,
        spoint: str,
        model_name: str,
        path: str,
        run_name: str,
        gdxcompress: bool,
    ) -> None:
        g = self.tc

        # IF(J('%SPOINT%'), Z = SUM(SAMEAS('%SPOINT%',J),ORD(J)); IF(MOD(Z,2), ...
        # save only for an odd numeric SPOINT; a non-numeric one (MLF's "") is no J label
        if not spoint.isdecimal() or int(spoint) % 2 == 0:
            return

        g.solve_options.savepoint = 1
        # * Reset GDX file to ensure it will always be written if SAVEPOINT=1
        if arg1:
            g.container.write(
                write_to=f"{model_name}_p.gdx",
                symbol_names=[g.imp.name],
                compress=gdxcompress,
            )
            return

        source = Path(f"{model_name}_p.gdx")
        target = Path(f"{path}{run_name}_p.gdx")
        if not source.exists():
            logger.debug("No %s to move to %s", source, target)
            return
        # mv -u: only move a newer source; compare in ns
        if target.exists() and target.stat().st_mtime_ns >= source.stat().st_mtime_ns:
            return
        try:
            shutil.move(source, target)
        except OSError:
            logger.warning("Could not move %s to %s", source, target)

    def exec2(self: SpointMod, eq_clitot_defined: bool, timesed_yes: bool) -> None:
        g = self.tc

        if eq_clitot_defined:
            g.eq_clitot.setRecords(None)
            g.eq_climax.setRecords(None)
            g.VAR_CLIBOX.l[g.CmVar, g.CmBox, g.ll].where[False] = 0.0

        g.VAR_BLND.l[g.r, g.t, g.Ble, g.Opr].where[False] = 0.0
        if timesed_yes:
            g.VAR_OBJELS.l[g.r, g.bd, g.cur].where[False] = 0.0

    def exec3(self: SpointMod, file: str) -> None:
        self.tc.add_gams_code(
            module=self,
            phase="run",
            code=rf"execute_loadpoint '{file}';",
        )

    def exec_finish1(self: SpointMod) -> None:
        g = self.tc

        g.reg_bdncap[g.r, g.Bdneq].where[g.reg_bdncap[g.r, "FX"]] = Max(
            g.reg_bdncap[g.r, g.Bdneq], g.reg_bdncap[g.r, "FX"]
        ).where[Sum(g.bd, g.reg_bdncap[g.r, g.bd].where[g.bdsig[g.bd]])]
        g.reg_bdncap[g.r, "FX"].where[
            Sum(g.Bdneq.where[g.reg_bdncap[g.r, g.Bdneq]], 1.0)
        ] = 0.0
        with Loop(Domain(g.r, g.bd).where[g.reg_bdncap[g.r, g.bd]]):
            g.z[...] = g.reg_bdncap[g.r, g.bd]
            g.RtNo[g.r, g.t].where[(g.m[g.t] <= g.z)] = True
        # * Determine which milestones available
        g.Rtcs[g.Rtc, g.s.lag(Ord(g.s), "circular")] = sparse(
            g.eqg_combal.m[g.Rtc, g.s]
        )
        g.Rtcs[g.Rtc, g.s.lag(Ord(g.s), "circular")] = sparse(
            g.eqe_combal.m[g.Rtc, g.s]
        )
        project(source=g.Rtcs, target=g.Fil)
        g.pastsum[g.Rtp[g.RtNo[g.r, g.t[g.Fil]], g.p]].where[g.PrcCap[g.r, g.p]] = (
            SpecialValues.EPS
        )
        g.pastsum[g.Rtp[g.RtNo, g.p]] = sparse(g.VAR_NCAP.l[g.Rtp])
        g.RtpsBd[g.Rtp[g.RtNo[g.r, g.t], g.p], g.Annual, g.bd].where[
            ((g.m[g.t] <= g.reg_bdncap[g.r, g.bd]).where[g.pastsum[g.Rtp]])
        ] = True
        g.RtpsBd[g.Rtp[g.RtNo[g.r, g.t], g.p], g.Annual[g.s], g.Bdneq].where[
            (g.RtpsBd[g.Rtp, g.s, "LO"].where[g.RtpsBd[g.Rtp, g.s, "UP"]])
        ] = g.bdsig[g.Bdneq] - g.ncap_bnd[g.r, "0", g.p, "N"]
        g.ncap_bnd[g.Rtp[g.RtNo[g.r, g.t], g.p], g.bd].where[
            g.RtpsBd[g.Rtp, "ANNUAL", g.bd]
        ] = Max(
            SpecialValues.EPS,
            g.pastsum[g.Rtp],
            g.ncap_bnd[g.Rtp, g.bd].where[g.Bdlox[g.bd]],
        )
        g.ncap_bnd[g.Rtp[g.RtNo, g.p], "UP"].where[
            (g.ncap_bnd[g.Rtp, "LO"].where[g.ncap_bnd[g.Rtp, "UP"]])
        ] = Smax(g.Bdneq, g.ncap_bnd[g.Rtp, g.Bdneq])

    def exec_finish2(
        self: SpointMod,
        var: str,
        sow: SowGPType,
        swt: tuple[Set | Alias | ImplicitSet, ...] | tuple[()],
    ) -> None:
        g = self.tc
        swt_cond: Set | Alias | ImplicitSet | Number = swt[0] if swt else Number(1)

        VAR_NCAP = g.get_variable(name=f"{var}_NCAP")
        VAR_NCAP.lo[g.Rtp[g.RtNo[g.r, g.t], g.p], *sow].where[swt_cond] = sparse(
            g.ncap_bnd[g.Rtp, "LO"]
        )
        VAR_NCAP.up[g.Rtp[g.RtNo[g.r, g.t], g.p], *sow].where[swt_cond] = sparse(
            g.ncap_bnd[g.Rtp, "UP"]
        )
        VAR_NCAP.fx[g.Rtp[g.RtNo[g.r, g.t], g.p], *sow].where[swt_cond] = sparse(
            g.ncap_bnd[g.Rtp, "FX"]
        )
        g.VAR_NCAP.l[g.Rtp[g.RtNo, g.p]] = sparse(g.pastsum[g.Rtp])

        g.pastsum.setRecords(None)
        g.Rtcs.setRecords(None)
        g.Fil.setRecords(None)
        g.RtpsBd.setRecords(None)
        g.RtNo.setRecords(None)

    def _label_finish(self, load: int) -> None:
        g = self.tc

        if not self.tc.defined("REG_BDNCAP"):
            load = 0
        if load != 2:
            g.reg_bdncap.setRecords(None)
            return

        # * Fix new capacities to previous solution if requested
        g.RtNo = Set(g.container, name="RT_NO", domain=[g.r, g.t])
        g.Rtcs = Set(g.container, name="RTCS", domain=[g.r, g.allyear, g.c, g.s])

        self.tc.enqueue(self.exec_finish1)
        if self.env.stages == "YES":
            self.env.set_local("swt_GP", (g.SwT[g.t, *self.env.sow_GP],))

        self.tc.enqueue(
            self.exec_finish2,
            var=self.env.var,
            sow=self.env.sow_GP,
            swt=self.env.swt_GP,
        )
