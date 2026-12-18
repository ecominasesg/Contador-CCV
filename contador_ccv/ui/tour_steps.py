"""Textos e condições da Montagem guiada (revisados com o Guilherme em 16/12/2026).

Cada passo: o que fica aceso (target), quando avança sozinho (done) ou o botão do balão (confirm).
Para mudar um texto, basta editar aqui."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDate
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication, QFormLayout, QWidget

from .tour import Step


def _visible(cls):
    for w in QApplication.topLevelWidgets():
        if isinstance(w, cls) and w.isVisible():
            return w
    return None


def _form_widgets(form: QFormLayout, rows) -> list[QWidget]:
    out = []
    for r in rows:
        for role in (QFormLayout.LabelRole, QFormLayout.FieldRole, QFormLayout.SpanningRole):
            it = form.itemAt(r, role)
            if it is None:
                continue
            if it.widget():
                out.append(it.widget())
            elif it.layout():
                lay = it.layout()
                out += [lay.itemAt(k).widget() for k in range(lay.count()) if lay.itemAt(k).widget()]
    return out


# =====================================================================================
# Preparar vídeo
# =====================================================================================
def video_steps(mw) -> list[Step]:
    def prep():
        p = getattr(mw, "_prep", None)
        try:
            return p if p is not None and p.isVisible() else None
        except RuntimeError:
            return None

    def on(f):
        """Atalho: só avalia se a janela Preparar vídeo estiver aberta."""
        return lambda: (lambda p: f(p) if p else None)(prep())

    s_pos: dict = {}
    s_sync: dict = {}
    s_gen: dict = {}
    s_date: dict = {}

    def date_check():
        p = prep()
        if p and p.date.date() == QDate.currentDate() and not s_date.get("warned"):
            s_date["warned"] = True
            return "A data ainda é a de hoje. Confira se é a data da filmagem; se for mesmo, clique de novo."
        return ""

    def final_check():
        p = prep()
        if not p:
            return ""
        if not p.point.text().strip():
            return "Preencha o Ponto (ex.: DIR.GMV 894 – Int. 05)."
        if not Path(p.folder.text()).is_dir():
            return "A pasta do vídeo final não existe. Use o botão … para escolher."
        return ""

    return [
        Step("Abrir o Preparar vídeo",
             "Vamos preparar o vídeo de um pico, pronto para a contagem. Clique em <b>Preparar vídeo</b>.",
             target=lambda: mw.hdr["Preparar vídeo"], done=lambda: prep() is not None),
        Step("Arquivos da câmera",
             "Clique em <b>Adicionar pasta…</b> e escolha a pasta do pico (ex.: “Pico manhã”). "
             "Todos os arquivos da câmera entram de uma vez.",
             target=on(lambda p: p.files_btns),
             done=lambda: bool(prep() and prep().plan.files and not any(f.error for f in prep().plan.files))),
        Step("Ordem dos arquivos",
             "Confira se os arquivos estão em ordem crescente (M2U00085, 86, 87…). "
             "Se algum estiver fora do lugar, selecione e use <b>↑</b> e <b>↓</b>.",
             target=on(lambda p: [p.listw, p.files_btns, p.total_lbl]), confirm="Está na ordem"),
        Step("Achar a hora filmada",
             "Dê play ou arraste a barra até aparecer o celular ou relógio com a hora. "
             "<b>Pause</b> no quadro em que ela está bem legível.",
             target=on(lambda p: p.preview_box),
             on_enter=lambda: s_pos.update(p=prep().player.position() if prep() else 0),
             done=lambda: bool(prep() and prep().player.playbackState() != QMediaPlayer.PlayingState
                               and prep().player.position() > 0 and prep().player.position() != s_pos.get("p"))),
        Step("Hora registrada",
             "Digite em <b>Hora registrada</b> a hora exatamente como aparece na tela "
             "(dá para selecionar tudo e digitar por cima) e clique em <b>Usar este quadro</b>.",
             target=on(lambda p: [p.sync_box, p.sync_lbl]),
             on_enter=lambda: s_sync.update(n=prep().sync_count if prep() else 0),
             done=lambda: bool(prep() and prep().sync_count > s_sync.get("n", 0))),
        Step("Período de contagem",
             "Confira a <b>data da filmagem</b> (não a de hoje), o período, o início "
             "(já sugerido pelo relógio: o próximo quarto de hora) e o fim (início + 3 h).",
             target=on(lambda p: p.period_box), confirm="Conferido",
             on_enter=lambda: s_date.clear(), check=date_check),
        Step("Conferir o corte",
             "Clique em <b>Ver início</b> e depois em <b>Ver fim</b> e confira as imagens. "
             "Se aparecer aviso de falta de filmagem, chame o coordenador antes de seguir.",
             target=on(lambda p: [p.cut_box, p.cut_lbl, p.problems]),
             done=lambda: bool(prep() and {0, 1} <= prep().seen_cut)),
        Step("Vídeo final",
             "Preencha o <b>Ponto</b> (ex.: “DIR.GMV 894 – Int. 05”) e confira a pasta e o nome do vídeo final.",
             target=on(lambda p: p.final_box), confirm="Pronto", check=final_check),
        Step("Gerar o vídeo",
             "Clique em <b>Gerar vídeo</b>. Pode levar alguns minutos, e esta janela precisa ficar aberta.",
             target=on(lambda p: p.go),
             on_enter=lambda: s_gen.update(n=prep().gen_done if prep() else 0),
             done=lambda: bool(prep() and prep().running())),
        Step("Conferência",
             "Aguarde o fim. Na mensagem final, leia a conferência: se aparecer <b>“Trecho sem imagem”</b>, "
             "o vídeo <b>não</b> vai para a contagem — avise o coordenador.",
             target=on(lambda p: [p.bar, p.eta]),
             done=lambda: (prep() is None and s_gen.get("n") is not None) or
                          bool(prep() and prep().gen_done > s_gen.get("n", 0)),
             waiting="A montagem segue quando a mensagem final for fechada."),
        Step("Montagem concluída",
             "O vídeo está pronto. Para contar, use a <b>Montagem guiada → Preparar contagem</b>.",
             confirm="Concluir"),
    ]


# =====================================================================================
# Preparar contagem
# =====================================================================================
def counting_steps(mw) -> list[Step]:
    from .dialogs import SessionDialog, KeysDialog

    st: dict = {}

    def dlg():
        return _visible(SessionDialog)

    def session_changed():
        return id(mw.session) != st.get("session")

    def mark_session():
        st["session"] = id(mw.session)

    def keys_enter():
        st["keys_seen"] = False

    def keys_done():
        if _visible(KeysDialog):
            st["keys_seen"] = True
            return False
        return st.get("keys_seen", False)

    def test_enter():
        st["ev"] = len(mw.session.events)
        st["undone"] = len(mw.session.undone)

    def test_leave():
        """Zera o teste das teclas: some da contagem e do log de auditoria."""
        n, u = st.get("ev"), st.get("undone")
        if n is None:
            return
        changed = len(mw.session.events) != n or len(mw.session.undone) != u
        del mw.session.events[n:]
        del mw.session.undone[u:]
        mw.redo_stack = []
        if changed:
            mw._changed()
            mw._show_last()
            mw.status.showMessage("Contagens de teste apagadas.", 5000)

    def save_enter():
        st["saved"] = False
        b = mw.hdr["Salvar"]
        if not st.get("save_hooked"):
            b.clicked.connect(lambda: st.__setitem__("saved", True))
            st["save_hooked"] = True

    def cam_enter():
        c = mw.session.camera
        st["cam"] = (round(c.angle, 1), round(c.x, 3), round(c.y, 3))

    def cam_done():
        c = mw.session.camera
        return (round(c.angle, 1), round(c.x, 3), round(c.y, 3)) != st.get("cam")

    def movs_check():
        if not mw.session.movements:
            return "Inclua pelo menos um movimento com + Movimento."
        return ""

    return [
        Step("Nova contagem",
             "Clique em <b>Nova</b> para começar uma contagem. (Se você veio do Preparar vídeo, o botão "
             "“Começar contagem com este vídeo” já abre esta janela com parte dos dados.)",
             target=lambda: mw.hdr["Nova"], on_enter=mark_session,
             done=lambda: dlg() is not None),
        Step("Dados da interseção",
             "Preencha projeto, número e descrição da interseção, data e período. "
             "Em <b>Hora do 1º quadro do vídeo</b>, use o início do corte (ex.: 06:15:00), "
             "e não a hora do celular.",
             target=lambda: _form_widgets(dlg().form, range(0, 6)) if dlg() else None,
             confirm="Seguir",
             jump=lambda: 2 if (dlg() is None and session_changed()) else 0,
             back=lambda: dlg() is None and not session_changed()),
        Step("Vídeo, croqui e contador",
             "Escolha o <b>vídeo</b> preparado e o <b>croqui</b> (figura do relatório) e coloque seu nome em "
             "<b>Contador(a)</b>. Os movimentos podem ficar para depois. Clique em <b>Começar</b> e escolha "
             "onde salvar a contagem.",
             target=lambda: (_form_widgets(dlg().form, range(6, 11)) + [dlg().buttons]) if dlg() else None,
             done=lambda: dlg() is None and session_changed(),
             back=lambda: dlg() is None and not session_changed()),
        Step("Ajustar o croqui",
             "Ajuste o croqui com ↺ ↻, o zoom e <b>Ajustar</b> até a interseção ficar clara. "
             "Se o croqui não apareceu, use <b>Trocar imagem</b>.",
             target=lambda: [mw.croqui_bar, mw.croqui, mw.croqui_img_btn], confirm="Croqui ok"),
        Step("Posição da câmera",
             "Arraste a câmera até o ponto de onde foi feita a filmagem e puxe a <b>bolinha amarela</b> "
             "para girá-la até ficar como na filmagem.",
             target=lambda: mw.croqui, on_enter=cam_enter, done=cam_done),
        Step("Movimentos",
             "Clique em <b>+ Movimento</b> para cada movimento do croqui e arraste cada etiqueta até a "
             "<b>origem</b> dele.",
             target=lambda: [mw.add_mov_btn, mw.croqui], confirm="Movimentos posicionados", check=movs_check),
        Step("Teclas",
             "Clique em <b>Configurar teclas</b> e confira que tecla conta cada movimento e tipo de veículo. "
             "Cada passada conta até 6 movimentos. Feche a janela das teclas para seguir.",
             target=lambda: [mw.keys_btn, mw.slots_panel], on_enter=keys_enter, done=keys_done),
        Step("Controles do vídeo",
             "Use <b>▶</b> e as velocidades para assistir. O relógio e o <b>intervalo de 15 min</b> atual "
             "aparecem ao lado. Dê play para seguir.",
             target=lambda: mw.ctrl_bar,
             done=lambda: mw.player.playbackState() == QMediaPlayer.PlayingState),
        Step("Teste das teclas",
             "Faça um teste com as teclas configuradas: aperte algumas e veja a contagem subir no quadro. "
             "Quando terminar, clique em <b>Seguir</b> — as contagens de teste são apagadas.",
             target=lambda: [mw.table, mw.slots_panel, mw.ctrl_bar], confirm="Seguir",
             on_enter=test_enter, on_leave=test_leave),
        Step("Salvar e exportar",
             "O programa salva sozinho de tempos em tempos, mas use <b>Salvar</b> sempre que parar. "
             "No fim, <b>Exportar Calc. CCV</b> grava na planilha do projeto (ou cria uma nova). "
             "Clique em Salvar para concluir.",
             target=lambda: [mw.hdr["Salvar"], mw.hdr["Exportar Calc. CCV"]], on_enter=save_enter,
             done=lambda: st.get("saved", False)),
        Step("Pronto!",
             "A contagem está preparada. Volte o vídeo ao início do período e bom trabalho.",
             confirm="Concluir"),
    ]
