"""Grava as contagens numa planilha Calc. CCV (.xlsx) existente.

A planilha é editada direto no XML do pacote, para não perder nada do modelo
(logotipos, imagens, formatação, fórmulas). Para cada movimento:

* se a aba "<interseção>.<origem>-<destino>" já existe, preenche B5:E68;
* se não existe, copia a primeira aba de movimento do arquivo como modelo,
  renomeia e insere depois das abas da mesma interseção.

Colunas: B auto, C moto, D ônibus, E caminhão. Linha 5 = 06:00, linha 68 = 21:45.
"""
from __future__ import annotations

import copy
import re
import shutil
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path

from lxml import etree

from .model import Session, CLASSES, CALC_FIRST_MIN, CALC_LAST_MIN, INTERVAL_MIN

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}
M = "{%s}" % NS["m"]
R_ID = "{%s}id" % NS["r"]
WS_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
WS_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
CALCCHAIN_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/calcChain"

MOV_SHEET_RE = re.compile(r"^(\d+)\.(\d+)-(\d+)$")
FIRST_ROW = 5
COLS = ["B", "C", "D", "E"]  # carro, moto, ônibus, caminhão


class ExportError(Exception):
    pass


PENDENTE = "(preencher)"
CAPA_MODEL = "Modelo Interseção"
TEMPLATE = Path(__file__).resolve().parent / "modelos" / "Calc CCV - modelo.xlsx"


def _is_mov_model(name: str) -> bool:
    n = name.strip().lower()
    return n.startswith("modelo") and not n.startswith("modelo interse")


def capa_name(intersection: int) -> str:
    return f"Interseção {intersection:02d}"


def _capa_number(name: str) -> int | None:
    m = re.fullmatch(r"Interse[çc][ãa]o 0*(\d+)", name.strip(), re.I)
    return int(m.group(1)) if m else None


def row_for(start_min: int) -> int | None:
    if start_min < CALC_FIRST_MIN or start_min >= CALC_LAST_MIN:
        return None
    return FIRST_ROW + (start_min - CALC_FIRST_MIN) // INTERVAL_MIN


def excel_serial(d: date) -> int:
    return (d - date(1899, 12, 30)).days


class Package:
    def __init__(self, path: Path):
        self.zin = zipfile.ZipFile(path)
        self.files: dict[str, bytes] = {n: self.zin.read(n) for n in self.zin.namelist()}
        self.order = self.zin.namelist()
        self.zin.close()

    def xml(self, name: str):
        return etree.fromstring(self.files[name])

    def put(self, name: str, root) -> None:
        if name not in self.files:
            self.order.append(name)
        self.files[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    def put_bytes(self, name: str, data: bytes) -> None:
        if name not in self.files:
            self.order.append(name)
        self.files[name] = data

    def delete(self, name: str) -> None:
        self.files.pop(name, None)
        if name in self.order:
            self.order.remove(name)

    def save(self, path: Path) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            # [Content_Types].xml primeiro, como o Excel grava
            names = ["[Content_Types].xml"] + [n for n in self.order if n != "[Content_Types].xml"]
            for n in names:
                if n in self.files:
                    z.writestr(n, self.files[n])
        tmp.replace(path)


def _sheet_map(pkg: Package):
    wb = pkg.xml("xl/workbook.xml")
    rels = pkg.xml("xl/_rels/workbook.xml.rels")
    rid_target = {r.get("Id"): r.get("Target") for r in rels}
    sheets = []
    for sh in wb.find("m:sheets", NS):
        target = rid_target[sh.get(R_ID)]
        target = target.lstrip("/")
        if not target.startswith("xl/"):
            target = "xl/" + target
        sheets.append({"name": sh.get("name"), "el": sh, "path": target})
    return wb, rels, sheets


def _set_cell(sheet_root, ref: str, value: float | int | None) -> None:
    """Grava número (ou apaga o valor) mantendo o estilo da célula."""
    col = re.match(r"[A-Z]+", ref).group(0)
    rown = int(ref[len(col):])
    sd = sheet_root.find("m:sheetData", NS)
    row = None
    for r in sd.findall("m:row", NS):
        rn = int(r.get("r"))
        if rn == rown:
            row = r
            break
        if rn > rown:
            row = etree.Element(M + "row", r=str(rown))
            r.addprevious(row)
            break
    if row is None:
        row = etree.SubElement(sd, M + "row", r=str(rown))
    cell = None
    for c in row.findall("m:c", NS):
        cref = c.get("r")
        if cref == ref:
            cell = c
            break
        ccol = re.match(r"[A-Z]+", cref).group(0)
        if (len(ccol), ccol) > (len(col), col):
            cell = etree.Element(M + "c", r=ref)
            c.addprevious(cell)
            break
    if cell is None:
        cell = etree.SubElement(row, M + "c", r=ref)
    for child in list(cell):
        cell.remove(child)
    cell.attrib.pop("t", None)
    if value is not None:
        v = etree.SubElement(cell, M + "v")
        v.text = str(int(value)) if float(value).is_integer() else repr(float(value))


def _set_text(sheet_root, ref: str, text: str) -> None:
    """Grava texto (string embutida) mantendo o estilo da célula."""
    _set_cell(sheet_root, ref, None)
    c = next(c for c in sheet_root.iter(M + "c") if c.get("r") == ref)
    for a in ("cm", "vm"):
        c.attrib.pop(a, None)
    c.set("t", "inlineStr")
    t = etree.SubElement(etree.SubElement(c, M + "is"), M + "t")
    t.text = text


def _set_formula(sheet_root, ref: str, formula: str) -> None:
    _set_cell(sheet_root, ref, None)
    c = next(c for c in sheet_root.iter(M + "c") if c.get("r") == ref)
    for a in ("cm", "vm"):
        c.attrib.pop(a, None)
    etree.SubElement(c, M + "f").text = formula


def _rels_name(part: str) -> str:
    d, f = part.rsplit("/", 1)
    return f"{d}/_rels/{f}.rels"


def _add_sheet_part(pkg: Package, rels, ct, root, rels_bytes: bytes | None) -> tuple[str, str]:
    """Grava uma aba nova no pacote; devolve (caminho, rId)."""
    existing = {n for n in pkg.files if n.startswith("xl/worksheets/sheet")}
    k = 1
    while f"xl/worksheets/sheet{k}.xml" in existing:
        k += 1
    path = f"xl/worksheets/sheet{k}.xml"
    pkg.put(path, root)
    if rels_bytes:
        pkg.put_bytes(_rels_name(path), rels_bytes)
    nums = [int(r.get("Id")[3:]) for r in rels if r.get("Id", "").startswith("rId") and r.get("Id")[3:].isdigit()]
    rid = f"rId{max(nums + [0]) + 1}"
    etree.SubElement(rels, "{%s}Relationship" % NS["pr"], Id=rid, Type=WS_TYPE, Target=f"worksheets/sheet{k}.xml")
    etree.SubElement(ct, "{%s}Override" % NS["ct"], PartName="/" + path, ContentType=WS_CT)
    return path, rid


def _ensure_capa(pkg: Package, wb, rels, ct, sheets: list, local_names: list, session: Session,
                 survey: date | None) -> str | None:
    """Cria a capa "Interseção NN" a partir da aba oculta "Modelo Interseção", se a planilha tiver o
    modelo e ainda não tiver a capa. Os campos que o programa não conhece ficam como "(preencher)"."""
    n = session.intersection
    if any(_capa_number(s["name"]) == n for s in sheets):
        return None
    model = next((s for s in sheets if s["name"].strip().lower() == CAPA_MODEL.lower()), None)
    if model is None:
        return None
    root = copy.deepcopy(pkg.xml(model["path"]))
    uid_attr = "{http://schemas.microsoft.com/office/spreadsheetml/2014/revision}uid"
    if uid_attr in root.attrib:
        root.set(uid_attr, "{%s}" % str(uuid.uuid4()).upper())
    for sv in root.iter(M + "sheetView"):
        sv.attrib.pop("tabSelected", None)
    name = capa_name(n)
    _set_text(root, "B9", f"{name}:")
    _set_text(root, "C9", session.intersection_name or PENDENTE)
    if survey:
        _set_cell(root, "C10", excel_serial(survey))
    _set_text(root, "C12", session.counter_name or PENDENTE)
    rels_name = _rels_name(model["path"])
    path, rid = _add_sheet_part(pkg, rels, ct, root, pkg.files.get(rels_name))
    sheets_el = wb.find("m:sheets", NS)
    new_el = etree.Element(M + "sheet", name=name, sheetId=str(max(int(s.get("sheetId")) for s in sheets_el) + 1))
    new_el.set(R_ID, rid)
    # antes da primeira aba de interseção maior, ou antes das abas de modelo
    before = None
    for el in sheets_el:
        nm = el.get("name")
        cn = _capa_number(nm)
        mm = MOV_SHEET_RE.match(nm)
        num = cn if cn is not None else (int(mm.group(1)) if mm else None)
        if (num is not None and num > n) or nm.strip().lower().startswith("modelo"):
            before = el
            break
    if before is None:
        sheets_el.append(new_el)
    else:
        before.addprevious(new_el)
    dn_parent = wb.find("m:definedNames", NS)
    if dn_parent is not None:
        for dn, owner in list(local_names):
            if owner == model["name"] and dn.get("name") == "_xlnm.Print_Area":
                nd = copy.deepcopy(dn)
                nd.text = dn.text.replace(f"'{model['name']}'", f"'{name}'")
                dn.addnext(nd)
                local_names.append((nd, name))
                break
    sheets.append({"name": name, "el": new_el, "path": path})
    _list_on_capa(pkg, sheets, n, session.intersection_name)
    return name


def _cell_text(pkg: Package, sheet_root, ref: str) -> str | None:
    c = next((c for c in sheet_root.iter(M + "c") if c.get("r") == ref), None)
    if c is None:
        return None
    if c.get("t") == "inlineStr":
        return "".join(t.text or "" for t in c.iter(M + "t"))
    v = c.find("m:v", NS)
    if v is None:
        return None
    if c.get("t") == "s" and "xl/sharedStrings.xml" in pkg.files:
        si = pkg.xml("xl/sharedStrings.xml").findall("m:si", NS)[int(v.text)]
        return "".join(t.text or "" for t in si.iter(M + "t"))
    return v.text


def _list_on_capa(pkg: Package, sheets: list, n: int, desc: str) -> None:
    """Lista "Interseções de análise" da CAPA (linha 22 + N), sem apagar o que já foi editado."""
    capa = next((s for s in sheets if s["name"].strip().upper() == "CAPA"), None)
    if capa is None:
        return
    root = pkg.xml(capa["path"])
    if (_cell_text(pkg, root, "B22") or "").strip().lower() != "interseções de análise":
        return
    r = 22 + n
    cur = _cell_text(pkg, root, f"C{r}")
    if cur and cur != PENDENTE:
        return
    _set_cell(root, f"B{r}", n)
    _set_text(root, f"C{r}", desc or PENDENTE)
    pkg.put(capa["path"], root)


def new_workbook(session: Session, workbook_out: str | Path, template: str | Path | None = None) -> dict:
    """Cria uma planilha Calc. CCV nova a partir do modelo da Ecominas e grava a sessão nela.
    Capa geral e capa da interseção ficam com "(preencher)" onde faltar informação."""
    template = Path(template or TEMPLATE)
    if not template.exists():
        raise ExportError(f"Modelo da planilha não encontrado: {template}")
    workbook_out = Path(workbook_out)
    pkg = Package(template)
    wb, rels, sheets = _sheet_map(pkg)
    capa = next((s for s in sheets if s["name"].strip().upper() == "CAPA"), None)
    if capa:
        root = pkg.xml(capa["path"])
        _set_text(root, "C9", session.project or PENDENTE)
        if session.survey_date:
            _set_cell(root, "C13", excel_serial(date.fromisoformat(session.survey_date)))
        pkg.put(capa["path"], root)
    pkg.save(workbook_out)
    return export_session(session, workbook_out, workbook_out, backup=False)


def _fill_sheet(root, values: dict[int, dict[str, int]], rows_to_write: set[int], survey: date | None) -> None:
    for rown in sorted(rows_to_write):
        cnt = values.get(rown, {c: 0 for c in CLASSES})
        for col, cls in zip(COLS, CLASSES):
            n = cnt.get(cls, 0)
            _set_cell(root, f"{col}{rown}", n if n else None)
    if survey:
        _set_cell(root, "F3", excel_serial(survey))
    # remove valores em cache das fórmulas: o Excel recalcula tudo ao abrir
    for c in root.iter(M + "c"):
        if c.find("m:f", NS) is not None:
            v = c.find("m:v", NS)
            if v is not None:
                c.remove(v)
            if c.get("t") in ("n", "str", "b", "e"):
                c.attrib.pop("t", None)


def _prepare_clone(model_root):
    root = copy.deepcopy(model_root)
    # zera B5:E68
    for r in range(FIRST_ROW, FIRST_ROW + (CALC_LAST_MIN - CALC_FIRST_MIN) // INTERVAL_MIN):
        for col in COLS:
            _set_cell(root, f"{col}{r}", None)
    # nova identidade e sem aba selecionada
    uid_attr = "{http://schemas.microsoft.com/office/spreadsheetml/2014/revision}uid"
    if uid_attr in root.attrib:
        root.set(uid_attr, "{%s}" % str(uuid.uuid4()).upper())
    for sv in root.iter(M + "sheetView"):
        sv.attrib.pop("tabSelected", None)
    return root


def backup_dir() -> Path:
    from .keys import config_dir
    d = config_dir() / "copias_planilhas"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _backup(path: Path, keep: int = 20) -> None:
    """Cópia de segurança fora da pasta do projeto (%APPDATA%/ContadorCCV/copias_planilhas)."""
    from datetime import datetime as _dt
    d = backup_dir()
    shutil.copy2(path, d / f"{path.stem} {_dt.now():%Y-%m-%d %H%M%S}{path.suffix}")
    olds = sorted(d.glob("*.xlsx"), key=lambda p: p.stat().st_mtime)
    for p in olds[:-keep]:
        try:
            p.unlink()
        except OSError:
            pass


def export_session(session: Session, workbook_in: str | Path, workbook_out: str | Path,
                   backup: bool = True) -> dict:
    """Grava a sessão na planilha. Retorna resumo {'atualizadas': [...], 'criadas': [...]}."""
    workbook_in, workbook_out = Path(workbook_in), Path(workbook_out)
    if backup and workbook_out.exists():
        _backup(workbook_out)

    pkg = Package(workbook_in)
    wb, rels, sheets = _sheet_map(pkg)
    by_name = {s["name"]: s for s in sheets}
    # modelo: aba "Modelo" (pode ficar oculta) ou, na falta dela, a primeira aba de movimento
    model = next((s for s in sheets if _is_mov_model(s["name"])), None) \
        or next((s for s in sheets if MOV_SHEET_RE.match(s["name"])), None)
    if model is None:
        raise ExportError("A planilha não tem a aba “Modelo” nem nenhuma aba de movimento (ex.: 1.1-2) "
                          "para servir de modelo às abas novas.")

    survey = date.fromisoformat(session.survey_date) if session.survey_date else None
    counts = session.counts()
    intervals = session.period_intervals()
    rows_period = {r for r in (row_for(m) for m in intervals) if r}
    out_of_range = [m for m in intervals if row_for(m) is None]

    # nomes de abas com localSheetId (área de impressão) antes de mexer na ordem
    dn_parent = wb.find("m:definedNames", NS)
    local_names = []
    if dn_parent is not None:
        for dn in dn_parent:
            if dn.get("localSheetId") is not None:
                local_names.append((dn, sheets[int(dn.get("localSheetId"))]["name"]))

    sheets_el = wb.find("m:sheets", NS)
    ct = pkg.xml("[Content_Types].xml")
    created, updated = [], []
    capa = _ensure_capa(pkg, wb, rels, ct, sheets, local_names, session, survey)
    if capa:
        by_name[capa] = next(s for s in sheets if s["name"] == capa)
        created.append(capa)
    model_root = pkg.xml(model["path"])
    model_rels_name = model["path"].replace("worksheets/", "worksheets/_rels/") + ".rels"

    for code in session.counted_movements():
        name = f"{session.intersection}.{code}"
        mov_counts = counts.get(code, {})
        values = {}
        for start_min, cnt in mov_counts.items():
            r = row_for(start_min)
            if r:
                values[r] = cnt
        if name in by_name:
            root = pkg.xml(by_name[name]["path"])
            _fill_sheet(root, values, rows_period | set(values), survey)
            pkg.put(by_name[name]["path"], root)
            updated.append(name)
            continue

        # ---- nova aba a partir do modelo ----
        root = _prepare_clone(model_root)
        _fill_sheet(root, values, rows_period | set(values), survey)
        existing = {n for n in pkg.files if n.startswith("xl/worksheets/sheet")}
        k = 1
        while f"xl/worksheets/sheet{k}.xml" in existing:
            k += 1
        path = f"xl/worksheets/sheet{k}.xml"
        pkg.put(path, root)
        if model_rels_name in pkg.files:
            pkg.put_bytes(path.replace("worksheets/", "worksheets/_rels/") + ".rels", pkg.files[model_rels_name])
        rid_nums = [int(r.get("Id")[3:]) for r in rels if r.get("Id", "").startswith("rId") and r.get("Id")[3:].isdigit()]
        rid = f"rId{max(rid_nums + [0]) + 1}"
        etree.SubElement(rels, "{%s}Relationship" % NS["pr"], Id=rid, Type=WS_TYPE, Target=f"worksheets/sheet{k}.xml")
        etree.SubElement(ct, "{%s}Override" % NS["ct"], PartName="/" + path, ContentType=WS_CT)
        sheet_id = max(int(s.get("sheetId")) for s in sheets_el) + 1
        new_el = etree.Element(M + "sheet", name=name, sheetId=str(sheet_id))
        new_el.set(R_ID, rid)

        # posição: depois da última aba "<interseção>.*" que venha antes; senão depois de "Interseção NN"
        names_now = [s.get("name") for s in sheets_el]
        anchor = None
        for i, n in enumerate(names_now):
            mm = MOV_SHEET_RE.match(n)
            if mm and int(mm.group(1)) == session.intersection:
                o, d = int(mm.group(2)), int(mm.group(3))
                oo, dd = (int(p) for p in code.split("-"))
                if (o, d) < (oo, dd):
                    anchor = i
        if anchor is None:
            for i, n in enumerate(names_now):
                if re.fullmatch(rf"Interse[çc][ãa]o 0*{session.intersection}", n, re.I):
                    anchor = i
        if anchor is None:
            sheets_el.append(new_el)
        else:
            sheets_el[anchor].addnext(new_el)

        # área de impressão igual à do modelo
        if dn_parent is not None:
            for dn, owner in list(local_names):
                if owner == model["name"] and dn.get("name") == "_xlnm.Print_Area":
                    nd = copy.deepcopy(dn)
                    nd.text = dn.text.replace(f"'{model['name']}'", f"'{name}'")
                    dn.addnext(nd)
                    local_names.append((nd, name))
                    break
        by_name[name] = {"name": name, "el": new_el, "path": path}
        created.append(name)

    # recalcula localSheetId pela nova ordem
    order = [s.get("name") for s in sheets_el]
    for dn, owner in local_names:
        dn.set("localSheetId", str(order.index(owner)))

    # força recálculo ao abrir e remove a cadeia de cálculo (o Excel refaz)
    calc = wb.find("m:calcPr", NS)
    if calc is None:
        calc = etree.SubElement(wb, M + "calcPr")
    calc.set("fullCalcOnLoad", "1")
    for r in list(rels):
        if r.get("Type") == CALCCHAIN_TYPE:
            rels.remove(r)
    for o in list(ct):
        if o.get("PartName") == "/xl/calcChain.xml":
            ct.remove(o)
    pkg.delete("xl/calcChain.xml")

    pkg.put("xl/workbook.xml", wb)
    pkg.put("xl/_rels/workbook.xml.rels", rels)
    pkg.put("[Content_Types].xml", ct)
    pkg.save(workbook_out)
    return {"criadas": created, "atualizadas": updated, "capa": capa,
            "fora_da_planilha": [f"{m // 60:02d}:{m % 60:02d}" for m in out_of_range]}
