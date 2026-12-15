"""Alias spellings of one Windows place, for the M2-B16 place-identity matrix.

Each kind spells a path under ``home`` another way Windows accepts for the
same place. A kind whose prerequisite this machine lacks (no 8.3 names, an
unreachable admin share, no junction) skips its row with the reason, never
silently.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

import pytest


# Kinds that reach a place by a spelling only; ``hard-link`` needs a file.
ALIAS_KINDS = (
    "case", "extended", "extended-unc", "localhost", "127.0.0.1", "short",
    "junction", "relative-dotdot",
)
# Spellings the lexical layer refuses before any place is compared.
REFUSED_SPELLINGS = {
    "trailing-dot": lambda text: text + ".",
    "trailing-space": lambda text: text + " ",
    "absolute-dotdot": lambda text: str(Path(text).parent / "sub" / ".." / Path(text).name),
}


def admin_share(path: str | Path, host: str = "localhost") -> str:
    text = str(path)
    return f"\\\\{host}\\{text[0]}$" + text[2:]


class PlaceAliases:
    """A folder with a long name, a junction to it and a ``sub`` folder inside."""

    def __init__(self, base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.home = base / "Long Directory Name"
        (self.home / "sub").mkdir(parents=True, exist_ok=True)
        self._base = base
        self._monkeypatch = monkeypatch

    def spell(self, kind: str, path: Path) -> str:
        """Spell ``path`` (under ``home``) as ``kind``, or skip the row with its reason."""

        relative = path.relative_to(self.home)
        if kind == "case":
            return str(path).swapcase()
        if kind == "extended":
            return "\\\\?\\" + str(path)
        if kind in ("localhost", "127.0.0.1", "extended-unc"):
            host = "127.0.0.1" if kind == "127.0.0.1" else "localhost"
            share = admin_share(self.home, host)
            if not os.path.isdir(share):
                pytest.skip(f"{kind}: admin share {admin_share(self.home.anchor, host)} unreachable")
            spelled = admin_share(path, host)
            return "\\\\?\\UNC\\" + spelled[2:] if kind == "extended-unc" else spelled
        if kind == "short":
            buffer = ctypes.create_unicode_buffer(32_768)
            length = ctypes.windll.kernel32.GetShortPathNameW(str(self.home), buffer, 32_768)
            if not length or buffer.value.casefold() == str(self.home).casefold():
                pytest.skip("short: the volume made no 8.3 name for the folder")
            return str(Path(buffer.value) / relative)
        if kind == "junction":
            link = self._base / "junction"
            if not os.path.lexists(link):
                try:
                    import _winapi
                    _winapi.CreateJunction(str(self.home), str(link))
                except (ImportError, OSError) as error:
                    pytest.skip(f"junction: cannot be created here ({error})")
            return str(link / relative)
        if kind == "relative-dotdot":
            self._monkeypatch.chdir(self.home / "sub")
            return str(Path("..") / relative)
        raise AssertionError(f"unknown alias kind {kind}")

    def hard_link(self, path: Path) -> Path:
        """A hard link to the existing file ``path``, or skip the row."""

        link = self._base / f"{path.name}.link"
        try:
            os.link(path, link)
        except OSError as error:
            pytest.skip(f"hard-link: cannot be created here ({error})")
        return link
