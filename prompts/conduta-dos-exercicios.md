Crie no tutor de piano em `/home/user_poc/piano_learning/tutor/` a feature **"conduta do exercício"**: cada
exercício/etapa diz **em que condição** ele vale (ensino, primeira vista, a frio, aquecimento), a página mostra a
regra ao aluno, aplica o que der para aplicar e **grava** se a regra foi respeitada.

## Contexto
- Leia primeiro: `CLAUDE.md`, `processo-aula.md` (escada D1–D5, testes a frio, primeira vista) e `README.md`.
  Regra absoluta: **nada sai desta máquina** (servidor só em 127.0.0.1; nada publicado/enviado).
- Já existe uma parte: a etapa/exercício aceita `"primeira_vista": true` (`scripts/planos.py`, cabeçalho;
  `scripts/web.py`, função `explicacao()`, textos `_ENSAIO` e `_PROVA`). Hoje isso **só troca o texto** "Como
  fazer" que aparece antes da partitura: o Ouvir continua liberado e nada fica registrado.
- A página segura o piano e grava a aula inteira (`E.hub.aula`, `gravacoes/AAAA-MM-DD/aula-HHMM.json`, com
  marcas de início e fim de exercício). O professor abre planos/avulsos com `./piano professor abrir`.
- Se já existir `prompts/sessoes-ligadas-a-aula.md` implementado (ligação automática sessão → aula), aproveite.
  Senão, não dependa dele.

## O guia de conduta (o que o aluno combinou com o professor)
Crie `conduta-exercicios.md` na raiz do tutor com este conteúdo, revisado e formatado. É o documento de
referência para o aluno e para o professor:

| Conduta | Quando | Antes de apertar Espaço | Tentativas | Ouvir | O que mede |
|---|---|---|---|---|---|
| **ensino** (padrão) | assunto do dia, escadinha, dificuldades abertas | pode olhar, tocar, ensaiar devagar, mãos separadas | quantas o plano disser | liberado | aprender |
| **primeira_vista** | leitura de material **nunca visto** | **olhar** a partitura alguns segundos (clave, compasso, armadura, nota mais grave e mais aguda, ritmos diferentes) e pôr as mãos **encostadas** na posição inicial, sem apertar. **Não toca nada** | 1 por partitura (cada rodada é uma partitura nova) | **bloqueado** | leitura |
| **a_frio** (D5) | material **já conhecido**, **no começo da aula**, antes do aquecimento | pode olhar a partitura à vontade e pôr as mãos **encostadas** na posição inicial, sem apertar. **Não toca nada**, nem "só para achar a posição" | **1**, sem repetir | **bloqueado** | retenção de um dia para o outro |
| **aquecimento** | 5 min, algo já dominado, devagar | livre | livre | liberado | não conta para avanço |

Regras comuns de primeira_vista e a_frio: mãos podem ficar encaixadas na posição (encostar não é tocar; só
apertar tecla conta); uma tentativa; nada de ensaio; errou, **não para**, entra de novo no
próximo tempo. Lembrete: a gravação da aula pega tudo, inclusive o que é tocado entre exercícios.
Resumo: "quando o professor mede, não se ensaia; quando ensina, ensaia-se à vontade".

## O que implementar
1. **Campo `conduta`** na etapa de plano e no exercício avulso (`professor abrir --exercicio`, também como flag
   `--conduta`): `ensino | primeira_vista | a_frio | aquecimento`. O padrão é `ensino`. `"primeira_vista": true`
   continua aceito como sinônimo (compatibilidade). Validação em `planos.py`:
   - `a_frio` exige rodadas = 1 (sem `ate_aprovar` nem `andamento`); recusa com motivo claro;
   - `primeira_vista` só em modos com partitura gerada ou trecho de música (`leitura`, `notas`, `ritmo`);
     cada rodada sorteia partitura nova (recusa `semente` fixa ou trecho repetido entre rodadas);
   - `"degrau": "D5"` sem `conduta: a_frio` → aviso (não erro).
2. **Na página**, antes da partitura: um selo visível com a conduta ("🧊 A frio: 1 tentativa, não toque antes",
   "👁 Primeira vista: só olhe; sem Ouvir") e os passos do guia no lugar do "Como fazer" (reaproveite `explicacao()`).
   - **Ouvir (O)** desabilitado em `primeira_vista` e `a_frio`, com tooltip explicando.
   - `a_frio`: depois da rodada **não há "de novo"**. A etapa termina com o resultado que saiu.
3. **Detectar e gravar violações** (a página já vê todo o MIDI):
   - notas tocadas entre o exercício aparecer na tela e o Espaço → `conduta.tocou_antes`: n notas, primeiras notas
     e horário;
   - `a_frio`: notas tocadas **na aula** antes desse exercício (qualquer coisa desde o início da gravação da aula)
     → `conduta.aquecido_antes`: n notas, minutos tocados. Não bloqueia, só registra;
   - `primeira_vista`: o mesmo trecho de música já foi tocado/ouvido antes (mesma `fonte` em gravação anterior,
     ou Ouvir usado nele) → `conduta.material_ja_visto: true`.
   Na sessão gravada: `"conduta": {"tipo": "...", "respeitada": true|false, "violacoes": [...]}`. **O veredito
   do avaliador não muda.** A conduta é um selo à parte: "aprovado (a frio ✓)" ou "aprovado (a frio ✗: tocou
   12 notas antes)".
4. **Relatórios:** `./piano ultimo`, `./piano professor aguardar`, `./piano resumo`, `./piano historico`, a memória
   (`memoria.db`) e o resumo do `aula encerrar` mostram a conduta e se foi respeitada. Na memória, um teste
   `a_frio` com conduta violada **não conta como D5** ("dados insuficientes para retenção"), com o motivo.
5. **Docs:** atualize `CLAUDE.md` (seção de planos: o campo `conduta`, quando usar cada uma) e `processo-aula.md`
   (testes a frio e primeira vista apontam para `conduta-exercicios.md`). Só onde mudou.

## Restrições
- Formatos só ganham campos. Gravações antigas continuam lidas, e sem `conduta` contam como `ensino` / "não
  informado".
- Não altere nada em `../midi_from_video/` nem em `../musicas/`.
- Nada de bloquear o piano. Tocar antes é **registrado**, não impedido: o aluno pode precisar testar o som.

## Testes
- Em `scripts/testes.py` (página simulada): (a) validação de `a_frio` com 2 rodadas → erro; (b) Ouvir recusado em
  `primeira_vista`/`a_frio`; (c) notas antes do Espaço → `tocou_antes` gravado e veredito inalterado;
  (d) `a_frio` com notas anteriores na aula → `aquecido_antes`; (e) `"primeira_vista": true` antigo vira
  `conduta: primeira_vista`; (f) memória não conta D5 com conduta violada.
- Em `web/testes.js`, se o selo/Ouvir desabilitado mexerem no desenho.
- Rode `python3 scripts/testes.py` e `node web/testes.js` antes de qualquer commit. Não faça commit sem eu pedir.
