"""Preparo do vídeo: une os arquivos da câmera, corta o período exato de contagem e comprime.

O horário vem do celular filmado no início: o usuário para no quadro em que o celular aparece e
informa a hora mostrada. A partir disso, cada instante da sequência de arquivos tem hora real.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

QUALITY = {  # nome: (CRF do H.264, texto)
    "Padrão": (26, "qualidade igual à do original para contagem; ~0,6 GB por 3 h"),
    "Mais leve": (28, "um pouco mais suave; ~0,4 GB por 3 h"),
    "Alta": (23, "para conferências finas; ~1 GB por 3 h"),
}


def _tool(name: str) -> str:
    exe = name + (".exe" if sys.platform == "win32" else "")
    places = []
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        places += [base / "ffmpeg" / exe, Path(sys.executable).parent / "ffmpeg" / exe]
    places.append(Path(__file__).resolve().parents[1] / "ffmpeg" / exe)
    for p in places:
        if p.exists():
            return str(p)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"{name} não encontrado junto do programa.")


def ffmpeg_path() -> str:
    return _tool("ffmpeg")


def ffprobe_path() -> str:
    return _tool("ffprobe")


def _no_window() -> dict:
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


@dataclass
class SourceFile:
    path: str
    duration_ms: int = 0
    width: int = 0
    height: int = 0
    error: str = ""

    @property
    def name(self) -> str:
        return Path(self.path).name


def probe(path: str) -> SourceFile:
    """Lê duração e tamanho do quadro; marca o arquivo com erro se não puder ser lido."""
    sf = SourceFile(path)
    try:
        out = subprocess.run([ffprobe_path(), "-v", "error", "-print_format", "json", "-show_format",
                              "-show_streams", "-select_streams", "v:0", path],
                             capture_output=True, text=True, timeout=120, **_no_window())
        d = json.loads(out.stdout or "{}")
        streams = d.get("streams") or []
        if not streams:
            sf.error = "sem imagem de vídeo (arquivo danificado ou de outro tipo)"
            return sf
        sf.width, sf.height = int(streams[0].get("width", 0)), int(streams[0].get("height", 0))
        dur = float((d.get("format") or {}).get("duration") or 0)
        if dur <= 0:
            sf.error = "não foi possível ler a duração"
        sf.duration_ms = int(round(dur * 1000))
        if out.returncode != 0 and not sf.error:
            sf.error = (out.stderr or "erro de leitura").strip().splitlines()[-1][:200]
    except FileNotFoundError as e:
        sf.error = str(e)
    except Exception as e:
        sf.error = f"erro ao ler: {e}"
    return sf


def natural_key(p: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", Path(p).name)]


@dataclass
class PrepPlan:
    files: list[SourceFile] = field(default_factory=list)
    sync_file: int = 0          # arquivo onde o celular aparece
    sync_pos_ms: int = 0        # posição nesse arquivo
    sync_clock_s: int = 0       # hora mostrada no celular (segundos do dia)
    start_clock_s: int = 6 * 3600
    duration_s: int = 3 * 3600

    def offset_ms(self, i: int) -> int:
        return sum(f.duration_ms for f in self.files[:i])

    def total_ms(self) -> int:
        return sum(f.duration_ms for f in self.files)

    def clock_at_global(self, g_ms: int) -> float:
        return self.sync_clock_s + (g_ms - (self.offset_ms(self.sync_file) + self.sync_pos_ms)) / 1000

    def global_of_clock(self, clock_s: float) -> int:
        return int(round(self.offset_ms(self.sync_file) + self.sync_pos_ms + (clock_s - self.sync_clock_s) * 1000))

    def cut(self) -> tuple[int, int]:
        """(início, fim) em ms na sequência unida."""
        a = self.global_of_clock(self.start_clock_s)
        return a, a + self.duration_s * 1000

    def locate(self, g_ms: int) -> tuple[int, int]:
        """Posição global -> (arquivo, ms dentro dele)."""
        acc = 0
        for i, f in enumerate(self.files):
            if g_ms < acc + f.duration_ms:
                return i, g_ms - acc
            acc += f.duration_ms
        return len(self.files) - 1, self.files[-1].duration_ms if self.files else 0

    def problems(self) -> list[str]:
        out = [f"{f.name}: {f.error}" for f in self.files if f.error]
        if not self.files:
            return ["Nenhum arquivo da câmera."]
        a, b = self.cut()
        if a < 0:
            out.append(f"A filmagem começa depois do início da contagem (faltam {_mmss(-a)} no começo).")
        if b > self.total_ms():
            out.append(f"A filmagem termina antes do fim da contagem (faltam {_mmss(b - self.total_ms())} no final).")
        return out


def _mmss(ms: int) -> str:
    s = abs(int(ms)) // 1000
    return f"{s // 3600:d}h{s % 3600 // 60:02d}min{s % 60:02d}s" if s >= 3600 else f"{s // 60:d}min{s % 60:02d}s"


def hms(s: float) -> str:
    s = int(round(s)) % 86400
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def build_command(plan: PrepPlan, out_path: str, quality: str = "Padrão", keep_audio: bool = False,
                  meta: dict | None = None) -> tuple[list[str], str]:
    """Comando do ffmpeg e o arquivo de lista (concat) que ele usa."""
    a, b = plan.cut()
    a, b = max(a, 0), min(b, plan.total_ms())
    i0, p0 = plan.locate(a)
    i1, _ = plan.locate(max(b - 1, 0))
    used = plan.files[i0:i1 + 1]
    lst = Path(tempfile.gettempdir()) / f"contador_ccv_lista_{os.getpid()}.txt"
    with open(lst, "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for sf in used:
            p = sf.path.replace("'", "'\\''")
            f.write(f"file '{p}'\nduration {sf.duration_ms / 1000:.3f}\n")
    crf = QUALITY.get(quality, QUALITY["Padrão"])[0]
    cmd = [ffmpeg_path(), "-hide_banner", "-nostdin", "-y",
           "-fflags", "+genpts+discardcorrupt", "-err_detect", "ignore_err",
           "-f", "concat", "-safe", "0", "-i", str(lst),
           "-ss", f"{p0 / 1000:.3f}", "-t", f"{(b - a) / 1000:.3f}",
           "-map", "0:v:0", "-vf", "yadif=0:-1:1",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if keep_audio:
        cmd += ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "64k", "-ac", "1"]
    else:
        cmd += ["-an"]
    for k, v in (meta or {}).items():
        cmd += ["-metadata", f"{k}={v}"]
    cmd += ["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", out_path]
    return cmd, str(lst)


def parse_progress(line: str) -> int | None:
    """Linha do -progress -> ms já gravados."""
    if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
        try:
            return int(line.split("=", 1)[1]) // 1000
        except ValueError:
            return None
    return None
