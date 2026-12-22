# Conduta do exercício

> Combinado entre o aluno e o professor: **em que condição** cada exercício vale.
> Resumo: **quando o professor mede, não se ensaia; quando ensina, ensaia-se à vontade.**

Cada etapa de plano (e cada exercício avulso que o professor abre) tem uma conduta. A página mostra o selo da
conduta antes da partitura, com os passos de "Como fazer", aplica o que dá para aplicar (Ouvir bloqueado, uma
tentativa só) e **grava** se a regra foi respeitada. Tocar antes **não é impedido** (às vezes é preciso testar o
som): fica registrado, e o resultado ganha o selo "✗" com o motivo. O veredito do exercício não muda.

| Conduta | Quando | Antes de apertar Espaço | Tentativas | Ouvir | O que mede |
|---|---|---|---|---|---|
| **ensino** (padrão) | assunto do dia, escadinha, dificuldades abertas | pode olhar, tocar, ensaiar devagar, mãos separadas | quantas o plano disser | liberado | aprender |
| **primeira_vista** 👁 | leitura de material **nunca visto** | só **olhar** a partitura alguns segundos: clave, compasso, armadura, nota mais grave e mais aguda, ritmos diferentes. **Não toca nada** | 1 por partitura (cada rodada é uma partitura nova) | **bloqueado** | leitura |
| **a_frio** 🧊 (D5) | material **já conhecido**, **no começo da aula**, antes do aquecimento | pode olhar a partitura à vontade e pôr as mãos **encostadas** na posição inicial, sem apertar. **Não toca nada**, nem "só para achar a posição" | **1**, sem repetir | **bloqueado** | retenção de um dia para o outro |
| **aquecimento** 🔥 | 5 min, algo já dominado, devagar | livre | livre | liberado | não conta para avanço |

## Regras comuns de primeira vista e a frio
- **Uma tentativa.** Não existe "de novo": o resultado que saiu é o que vale.
- **Nada de ensaio** antes do Espaço.
- **Errou, não para**: segue e entra de novo no próximo tempo.
- A gravação da aula pega **tudo**, inclusive o que é tocado entre os exercícios.

## O que a página registra
| Registro | Quando | Efeito |
|---|---|---|
| `tocou_antes` | notas tocadas entre o exercício aparecer na tela e o começo da rodada — o Espaço ou o fim do cronômetro de 3 s do Lá0 (primeira vista e a frio) | conduta ✗ |
| `aquecido_antes` | a frio: notas tocadas na aula antes de o exercício aparecer (desde o início da gravação da aula), **menos** as tocadas dentro das rodadas `a_frio` anteriores do mesmo plano | conduta ✗ (só registra) |
| `material_ja_visto` | primeira vista: o mesmo trecho de música já foi tocado numa gravação anterior ou ouvido (Ouvir) | conduta ✗ |

**Vários testes a frio no mesmo plano** (desde 2026-12-17): um teste não é aquecimento do seguinte. O que foi tocado
**dentro** das rodadas `a_frio` anteriores do plano não conta. Continua contando tudo o resto: notas antes do plano,
**entre** as etapas, e em qualquer outro exercício (inclusive etapa de outra conduta ou teste a frio de outro plano).
Gravações anteriores a essa data ficam como foram gravadas.

> **Em aberto (falta o aluno decidir):** testes da mesma coisa em seguida (Dó MD → Dó ME → Dó mãos juntas) podem
> aquecer um ao outro. Hoje a página **não** distingue: todos podem valer como D5.

Na sessão gravada: `"conduta": {"tipo": "...", "respeitada": true|false, "violacoes": [...]}`. Gravações antigas,
sem o campo, contam como `ensino` ("não informado").

**Na memória**, um teste **a frio** com a conduta violada **não conta como D5**: fica "dados insuficientes para
retenção", com o motivo.

## Para o professor (plano / avulso)
- Na etapa: `"conduta": "ensino" | "primeira_vista" | "a_frio" | "aquecimento"` (padrão `ensino`;
  `"primeira_vista": true` ainda vale como sinônimo). No avulso: `--conduta a_frio` ou `"conduta"` no JSON.
- `a_frio`: exatamente 1 rodada (sem `ate_aprovar` nem `andamento`); use `"degrau": "D5"`.
- `primeira_vista`: só `leitura`, `notas` ou `ritmo`; cada rodada tem de sortear partitura nova (sem `semente`
  fixa; trecho de música fixo `fonte`/`partitura` só com 1 rodada).
- `"degrau": "D5"` sem `a_frio` → aviso na validação.
