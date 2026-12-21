# Bug pequeno: `professor dizer - --detalhe -` perde o detalhe em silêncio

Corrija em `/home/user_poc/piano_learning/tutor/`. Leia antes o `CLAUDE.md` do projeto ("Conversa pela página").

## O que aconteceu (aula 5, 2026-12-21)
O `CLAUDE.md` diz que `-` no lugar do texto **ou** do detalhe lê da entrada. O professor usou os dois ao mesmo
tempo com um heredoc. Em `scripts/piano.py` (perto das linhas 1265–1266) o texto lê toda a entrada e o detalhe
lê de novo, vazio. A mensagem 31 de `gravacoes/2026-12-21/conversa-1236.jsonl` saiu **sem detalhe**, sem erro
nem aviso.

## O que fazer
- Texto e detalhe com `-` ao mesmo tempo = **erro claro** antes de enviar ("use `-` em só um dos dois; o outro
  vai como argumento"). Código de saída ≠ 0, nada enviado à página.
- Entrada vazia com `-` (texto ou detalhe) = erro claro também, em vez de enviar mensagem vazia.
- Ajuste a frase do `CLAUDE.md` ("`-` no lugar do texto **ou** do detalhe") se precisar deixar isso explícito.

## Pronto quando
- Testes em `scripts/testes.py` para os dois erros e para o caso válido (só um `-`).
- `./verificar.sh` passa. **Um commit** só desta correção, mensagem em português (ex.: `professor dizer: erro
  claro com - no texto e no detalhe`). Sem push.

## Regras
- Nada sai desta máquina. Não mexa em `../midi_from_video/` nem em `../musicas/`. Não edite registros de aula
  (a conversa da aula 5 fica como está).
