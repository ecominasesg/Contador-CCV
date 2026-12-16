"""Gera o modelo que o programa usa para criar planilhas Calc. CCV novas
(contador_ccv/modelos/Calc CCV - modelo.xlsx) a partir de um Calc. CCV existente.

    python tools/gerar_modelo_padrao.py "CLI.CalcCCV.xlsx"

Resultado:
* CAPA sem mapa e com Cliente / Filmagens / Local como "(preencher)";
* aba oculta "Modelo Interseção" (capa da interseção sem fotos, campos do projeto como "(preencher)"),
  copiada pelo programa para cada "Interseção NN" nova;
* aba oculta "Modelo" (aba de movimento zerada, empreendimento e endereço puxados da CAPA);
* nenhuma outra aba de interseção ou de movimento.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from contador_ccv.export_calc import (Package, _sheet_map, _set_text, _set_formula, _set_cell, _rels_name,  # noqa: E402
                                      NS, M, R_ID, MOV_SHEET_RE, CAPA_MODEL, PENDENTE)

DRAWING_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"

src = Path(sys.argv[1])
dst = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "contador_ccv" / "modelos" / "Calc CCV - modelo.xlsx"
dst.parent.mkdir(parents=True, exist_ok=True)

# 1) capa + abas de interseção + "Modelo" oculto (ferramenta já existente)
tmp = Path(tempfile.gettempdir()) / "calc_ccv_modelo_intermediario.xlsx"
subprocess.run([sys.executable, str(ROOT / "tools" / "criar_modelo.py"), str(src), str(tmp)], check=True)

pkg = Package(tmp)
wb, rels, sheets = _sheet_map(pkg)
ct = pkg.xml("[Content_Types].xml")
names = [s["name"] for s in sheets]
local = []
dn_parent = wb.find("m:definedNames", NS)
if dn_parent is not None:
    for dn in list(dn_parent):
        if dn.get("localSheetId") is not None:
            local.append((dn, names[int(dn.get("localSheetId"))]))


def drop_drawings(sheet):
    """Tira imagens/desenhos da aba (mapa da capa, fotos das interseções)."""
    root = pkg.xml(sheet["path"])
    rn = _rels_name(sheet["path"])
    if rn not in pkg.files:
        return root
    srels = pkg.xml(rn)
    for r in list(srels):
        if r.get("Type") == DRAWING_TYPE:
            part = "xl/" + r.get("Target").replace("../", "")
            pkg.delete(part)
            pkg.delete(_rels_name(part))
            for o in list(ct):
                if o.get("PartName") == "/" + part:
                    ct.remove(o)
            for d in root.findall("m:drawing", NS):
                if d.get(R_ID) == r.get("Id"):
                    root.remove(d)
            srels.remove(r)
    pkg.put(rn, srels)
    return root


def remove_sheet(sheet):
    rid_of = {r.get("Id"): r for r in rels}
    drop_drawings(sheet)
    sheet["el"].getparent().remove(sheet["el"])
    rels.remove(rid_of[sheet["el"].get(R_ID)])
    for o in list(ct):
        if o.get("PartName") == "/" + sheet["path"]:
            ct.remove(o)
    pkg.delete(sheet["path"])
    pkg.delete(_rels_name(sheet["path"]))
    for dn, owner in list(local):
        if owner == sheet["name"]:
            dn.getparent().remove(dn)
            local.remove((dn, owner))


capas = [s for s in sheets if re.fullmatch(r"Interse[çc][ãa]o 0*\d+", s["name"], re.I)]
if not capas:
    sys.exit("Sem aba 'Interseção NN' para usar como modelo de capa.")
first, extra = capas[0], capas[1:]
for s in extra:
    remove_sheet(s)

# capa geral
capa = next(s for s in sheets if s["name"].strip().upper() == "CAPA")
root = drop_drawings(capa)
for ref in ("C9", "C13", "C14"):
    _set_text(root, ref, PENDENTE)
for r in range(23, 41):  # lista "Interseções de análise": o programa preenche ao criar cada capa
    for col in "BC":
        _set_cell(root, f"{col}{r}", None)
pkg.put(capa["path"], root)

# modelo de capa da interseção (oculto, no fim, antes do "Modelo")
root = drop_drawings(first)
_set_text(root, "B9", "Interseção NN:")
for ref in ("C9", "C10", "C12"):
    _set_text(root, ref, PENDENTE)
for sv in root.iter(M + "sheetView"):
    sv.attrib.pop("tabSelected", None)
pkg.put(first["path"], root)
old = first["name"]
first["el"].set("name", CAPA_MODEL)
first["el"].set("state", "hidden")
sheets_el = wb.find("m:sheets", NS)
sheets_el.remove(first["el"])
mov_model = next(el for el in sheets_el if el.get("name") == "Modelo")
mov_model.addprevious(first["el"])
for i, (dn, owner) in enumerate(local):
    if owner == old:
        dn.text = dn.text.replace(f"'{old}'", f"'{CAPA_MODEL}'")
        local[i] = (dn, CAPA_MODEL)

# aba de movimento modelo: empreendimento e endereço vêm da capa
mm = next(s for s in sheets if s["name"] == "Modelo")
root = pkg.xml(mm["path"])
_set_formula(root, "C1", "CAPA!C9")
_set_formula(root, "F2", "CAPA!C14")
_set_cell(root, "F3", None)
pkg.put(mm["path"], root)

order = [el.get("name") for el in sheets_el]
for dn, owner in local:
    dn.set("localSheetId", str(order.index(owner)))
leftover = [n for n in order if MOV_SHEET_RE.match(n)]
assert not leftover, leftover

# mídia que ninguém mais usa
used = set()
for n, data in pkg.files.items():
    if n.endswith(".rels"):
        for t in re.findall(rb'Target="([^"]+)"', data):
            used.add(t.decode().split("/")[-1])
for n in list(pkg.files):
    if n.startswith("xl/media/") and n.split("/")[-1] not in used:
        pkg.delete(n)

pkg.put("xl/workbook.xml", wb)
pkg.put("xl/_rels/workbook.xml.rels", rels)
pkg.put("[Content_Types].xml", ct)
pkg.save(dst)
print("modelo:", dst, order)
