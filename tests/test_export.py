import random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contador_ccv.model import Session, Event, CLASSES
from contador_ccv.export_calc import export_session
import openpyxl

def make(inter, movs, seed=1):
    s = Session(project="Teste", intersection=inter, survey_date="2026-08-04", start_time="06:00:00", duration_ms=3*3600*1000)
    random.seed(seed)
    for m in movs: s.add_movement(m)
    for _ in range(2000):
        s.events.append(Event(random.randrange(s.duration_ms), random.choice(movs), random.choice(CLASSES)))
    return s

src = sys.argv[1]; out = Path(sys.argv[2])
s = make(3, ["1-3", "1-4", "3-1"])
print(export_session(s, src, out, backup=False))
s1 = make(1, ["2-2"], seed=2)
print(export_session(s1, out, out, backup=False))
wb = openpyxl.load_workbook(out)
print(wb.sheetnames)
for name, sess, code in [("3.1-3", s, "1-3"), ("1.2-2", s1, "2-2")]:
    ws = wb[name]
    tot = {c: 0 for c in CLASSES}
    for r in range(5, 69):
        for col, c in zip("BCDE", CLASSES):
            tot[c] += ws[f"{col}{r}"].value or 0
    print(name, tot, sess.total_counts(code), tot == sess.total_counts(code), ws["F3"].value, ws["B4"].value, ws["G6"].value)
    # time check: row 5 = 06:00
    first = sess.interval_counts(code, 360)
    print(' 06:00', [ws[f"{c}5"].value for c in "BCDE"], first, ' 08:45', [ws[f"{c}16"].value for c in "BCDE"], sess.interval_counts(code, 525), ws['B17'].value)
