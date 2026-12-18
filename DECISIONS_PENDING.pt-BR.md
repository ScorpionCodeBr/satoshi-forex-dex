# Decisões abertas — a lista curta

[English](DECISIONS_PENDING.md) · Atualizado em 2026-12-18

Só perguntas genuinamente indecididas moram aqui, cada uma com quem
decide e o que a dispara. Todo o resto tem casa e não se repete:

- **Decidido:** seções 1-53 de `DECISIONS.md`. Isso inclui os
  parâmetros da pool, a divisão de reservas, a pausa no circuit
  breaker, claims, alocação de haircut e regras de saque (seções 5,
  8-19), a economia da auditoria (21-22) e **a SOL-09 (seção 23):
  Tier 1 bilateral, não-fungível por ora; o SATX fungível de Tier 2
  é limite pós-v1.0 com portões de reabertura. Está decidida — não
  espera ninguém e não reaparece abaixo.**
- **Trabalho a construir** (não são decisões): as fatias nomeadas em
  `V1_RULER.pt-BR.md`. Fatia não construída não é decisão aberta.
- **História e evidência:** a antiga versão longa deste arquivo,
  arquivada sem alteração em
  `docs/decisions-pending-history-2026-12-16.pt-BR.md`.
- **Limites honestos pós-v1.0** (mainnet, adoção, liquidez viva,
  auditoria independente, ponte fungível): `V1_RULER.pt-BR.md`, com
  gatilhos de reabertura. Limite nunca é "esperando".

**Nada na v1.0 espera o dono hoje.** Cada item abaixo é decisão de
conselho interno com números, registrada em `DECISIONS.md` quando
tomada — nunca adotada nem rejeitada em silêncio.

## Abertas agora — conselho interno, com números

| # | Decisão | Gatilho / evidência exigida | Fatia |
|---|---|---|---|
| 1 | Bond de keeper/operador: nenhum parâmetro de bond existe (`spec/params.json` o registra indecidido, não inventado) | O registro de capacidade com bond foi construído sem bond de keeper (seção 32); conselho antes de qualquer bond de keeper/operador ser reivindicado, e nenhum número de bond pode ser inventado primeiro no código | B10 |

Churn, tempo-até-o-fundo-alvo e o haircut quantificado (seção 30) e
a sobrevivência ao mercado de taxas (seção 29) saíram desta lista
em 2026-12-17, decididos com números; o mesmo vale para a escolha
de transporte do oráculo (seção 31), as taxas de mineração em
cofres pequenos (seção 32) e o vazamento do id do cofre (baldes de
coorte, seções 33 e 36 — decomposição em dígitos rejeitada com
números, A15 fechada em emulação).

## Reaberturas condicionais — decididas, com gatilho declarado

Não estão abertas hoje e não bloqueiam nada. Reabrem só quando o
gatilho dispara, e então por conselho com números medidos:

- **A divisão de taxas 80/20/0** reabre quando o fundo de seguro
  atinge o alvo de 5% (seção 8 de `DECISIONS.md`).
- **Os parâmetros da pool juntos** (A, faixa, divisão de reservas,
  divisão de taxas) na revisão do portão 2 da seção 8: atraso de
  centro / LVR / volume medidos, obrigatória em US$ 250 mil de TVL
  ou seis meses de operação real — nenhum dos dois existe, logo é
  pós-v1.0 por construção.
- **Mecanismo de pagamento ao protocolo** só se um orçamento de
  protocolo diferente de zero um dia for decidido; a fatia é 0%
  hoje, logo nenhum mecanismo de claim existe.
- **As escolhas rotuladas da escada de tetos** ("6 meses" como
  metade de um ano de 365 dias, relógio limpo reiniciando no
  pós-mortem, um tier por promoção, sem rebaixamento) são escolhas
  de implementação reabertas registradas em
  `prototype/cap_ladder.py`, sem esperar ninguém.
- **O fator R global** (rejeitado para o Tier 1, seção 28 de
  `DECISIONS.md`) só reabre no seu portão de quatro partes: os
  portões Tier-2 da seção 23, um ledger único onde a atualização é
  atômica com a liquidação, um recebedor do corte dentro da
  transação de liquidação e uma regra de mint ao par depois de
  R < 1 — os quatro, com números.
- **O formato da pool classe-B** (pausa + híbrido largo, seção 27):
  a alternativa só-stableswap reabre com volume classe-B medido
  contra frequência de gap; nenhum dos dois existe hoje.
- **Condição da CI hospedada (seção 53):** C7 fechado condicionado à
  primeira corrida hospedada de push de `ci.yml`/`regtest.yml` ser
  verde; vermelha reabre em 36/37. Quem publicar confere e registra.
- **Roll WP6 na Signet, 2026-12-22:** observação datada, não
  decisão. Se falhar, a fatia A8 reabre (`V1_RULER.pt-BR.md`).

## Só decisão expressa do dono — nenhuma pendente na v1.0

Só estas um dia vão ao dono, e nenhuma é necessária para a v1.0:
mainnet, dinheiro real, implantação ou criação de token (decisão
expressa nova, nunca inferida); dado pessoal em qualquer lugar
público; ato de pessoa real (por exemplo, encomendar uma auditoria
independente); mudança genuína de direção filosófica. Decisões
técnicas e econômicas dentro do desenho decidido vão ao conselho
acima.

Desenho, motor e simulações na régua fechada de
`V1_RULER.pt-BR.md`, **NÃO um produto** — adoção zero, sem liquidez
viva, estabilidade/peg reais não provados, mainnet só com decisão
expressa nova do dono.
