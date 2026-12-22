"""Modelo de dados da sessão de contagem.

Cada toque de tecla vira um Evento com o tempo do vídeo (ms). Tudo o mais
(volumes de 15 min, totais) é calculado a partir da lista de eventos.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, time, timedelta
from pathlib import Path, PureWindowsPath

CLASSES = ["carro", "moto", "onibus", "caminhao"]
CLASS_LABELS = {"carro": "Carro", "moto": "Moto", "onibus": "Ônibus", "caminhao": "Caminhão"}
# Fatores de equivalência da planilha Calc. CCV
UVP = {"carro": 1.0, "moto": 0.5, "onibus": 2.25, "caminhao": 2.0}

SLOTS = ["A", "B", "C", "D", "E", "F"]

# A planilha Calc. CCV vai de 06:00 (linha 5) a 22:00 (linha 68), de 15 em 15 min.
CALC_FIRST_MIN = 6 * 60
CALC_LAST_MIN = 22 * 60
INTERVAL_MIN = 15

MOV_RE = re.compile(r"^(\d+)-(\d+)$")
FORMAT_VERSION = 1


@dataclass
class Movement:
    code: str                 # "origem-destino", ex.: "1-3"
    x: float = 0.5            # posição do botão no croqui (0–1)
    y: float = 0.5
    done: bool = False        # contado numa passada anterior
    used: bool = False        # já esteve num slot nesta sessão (entra na exportação, mesmo com zero)
    color: str = ""           # cor da etiqueta no croqui ("" = cor padrão da aproximação)

    @property
    def origin(self) -> int:
        return int(self.code.split("-")[0])


@dataclass
class Event:
    t_ms: int                 # posição no vídeo
    mov: str
    cls: str
    slot: str = ""            # slot usado no toque (auditoria)
    key: str = ""             # tecla pressionada
    registered_at: str = ""   # data e hora do computador no toque
    counter: str = ""         # quem contou
    undone_at: str = ""       # preenchido quando o registro é desfeito
    video: str = ""           # arquivo de vídeo em que foi registrado (várias posições de câmera)
    video_ms: int = -1        # tempo nesse vídeo no momento do toque (auditoria)


@dataclass
class Camera:
    x: float = 0.9
    y: float = 0.9
    angle: float = -45.0      # graus; 0 = apontando para cima
    visible: bool = True


@dataclass
class Session:
    project: str = ""
    intersection: int = 1
    intersection_name: str = ""
    survey_date: str = ""          # AAAA-MM-DD
    period: str = "Manhã"
    start_time: str = "06:00:00"   # hora real do primeiro quadro do vídeo
    video_path: str = ""
    croqui_path: str = ""
    croqui_rotation: float = 0.0   # giro da figura (graus, horário)
    croqui_zoom: float = 1.0       # aproximação da vista do croqui
    croqui_center: list[float] = field(default_factory=lambda: [0.5, 0.5])  # centro da vista (0–1 na figura)
    tag_scale: float = 1.0         # tamanho das etiquetas no croqui
    calc_path: str = ""            # última planilha Calc. CCV usada na exportação
    counter_name: str = ""
    movements: list[Movement] = field(default_factory=list)
    slots: dict[str, str | None] = field(default_factory=lambda: {s: None for s in SLOTS})
    camera: Camera = field(default_factory=Camera)
    events: list[Event] = field(default_factory=list)
    undone: list[Event] = field(default_factory=list)   # registros desfeitos (auditoria)
    duration_ms: int = 0
    last_position_ms: int = 0      # onde o vídeo estava ao salvar (retomada)
    playback_rate: float = 1.0     # velocidade em uso ao salvar
    file_path: str = ""            # onde a sessão está salva (não gravado)

    # ---------- movimentos ----------
    def movement(self, code: str) -> Movement | None:
        return next((m for m in self.movements if m.code == code), None)

    def add_movement(self, code: str) -> Movement:
        code = normalize_code(code)
        m = self.movement(code)
        if m is None:
            n = len(self.movements)
            m = Movement(code, x=0.1 + 0.12 * (n % 7), y=0.08 + 0.08 * (n // 7))
            self.movements.append(m)
            self.movements.sort(key=lambda mm: tuple(int(p) for p in mm.code.split("-")))
        return m

    def remove_movement(self, code: str) -> None:
        self.movements = [m for m in self.movements if m.code != code]
        for s, c in self.slots.items():
            if c == code:
                self.slots[s] = None

    def slot_of(self, code: str) -> str | None:
        return next((s for s, c in self.slots.items() if c == code), None)

    def assign(self, slot: str, code: str | None) -> None:
        # um movimento ocupa no máximo um slot
        for s, c in self.slots.items():
            if c == code:
                self.slots[s] = None
        self.slots[slot] = code
        m = self.movement(code) if code else None
        if m:
            m.used = True

    # ---------- tempo ----------
    def start_dt(self) -> datetime:
        d = date.fromisoformat(self.survey_date) if self.survey_date else date.today()
        h, m, *rest = [int(p) for p in self.start_time.split(":")]
        s = rest[0] if rest else 0
        return datetime.combine(d, time(h, m, s))

    def clock_at(self, t_ms: int) -> datetime:
        return self.start_dt() + timedelta(milliseconds=t_ms)

    def clock_minutes(self, t_ms: int) -> float:
        st = self.start_dt()
        return st.hour * 60 + st.minute + st.second / 60 + t_ms / 60000

    def interval_start_min(self, t_ms: int) -> int:
        """Minuto do dia (múltiplo de 15) do intervalo que contém t."""
        m = self.clock_minutes(t_ms)
        return int(m // INTERVAL_MIN) * INTERVAL_MIN

    def period_intervals(self) -> list[int]:
        """Inícios (minuto do dia) dos intervalos cobertos pelo vídeo."""
        if self.duration_ms <= 0:
            return []
        first = self.interval_start_min(0)
        last = self.interval_start_min(max(self.duration_ms - 1, 0))
        return list(range(first, last + 1, INTERVAL_MIN))

    # ---------- agregação ----------
    def counts(self) -> dict[str, dict[int, dict[str, int]]]:
        """{movimento: {inicio_intervalo_min: {classe: n}}}"""
        out: dict[str, dict[int, dict[str, int]]] = {}
        for e in self.events:
            k = self.interval_start_min(e.t_ms)
            out.setdefault(e.mov, {}).setdefault(k, {c: 0 for c in CLASSES})[e.cls] += 1
        return out

    def interval_counts(self, mov: str, start_min: int) -> dict[str, int]:
        res = {c: 0 for c in CLASSES}
        for e in self.events:
            if e.mov == mov and self.interval_start_min(e.t_ms) == start_min:
                res[e.cls] += 1
        return res

    def total_counts(self, mov: str) -> dict[str, int]:
        res = {c: 0 for c in CLASSES}
        for e in self.events:
            if e.mov == mov:
                res[e.cls] += 1
        return res

    def counted_movements(self) -> list[str]:
        """Movimentos contados nesta sessão: têm registros ou passaram por um slot.

        Movimentos só marcados como contados (✓) sem nunca terem tido slot aqui
        foram contados em outro lugar e não são gravados, para não apagar dados.
        """
        with_events = {e.mov for e in self.events}
        return [m.code for m in self.movements if m.code in with_events or m.used]

    # ---------- arquivo ----------
    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("file_path", None)
        d["format"] = FORMAT_VERSION
        d["app"] = "Contador CCV"
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Session":
        d = dict(d)
        d.pop("format", None)
        d.pop("app", None)
        d["movements"] = [Movement(**m) for m in d.get("movements", [])]
        d["events"] = [Event(**e) for e in d.get("events", [])]
        d["undone"] = [Event(**e) for e in d.get("undone", [])]
        d["camera"] = Camera(**d.get("camera", {}))
        d["croqui_center"] = list(d.get("croqui_center", [0.5, 0.5]))
        slots = {s: None for s in SLOTS}
        slots.update(d.get("slots", {}))
        d["slots"] = slots
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in known})

    def save(self, path: str | Path) -> None:
        path = Path(path)
        d = self.to_dict()
        # caminhos relativos ao .ccv: outra pessoa abre de outro computador (pasta de rede, OneDrive)
        d["relativos"] = {k: _rel(getattr(self, k), path.parent) for k in ("video_path", "croqui_path", "calc_path")}
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        self.file_path = str(path)

    @classmethod
    def load(cls, path: str | Path) -> "Session":
        path = Path(path)
        d = json.loads(path.read_text(encoding="utf-8"))
        rel = d.pop("relativos", {}) or {}
        s = cls.from_dict(d)
        s.file_path = str(path)
        # arquivo não está no caminho gravado (outra letra de drive, outro usuário): procura a partir do .ccv
        for k in ("video_path", "croqui_path", "calc_path"):
            cur = getattr(s, k)
            if cur and not Path(cur).exists():
                found = find_moved(cur, path.parent, rel.get(k, ""))
                if found:
                    setattr(s, k, found)
        return s


def find_moved(old: str, base: Path, rel: str = "") -> str | None:
    """Acha um arquivo que mudou de lugar, usando a pasta do .ccv como referência.

    1. caminho relativo gravado (a partir da 0.1.7);
    2. o final do caminho antigo encaixado na pasta do .ccv ou em alguma pasta acima dela
       (ex.: Z:\\Projetos\\X\\Videos\\v.m4v -> G:\\Projetos\\X\\Videos\\v.m4v);
    3. o nome do arquivo na pasta do .ccv e nas subpastas (até 3 níveis).
    """
    if rel:
        c = base / rel
        if c.exists():
            return str(c.resolve())
    parts = [p for p in PureWindowsPath(old).parts[1:] if p not in ("\\", "/")]
    if not parts:
        return None
    for anc in [base, *base.parents]:
        for i in range(len(parts)):
            c = anc.joinpath(*parts[i:])
            if c.exists():
                return str(c.resolve())
    name = parts[-1]
    for depth in range(4):
        hits = list(base.glob("/".join(["*"] * depth + [name])))
        if hits:
            return str(hits[0].resolve())
    return None


def _rel(p: str, base: Path) -> str:
    if not p:
        return ""
    try:
        return os.path.relpath(p, base)
    except ValueError:   # outro disco no Windows
        return ""


def normalize_code(code: str) -> str:
    code = code.strip().replace(" ", "").replace("–", "-")
    if not MOV_RE.match(code):
        raise ValueError(f"Movimento inválido: {code!r} (use origem-destino, ex.: 1-3)")
    o, d = code.split("-")
    return f"{int(o)}-{int(d)}"


def fmt_hm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"
