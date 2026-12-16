"""Perfis de teclas (um por contador), salvos na pasta de configuração do usuário."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .model import SLOTS, CLASSES

PRESETS: dict[str, dict[str, list[str]]] = {
    "6 movimentos": {
        "A": list("QWER"), "B": list("ASDF"), "C": list("ZXCV"),
        "D": list("UIOP"), "E": list("JKLÇ"), "F": ["M", ",", ".", ";"],
    },
}
PRESETS["4 movimentos"] = {k: v for k, v in PRESETS["6 movimentos"].items() if k in "ABDE"}
PRESETS["2 movimentos"] = {k: v for k, v in PRESETS["6 movimentos"].items() if k in "AD"}

# No preset de 2 e 4, os slots seguem a ordem A, B, ... para quem conta
def _remap(p: dict[str, list[str]]) -> dict[str, list[str]]:
    return {SLOTS[i]: keys for i, keys in enumerate(p.values())}

PRESETS["4 movimentos"] = _remap(PRESETS["4 movimentos"])
PRESETS["2 movimentos"] = _remap(PRESETS["2 movimentos"])

DEFAULT_CONTROLS = {
    "play_pause": "Space",
    "back": "Left",
    "forward": "Right",
    "slower": "[",
    "faster": "]",
    "undo": "Ctrl+Z",
    "redo": "Ctrl+Y",
}
CONTROL_LABELS = {
    "play_pause": "Play / pausa",
    "back": "Voltar 10 s",
    "forward": "Avançar 10 s",
    "slower": "Velocidade −",
    "faster": "Velocidade +",
    "undo": "Desfazer último",
    "redo": "Refazer",
}


@dataclass
class KeyProfile:
    name: str = "Padrão"
    slots: dict[str, list[str]] = field(default_factory=lambda: {k: list(v) for k, v in PRESETS["6 movimentos"].items()})
    controls: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_CONTROLS))

    def lookup(self, key: str) -> tuple[str, str] | None:
        """Tecla (texto em maiúsculas) -> (slot, classe)."""
        for s, keys in self.slots.items():
            for i, k in enumerate(keys):
                if k and k.upper() == key.upper():
                    return s, CLASSES[i]
        return None

    def conflicts(self) -> list[str]:
        seen: dict[str, str] = {}
        out = []
        for s, keys in self.slots.items():
            for i, k in enumerate(keys):
                if not k:
                    continue
                kk = k.upper()
                where = f"{s}/{CLASSES[i]}"
                if kk in seen:
                    out.append(f"Tecla {k} usada em {seen[kk]} e {where}")
                seen[kk] = where
        return out

    def active_slots(self) -> list[str]:
        return [s for s in SLOTS if s in self.slots and any(self.slots[s])]


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / "ContadorCCV"
    d.mkdir(parents=True, exist_ok=True)
    return d


class ProfileStore:
    def __init__(self, path: Path | None = None):
        self.path = path or (config_dir() / "perfis_teclas.json")
        self.profiles: dict[str, KeyProfile] = {}
        self.current = "Padrão"
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                for name, p in d.get("profiles", {}).items():
                    prof = KeyProfile(**p)
                    # completa slots/controles ausentes
                    for s in SLOTS:
                        prof.slots.setdefault(s, ["", "", "", ""])
                    for k, v in DEFAULT_CONTROLS.items():
                        prof.controls.setdefault(k, v)
                    self.profiles[name] = prof
                self.current = d.get("current", self.current)
            except Exception:
                self.profiles = {}
        if not self.profiles:
            self.profiles["Padrão"] = KeyProfile()
        if self.current not in self.profiles:
            self.current = next(iter(self.profiles))

    def save(self) -> None:
        d = {"current": self.current, "profiles": {n: asdict(p) for n, p in self.profiles.items()}}
        self.path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

    @property
    def profile(self) -> KeyProfile:
        return self.profiles[self.current]
