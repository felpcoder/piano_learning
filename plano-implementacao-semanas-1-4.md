# Plano de implementação — o que falta para as semanas 1–4

Base: [analise-lacunas-2026-12-12.md](analise-lacunas-2026-12-12.md) (itens 1–4). Escrito em 2026-12-13.

## Como vai ser feito (git + testes)

- **Git (só local, sem remoto):** branch `semanas-1-4` a partir do `master`. Um commit por etapa (1a, 1b, …),
  e cada commit só entra com **todos os testes verdes**. O merge no `master` acontece só quando o aluno aprovar.
- **Regra: nenhuma etapa fica sem teste.** O teste é escrito junto com a etapa, e o commit leva os dois.
  Quatro camadas:

| Camada | O que cobre | Como roda |
|---|---|---|
| **T1 · unidade (Python)** | Geradores, avaliador, regras (andamento, teoria, transcrição, comparação) | `python3 scripts/testes.py` (hoje 28/28; os novos entram no mesmo arquivo) |
| **T2 · integração (Python)** | Servidor da página com `--simular`: `/api/novo` → `/api/tocar` → execução simulada → gravação salva → `resumo`/`ultimo`/planos | Mesmo arquivo, no padrão de `t_aula_terminal_usa_piano_da_pagina` (servidor numa raiz temporária, porta de teste) |
| **T3 · desenho (JS)** | `web/partitura.js`: dedos, acordes, staccato, dinâmica, pauta dupla, teclado, marcas de resultado | `node web/testes.js` (novo; Node 20 já instalado, **sem baixar pacotes**). A partitura é gerada como texto SVG, então dá para verificar o SVG sem navegador |
| **T4 · visual** | A página de verdade, desenhada | Screenshot com o Edge headless + `--simular`, conferido por mim a cada etapa visual (não é teste automático: digo isso no relatório) |

- **Regressão em todo commit:** `testes.py` completo, `node web/testes.js`, `./piano planos --validar` e
  `./piano treino ESC-01 --ja --uma-vez` simulado (os comandos de terminal não podem mudar de comportamento).
- **Testes em cópia:** tudo com `--simular` numa raiz temporária. Nada em `gravacoes/` de verdade, e nada em
  `../musicas/` (só leitura).
- **O que só o aluno consegue testar:** tocar de verdade no piano. No fim há um roteiro de 10 min para isso.

---

## Item 1 — Técnica e peça na página (usado em toda aula)

### 1a. Modos `tecnica` e `peca` no servidor
- `web.py › novo_exercicio`:
  - `modo: "tecnica"` recebe `"comando": "escala --tom C --maos MD --figura e --bpm 60"`. É **o mesmo texto**
    de `habilidades.json`, interpretado pelo parser do `./piano` (`ex_escala`/`ex_acordes`), então o
    exercício da página é idêntico ao do terminal.
  - `modo: "peca"` recebe `nome`, `compassos` e `so_mao` (via `ex_peca`).
  - Critérios: os do exercício + os da habilidade.
- `_rodada_tempo`: a gravação sai com o tipo certo (`escala`/`acordes`/`peca`, `origem: "web"`), para que
  `resumo`, `ultimo` e o progresso enxerguem como hoje.
- `resultado_de`: passa a mandar também assincronia, legato/staccato %, CV de volume, dinâmica/equilíbrio e
  passagens do polegar.
- `/api/pecas`: lista `exercicios/pecas/`.

**Testes**
- T1: `novo_exercicio(tecnica, comando)` gera as mesmas notas, dedos e critérios que `ex_escala` do terminal,
  para escala, arpejo, pentacorde, acordes e MJ.
- T1: o modo `peca` respeita `compassos` e `so_mao`. Peça ou comando inválido dá um erro claro, não um traceback.
- T2: rodada simulada perfeita → aprovada; com nota errada → reprovada, com a nota apontada. A gravação sai com
  o tipo certo e aparece em `resumo`/`ultimo`.
- T2: um comando de terminal ocupando o piano → `/api/tocar` recusa (409), como hoje.

### 1b. Regra de andamento nas etapas dos planos
- `planos.py`: a etapa ganha
  `"andamento": {"ini": 48, "alvo": 60, "passo": 4, "limpas": 3, "falhas": 2, "piso": 40}`.
  - 3 rodadas limpas seguidas → +4; 2 falhas seguidas → −4 (nunca abaixo do piso).
  - A etapa só é **aprovada no ♩ alvo** (regra do avaliador rigoroso).
  - Cada rodada grava o ♩ usado e a etapa grava o ♩ final atingido.
- A validação (`--validar`) aceita os modos `tecnica`/`peca` e confere o comando e a peça.

**Testes**
- T1: a função pura da regra com sequências de resultados → trajetória de ♩. Casos:
  - sobe;
  - desce;
  - piso;
  - não passa do alvo;
  - limpa/falha alternando não mexe;
  - aprovada só no alvo;
  - `max_rodadas` encerra como reprovada.
- T1: `--validar` aceita um plano bom e rejeita comando inválido, peça inexistente e andamento incoerente
  (ini > alvo).
- T2: plano simulado com etapa de técnica + andamento → o ♩ sobe no servidor e o veredito sai certo.

### 1c. Partitura e tela
- `partitura.js`: dedos (sobre a MD, sob a ME), acordes empilhados, ponto de staccato, p/f/cresc/dim,
  pauta dupla em MJ, quebra de sistema na escala de 2 oitavas.
- `index.html`/`app.js`: campos dos modos (tom, mãos, tipo, figura…; peça e compassos) e, no resultado, as
  métricas novas em linguagem de aula ("ME atrasa 32 ms", "polegar no Fá: +45 ms").

**Testes**
- T3: o SVG tem os dedos certos na ordem certa, nas duas mãos; acorde = 3 cabeças na mesma coluna; staccato;
  marcas de dinâmica; MJ em pauta dupla; 2 oitavas quebram em sistemas sem perder nota.
- T3: as marcas de resultado (verde/laranja/vermelho) continuam funcionando com acordes.
- T4: screenshots de escala MD, escala MJ, cadência e Ode MJ.

### 1d. Planos prontos e documentação
- Planos exemplo: TEC-01 e ESC-01 com andamento.
- `CLAUDE.md` e `README.md` atualizados (como pedir técnica/peça na página).
- **Teste:** `planos --validar` verde (entra na regressão).

---

## Item 2 — Teoria respondida no piano (semanas 1–2)

### 2a. Gerador e correção (`scripts/teoria_quiz.py`, usado pelo terminal e pela página)
- Tipos de pergunta:
  - tom/semitom acima/abaixo de X;
  - intervalo 2ª–8ª;
  - tríade maior/menor em qualquer nota (por padrão em **estado fundamental**; inversão livre só se o
    professor pedir);
  - escala maior pela fórmula T-T-S-T-T-T-S.
- Resposta pelo piano:
  - acorde = notas que chegam em até 300 ms;
  - sequência = notas uma a uma;
  - enarmonia aceita pela tecla (Fá♯ = Sol♭), mas o nome certo aparece no retorno.
- Errou → mostra o que tocou × o que era, conta erro e repete (como em `notas`). Mede acerto % e tempo.

**Testes**
- T1: respostas certas:
  - Ré menor = Ré-Fá-Lá;
  - semitom acima de Mi = Fá;
  - escala de Ré = Ré Mi Fá♯ Sol Lá Si Dó♯ Ré;
  - 3ª maior de Lá♭ = Dó.
- T1: correção:
  - acorde com 30 ms de espalhamento = certo;
  - nota a mais = errado;
  - inversão quando se pede fundamental = errado, com o motivo;
  - escala com o 7º grau errado aponta a posição.
- T1: o sorteio é determinístico com semente e não repete a mesma pergunta seguida.

### 2b. Página e terminal
- Modo `teoria` na página: pergunta em texto, teclado desenhado e resposta mostrada na pauta e no teclado.
- `./piano teoria --tipo triade --n 10` no terminal, para o `treino` funcionar.
- Habilidades novas:
  - TEO-01 tom/semitom (semana 1);
  - TEO-02 tríades M/m (semana 2);
  - critério ≥ 90% e ≤ 4 s.
  
  Entram em `habilidades.json` + `ementa.md` + `./piano progresso md`.

**Testes**
- T2: sessão simulada respondendo pelo `/api/simular/tocar` (certas e erradas) → resultado e gravação
  `teoria-web` aparecem em `resumo`.
- T1: o `treino TEO-01` simulado passa pelo caminho do terminal.
- T3: o teclado desenha as teclas marcadas certas.
- T4: screenshot.

---

## Item 3 — Peças do livro (REP-01 já na semana 1)

### 3a. Análise sem gabarito na captura livre (`avaliador.analise_livre`)
- Novas medidas:
  - hesitações (pausa > 2× o pulso local) com o horário;
  - **recomeços** (parou e repetiu um trecho que já tinha tocado);
  - andamento ao longo da peça (acelerou/atrasou, em %, e onde);
  - CV de volume;
  - MD × ME estimado pelo registro (o relatório diz que é **estimativa**).

**Testes**
- T1, com performances simuladas de peças conhecidas:
  - limpa → nenhuma hesitação/recomeço (sem falso positivo);
  - com hesitação de 1,2 s no c. 3 → detectada no lugar certo;
  - com recomeço → detectado;
  - acelerando 60→70 → "acelerou ~15%";
  - volume irregular → CV alto.
- T1: `./piano avaliar` numa captura livre mostra as medidas novas.

### 3b. Criar a peça tocando (`./piano transcrever <captura> --nome … --compasso 3/4 [--grade 0.5] [--divisao C4]`)
- Pega uma captura **com clique**, quantiza na grade e separa as mãos pelo ponto de divisão. Escreve
  `exercicios/pecas/<nome>.json` (DSL) com `"origem": "transcrito do aluno — conferir com o livro"`.
- Lista onde ficou ambíguo ("c. 3 t. 2: entre colcheia e semínima — confira").
- As notas vêm do que o aluno tocou do livro dele: nada inventado.
- Depois: `./piano ver <nome>` para o aluno conferir e corrigir.

**Testes**
- T1: ida e volta com Ode MJ e Minueto MD: simular com jitter de 30 ms → transcrever → mesma DSL do original.
- T1: casos de borda:
  - jitter de 90 ms → marca as notas ambíguas;
  - pausa;
  - nota longa ligada;
  - anacruse;
  - acorde na ME;
  - compassos fecham.
- T1: captura sem clique → recusa com mensagem clara.

---

## Item 4 — Recital e "escuta você mesmo" (até a semana 4)

### 4a. Ouvir a minha gravação
- `/api/ouvir_gravacao {arquivo}`: toca os eventos gravados (som do PC ou piano), com o cursor e as marcas da
  rodada. Não grava nem conta rodada. Botão nas Sessões salvas.

**Testes**
- T2 (simulado, saída falsa que registra o que seria enviado): mesma ordem e tempos (±5 ms) da gravação; não
  cria arquivo nem rodada; "parar" interrompe e solta todas as notas.

### 4b. Comparar antes × depois
- `./piano comparar A B` e um painel nas Sessões salvas: ♩ real, erros, desvio médio/máx, hesitações,
  recomeços, assincronia, CV, pontuação, lado a lado com ↑/↓. Funciona para exercício × exercício e para
  captura livre × captura livre (recital × diagnóstico).

**Testes**
- T1: duas gravações simuladas (pior → melhor) → setas e sinais certos.
- T1: exercícios diferentes → aviso "não é o mesmo exercício" (não compara em silêncio).
- T1: livre × livre usa as medidas do 3a.
- T2: a API devolve a comparação.
- T4: screenshot do painel.

---

## Ordem, commits e checagem final

| # | Commit | Depende de |
|---|---|---|
| 0 | análise + este plano | — |
| 1 | 1a modos tecnica/peca (servidor) | — |
| 2 | 1b regra de andamento nos planos | 1 |
| 3 | 1c partitura + tela + `web/testes.js` | 1 |
| 4 | 1d planos exemplo + docs | 2, 3 |
| 5 | 2a gerador/correção de teoria | — |
| 6 | 2b teoria na página/terminal + TEO-01/02 | 3, 5 |
| 7 | 3a análise sem gabarito | — |
| 8 | 3b transcrever | — |
| 9 | 4a ouvir a gravação | 3 |
| 10 | 4b comparar | 7 |

A cada commit: T1+T2 (`testes.py`), T3 (`node web/testes.js`), `planos --validar`, mais T4 nas etapas
visuais. O relatório de cada etapa diz o número de testes antes → depois.

**Roteiro final com o piano (aluno, ~10 min):**
1. ESC-01 na página.
2. Um plano com andamento.
3. 5 perguntas de teoria.
4. Gravar 8 compassos do livro → transcrever → `ver`.
5. Ouvir a gravação.
6. Comparar duas tentativas.

O que falhar aqui vira correção antes do merge.

**Riscos já vistos**
- Escala de 2 oitavas na página precisa de quebra de sistema (a partitura já quebra, mas nunca foi testada
  com dedos).
- Transcrição com hesitações grandes perde a grade: por isso só com clique, e com lista de ambiguidades.
- Ouvir a gravação pelo piano precisa da porta de saída livre (mesmo cuidado do botão Ouvir).
