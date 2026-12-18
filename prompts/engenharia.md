# Engenharia de software do tutor — prompt geral

> **Como usar:** diga "rode `prompts/engenharia.md`" (ou cole este arquivo). Serve para qualquer data: nada aqui
> está preso a uma rodada passada. Para apontar algo, preencha **"Pistas desta vez"** no fim antes de rodar.
> Se o pedido disser **"só propor"**, não aplique nada: tudo vira relatório.
>
> **Diferença para `prompts/auditoria.md`:** a auditoria caça **bugs de comportamento** e propõe **features**.
> Este prompt cuida da **engenharia**: o tutor continua fazendo exatamente o que faz hoje, mas com testes mais
> rápidos e confiáveis, dados que não se corrompem, código mais fácil de mudar e problemas que aparecem cedo.
> Bug de comportamento achado no caminho vira achado (com evidência) para a auditoria; não se corrige aqui,
> salvo se a correção for parte direta de uma melhoria (ex.: o teste novo revelou o bug).

Faça uma rodada de **melhoria de engenharia de software** do tutor de piano em
`/home/user_poc/piano_learning/tutor/`, em três tempos: **investigar** (medir antes de opinar), **propor**
(cada ideia com evidência, valor, esforço e risco) e **aplicar** o que for seguro, um commit por melhoria.

## Regras que valem acima de tudo
- **Nada sai desta máquina** (regra global em `~/.claude/CLAUDE.md`). Pesquisa na web só com termos genéricos
  (ex.: "python os.replace atomic windows"), nunca com nomes de arquivos, trechos de código, números ou dados do
  aluno. Pode baixar ferramentas públicas de desenvolvimento (ex.: `pip install ruff` numa venv **no
  scratchpad**) para investigar. Nada de publicar, Artifact, gist, upload, agente remoto ou sessão na nuvem.
  Relatório só como arquivo local.
- **O comportamento não muda.** Refatoração é refatoração: mesmos comandos, mesmas opções, mesmas saídas, mesmos
  formatos de arquivo, mesmas mensagens para o aluno. Toda mudança visível ao aluno ou ao professor é **feature**
  e fica como proposta (com o porquê). Exceção: mensagens de erro que hoje escondem a causa podem ficar mais
  claras.
- **Dois Pythons.** Os comandos com piano, a página e a gravação da aula rodam no **Python do Windows**
  (Anaconda, `python_windows` em `config.json`, hoje 3.11, com `mido` + `python-rtmidi`); o resto roda no
  `python3` do WSL (hoje 3.12) e a busca na `.venv-busca`. Código compartilhado precisa funcionar nos dois.
  **Não acrescente dependência ao Python do Windows** sem o ok do aluno; em `scripts/` só biblioteca padrão
  (fora a busca). Ferramenta de desenvolvimento nova (linter etc.) é opcional para rodar: o `./verificar.sh`
  não pode passar a depender dela sem decisão do aluno.
- **Não atrapalhe uma aula.** Antes de qualquer coisa que use o piano ou a página, rode `./piano aula status` e
  `./piano professor status`. Aula gravando ou plano em andamento → só leitura e análise estática; não encerre
  página nem processo que você não abriu.
- **Registro de aula é histórico.** Não edite, mova nem apague gravações (`gravacoes/`), históricos e resumos de
  aulas dadas, planos executados, conversas, `progresso.json` (só por `./piano progresso …`) e `memoria.db`
  (só por `./piano memoria|reconstruir`). Migração de formato de arquivo de aula = proposta, nunca aplicada aqui.
- **O teste é a rede de segurança.** Nenhum teste é removido, pulado ou afrouxado (tolerância, critério,
  limite de tempo) sem decisão do aluno. Teste instável se conserta pela causa, não pela tolerância.
- Tudo que **grava** roda numa **cópia do `tutor/` no scratchpad** (sem `modelos/`, `.venv-busca/`,
  `backups/`, `logs/`: link simbólico onde precisar), com `--simular` quando for a página.
- `../musicas/` é só leitura; `../midi_from_video/` e `../validacao_audio/` estão **fora do escopo**.
- Cada achado e cada proposta levam **evidência exata**: `arquivo:linha`, comando e saída, número medido.

## Passo 0 — Ponto de partida
1. Leia `CLAUDE.md` (regras, mapa da pasta, "Problemas comuns"), `README.md`, `verificar.sh`, o atalho `piano`,
   e as memórias (`~/.claude/projects/-home-user-poc-piano-learning/memory/`), em especial as de armadilhas do
   ambiente e de commit.
2. Abra o **relatório de engenharia mais recente** (`auditoria/*-engenharia.html`), se houver, e dê o status de
   cada proposta (aplicada · continua · piorou · descartada pelo aluno). Abra também o **relatório de auditoria
   mais recente** (`auditoria/AAAA-MM-DD.html`): os achados e perspectivas de **manutenção** (testes lentos ou
   instáveis, verificação, observabilidade, organização) entram aqui.
3. `git log` desde o último relatório e `git status`: mudanças não commitadas que não são suas ficam fora dos
   seus commits (anote no relatório).
4. **Linha de base**: `./verificar.sh` com o tempo total (`time`). Se não passa, o primeiro item é esse.

## Parte 1 — Investigação (meça antes de opinar)

### A. Rede de segurança: testes e verificação
- **Tempo**: total do `./verificar.sh` e por teste (rode cada função de `TESTES` de `scripts/testes.py` com
  cronômetro numa cópia). Os 10 mais lentos e por quê (esperas fixas com `sleep`, servidor subindo, tempo real).
- **Instabilidade**: rode a suíte várias vezes, inclusive com a máquina ocupada (ex.: um `./piano memoria`
  numa cópia rodando junto). Teste que falha ao acaso: ache a causa (tempo real, GIL, porta, ordem, relógio).
- **Seleção e diagnóstico**: dá para rodar um teste pelo nome? Ver o tempo de cada um? Parar na 1ª falha?
- **Isolamento**: algum teste escreve no `tutor/` de verdade? (compare `git status` e as datas de
  `gravacoes/`, `memoria.db`, `progresso.json`, `catalogo/` antes e depois de uma rodada.) Quantos globais de
  módulo os testes precisam trocar para isolar a pasta (ex.: `RAIZ`, `GRAV`, `PLANOS` em cada módulo)?
  Esquecer um deles escreve nos dados do aluno?
- **Cobertura por módulo**: para cada `scripts/*.py` e `web/*.js`, quais testes o exercitam; o que não tem teste
  nenhum. Priorize pelo risco (avaliação, gravação, progresso) e não pelo tamanho.
- **Os dois Pythons**: o `./verificar.sh` só roda no Python do WSL? O que garante que o código importa e roda
  no Python do Windows (versão menor, sem as mesmas bibliotecas)? Compile e importe os módulos com ele.

### B. Integridade dos dados
- Toda escrita de arquivo persistente (`write_text`, `json.dump`, `open(..., "w")`, SQLite): gravações,
  sessões, `ultimo.txt`, `progresso.json`/`.md`, `config.json`, planos, catálogo, resumos, `.servidor.json`.
  Para cada uma: é **atômica** (temporário + `os.replace`)? O que acontece se o processo cair no meio
  (arquivo vazio ou JSON pela metade)? Reescreve um registro **existente** (pior caso: corrompe o histórico)?
- **Concorrência**: dois processos podem escrever o mesmo arquivo (página no Windows + terminal no WSL;
  pós-aula; `memoria`)? Há trava? O que perde?
- **Leitura defensiva**: um JSON quebrado em `gravacoes/` derruba `resumo`, `ultimo`, a página, a memória?
- Codificação e fim de linha consistentes (`utf-8`, `newline="\n"`), já que Windows e WSL escrevem na mesma pasta.

### C. Estrutura do código
- Tamanho de módulo e de função (liste as funções com mais de ~80 linhas), importações circulares
  (`piano` ↔ `aula` ↔ `web`), estado global (ganchos como `AO_SALVAR`, caminhos duplicados em vários módulos),
  `sys.path.insert` espalhado.
- **Duplicação**: leitura de `config.json`, ler/gravar JSON, caminhos da raiz, datas, `slug`, formatação de
  relatório. Conte as cópias e onde divergem (divergência entre cópias é bug esperando para acontecer).
- **Código morto**: funções, opções e ramos que nada chama. Use um linter numa venv do scratchpad (ex.:
  `ruff check --select F,B,E9 scripts/`) e confira cada aviso à mão antes de reportar.
- `web/`: tamanho do `app.js`, o que é testado em `web/testes.js` e o que só se vê no navegador.

### D. Erros e observabilidade
- `except Exception` (e `except: pass`): liste e classifique — **certo** (gancho que não pode derrubar a
  gravação), **perigoso** (engole falha que muda resultado ou perde dado sem rastro) ou **indiferente**.
- Onde uma falha deixa rastro (`logs/`)? Um problema na aula pode ser diagnosticado depois?
- Mensagens de erro dizem a causa e o que fazer?

### E. Ferramentas de quem mantém
- Documentação × código: os comandos e opções citados nos `.md` e memórias existem? (A auditoria confere à mão;
  um teste automático evitaria a deriva.) Lista de comandos que rodam no Windows aparece em mais de um lugar?
- Ambiente reproduzível: dá para recriar as venvs e o Python do Windows só com o que está no repositório
  (`requirements-*.txt`, README)? O que falta anotar?
- Organização da pasta: documentos de projeto, prompts executados, arquivos gerados no lugar certo
  (sem mover registro de aula).

### F. Segurança local (rápido: a auditoria cobre o resto)
- Servidor só em `127.0.0.1` com checagem de `Host`; endpoints que recebem caminho recusam `..` e caminho
  absoluto; nenhum `shell=True`, `eval`/`exec` com dado de fora; nenhuma chamada de rede para fora.

## Parte 2 — Propostas
Para cada proposta: **problema** (com a evidência da Parte 1) · **proposta** · **valor** (alto/médio/baixo) ·
**esforço** (P/M/G) · **risco** (o que pode quebrar; Windows × WSL; aula) · **como verificar** (teste ou
comparação de saída).

Classifique cada uma:
| Classe | Critério | O que você faz |
|---|---|---|
| ✅ **Aplicar agora** | Valor alto ou médio, esforço P ou M, **sem mudança visível**, reversível, verificável por teste ou por comparação de saída | Aplica (Parte 3) |
| 📋 **Propor** | Esforço G (ex.: dividir um módulo grande), muda comportamento ou formato de arquivo, dependência nova, ou precisa de decisão do aluno | Só reporta, com mini-brief |
| 🗑 **Descartar** | Custo maior que o valor, ou contra uma decisão já tomada | Diz por quê, numa linha |

**Ordem de aplicação**: primeiro o que deixa o `./verificar.sh` **rápido e confiável** (todo o resto depende
dele), depois **integridade dos dados**, depois **estrutura** e **ferramentas**. Respeite decisões já tomadas
(memórias, relatórios anteriores, `memory/ideias-descartadas.md`).

## Parte 3 — Aplicar
1. **Uma melhoria = um commit** (regra do `CLAUDE.md`), só com os arquivos dela, depois de `./verificar.sh`
   passar. Mensagem em português: `engenharia AAAA-MM-DD: <o que melhorou>`. Sem push (não há remoto).
2. **Teste primeiro** quando couber: o teste novo falha antes e passa depois (ex.: escrita interrompida não deixa
   JSON pela metade; teste instável reproduzido de forma determinística).
3. **Refatoração prova que não mudou nada**: além do `./verificar.sh`, rode na cópia os comandos afetados antes e
   depois e compare as saídas (ex.: `./piano resumo --desde …`, `./piano ultimo --json`, `./piano progresso md`,
   `./piano catalogo`, `./piano memoria`, `./piano planos --validar`). Diferença = não é refatoração.
4. **Código que roda no Windows**: compile e importe com o Python do Windows antes do commit. Se a mudança toca a
   página ou o MIDI, rode os testes da página simulada; o que só dá para ver com o piano vai para "Não verificado".
5. Mudou o jeito de trabalhar (opção nova em `testes.py`, `verificar.sh` novo, helper novo que todo módulo deve
   usar)? Atualize no mesmo commit o `CLAUDE.md` ("Problemas comuns"), o `README.md` e a memória de armadilhas,
   se ela citar o jeito antigo.
6. **Sem big-bang**: nada de reescrever um módulo inteiro numa tacada. Mudança grande vira passos pequenos, cada um
   com o verificar verde — ou vira proposta 📋.
7. Se o `./verificar.sh` quebrar e a causa não for clara em pouco tempo, desfaça (`git checkout -- <arquivos>`) e
   rebaixe a melhoria para 📋, explicando por quê.

## Entrega
- **Relatório HTML local** em `tutor/auditoria/AAAA-MM-DD-engenharia.html` (data do dia; se já existir, sufixo
  `-2`). Página simples, sem recursos externos (nada de CDN ou fonte da web), com:
  1. resumo no topo: **métricas antes × depois** (tempo do `./verificar.sh`, nº de testes, testes instáveis,
     escritas não atômicas, cópias de código duplicado, avisos do linter), nº de melhorias aplicadas e propostas;
  2. status das propostas do relatório de engenharia anterior (e das de manutenção da última auditoria);
  3. o que foi investigado (Parte 1), com os números;
  4. ✅ aplicadas: o que mudou, por quê, hash do commit, como foi verificado;
  5. 📋 propostas com valor/esforço/risco e um **mini-brief pronto para virar prompt** nas 3 mais valiosas
     (objetivo, onde mexer, o que não pode quebrar, como saber que está pronto); 🗑 descartadas numa linha cada;
  6. bugs de comportamento achados no caminho (para a próxima auditoria);
  7. **Não verificado** e por quê; **Como foi feito** (comandos principais).
- O relatório vai num **commit próprio** (`engenharia AAAA-MM-DD: relatório`), depois dos commits das melhorias.
- **No chat**: métricas antes × depois, o que foi aplicado (com hash), as 3 propostas mais valiosas e o caminho
  do HTML.

## Pistas desta vez (opcional)
- (nada)
