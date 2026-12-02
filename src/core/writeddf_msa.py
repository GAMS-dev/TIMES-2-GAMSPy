# writeddf_msa.py
# *++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
# * Copyright (C) 2000-2023 Energy Technology Systems Analysis Programme (ETSAP)
# * This file is part of the IEA-ETSAP TIMES model generator, licensed
# * under the GNU General Public License v3.0 (see file NOTICE-GPLv3.txt).
# *==============================================================================
# * TIMES MACRO/MSA DDF Writing utility
# *==============================================================================

from __future__ import annotations

import logging
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from core.utils import put_number, put_values, records_frame

if TYPE_CHECKING:
    from gamspy import Parameter

    from utils.times_model_class import TimesModelClass

logger = logging.getLogger(__name__)


def writeddf_msa_GP(g: TimesModelClass, path: Path, gr: Parameter) -> None:
    """Write the DD file of the calibrated MACRO parameters, with gr as TM_GR.

    The GAMS source does it with PUT statements; this writes the same file
    from the symbols' records, emulating PUT's formatting: numbers per
    DDFFILE's .nw/.nd (and the defaults .nr=1, .nz=1e-10), trailing blanks
    trimmed.
    """
    t = g.t.toList()
    mr = g.Mr.toList()

    # FILE DDFFILE /%1.DD/;
    # PUT DDFFILE;
    # * make 7 decimals points and allow for wider page
    # DDFFILE.NW=15;DDFFILE.ND=7;DDFFILE.PW=255;
    num = partial(put_number, nr=1, nw=15, nd=7, nz=1e-10)
    lines: list[str] = []

    # * Output updated value of TM_EC0
    tm_ec0 = put_values(g.tm_ec0)
    lines.append("PARAMETER  TM_EC0(R) /")
    lines += [r + num(tm_ec0.get((r,), 0.0)) for r in mr]
    lines.append("/;")
    if g.tm_amp.number_records:
        tm_amp = put_values(g.tm_amp)
        lines.append("PARAMETER  TM_AMP(R,ALLYEAR) /")
        lines += [
            f"{r}.{tt}" + num(tm_amp[r, tt])
            for r in mr
            for tt in t
            if (r, tt) in tm_amp
        ]
        lines.append("/;")
    # * Output updated value of TM_GROWV
    tm_growv = put_values(g.tm_growv)
    lines.append("PARAMETER TM_GROWV(R,ALLYEAR) /")
    lines += [
        f"{r}.{tt}" + num(tm_growv[r, tt])
        for r in mr
        for tt in t
        if (r, tt) in tm_growv
    ]
    lines.append("/;")
    # * Output calibrated Baseline GDP GROWth
    par_grgdp, gr_values = put_values(g.par_grgdp), put_values(gr)
    lines.append("PARAMETER TM_GR(R,ALLYEAR) /")
    lines += [
        f"{r}.{tt}" + num(gr_values.get((r, tt), 0.0))
        for r in mr
        for tt in t
        if (r, tt) in par_grgdp
    ]
    lines.append("/;")
    # * Output calibrated Baseline IV
    par_iv = put_values(g.par_iv)
    lines.append("PARAMETER PAR_IV(R,ALLYEAR) /")
    lines += [
        f"{r}.{tt}" + num(par_iv[r, tt]) for r in mr for tt in t if (r, tt) in par_iv
    ]
    lines.append("/;")
    # * Output calibrated Baseline Discount Factors
    if g.tm_udf.number_records:
        tm_udf = put_values(g.tm_udf)
        lines.append("PARAMETER TM_UDF(R,ALLYEAR) /")
        lines += [
            f"{r}.{tt}" + num(tm_udf[r, tt])
            for r in mr
            for tt in t
            if (r, tt) in tm_udf
        ]
        lines.append("/;")
    # *
    # * output the PREFs
    tm_ddatpref = put_values(g.tm_ddatpref)
    dem = records_frame(g.Dem, ["r", "c"]).itertuples(index=False, name=None)
    lines.append("PARAMETER TM_DDATPREF(R,C) /")
    lines += [
        f"{r}.{c}" + num(tm_ddatpref[r, c])
        for r, c in dem
        if r in mr and (r, c) in tm_ddatpref
    ]
    lines.append("/;")

    # * output the DDFs
    tm_ddf = put_values(g.tm_ddf)
    lines.append("PARAMETER TM_DDF(R,ALLYEAR,C) /")
    lines += [
        f"{r}.{tt}.{c}" + num(tm_ddf[r, tt, c])
        for r in mr
        for tt in t
        for c in g.Dm.toList()
        if (r, tt, c) in tm_ddf
    ]
    lines.append("/;")

    # Each PUT below starts with '/', which ends the pending '/;' line of the
    # previous one, or else writes a blank line
    pending = False
    for name, scalar in [
        ("TM_ARBM", g.tm_arbm),
        ("TM_SCALE_UTIL", g.tm_scale_util),
        ("TM_SCALE_CST", g.tm_scale_cst),
        ("TM_SCALE_NRG", g.tm_scale_nrg),
    ]:
        # PUT / @1,'SCALAR  <name>' /  @1 '/' /;
        # PUT @1 <name> / @1 '/;';
        if not pending:
            lines.append("")
        lines += [f"SCALAR  {name}", "/", num(scalar.toValue()), "/;"]
        pending = True

    for name, param in [
        ("TM_KGDP", g.tm_kgdp),
        ("TM_KPVS", g.tm_kpvs),
        ("TM_DEPR", g.tm_depr),
        ("TM_ESUB", g.tm_esub),
        ("TM_GDP0", g.tm_gdp0),
        ("TM_DMTOL", g.tm_dmtol),
        ("TM_IVETOL", g.tm_ivetol),
    ]:
        # PUT / @1,'PARAMETER  <name>(R)' /  @1 '/' /;
        # LOOP(MR(R), PUT @1 R.TL:0, <name>(R) / @1 '/;');
        # Each element overwrites the previous one's '/;' (@1), so only the
        # last '/;' stays, closing the list
        if not pending:
            lines.append("")
        values = put_values(param)
        lines += [f"PARAMETER  {name}(R)", "/"]
        lines += [r + num(values.get((r,), 0.0)) for r in mr]
        pending = bool(mr)
        if pending:
            lines.append("/;")

    # PUTCLOSE DDFFILE; text mode writes the platform's line ends, as PUT does
    with path.open("w", encoding="utf-8") as ddffile:
        ddffile.writelines(line.rstrip() + "\n" for line in lines)
