# Feature: `perfil-erros` com padrões de comportamento

Implemente em `/home/user_poc/piano_learning/tutor/`. Leia antes o `CLAUDE.md` do projeto (parte "Memória do
desempenho"). O comando está em `scripts/piano.py` (perto da linha 1096: `C.perfil_erros(con, args.aulas)`),
com as consultas em `scripts/consultas.py` e os dados em `memoria.db` (derivado das gravações, refeito por
`./piano reconstruir`).

## Por quê
O professor usa `./piano perfil-erros` no começo de cada aula para escolher o foco. Antes da aula 5 ele devolveu
5 linhas como "erra Sol4 (ME) em 4 das últimas 4 aulas" (também Sol3, Si3, Ré4, Mi4). São as notas da escala de
Sol com a mão esquerda: ruído, não um foco. O padrão mais importante da aula 5 não apareceu e só foi achado
lendo ~50 relatórios: **a 1ª rodada de quase todo bloco saiu adiantada** (aquecimento a ♩61,5 com o clique a
56; staccato 175–220 ms fora; pentacordes 60–76 ms; Lightly Row a ♩71 com o clique a 55), e as seguintes
saíram boas. Também se repetiu "nota longa segurada 1,7 t e a seguinte faltando" (ritmo, aulas 4 e 5).

## O que fazer
Acrescente padrões **que atravessam exercícios**, sempre a partir dos números já gravados pelo avaliador (nada
é julgado de novo), com contagem por aula e um exemplo com números:
1. **1ª rodada pior que as seguintes**: em cada sessão/bloco com 2+ rodadas do mesmo exercício, compare a 1ª
   com a mediana das outras (desvio médio vs clique, aprovação). Ex.: "1ª rodada pior em 5 de 6 blocos na
   última aula (desvio mediano 76 × 30 ms); em 3 das últimas 4 aulas".
2. **Entra adiantado ou correndo**: ♩ do início acima do alvo, ou média vs clique negativa nos primeiros
   ataques. Separe "só na 1ª rodada" de "sempre".
3. **Nota longa segurada demais engolindo a seguinte**: nota "longa" no relatório de duração seguida de nota
   faltando no tempo seguinte.
4. **Menos ruído nas notas**: quando muitas notas erradas caem no mesmo exercício, agrupe ("Escala de Sol ME:
   5 notas diferentes, sobretudo na passagem do polegar") em vez de uma linha por nota.
5. Mantenha o que já existe e funciona; a saída continua curta (o professor lê em segundos). Se houver
   `--json`, inclua os padrões nele.

Regras da memória (do `CLAUDE.md`): menos de 3 amostras = "dados insuficientes", nunca tendência; gravação sem
exercício identificável, vazia ou quebrada fica de fora com o motivo; aula vazia não conta. Aquecimento
(`conduta: aquecimento`) não entra nos padrões de desempenho (pode entrar no "entra adiantado", marcado como
aquecimento).

## Pronto quando
- Rodando nas gravações reais (só leitura), `./piano perfil-erros` mostra o padrão "1ª rodada pior/adiantada"
  da aula 2026-12-21 com números conferíveis no `./piano ultimo`/`resumo`.
- Testes em `scripts/testes.py` com gravações sintéticas para cada padrão, incluindo o caso de dados
  insuficientes.
- `./verificar.sh` passa. **Um commit** só desta feature, mensagem em português (ex.: `memória: perfil-erros
  com padrões de comportamento`). Sem push.

## Regras
- Nada sai desta máquina. Não mexa em `../midi_from_video/` nem em `../musicas/`.
- Não edite registros de aula; `memoria.db` só muda por `./piano memoria` / `./piano reconstruir` (backup antes,
  como o próprio comando faz).
