"""Log de auditoria: planilha com cada toque (hora real x tempo de vídeo)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from . import __version__
from .model import Session, CLASSES, CLASS_LABELS, UVP, fmt_hm

HEAD_FILL = PatternFill("solid", fgColor="1F2937")
HEAD_FONT = Font(bold=True, color="FFFFFF")


def _vt(ms: int) -> str:
    ms = max(int(ms), 0)
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d}.{ms % 1000:03d}"


def _reg(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return iso or ""


def _table(ws, header: list[str], rows: list[list], widths: list[int]):
    ws.append(header)
    for c in ws[1]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions


def export_log(s: Session, path: str | Path) -> dict:
    wb = Workbook()

    # ----- Sessão -----
    ws = wb.active
    ws.title = "Sessão"
    info = [
        ("Projeto", s.project), ("Interseção", s.intersection), ("Descrição", s.intersection_name),
        ("Data da filmagem", s.survey_date), ("Período", s.period), ("Hora do 1º quadro", s.start_time),
        ("Vídeo", s.video_path), ("Duração do vídeo", _vt(s.duration_ms)[:8]),
        ("Contador(a)", s.counter_name), ("Arquivo da contagem", s.file_path),
        ("Registros válidos", len(s.events)), ("Registros desfeitos", len(s.undone)),
        ("Gerado em", datetime.now().strftime("%d/%m/%Y %H:%M")), ("Programa", f"Contador CCV {__version__}"),
    ]
    for k, v in info:
        ws.append([k, v])
        ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 70

    # ----- Registros (um por toque) -----
    ws = wb.create_sheet("Registros")
    order = sorted(range(len(s.events)), key=lambda i: (s.events[i].t_ms, i))
    rows = []
    for n, i in enumerate(order, start=1):
        e = s.events[i]
        iv = s.interval_start_min(e.t_ms)
        vt = e.video_ms if e.video_ms >= 0 else e.t_ms
        rows.append([n, i + 1, s.clock_at(e.t_ms).strftime("%H:%M:%S"), _vt(vt), e.video or Path(s.video_path).name,
                     f"{fmt_hm(iv)}–{fmt_hm(iv + 15)}", f"{s.intersection}.{e.mov}", e.mov,
                     CLASS_LABELS[e.cls], e.slot, e.key, _reg(e.registered_at), e.counter])
    _table(ws, ["Nº", "Ordem do toque", "Hora real", "Tempo do vídeo", "Vídeo", "Intervalo", "Aba Calc. CCV",
                "Movimento", "Categoria", "Slot", "Tecla", "Registrado em", "Contador(a)"],
           rows, [7, 10, 11, 15, 28, 14, 13, 11, 12, 6, 7, 20, 18])

    # ----- Resumo 15 min (confere com o Calc. CCV) -----
    ws = wb.create_sheet("Resumo 15 min")
    counts = s.counts()
    rows = []
    for mov in sorted(counts, key=lambda c: tuple(int(p) for p in c.split("-"))):
        for iv in sorted(counts[mov]):
            c = counts[mov][iv]
            tot = sum(c.values())
            uvp = sum(c[k] * UVP[k] for k in CLASSES)
            rows.append([f"{s.intersection}.{mov}", f"{fmt_hm(iv)}–{fmt_hm(iv + 15)}"] +
                        [c[k] for k in CLASSES] + [tot, uvp])
    _table(ws, ["Aba Calc. CCV", "Intervalo"] + [CLASS_LABELS[k] for k in CLASSES] + ["Total", "UVP"],
           rows, [14, 14, 9, 9, 9, 10, 9, 9])

    # ----- Desfeitos -----
    ws = wb.create_sheet("Desfeitos")
    rows = [[n, s.clock_at(e.t_ms).strftime("%H:%M:%S"), _vt(e.video_ms if e.video_ms >= 0 else e.t_ms),
             e.video, e.mov, CLASS_LABELS[e.cls], e.slot, e.key,
             _reg(e.registered_at), _reg(e.undone_at), e.counter] for n, e in enumerate(s.undone, start=1)]
    _table(ws, ["Nº", "Hora real", "Tempo do vídeo", "Vídeo", "Movimento", "Categoria", "Slot", "Tecla",
                "Registrado em", "Desfeito em", "Contador(a)"], rows, [6, 11, 15, 28, 11, 12, 6, 7, 20, 20, 18])

    wb.save(path)
    return {"registros": len(s.events), "desfeitos": len(s.undone)}
