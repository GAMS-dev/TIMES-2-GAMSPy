# rptmain_stc.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2025 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *=============================================================================*
# * RPTMAIN.stc is the main driver for the report writer for stochastics
# *   arg1, arg2 - SOW, self.env.sws
# *=============================================================================*
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gamspy import Loop, Number, Parameter, SpecialValues, Sum, Variable, sparse
from gamspy.math import power

from core.base_class import GamsClass
from core.clearsol_stc import ClearsolStc, clearsol_stc_GP
from core.cost_ann_rpt import CostAnnRptConfig, cost_ann_rpt_GP
from core.pextlevs_stc import PextlevsStc, PextlevsStcConfig
from core.rpt_obj_rpt import RptObjRptConfig, rpt_obj_rpt_GP
from core.rptlite_rpt import RptliteRpt, RptliteRptConfig
from core.rptmisc_rpt import RptmiscRptConfig, rptmisc_rpt_GP
from core.sol_flo_red import SolFloRed, SolFloRedConfig, sol_flo_red_GP
from core.sol_ire_rpt import SolIreRpt, SolIreRptConfig, sol_ire_rpt_GP
from core.utils import apply_sw_notags, extract_var_domain, wrap_in_sum

if TYPE_CHECKING:
    from gamspy._symbols.implicits import ImplicitParameter, ImplicitSet

    from core.utils import SET_OR_ALIAS, SowGPType, TpulseType
    from utils.compile_environment import CompileEnvironment
    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


@dataclass
class RptmainStcConfig:
    """Strongly typed data contract for rptmain.stc."""

    # %1 - SOW control, e.g. (SOW,): trailing index of %VAR%_SCAP/SW_TSW
    arg1: tuple[SET_OR_ALIAS | str] | tuple[()] = ()
    # %2 - %SWS%, e.g. (W,): trailing index of the %VART%_CAP/NCAP/SCAP/IC levels
    arg2: tuple[SET_OR_ALIAS | str, ...] | tuple[()] = ()
    # %3 / %4 - replace %1 / %2 after $SHIFT SHIFT when %SPINES%==YES
    arg3: tuple[SET_OR_ALIAS | str] | tuple[()] = ()
    arg4: tuple[SET_OR_ALIAS | str, ...] | tuple[()] = ()


class RptmainStc(GamsClass):
    """Translation unit for rptmain.stc."""

    # Instance attributes
    module_name: str = "rptmain_stc"
    gams_source: str = "rptmain.stc"

    def __init__(
        self,
        tc: TimesModelClass,
        env: CompileEnvironment,
        config: RptmainStcConfig,
    ):
        self.env = env.fork()
        self._sub_modules = {}
        self.tc = tc
        self.config = config
        self.compile()

    def compile(self) -> None:
        cc = self.config
        g = self.tc
        m = g.container

        self.env.set_scoped("eqs", self.env.eq)
        self.env.set_scoped("v", self.env.var)

        self.include(ClearsolStc(self.tc, self.env, arg1="DEF"))

        if self.env.etl == "YES":
            g.VAR_IC = Variable(
                m, name="VAR_IC", domain=[g.r, g.year, g.prc], type="positive"
            )

        g.sw_unpb = Parameter(m, name="SW_UNPB", domain=[g.ll, g.ww])
        g.sw_unpc = Parameter(m, name="SW_UNPC", domain=[g.ll, g.ww])

        if self.env.stepped == "+":
            self.env.set_scoped("solveda", "1")

        if self.env.spines.upper() == "YES":
            # $SHIFT SHIFT (rptmain.stc:19): %1/%2 drop, so what the caller
            # passed as arg3/arg4 become the new arg1/arg2.
            cc = RptmainStcConfig(arg1=cc.arg3, arg2=cc.arg4)

        if str(self.env.spines + self.env.solveda).upper() != "YES1":
            self.env.set_scoped("solveda", "1")
            self.include(
                RptliteRpt(
                    self.tc,
                    self.env,
                    config=RptliteRptConfig(arg1="S", arg2=(self.tc.ww,)),
                )
            )

            self.tc.enqueue(self.calculate_sw_unpb, spines=self.env.spines)

            self.tc.enqueue(
                self.sow_loop,
                arg1_GP=cc.arg1,
                arg2_GP=cc.arg2,
                vart=self.env.vart_GP,
                sws=self.env.sws_GP,
                var=self.env.var,
                etl=self.env.etl,
                eq=self.env.eq,
                v=self.env.v,
                pgprim=self.env.pgprim,
                sow=self.env.sow_GP,
                rtp_ffcs_defined=self.tc.defined("RTP_FFCS"),
                var_dam_defined=self.tc.defined(f"{self.env.var}_DAM"),
                var_scap_defined=self.tc.defined(f"{self.env.var}_SCAP"),
                stages=self.env.stages,
                sysprefix=self.env.sysprefix,
                capjd=self.env.capjd_GP,
                capwd=self.env.capwd_GP,
                timesed=self.env.timesed,
                obj=self.env.obj,
                varcost=self.env.varcost,
                discshift=self.env.discshift,
                varv=self.env.varv_GP,
                varm=self.env.varm_GP,
                bencost=self.env.bencost,
                invlif=self.env.invlif,
                anncost=self.env.anncost,
                tpulse=self.env.tpulse_GP,
                micro=self.env.micro,
                is_vnret_defined=self.tc.defined("VNRET"),
                is_obj_combal_defined=self.tc.defined("OBJ_COMBAL"),
                is_mi_agc_defined=self.tc.defined("MI_AGC"),
                cufscal=self.env.cufscal,
                var_uc=self.env.var_uc,
                rpt_flots=self.env.rpt_flots,
                solans=self.env.solans,
                if_defined_eqe_ucrtp=self.tc.defined("EQE_UCRTP"),
                if_not_defined_eq_g_ucmax=not self.tc.defined(f"{self.env.eq}G_UCMAX"),
            )

            self.include(
                PextlevsStc(
                    self.tc,
                    self.env,
                    config=PextlevsStcConfig(arg1=cc.arg1),
                )
            )
            self.tc.enqueue(self.set_auxsow)
            return

        # *-----------------------------------------------------------------------------
        # * Standard Reports based on expected values
        # *-----------------------------------------------------------------------------

        apply_sw_notags(env=self.env)
        self.tc.enqueue(self.report_param)
        self.include(
            RptliteRpt(
                self.tc,
                self.env,
                config=RptliteRptConfig(arg1="S", arg2=(self.tc.ww,)),
            )
        )

        self.env.set_scoped("sow", ",SOW")
        self.env.set_scoped("sow_GP", (g.Sow,))
        self.env.set_scoped("eq", self.env.eqs)
        self.env.set_scoped("var", self.env.v)

        self.include(
            SolFloRed(
                self.tc,
                self.env,
                config=SolFloRedConfig(
                    arg1=f"{self.env.v}_FLO",
                    arg2=".L",
                    arg3=".L",
                    arg4="GLOBAL",
                    arg5=(g.Sow,),
                    arg6=g.SwT[g.t, g.Sow],
                ),
            ),
        )

        self.include(
            SolIreRpt(
                self.tc,
                self.env,
                config=SolIreRptConfig(
                    arg1="GLOBAL",
                    arg2=(g.Sow,),
                    arg3=(g.SwT[g.t, g.Sow], g.sw_tprob[g.t, g.Sow]),
                    arg4=True,
                ),
            )
        )

        self.include(
            PextlevsStc(
                self.tc,
                self.env,
                PextlevsStcConfig(arg1=cc.arg1),
            )
        )

        self.env.set_scoped("sow", "")
        self.env.set_scoped("sow_GP", ())
        self.env.set_scoped("eq", "EQ")
        self.env.set_scoped("var", "VAR")

        if self.tc.defined("RTP_FFCS"):
            # $KILL RTP_FFCS
            g.kill(g.rtp_ffcs)

        self.tc.enqueue(self.clear_symbols)
        self.include(
            RptliteRpt(
                self.tc,
                self.env,
                config=RptliteRptConfig(
                    arg1="S", arg2=(self.tc.ww,), arg3=("1",), arg4="NO"
                ),
            )
        )

        if self.tc.declared("RTP_FFCS"):
            g.rtp_ffcs.setRecords(None)

    def report_param(self: RptmainStc) -> None:
        g = self.tc
        g.sw_unpb[g.SwT] = 1.0

    def clear_symbols(self: RptmainStc) -> None:
        g = self.tc
        g.RpcEmis.setRecords(None)
        g.RpcFfunc.setRecords(None)
        g.FIoset.setRecords(None)
        g.Sow[g.w] = g.Auxsow[g.w]

    def calculate_sw_unpb(self: RptmainStc, spines: str) -> None:
        g = self.tc
        g.sw_unpb[g.SwT[g.t, g.w]] = power(
            g.sw_tprob[g.t, g.w] / g.sw_norm, Number(1.0).where[g.sw_phase] - 1.0
        )
        g.sw_unpc[g.t, g.w] = sparse(g.sw_unpb[g.t, g.w])
        g.sw_unpb["0", g.w] = power(
            g.sw_prob[g.w] / g.sw_norm,
            Number(1.0).where[g.sw_phase] - Number(1.0).where[g.sw_prob[g.w]],
        )
        if spines == "YES":
            g.sw_unpc[g.SwT] = 1.0

    def sow_loop(
        self: RptmainStc,
        arg1_GP: tuple[SET_OR_ALIAS | str] | tuple[()],
        arg2_GP: tuple[SET_OR_ALIAS | str, ...] | tuple[()],
        vart: tuple[str, ImplicitSet | tuple[ImplicitSet, ImplicitParameter] | None],
        sws: tuple[SET_OR_ALIAS, ...] | tuple[()],
        var: str,
        etl: str,
        eq: str,
        v: str,
        pgprim: str,
        sow: SowGPType,
        rtp_ffcs_defined: bool,
        var_dam_defined: bool,
        var_scap_defined: bool,
        stages: str,
        sysprefix: str,
        capjd: ImplicitParameter | Number,
        capwd: ImplicitParameter | Number,
        timesed: str,
        obj: str,
        varcost: str,
        discshift: float,
        varv: tuple[str, ImplicitSet | None],
        varm: tuple[str, ImplicitSet | None],
        bencost: str,
        invlif: str,
        anncost: str,
        tpulse: TpulseType,
        micro: str,
        is_vnret_defined: bool,
        is_obj_combal_defined: bool,
        is_mi_agc_defined: bool,
        cufscal: int,
        var_uc: str,
        rpt_flots: str,
        solans: str,
        if_defined_eqe_ucrtp: bool,
        if_not_defined_eq_g_ucmax: bool,
    ) -> None:
        g = self.tc
        r, v_, t, p, s, c, cg, ie, j, bd = (
            g.r,
            g.v,
            g.t,
            g.p,
            g.s,
            g.c,
            g.cg,
            g.ie,
            g.j,
            g.bd,
        )
        Com, lA, upt, w, Sow, SwTsw, sw_unpb, sw_unpc = (
            g.Com,
            g.lA,
            g.upt,
            g.w,
            g.Sow,
            g.SwTsw,
            g.sw_unpb,
            g.sw_unpc,
        )
        vart_id, vart_domain = extract_var_domain(vart)
        (
            VART_ACT,
            VART_BLND,
            VART_CAP,
            VART_COMNET,
            VART_COMPRD,
            VART_IRE,
            VART_ELAST,
            VART_FLO,
            VART_NCAP,
            VART_SIN,
            VART_SOUT,
            VART_UPS,
            VART_UPT,
            VART_UDP,
            VART_SCAP,
        ) = (
            g.get_variable(f"{vart_id}_ACT"),
            g.get_variable(f"{vart_id}_BLND"),
            g.get_variable(f"{vart_id}_CAP"),
            g.get_variable(f"{vart_id}_COMNET"),
            g.get_variable(f"{vart_id}_COMPRD"),
            g.get_variable(f"{vart_id}_IRE"),
            g.get_variable(f"{vart_id}_ELAST"),
            g.get_variable(f"{vart_id}_FLO"),
            g.get_variable(f"{vart_id}_NCAP"),
            g.get_variable(f"{vart_id}_SIN"),
            g.get_variable(f"{vart_id}_SOUT"),
            g.get_variable(f"{vart_id}_UPS"),
            g.get_variable(f"{vart_id}_UPT"),
            g.get_variable(f"{vart_id}_UDP"),
            g.get_variable(f"{vart_id}_SCAP"),
        )
        (
            VAS_CAP,
            VAS_NCAP,
            VAS_SCAP,
        ) = (
            g.get_variable(f"{var}_CAP"),
            g.get_variable(f"{var}_NCAP"),
            g.get_variable(f"{var}_SCAP"),
        )
        (
            esg_combal,
            ese_combal,
            ese_comprd,
            es_peak,
            es_ire,
            ese_cpt,
            ese_ucrtp,
            esn_ucrtp,
        ) = (
            g.get_equation(f"{eq}G_COMBAL"),
            g.get_equation(f"{eq}E_COMBAL"),
            g.get_equation(f"{eq}E_COMPRD"),
            g.get_equation(f"{eq}_PEAK"),
            g.get_equation(f"{eq}_IRE"),
            g.get_equation(f"{eq}E_CPT"),
            g.get_equation(f"{eq}E_UCRTP"),
            g.get_equation(f"{eq}N_UCRTP"),
        )
        if etl == "YES":
            VART_IC = g.get_variable(f"{vart_id}_IC")

        # *------------------------------------------------------------------------------
        # * Reports based on SOW-specific values
        # *------------------------------------------------------------------------------
        with Loop(Sow.where[g.sw_prob[Sow]]):
            # *------------------------------------------------------------------------------
            # * Clear results from previous SOW
            clearsol_stc_GP(
                g=g,
                var_dam_defined=var_dam_defined,
                var_scap_defined=var_scap_defined,
            )
            # * Get the variable levels
            g.VAR_ACT.l[r, v_, t, p, s] = sparse(
                wrap_in_sum(VART_ACT.l[r, v_, t, p, s, *sws], vart_domain)
            )
            g.VAR_BLND.l[r, t, Com, c] = sparse(
                wrap_in_sum(VART_BLND.l[r, t, Com, c, *sws], vart_domain)
            )
            g.VAR_CAP.l[r, t, p] = sparse(
                wrap_in_sum(VART_CAP.l[r, t, p, *arg2_GP], vart_domain)
            )
            g.VAR_COMNET.l[r, t, Com, s] = sparse(
                wrap_in_sum(VART_COMNET.l[r, t, Com, s, *sws], vart_domain)
            )
            g.VAR_COMPRD.l[r, t, Com, s] = sparse(
                wrap_in_sum(VART_COMPRD.l[r, t, Com, s, *sws], vart_domain)
            )
            g.VAR_IRE.l[r, v_, t, p, c, s, ie] = sparse(
                wrap_in_sum(VART_IRE.l[r, v_, t, p, c, s, ie, *sws], vart_domain)
            )
            g.VAR_ELAST.l[r, t, c, s, j, bd] = sparse(
                wrap_in_sum(VART_ELAST.l[r, t, c, s, j, bd, *sws], vart_domain)
            )
            g.VAR_FLO.l[r, v_, t, p, c, s] = sparse(
                wrap_in_sum(VART_FLO.l[r, v_, t, p, c, s, *sws], vart_domain)
            )
            g.VAR_NCAP.l[r, t, p] = sparse(
                wrap_in_sum(VART_NCAP.l[r, t, p, *arg2_GP], vart_domain)
            )
            g.VAR_SIN.l[r, v_, t, p, c, s] = sparse(
                wrap_in_sum(VART_SIN.l[r, v_, t, p, c, s, *sws], vart_domain)
            )
            g.VAR_SOUT.l[r, v_, t, p, c, s] = sparse(
                wrap_in_sum(VART_SOUT.l[r, v_, t, p, c, s, *sws], vart_domain)
            )
            g.VAR_UPS.l[r, v_, t, p, s, lA] = sparse(
                wrap_in_sum(VART_UPS.l[r, v_, t, p, s, lA, *sws], vart_domain)
            )
            g.VAR_UPT.l[r, v_, t, p, s, upt] = sparse(
                wrap_in_sum(VART_UPT.l[r, v_, t, p, s, upt, *sws], vart_domain)
            )
            g.VAR_UDP.l[r, v_, t, p, s, lA] = sparse(
                wrap_in_sum(VART_UDP.l[r, v_, t, p, s, lA, *sws], vart_domain)
            )
            g.VAR_SCAP.l[r, v_, t, p] = sparse(
                wrap_in_sum(VART_SCAP.l[r, v_, t, p, *arg2_GP], vart_domain)
            )
            g.VAR_SCAP.l[r, v_, "0", p] = sparse(VAS_SCAP.l[r, v_, "0", p, *arg1_GP])
            if etl == "YES":
                g.VAR_IC.setRecords(None)
                g.VAR_IC.l[r, t, p] = sparse(
                    wrap_in_sum(VART_IC.l[r, t, p, *arg2_GP], vart_domain)
                )

            # * Get variable marginals
            g.VAR_ACT.m[r, v_, t, p, s] = sparse(
                wrap_in_sum(
                    VART_ACT.m[r, v_, t, p, s, w] * sw_unpb[t, *sws], vart_domain
                )
            )
            g.VAR_CAP.m[r, t, p] = sparse(
                Sum(
                    SwTsw[(*arg1_GP, t, w)],
                    VAS_CAP.m[r, t, p, w] * sw_unpc[t, w],
                )
            )
            g.VAR_NCAP.m[r, t, p] = sparse(
                Sum(
                    SwTsw[(*arg1_GP, t, w)],
                    VAS_NCAP.m[r, t, p, w] * sw_unpc[t, w],
                )
            )
            g.VAR_COMNET.m[r, t, Com, s] = sparse(
                wrap_in_sum(
                    VART_COMNET.m[r, t, Com, s, w] * sw_unpb[t, *sws], vart_domain
                )
            )
            g.VAR_COMPRD.m[r, t, Com, s] = sparse(
                wrap_in_sum(
                    VART_COMPRD.m[r, t, Com, s, w] * sw_unpb[t, *sws], vart_domain
                )
            )
            g.VAR_FLO.m[r, v_, t, p, c, s] = sparse(
                wrap_in_sum(
                    VART_FLO.m[r, v_, t, p, c, s, w] * sw_unpb[t, *sws], vart_domain
                )
            )

            # * Get equation marginals
            g.eqg_combal.m[r, t, c, s] = sparse(
                Sum(
                    SwTsw[Sow, t, w],
                    esg_combal.m[r, t, c, s, t, w] * sw_unpb[t, w],
                )
            )
            g.eqe_combal.m[r, t, c, s] = sparse(
                Sum(
                    SwTsw[Sow, t, w],
                    ese_combal.m[r, t, c, s, t, w] * sw_unpb[t, w],
                )
            )
            g.eqe_comprd.m[r, t, c, s] = sparse(
                Sum(
                    SwTsw[Sow, t, w],
                    ese_comprd.m[r, t, c, s, t, w] * sw_unpb[t, w],
                )
            )
            g.eq_peak.m[r, t, cg, s] = sparse(
                Sum(
                    SwTsw[Sow, t, w],
                    es_peak.m[r, t, cg, s, t, w] * sw_unpb[t, w],
                )
            )
            g.eq_ire.m[r, t, p, c, ie, s] = sparse(
                Sum(
                    SwTsw[Sow, t, w],
                    es_ire.m[r, t, p, c, ie, s, t, w] * sw_unpb[t, w],
                )
            )
            g.eqe_cpt.m[r, t, p] = sparse(
                Sum(
                    SwTsw[(*arg1_GP, t, w)],
                    ese_cpt.m[r, t, p, t, w] * sw_unpc[t, w],
                )
            )
            g.eqg_combal.l[r, t, c, s] = sparse(esg_combal.l[r, t, c, s, t, Sow])

            # *-----------------------------------------------------------------------------
            # * Calculate the reporting parameters
            # *-----------------------------------------------------------------------------
            # * Calculation of solution values for (due to reduction) substituted flows
            # *-----------------------------------------------------------------------------
            g.par_flo.setRecords(None)
            g.par_flom.setRecords(None)
            sol_flo_red_GP(
                g=g,
                config=SolFloRedConfig(arg1="PAR_FLO", arg2="", arg3=".L"),
                v=v,
                pgprim=pgprim,
                sow=sow,
                rtp_ffcs_defined=rtp_ffcs_defined,
            )
            sol_flo_red_GP(
                g=g,
                config=SolFloRedConfig(arg1="PAR_FLO", arg2="M", arg3=".M"),
                v=v,
                pgprim=pgprim,
                sow=sow,
                rtp_ffcs_defined=rtp_ffcs_defined,
            )
            sol_ire_rpt_GP(
                g=g,
                config=SolIreRptConfig(),
                v=v,
                sow=sow,
                rtp_ffcs_defined=rtp_ffcs_defined,
            )
            # *-----------------------------------------------------------------------------
            # * Objective function
            # *-----------------------------------------------------------------------------
            g.coef_objinv.setRecords(None)
            rpt_obj_rpt_GP(
                g=g,
                cc=RptObjRptConfig(arg1="S", arg2=(Sow,), arg3=(Sow,), arg4=sysprefix),
                stages=stages,
                sysprefix=sysprefix,
                etl=etl,
                capjd=capjd,
                capwd=capwd,
                var=var,
                discshift=discshift,
                is_vnret_defined=is_vnret_defined,
                timesed=timesed,
                pgprim=pgprim,
                obj=obj,
                varcost=varcost,
                varv=varv,
                sws=sws,
                varm=varm,
                bencost=bencost,
            )
            # *-----------------------------------------------------------------------------
            # * Calculation of annual costs
            # *-----------------------------------------------------------------------------
            cost_ann_rpt_GP(
                g=g,
                cc=CostAnnRptConfig(arg1="S", arg2=(Sow,)),
                stages=stages,
                etl=etl,
                invlif=invlif,
                anncost=anncost,
                sysprefix=sysprefix,
                pgprim=pgprim,
                tpulse_GP=tpulse,
                is_vnret_defined=is_vnret_defined,
                varv=varv,
                sws=sws,
                varm=varm,
                is_obj_combal_defined=is_obj_combal_defined,
                sow=sow,
                var=var,
                vart=vart,
                micro=micro,
                is_mi_agc_defined=is_mi_agc_defined,
            )
            # *-----------------------------------------------------------------------------
            # * Miscellaneous reportings
            g.eqn_ucrtp.m[g.ucn, r, t, p, g.ucgrptype, bd["FX"]] = sparse(
                Sum(
                    SwTsw[Sow, t, w],
                    ese_ucrtp.m[g.ucn, r, t, p, g.ucgrptype, bd, t, w] * sw_unpb[t, w],
                )
            )
            g.eqn_ucrtp.m[g.ucn, r, t, p, g.ucgrptype, g.Bdneq[bd]] = sparse(
                Sum(
                    SwTsw[Sow, t, w],
                    esn_ucrtp.m[g.ucn, r, t, p, g.ucgrptype, bd, t, w] * sw_unpb[t, w],
                )
            )

            rptmisc_rpt_GP(
                g=g,
                cc=RptmiscRptConfig(
                    arg1="S",
                    arg2=(Sow,),
                    arg3=(Sow,),
                    arg4=(w,),
                    arg4_weight=sw_unpb[t, w],
                    arg5=(Sow,),
                    arg5_weight=sw_unpb["0", Sow],
                ),
                var=var,
                cufscal=cufscal,
                var_uc=var_uc,
                sysprefix=sysprefix,
                vart=vart,
                sws=sws,
                sow=sow,
                eq=eq,
                rpt_flots=rpt_flots,
                stages=stages,
                solans=solans,
                if_defined_vnret=is_vnret_defined,
                if_defined_eqe_ucrtp=if_defined_eqe_ucrtp,
                if_not_defined_eq_g_ucmax=if_not_defined_eq_g_ucmax,
            )

            # * Non-common reporting
            g.spar_capbd[Sow, g.Rtp[r, t, p], "LO"] = sparse(
                g.s_cap_bnd[g.Rtp, "LO", "1", Sow]
            )
            g.spar_capbd[Sow, g.Rtp[r, t, p], "UP"].where[
                g.s_cap_bnd[g.Rtp, "UP", "1", Sow] < SpecialValues.POSINF
            ] = sparse(g.s_cap_bnd[g.Rtp, "UP", "1", Sow])
            # *-----------------------------------------------------------------------------
            # * ** End of SOW loop **
            # *-----------------------------------------------------------------------------
        g.reg_wobj[r, g.item, g.cur] = sparse(
            Sum(
                w.where[g.sreg_wobj[w, r, g.item, g.cur]],
                g.sw_prob[w] * g.sreg_wobj[w, r, g.item, g.cur],
            )
        )

    def set_auxsow(self: RptmainStc) -> None:
        g = self.tc
        g.Auxsow[g.w] = True
