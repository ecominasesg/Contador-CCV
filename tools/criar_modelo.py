"""Cria uma planilha inicial a partir de um Calc. CCV existente:
mantém capa e abas de interseção, transforma a primeira aba de movimento na aba oculta "Modelo"
(dados zerados) e remove as demais abas de movimento.

    python tools/criar_modelo.py "Calc CCV antigo.xlsx" "Calc CCV - modelo.xlsx"
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lxml import etree
from contador_ccv.export_calc import (Package, _sheet_map, _prepare_clone, MOV_SHEET_RE, NS, CALCCHAIN_TYPE, M)

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
pkg = Package(src)
wb, rels, sheets = _sheet_map(pkg)
ct = pkg.xml("[Content_Types].xml")
movs = [s for s in sheets if MOV_SHEET_RE.match(s["name"])]
if not movs:
    sys.exit("Nenhuma aba de movimento para usar como modelo.")
model, others = movs[0], movs[1:]
names_before = [s["name"] for s in sheets]
dn_parent = wb.find("m:definedNames", NS)
local = []
if dn_parent is not None:
    for dn in list(dn_parent):
        if dn.get("localSheetId") is not None:
            local.append((dn, names_before[int(dn.get("localSheetId"))]))

# remove as outras abas de movimento
rid_of = {r.get("Id"): r for r in rels}
for s in others:
    rid = s["el"].get("{%s}id" % NS["r"])
    s["el"].getparent().remove(s["el"])
    rels.remove(rid_of[rid])
    for o in list(ct):
        if o.get("PartName") == "/" + s["path"]:
            ct.remove(o)
    pkg.delete(s["path"])
    pkg.delete(s["path"].replace("worksheets/", "worksheets/_rels/") + ".rels")
    for dn, owner in list(local):
        if owner == s["name"]:
            dn.getparent().remove(dn); local.remove((dn, owner))

# a primeira vira "Modelo", oculta e zerada, no fim
root = _prepare_clone(pkg.xml(model["path"]))
pkg.put(model["path"], root)
old = model["name"]
model["el"].set("name", "Modelo")
model["el"].set("state", "hidden")
sh = model["el"]; parent = sh.getparent(); parent.remove(sh); parent.append(sh)
for i, (dn, owner) in enumerate(local):
    if owner == old:
        dn.text = dn.text.replace(f"'{old}'", "Modelo")
        local[i] = (dn, "Modelo")
order = [s.get("name") for s in wb.find("m:sheets", NS)]
for dn, owner in local:
    dn.set("localSheetId", str(order.index(owner)))
# só a capa fica selecionada
for s_ in sheets:
    if s_ in others:
        continue
    r_ = pkg.xml(s_["path"]) if s_ is not model else root
    for sv in r_.iter(M + "sheetView"):
        if s_ is sheets[0]:
            sv.set("tabSelected", "1")
        else:
            sv.attrib.pop("tabSelected", None)
    pkg.put(s_["path"], r_)
# a aba ativa precisa ser visível
bv = wb.find("m:bookViews/m:workbookView", NS)
if bv is not None:
    bv.set("activeTab", "0"); bv.attrib.pop("firstSheet", None)
for o in list(ct):
    if o.get("PartName") == "/xl/calcChain.xml":
        ct.remove(o)
for r in list(rels):
    if r.get("Type") == CALCCHAIN_TYPE:
        rels.remove(r)
pkg.delete("xl/calcChain.xml")
calc = wb.find("m:calcPr", NS)
if calc is not None:
    calc.set("fullCalcOnLoad", "1")
pkg.put("xl/workbook.xml", wb); pkg.put("xl/_rels/workbook.xml.rels", rels); pkg.put("[Content_Types].xml", ct)
pkg.save(dst)
print("ok:", order)
