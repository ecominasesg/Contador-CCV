"""Verificação de nova versão.

O endereço vem de `atualizacao.json` ao lado do executável (ou na pasta de
configuração), no formato {"fonte": "..."}. A fonte pode ser:

* "github:dono/repositorio"  -> última release do GitHub (repositório público
  ou repositório só de releases);
* um endereço http(s) ou caminho de rede para um JSON
  {"versao": "0.2.0", "url": "https://.../ContadorCCV-setup.exe", "notas": "..."}.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from . import __version__
from .keys import config_dir


DEFAULT_SOURCE = "github:ecominasesg/Contador-CCV"


def _source() -> str | None:
    places = [config_dir() / "atualizacao.json"]          # permite trocar a fonte sem reinstalar
    if getattr(sys, "frozen", False):
        places.append(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "atualizacao.json")
        places.append(Path(sys.executable).parent / "atualizacao.json")
    else:
        places.append(Path(__file__).resolve().parents[1] / "atualizacao.json")
    for p in places:
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8")).get("fonte") or DEFAULT_SOURCE
            except Exception:
                pass
    return DEFAULT_SOURCE


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in v.lstrip("vV").split(".") if x.isdigit())


def check(timeout: float = 6.0) -> dict | None:
    """Retorna {'versao', 'url', 'notas'} se houver versão mais nova; senão None."""
    src = _source()
    if not src:
        return None
    try:
        if src.startswith("github:"):
            repo = src.split(":", 1)[1]
            req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                         headers={"Accept": "application/vnd.github+json", "User-Agent": "ContadorCCV"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
            info = {"versao": d.get("tag_name", ""), "url": d.get("html_url", ""), "notas": d.get("body", "")}
            for a in d.get("assets", []):
                if a.get("name", "").lower().endswith(".exe"):
                    info["url"] = a.get("browser_download_url", info["url"])
        elif src.startswith(("http://", "https://")):
            with urllib.request.urlopen(src, timeout=timeout) as r:
                info = json.load(r)
        else:
            info = json.loads(Path(src).read_text(encoding="utf-8"))
        if info.get("versao") and _ver(info["versao"]) > _ver(__version__):
            return info
    except Exception:
        return None
    return None


def download(url: str, dest: Path, progress=None, timeout: float = 30.0) -> Path:
    """Baixa o instalador; progress(baixados, total) é chamado durante o download."""
    req = urllib.request.Request(url, headers={"User-Agent": "ContadorCCV", "Accept": "application/octet-stream"})
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    tmp.replace(dest)
    return dest


def run_installer(path: Path) -> None:
    """Executa o instalador em modo silencioso; ele fecha, atualiza e reabre o programa."""
    import subprocess
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                     creationflags=flags, close_fds=True)
