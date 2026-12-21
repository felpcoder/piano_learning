# Feature: ver as notas de um trecho no catálogo (`catalogo --mostrar <id> --notas`)

Implemente em `/home/user_poc/piano_learning/tutor/`. Leia antes o `CLAUDE.md` do projeto (parte "Fonte dos
exercícios"). A opção `--mostrar` está em `scripts/piano.py` (perto da linha 1737); as peças limpas ficam em
`catalogo/pecas/<id>.json` (gerado por `./piano catalogo` a partir de `../musicas/`, que é só leitura).

## Por quê
`./piano catalogo --mostrar <id>` dá, por trecho de 4 compassos, extensão, figuras e dificuldade, mas **não as
notas**. Na aula 5 o professor precisou delas para escrever lembretes ("c.7: Dó Mi Sol Sol", "c.8: semibreve")
e para escolher trechos de primeira vista que não repetissem material já tocado. Teve de escrever um script
avulso para ler a peça compasso por compasso.

## O que fazer
1. `./piano catalogo --mostrar <id> --notas [--voz MD,ME|melodia,baixo,…] [--compassos a-b]`: uma linha por
   compasso e voz, com nomes em português e figura, e o tempo onde começa só quando não for óbvio. Ex.:
   `c.7  MD  Dó4 ♩  Mi4 ♩  Sol4 ♩  Sol4 ♩` · `c.1  MD  𝄽 ♩  Dó4 ♩  Mi4 ♩  Fá4 ♩` (pausas aparecem).
   Use as mesmas vozes do `"fonte"` dos exercícios (`melodia`, `baixo`, `MD`, `ME`, `MJ`) e, para `melodia` e
   `baixo`, a mesma oitava ajustada que a página usa (diga quando ajustou).
2. Marque **compassos repetidos**: `c.3 = c.1` (mesmas notas e ritmo na voz), para o professor ver na hora o
   que é material novo.
3. `--json` com a mesma informação, se o `--mostrar` já tiver `--json` (senão, só texto).
4. Documente no `CLAUDE.md` (parte "Fonte dos exercícios") e no `--help`.

## Pronto quando
- `./piano catalogo --mostrar iniciante-04-lightly-row --notas --compassos 1-8` mostra c.1–8 de MD e ME. Confira
  com o arquivo da peça: c.7 MD = Dó4 Mi4 Sol4 Sol4 em semínimas, c.8 MD = Dó4 semibreve, ME = Dó3/Sol3 em
  semibreves, c.5 = c.1 e c.6 = c.2 na MD.
- Testes em `scripts/testes.py` (peça sintética com pausa, ligadura e compasso repetido).
- `./verificar.sh` passa. **Um commit** só desta feature, mensagem em português (ex.: `catálogo: --notas mostra
  as notas de cada compasso`). Sem push.

## Regras
- Nada sai desta máquina. `../musicas/` é só leitura (nada de escrever ou mover arquivos lá). Não mexa em
  `../midi_from_video/`. Não edite registros de aula.
