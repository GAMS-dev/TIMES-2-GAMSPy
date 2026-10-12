# rpt_ext_msa.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *-----------------------------------------------------------------------------
# * RPT_EXT.msa - Extension for MACRO Stand-Alone link: soft-link driver
# *-----------------------------------------------------------------------------
# * Questions/Comments:
# *
# *-----------------------------------------------------------------------------

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gamspy import Domain, If, Loop, Ord, Set, Smax, SpecialValues, Sum, sparse
from gamspy.math import Max, Min, ceil, power, project

from core.base_class import GamsClass
from core.pp_clean_mod import PpCleanMod
from core.rptlite_rpt import RptliteRpt, RptliteRptConfig
from core.solprep_msa import solprep_msa
from core.solvcoef_msa import SolvcoefMsa
from core.solve_msa import SolveMsa
from core.solve_stp import SolveStp

if TYPE_CHECKING:
    from gamspy import Equation

    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


class RptExtMsa(GamsClass):
    """Translation unit for rpt_ext.msa."""

    # Instance attributes
    module_name: str = "rpt_ext_msa"
    gams_source: str = "rpt_ext.msa"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        model_name: str,
        equations: list[Equation],
        arg1: str = "",
        arg2: str = "",
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.model_name = model_name
        self.equations = equations
        self.tc = tc
        self.compile()

    def compile(self) -> None:
        g = self.tc
        g.macst = Set(g.container, name="MACST", records=["VAR", "IRE", "DAM"])

        rpt_labels = [
            "TM_GDP-REF",
            "TM_GDP-ACT",
            "TM_PRD-Y",
            "TM_CON-C",
            "TM_INV-I",
            "TM_ESCOST",
        ]
        if self.env.msa.upper() == "MSA":
            rpt_labels.append("TM_GDPLOS")
        self.add_records_to_universe_item(records=rpt_labels)

        self.tc.enqueue(self.exec1)

        self.env.set_scoped("solveda", "1")
        self.include(RptliteRpt(self.tc, self.env, config=RptliteRptConfig()))
        self.env.set_scoped("solveda", "0")
        self.tc.enqueue(
            self.exec_solprep_msa,
            arg1="INIT",
            arg2="0",
            msa=self.env.msa,
            v=self.env.v,
            pgprim=self.env.pgprim,
            sow=self.env.sow,
            stages=self.env.stages,
            etl=self.env.etl,
            invlif=self.env.invlif,
            anncost=self.env.anncost,
            sysprefix=self.env.sysprefix,
            tpulse=self.env.tpulse,
            mx=self.env.mx,
            varv=self.env.varv,
            sws=self.env.sws,
            varm=self.env.varm,
            var=self.env.var,
            vart=self.env.vart,
            micro=self.env.micro,
            capjd=self.env.capjd,
            capwd=self.env.capwd,
            timesed=self.env.timesed,
            obj=self.env.obj,
            varcost=self.env.varcost,
            cli=self.env.cli,
            solveda=self.env.solveda,
            scum=self.env.scum,
            sw_notags=self.env.sw_notags,
            objann=self.env.objann,
            dflbl=self.env.dflbl,
            bencost=self.env.bencost,
            discshift=self.env.discshift,
            rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
            vnret_defined=self.tc.defined("VNRET"),
            is_vnret_defined=self.tc.defined("VNRET"),
            is_obj_combal_defined=self.tc.defined("OBJ_COMBAL"),
            is_mi_agc_defined=self.tc.defined("MI_AGC"),
            is_tm_catt_defined=self.tc.defined("TM_CATT"),
            is_dam_cost_defined=self.tc.defined("DAM_COST"),
        )
        if self.env.rpoint != "NO":
            self.tc.enqueue(self.exec_optfile, self.env.model_name)
            self.include(PpCleanMod(self.tc, self.env))
            if self.env.is_set("fixboh"):
                self.include(
                    SolveStp(
                        self.tc,
                        self.env,
                        arg1="mod",
                        model_name=self.model_name,
                        equations=self.equations,
                    )
                )

        self.tc.enqueue(self.exec_process_macro, self.env.msa)
        self.include(SolvcoefMsa(self.tc, self.env))
        self.tc.enqueue(self.exec_complete_beoh_params)
        self.include(SolveMsa(self.tc, self.env))
        self.tc.enqueue(self.exec_reporting, self.env.msa)

    def exec1(self: RptExtMsa) -> None:
        g = self.tc
        r, Mr = g.r, g.Mr
        with Loop(g.t):
            Mr[r].where[g.reg_fixt[r] < g.yearval[g.t]] = True
        Mr[r].where[~Sum(g.allyear.where[g.tm_gr[r, g.allyear]], 1.0)] = False
        g.Mreg[Mr] = True

    def exec_optfile(self: RptExtMsa, model_name: str) -> None:
        self.tc.add_gams_code(
            module=self,
            phase="run",
            code=rf"""
  {model_name}.OPTFILE = 1;
""",
        )

    def exec_process_macro(self: RptExtMsa, msa: str) -> None:
        g = self.tc
        r, t, tt, Mr, tm_defval, tm_annc, tm_gdpgoal = (
            g.r,
            g.t,
            g.tt,
            g.Mr,
            g.tm_defval,
            g.tm_annc,
            g.tm_gdpgoal,
        )
        # * Process macro parameters
        g.tm_depr[r].where[~g.tm_depr[r]] = tm_defval["DEPR"]
        g.tm_esub[r].where[~g.tm_esub[r]] = tm_defval["ESUB"]
        g.tm_kgdp[r].where[~g.tm_kgdp[r]] = tm_defval["KGDP"]
        g.tm_kpvs[r].where[~g.tm_kpvs[r]] = tm_defval["KPVS"]
        g.tm_dmtol[r].where[~g.tm_dmtol[r]] = tm_defval["DMTOL"]
        g.tm_ivetol[r].where[~g.tm_ivetol[r]] = tm_defval["IVETOL"]

        if not g.tm_growv.number_records:
            g.tm_growv[r, t] = sparse(g.tm_gr[r, t])
        if msa.upper() == "CSA":
            g.tm_amp[Mr, t] = Max(
                0.0,
                Smax(
                    g.Pp[tt].where[Ord(tt) > Ord(t)],
                    tm_annc[Mr, tt]
                    / (tm_gdpgoal[Mr, tt] / tm_gdpgoal[Mr, t])
                    * power(tm_defval["ESC"], g.yearval[t] - g.yearval[tt]),
                )
                - tm_annc[Mr, t],
            )
        project(source=g.tm_dem, target=g.Dem)
        project(source=g.tm_dem, target=g.Mrtc)
        if not g.tm_ddf.number_records:
            g.tm_ddf[g.Mrtc] = SpecialValues.EPS
        g.VAR_NTX.fx[Mr, g.tp, g.trd] = SpecialValues.EPS
        g.trd[g.macst] = False

    def exec_complete_beoh_params(self: RptExtMsa) -> None:
        g = self.tc
        r, t, ll, Xtp, Tlast, Superyr = g.r, g.t, g.ll, g.Xtp, g.Tlast, g.Superyr
        tm_pwt, tm_udf, tm_xwt, cm_led, yearval, f, z, cnt, my_f = (
            g.tm_pwt,
            g.tm_udf,
            g.tm_xwt,
            g.cm_led,
            g.yearval,
            g.f,
            g.z,
            g.cnt,
            g.my_f,
        )
        # * Complete BEOH parameters for damage
        with Loop(Tlast[t]):
            f[...] = g.e[t]
            cnt[...] = tm_pwt[t] / g.d[t]
        with Loop(Domain(Xtp[g.year], Superyr[Tlast, ll[g.year - cm_led[g.year]]])):
            z[...] = cm_led[Xtp] / 2.0
            my_f[...] = yearval[ll]
            with If(my_f > f):
                tm_pwt[ll] = cnt * (my_f - f + z)
                f[...] = my_f + z
            tm_pwt[Xtp] = cnt * ceil(yearval[Xtp] - f)
            tm_udf[r, Xtp] = tm_udf[r, ll] * g.tm_dfactcurr[r, ll] ** (2.0 * z)
        z[...] = Sum(Tlast[t], g.b[t] + g.tm_arbm * g.d[t])
        tm_xwt[r, Xtp].where[cm_led[Xtp] > 0.0] = (
            (Min(yearval[Xtp], z) - Min(yearval[Xtp] - cm_led[Xtp], z))
            / cm_led[Xtp]
            * tm_pwt[Xtp]
            * tm_udf[r, Xtp]
        )
        with Loop(g.Pp[t]):
            tm_xwt[g.Mr[r], Xtp].where[Superyr[t, Xtp]] = tm_xwt[r, Xtp] / Sum(
                Superyr[t, ll].where[Xtp[ll]], tm_xwt[r, ll]
            )

    def exec_reporting(self: RptExtMsa, msa: str) -> None:
        g = self.tc
        t, Mr, tm_result, tm_gdpgoal, tm_gdp = (
            g.t,
            g.Mr,
            g.tm_result,
            g.tm_gdpgoal,
            g.tm_gdp,
        )
        # * Reporting parameters
        tm_result["TM_GDP-REF", Mr, t] = tm_gdpgoal[Mr, t]
        tm_result["TM_GDP-ACT", Mr, t] = tm_gdp[Mr, t]
        tm_result["TM_PRD-Y", Mr, t] = g.VAR_Y.l[Mr, t]
        tm_result["TM_CON-C", Mr, t] = g.VAR_C.l[Mr, t]
        tm_result["TM_INV-I", Mr, t] = g.VAR_INV.l[Mr, t]
        tm_result["TM_ESCOST", Mr, t] = g.VAR_EC.l[Mr, t]
        if msa.upper() == "MSA":
            tm_result["TM_GDPLOS", Mr, t] = (
                100.0 * (tm_gdpgoal[Mr, t] - tm_gdp[Mr, t]) / tm_gdpgoal[Mr, t]
            )
        print(tm_result.records)

    def exec_solprep_msa(
        self: RptExtMsa,
        arg1: str,
        arg2: str,
        msa: str,
        v: str,
        pgprim: str,
        sow: str,
        rtp_ffcs_defined: bool,
        stages: str,
        etl: str,
        invlif: str,
        anncost: str,
        sysprefix: str,
        tpulse: str,
        is_vnret_defined: bool,
        varv: str,
        sws: str,
        varm: str,
        is_obj_combal_defined: bool,
        var: str,
        vart: str,
        micro: str,
        is_mi_agc_defined: bool,
        capjd: str,
        capwd: str,
        timesed: str,
        obj: str,
        varcost: str,
        vnret_defined: bool,
        is_tm_catt_defined: bool,
        is_dam_cost_defined: bool,
        cli: str,
        mx: str,
        solveda: str,
        scum: str,
        sw_notags: str,
        objann: str,
        dflbl: str,
        bencost: str,
        discshift: float,
    ) -> None:
        code = solprep_msa(
            arg1=arg1,
            arg2=arg2,
            msa=msa,
            v=v,
            pgprim=pgprim,
            sow=sow,
            stages=stages,
            etl=etl,
            invlif=invlif,
            anncost=anncost,
            sysprefix=sysprefix,
            tpulse=tpulse,
            mx=mx,
            varv=varv,
            sws=sws,
            varm=varm,
            var=var,
            vart=vart,
            micro=micro,
            capjd=capjd,
            capwd=capwd,
            timesed=timesed,
            obj=obj,
            varcost=varcost,
            cli=cli,
            solveda=solveda,
            rtp_ffcs_defined=rtp_ffcs_defined,
            is_vnret_defined=is_vnret_defined,
            is_obj_combal_defined=is_obj_combal_defined,
            is_mi_agc_defined=is_mi_agc_defined,
            vnret_defined=vnret_defined,
            is_tm_catt_defined=is_tm_catt_defined,
            is_dam_cost_defined=is_dam_cost_defined,
            scum=scum,
            sw_notags=sw_notags,
            objann=objann,
            dflbl=dflbl,
            bencost=bencost,
            discshift=discshift,
        )
        self.tc.add_gams_code(module=self, phase="run", code=code)
