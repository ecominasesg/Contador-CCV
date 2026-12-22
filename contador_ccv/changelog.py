"""Histórico de versões mostrado no programa (clique em "versão x.y.z" no cabeçalho).

A cada versão nova, acrescente um item NO TOPO da lista, em linguagem de quem usa o programa.
"""

CHANGELOG: list[tuple[str, str, list[str]]] = [
    ("0.3.4", "22/12/2026", [
        "Clique em “versão …” no cabeçalho para ver este histórico de versões.",
        "Depois de cada atualização, as novidades aparecem uma vez ao abrir o programa.",
    ]),
    ("0.3.3", "22/12/2026", [
        "Novas velocidades: 6×, 8×, 10× e 12× (as teclas [ ] também passam por elas).",
        "Botão “Trocar vídeo” (acima do croqui), para interseções filmadas de mais de uma posição: troca só "
        "o vídeo e a hora do 1º quadro, mantendo interseção, croqui, movimentos e teclas.",
        "Na troca, os registros já feitos ficam no mesmo horário real e o vídeo novo abre no mesmo horário.",
        "Log de auditoria com a coluna “Vídeo”: mostra de qual vídeo veio cada registro.",
    ]),
    ("0.3.2", "18/12/2026", [
        "Preparar vídeo: ao acertar o relógio, o início é sugerido no próximo quarto de hora "
        "(nunca antes de 06:00 de manhã ou 16:00 à tarde).",
        "O campo “Duração” virou “Fim” (início + 3 h, pode ser alterado).",
        "Aviso no canto inferior direito da tela quando o vídeo fica pronto (ou se der erro).",
    ]),
    ("0.3.1", "17/12/2026", [
        "Montagem guiada: o balão não some mais atrás do vídeo.",
        "Botão “✕ Encerrar montagem” sempre visível no cabeçalho durante a montagem.",
    ]),
    ("0.3.0", "17/12/2026", [
        "Montagem guiada, passo a passo, para Preparar vídeo e Preparar contagem.",
        "Planilha Calc. CCV nova a partir do modelo, com as capas a completar.",
        "Versão do programa no cabeçalho; horários podem ser digitados ou colados inteiros.",
    ]),
    ("0.2.3", "16/12/2026", [
        "Preparar vídeo lê os arquivos .MPG da câmera como uma sequência contínua.",
        "O vídeo gerado é conferido quadro a quadro, com aviso de trechos sem imagem.",
    ]),
    ("0.2.2", "16/12/2026", [
        "Atualização automática mais confiável na rede do escritório, com registro de erros.",
    ]),
    ("0.2.0", "16/12/2026", [
        "Preparar vídeo: une os arquivos da câmera, acerta o relógio pelo celular filmado, corta o período "
        "exato e comprime (cerca de 0,6 GB por 3 h, contra 12 GB do original).",
    ]),
    ("0.1.9", "16/12/2026", [
        "O botão de atualização baixa, instala e reabre o programa sozinho.",
    ]),
    ("0.1.8", "16/12/2026", [
        "Ao abrir uma contagem salva em outro computador, o programa acha o vídeo, o croqui e a planilha "
        "a partir da pasta do arquivo .ccv (mesmo com outra letra de drive).",
    ]),
    ("0.1.6", "16/12/2026", [
        "Ctrl+Y refaz o que foi desfeito.",
        "A exportação grava na própria planilha, sem cópias na pasta, e cria abas novas a partir da aba "
        "“Modelo”.",
    ]),
    ("0.1.5", "11/12/2026", [
        "Log de auditoria: cada toque com hora real, tempo do vídeo, movimento, categoria, tecla e quem contou.",
        "Ao abrir uma contagem, o vídeo volta em 1× e mostra o último veículo registrado.",
    ]),
    ("0.1.4", "11/12/2026", [
        "A contagem guarda o ponto do vídeo e retoma de onde parou.",
    ]),
    ("0.1.3", "10/12/2026", [
        "Etiquetas do croqui maiores, contorno na cor do movimento e ajuste de tamanho (Aa− / Aa+).",
    ]),
    ("0.1.1", "10/12/2026", [
        "Cor das etiquetas, giro e zoom do croqui, giro da câmera e exportação direto na planilha.",
    ]),
    ("0.1.0", "10/12/2026", [
        "Primeira versão: contagem por teclas sobre o vídeo, croqui com movimentos e câmera, "
        "exportação para o Calc. CCV.",
    ]),
]


def html(since: str | None = None) -> str:
    """Histórico em HTML. Com `since`, só as versões mais novas que ela."""
    def key(v: str):
        return tuple(int(x) for x in v.split("."))
    parts = []
    for ver, day, items in CHANGELOG:
        if since and key(ver) <= key(since):
            continue
        lis = "".join(f"<li style='margin-bottom:4px'>{t}</li>" for t in items)
        parts.append(f"<h3 style='margin:14px 0 4px 0'>Versão {ver} <span style='color:#9AA4B2; "
                     f"font-weight:normal; font-size:12px'>· {day}</span></h3><ul style='margin-top:2px'>{lis}</ul>")
    return "".join(parts)
