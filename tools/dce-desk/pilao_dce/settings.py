"""What the program remembers between two starts: the key and the last choices."""

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

from pilao_dce.pilao import ADDRESS

NAME = "Pilao DCE"


def config_folder() -> Path:
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return Path(base or Path.home() / ".local" / "share") / NAME


def files_folder() -> Path:
    """« Documents\\Pilao DCE »; Windows may have moved Documents (OneDrive)."""
    documents = Path.home() / "Documents"
    if sys.platform == "win32":
        import winreg

        shell = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, shell) as at:
                documents = Path(os.path.expandvars(winreg.QueryValueEx(at, "Personal")[0]))
        except OSError:
            pass
    return documents / NAME


@dataclass
class Settings:
    folder: Path
    key: str = ""
    address: str = ADDRESS
    trade: str = "cleaning"
    site: str = ""  # every site
    closed: dict[str, str] = field(default_factory=dict)  # sites that refused the program: platform

    @classmethod
    def load(cls, folder: Path) -> Self:
        found = cls(folder)
        try:
            kept: dict[str, Any] = json.loads((folder / "settings.json").read_text("utf-8"))
        except (OSError, ValueError):
            kept = {}
        for name in ("key", "address", "trade", "site"):
            if isinstance(kept.get(name), str):
                setattr(found, name, kept[name])
        if isinstance(kept.get("closed"), dict):
            found.closed = {str(site): str(kind) for site, kind in kept["closed"].items()}
        found.address = os.environ.get("PILAO_DCE_ADDRESS") or found.address
        return found

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        kept = {n: getattr(self, n) for n in ("key", "address", "trade", "site", "closed")}
        path = self.folder / "settings.json"
        path.write_text(json.dumps(kept, ensure_ascii=False, indent=1), "utf-8")
        if sys.platform != "win32":
            path.chmod(0o600)
