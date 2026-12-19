"""Quoting for the PowerShell command lines NamiSync tells the user to run."""

from __future__ import annotations

import re


_SINGLE_QUOTE = re.compile("['\u2018-\u201b]")


def powershell_quoted(value: object) -> str:
    """Quote text as one literal PowerShell argument, never evaluated when pasted.

    PowerShell reads U+0027 and the typographic U+2018-U+201B as single quotes.
    Inside single quotes nothing else is special ($, backtick and every double
    quote stay literal), and a single quote followed by any other stands for
    that second one, so doubling each keeps it as it is (Windows PowerShell 5.1
    and PowerShell 7 alike). The CLI quotes only text that its output can show as
    it is (``_database_options``).
    """

    return "'" + _SINGLE_QUOTE.sub(lambda quote: quote[0] * 2, str(value)) + "'"
