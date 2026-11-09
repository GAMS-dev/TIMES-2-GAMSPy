# pp_qaput_mod.py
# *============================================================================*
# * PP_QAPUT.MOD - puts out an error message
# *   arg1 - main header output flag
# *   arg2 - group header output flag
# *   arg3 - error level (e.g., WARNING, ERROR, FATAL)
# *   arg4 - group description
# * -- group header written on first error for group; ERRLEV holds highest errlevel
# *============================================================================*

from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


class QALogger:
    """
    Python counterpart of pp_qaput.mod, used by every QA check: each call site
    builds a violations DataFrame and logs it here. max_err_level stands in
    for ERRLEV and seen_groups for PUTOUT. The messages go to the log only,
    no QA_CHECK.LOG file is written. This logger does not reproduce the
    one-time main "QUALITY ASSURANCE LOG" banner (only the per-group header).
    """

    def __init__(self) -> None:
        self.seen_groups: set[str] = set()
        self.max_err_level = 0

    def log_group_header(self, group_desc: str) -> None:
        """
        Logs the group header, only the first time the group is seen.
        """
        # separate for pp_qack exec4's header-only ALL QUALITY CHECKS PASSED (arg3 '*')
        if group_desc not in self.seen_groups:
            logger.warning(f"\n *** {group_desc} ")
            self.seen_groups.add(group_desc)

    def log_violations(
        self,
        violations_df: pd.DataFrame | None,
        err_level: int,
        group_desc: str,
        message_template: str,
    ) -> None:
        """
        Logs QA violations if any exist, tracking group headers and max error levels.
        """
        if violations_df is None or violations_df.empty:
            return

        # 1. Print the group header only if it's the first time seeing it
        self.log_group_header(group_desc)

        # 2. Update the highest error level (for shutdown checks later)
        self.max_err_level = max(self.max_err_level, err_level)

        # 3. Log every violating record using the provided template
        for _, row in violations_df.iterrows():
            # .to_dict() allows us to use {R} and {P} in the message template
            row_values = {str(key): value for key, value in row.to_dict().items()}
            formatted_msg = message_template.format(**row_values)
            logger.warning(f" *{min(99, err_level):02d} {formatted_msg}")
