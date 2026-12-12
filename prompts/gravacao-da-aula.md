Implemente a **gravação da aula inteira** no tutor de piano em `/home/user_poc/piano_learning/tutor/`.

## Contexto
- Leia primeiro: `CLAUDE.md`, `processo-aula.md` (seção "Gravação da aula", marcada como "⚠️ A implementar") e
  `README.md`. Regra absoluta: **nada sai desta máquina** (servidor só em 127.0.0.1, nada publicado/enviado).
- O piano é USB no Windows; o WSL não enxerga MIDI. O atalho `./piano` chama o Python do Anaconda no Windows
  (`config.json` → `python_windows`) para os comandos com piano. A entrada MIDI é a classe `Entrada` em
  `scripts/midi_io.py` (python-rtmidi via mido).
- **Restrição central:** no Windows (WinMM) a entrada do piano só pode ser aberta por **um processo de cada vez**.
  A página `./piano web` (`scripts/web.py`, classe `Estado`, método `conectar()`) segura a porta enquanto está
  aberta; os comandos de terminal (`escala`, `acordes`, `tocar`, `treino`, `capturar`, `notas`, `ritmo`,
  `leitura` em `scripts/piano.py`) abrem a própria `Entrada` e falham se a página estiver aberta.
  Por isso a gravação **não pode** ser um processo gravador independente.

## O que o aluno quer
1. Quando a aula começa, **tudo** o que ele toca é gravado do início ao fim, inclusive entre os exercícios.
2. Os exercícios continuam gravados **separados**, como hoje (`gravacoes/AAAA-MM-DD/*.json` + `.mid`).
3. Durante a aula, se ele perguntar "o que eu fiz agora?", o professor (Claude, no WSL) precisa conseguir ler
   **o trecho recente** da gravação da aula (ex.: os últimos N segundos ou desde um horário), com as notas, os
   tempos e a velocity, num formato fácil de interpretar.

## Direção sugerida (confirme lendo o código; se achar caminho melhor, explique antes)
- A gravação fica **dentro do processo que segura o piano**: o servidor da página. Todo evento que chega na
  `Entrada` vai para um log contínuo da aula **além** de ir para o exercício em curso.
- Arquivos: `gravacoes/AAAA-MM-DD/aula-HHMM.json` (eventos com tempo absoluto, mais marcadores de início e fim
  de cada exercício apontando para o arquivo do exercício) e `aula-HHMM.mid`. Grave em disco de forma
  incremental (não perder a aula se o processo cair).
- API local: `POST /api/aula/iniciar`, `POST /api/aula/encerrar`, `GET /api/aula/recente?s=30` (ou `?desde=`).
  Comando no WSL: `./piano aula iniciar|encerrar|recente [--s 30]`, que fala com o servidor via
  `/mnt/c/Windows/System32/curl.exe` (o localhost do Windows).
- **Exercícios de terminal durante a aula:** precisam usar a porta que o servidor já segura, em vez de abrir uma
  `Entrada` própria. Por exemplo: se o servidor estiver de pé, `escala/acordes/tocar/treino/capturar` pedem ao
  servidor para rodar e avaliar (ou recebem dele os eventos por um endpoint local) e imprimem o mesmo relatório
  de hoje. Sem servidor, continuam funcionando como hoje. O clique/metrônomo também tem de continuar funcionando
  (`Clique`, `--click som|piano|visual|nenhum`).
- Se a página for encerrada no meio, a aula é fechada como **interrompida** (o processo diz que a próxima é
  uma aula nova).

## Cuidados
- Não altere nada em `../midi_from_video/` nem em `../musicas/`.
- Não quebre o que existe: `python3 scripts/testes.py` tem de passar. Acrescente testes para o log da aula
  usando o modo `--simular` (`EntradaSimulada`).
- Teste numa **cópia em scratchpad** com `--simular`, para não sujar `gravacoes/`. Screenshots da página com Edge
  headless, se precisar (`msedge.exe --headless=new --screenshot=...`).
- Lembre: o servidor só enxerga o piano se o piano já estava ligado quando ele abriu.

## No fim
- Atualize `processo-aula.md` (tire o "⚠️ A implementar" e descreva como ficou), `CLAUDE.md` (como iniciar,
  encerrar e consultar a gravação da aula; como os exercícios de terminal rodam com a página aberta) e
  `README.md`.
- Diga o que foi testado com o piano de verdade e o que só foi testado com `--simular`.
