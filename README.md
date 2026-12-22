# Contador CCV

Programa da Ecominas para contagem classificada de veículos (CCV) a partir dos vídeos de campo.
O vídeo é assistido dentro do programa, cada veículo é registrado por tecla e a hora é tirada do
próprio vídeo (hora do 1º quadro + posição). No fim, as contagens são gravadas na planilha
**Calc. CCV** do projeto, uma aba por movimento (`interseção.origem-destino`, ex.: `3.1-3`).

## Preparar vídeo (arquivos da câmera → período de contagem)

**Preparar vídeo** une os arquivos da câmera (ex.: `M2U00031.MPG`, `M2U00032.MPG`…), corta o período
exato e grava um MP4 leve (H.264, ~0,6 GB por 3 h em vez de ~12 GB do MPEG-2 original):

1. Adicione os arquivos (ou a pasta); eles entram em ordem pelo nome. Arquivos com defeito aparecem em
   vermelho logo aqui, antes de gerar.
2. Pare no quadro em que o celular aparece, digite a hora mostrada e clique em **Usar este quadro**.
3. Informe data, início (06:00 ou 16:00 já sugeridos) e duração (3 h). **Ver início/Ver fim** confere o corte.
4. Escolha pasta, nome e qualidade e clique em **Gerar vídeo**. No fim, **Começar contagem com este
   vídeo** já abre a contagem com a hora de início certa.

O vídeo final guarda nos metadados de onde veio (arquivos de origem e acerto do relógio).

## Como usar

1. **Nova** → preencha projeto, nº da interseção, data, período (Manhã = 06:00, Tarde = 16:00,
   ou outro horário), o vídeo, o croqui do relatório e os movimentos (`1-3, 1-4, 2-4…`).
2. No croqui, gire a figura (⟲ ⟳ 90° e ajuste fino) para ficar na mesma posição do vídeo; a roda do
   mouse aproxima e arrastar o fundo move. Arraste cada movimento até a origem e posicione a câmera
   (arraste para mover; puxe a bolinha amarela ou role o mouse sobre ela para girar).
3. Clique num movimento e escolha o slot (A–F) ou a cor da etiqueta (dá para aplicar à aproximação
   toda, para bater com as cores do croqui). Até 6 movimentos por passada.
4. Dê play e conte. Teclas padrão:

   | Slot | Carro | Moto | Ônibus | Caminhão |
   |---|---|---|---|---|
   | A | Q | W | E | R |
   | B | A | S | D | F |
   | C | Z | X | C | V |
   | D | U | I | O | P |
   | E | J | K | L | Ç |
   | F | M | , | . | ; |

   Espaço = play/pausa · ← → = 10 s · [ ] = velocidade (0,25× a 12×) · Ctrl+Z = desfaz o último registro · Ctrl+Y = refaz.
   Tudo pode ser trocado em **Configurar teclas**, com um perfil por contador.
5. Terminada a passada, marque os movimentos como contados (✓), troque os slots e volte o vídeo
   para contar os seguintes. Tudo fica no mesmo arquivo `.ccv`.
6. **Exportar Calc. CCV** → escolha a planilha do projeto. Ela é atualizada no próprio arquivo, sem
   cópias na pasta: abas que já existem são atualizadas e as que faltam são criadas na posição certa
   (depois da aba "Interseção NN"). As abas novas copiam a aba **Modelo** (pode ficar oculta); sem ela,
   copiam a primeira aba de movimento do arquivo. Por segurança, o programa guarda as 20 últimas
   versões anteriores em `%APPDATA%\ContadorCCV\copias_planilhas`.

   Planilha inicial de um projeto: capa + abas "Interseção NN" + aba oculta "Modelo".
   `tools/criar_modelo.py` gera uma a partir de um Calc. CCV antigo.

O programa guarda também o ponto do vídeo: ao abrir a contagem, retoma de onde parou (em 1×) e mostra o último
veículo registrado.

**Log de auditoria** gera uma planilha com cada toque (hora real, tempo do vídeo, intervalo, movimento,
categoria, slot, tecla, quando foi registrado e por quem), o resumo de 15 min para conferir com o Calc. CCV
e os registros desfeitos.
O programa salva sozinho a cada 20 s (no `.ccv` da sessão ou, se ainda não salva, em
`%APPDATA%\ContadorCCV\autosave.ccv`).

### O que vai para a planilha
- Colunas B–E (auto, moto, ônibus, caminhão), linhas 5–68 (06:00 a 22:00), célula F3 (data).
- Só entram movimentos contados nesta sessão (que tiveram slot ou registros). Movimentos só
  marcados com ✓ e nunca colocados num slot aqui não são tocados.
- Fórmulas, formatação, imagens e capa ficam como estão; o Excel recalcula ao abrir.

## Desenvolvimento

```
pip install -r requirements-dev.txt
python run.py                 # abre o programa
python tests/test_model.py    # testes
pyinstaller ContadorCCV.spec  # gera dist/ContadorCCV
```

## Versões e atualização automática

A cada versão, acrescente as novidades no topo de `contador_ccv/changelog.py` (é o que aparece ao clicar em
"versão …" no programa e depois de cada atualização).

1. Altere `__version__` em `contador_ccv/__init__.py`.
2. `git tag v0.2.0 && git push --tags`.
3. O GitHub Actions (`.github/workflows/release.yml`) gera `ContadorCCV-setup-0.2.0.exe` e publica
   a release.

Ao abrir, o programa consulta a fonte indicada em `atualizacao.json` e mostra um botão quando há
versão nova; ao clicar, baixa o instalador, fecha, instala em modo silencioso e reabre sozinho. A consulta ao GitHub sem senha só funciona com releases públicas: deixe este
repositório público ou crie um repositório público só para as releases (o código não contém
dados de clientes). Alternativa: apontar `fonte` para um JSON numa pasta de rede ou SharePoint
(`{"versao": "0.2.0", "url": "...exe"}`).

## Retomar em outro computador

A contagem fica inteira no arquivo `.ccv` (registros, movimentos, croqui, ponto do vídeo). Salve o `.ccv`
na pasta do projeto (rede, OneDrive ou SharePoint sincronizado), junto com o vídeo e o croqui. Em outro
computador, basta abrir o `.ccv`: o programa procura o vídeo, o croqui e a planilha pelo caminho relativo
ao `.ccv` (outra letra de drive ou outro usuário não atrapalham, inclusive em arquivos salvos por versões antigas);
se ainda assim não achar o vídeo, pede para indicá-lo uma vez e procura o croqui e a planilha a partir dele. Só uma pessoa por vez deve abrir cada `.ccv`.

Ficam só no computador (`%APPDATA%\ContadorCCV`): perfis de teclas, cópias de segurança das planilhas e o
salvamento automático de contagens que ainda não foram salvas com nome.

## Interseção filmada de mais de uma posição

Use **Trocar vídeo** (acima do croqui): escolha o vídeo da outra posição e a hora do 1º quadro (vídeos do
Preparar vídeo trazem a hora no nome e ela é preenchida sozinha). Interseção, croqui, movimentos e teclas
continuam iguais; os registros já feitos ficam no mesmo horário real, e o log de auditoria mostra de qual
vídeo veio cada registro. O programa volta ao mesmo horário em que você estava no vídeo anterior.
