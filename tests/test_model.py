"""Testes sem interface: tempo -> intervalo, salvar/abrir sessão e exportação para um Calc. CCV mínimo."""
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl
from contador_ccv.model import Session, Event, CLASSES
from contador_ccv.export_calc import export_session, row_for
from contador_ccv.keys import KeyProfile, PRESETS


def make_template(path: Path):
    wb = openpyxl.Workbook()
    wb.active.title = "CAPA"
    wb.create_sheet("Interseção 01")
    ws = wb.create_sheet("1.1-2")
    ws["A4"], ws["B4"], ws["C4"], ws["D4"], ws["E4"] = "Hora", "Auto", "Moto", "Ônibus", "Caminhão"
    for r in range(5, 69):
        m = 360 + (r - 5) * 15
        ws[f"A{r}"] = f"{m // 60:02d}:{m % 60:02d}"
        ws[f"F{r}"] = f"=SUM(B{r}:E{r})"
        ws[f"G{r}"] = f"=B{r}+(C{r}*0.5)+(D{r}*2.25)+(E{r}*2)"
    ws["B5"] = 99  # dado de exemplo que precisa ser apagado na cópia
    wb.create_sheet("Interseção 02")
    wb.save(path)


def test_all():
    s = Session(intersection=2, survey_date="2026-08-04", start_time="16:00:00", duration_ms=3 * 3600 * 1000)
    assert s.interval_start_min(0) == 16 * 60
    assert s.interval_start_min(15 * 60 * 1000 - 1) == 16 * 60
    assert s.interval_start_min(15 * 60 * 1000) == 16 * 60 + 15
    assert len(s.period_intervals()) == 12
    assert row_for(6 * 60) == 5 and row_for(21 * 60 + 45) == 68 and row_for(22 * 60) is None

    for c in ["1-3", "2-1", "3-2"]:
        s.add_movement(c)
    s.assign("A", "1-3"); s.assign("B", "2-1"); s.assign("C", "3-2")
    random.seed(0)
    for _ in range(500):
        s.events.append(Event(random.randrange(s.duration_ms), random.choice(["1-3", "2-1"]), random.choice(CLASSES)))

    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        s.save(d / "s.ccv")
        s2 = Session.load(d / "s.ccv")
        assert len(s2.events) == 500 and s2.slots["A"] == "1-3"

        make_template(d / "calc.xlsx")
        res = export_session(s, d / "calc.xlsx", d / "out.xlsx", backup=False)
        assert sorted(res["criadas"]) == ["2.1-3", "2.2-1", "2.3-2"], res
        wb = openpyxl.load_workbook(d / "out.xlsx")
        names = wb.sheetnames
        assert names.index("2.1-3") > names.index("Interseção 02"), names
        ws = wb["2.1-3"]
        assert ws["B5"].value is None  # cópia do modelo zerada; 16h00 está na linha 45
        tot = {c: sum((ws[f"{col}{r}"].value or 0) for r in range(5, 69)) for col, c in zip("BCDE", CLASSES)}
        assert tot == s.total_counts("1-3"), (tot, s.total_counts("1-3"))
        r16 = row_for(16 * 60)
        assert [ws[f"{c}{r16}"].value or 0 for c in "BCDE"] == list(s.interval_counts("1-3", 960).values())
        # movimento com slot mas sem veículos sai com zeros (células vazias), não fica de fora
        assert "2.3-2" in names

    p = KeyProfile()
    assert p.lookup("q") == ("A", "carro") and p.lookup("Ç") == ("E", "caminhao") and p.lookup(";") == ("F", "caminhao")
    assert not p.conflicts()
    assert set(PRESETS["2 movimentos"]) == {"A", "B"}
    print("ok")


if __name__ == "__main__":
    test_all()
