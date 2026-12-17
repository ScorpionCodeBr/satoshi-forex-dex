# Roll do WP6 conduzido pelo próprio driver (fatia A8 da v1.0)

[English](DRIVER_ROLL.md)

A A3 provou os formatos de transação do roll por um exemplo Rust
e a A13 provou a decisão de vencimento do keeper numa cadeia.
Nenhuma das duas rodou o driver do operador
(`prototype/wp5.py`): a máquina de estados dele, as leituras de
cadeia vinculadas, o PSBT de top-up exato e o registro do roll
só tinham encontrado UTXOs falsos e visões de cadeia simuladas
em testes unitários, enquanto os rolls vivos em Signet esperam
o vencimento de 2026-12-22 (DECISIONS.md, seção 4 — observação
datada, não trava). `rehearse_driver_roll.py` roda as próprias
funções do driver, na ordem do runbook, contra um bitcoind
regtest descartável:

```
python3 prototype/regtest/rehearse_driver_roll.py
```

A assinatura nas carteiras continua sendo o passo do operador
que o runbook diz que é (`walletprocesspsbt` em duas carteiras
Core reais, combinar, finalizar); todo o resto é o driver:
setup, record-funding, broadcast, confirm-funding, complete,
confirm-cet, roll-plan, topup-setup, record-topup,
confirm-topup, roll-setup, confirm-roll. As duas costuras
injetáveis dele são ligadas ao nó, sem afrouxar nada: a leitura
de cadeia é `regtest_chain.RegtestTxStatus`, que aplica as
regras de prontidão de `chainview.tx_status` — conjuntos
completos de inputs/outputs, prevouts vinculados aos outputs
reais da transação anterior, versão, locktime, sequências, um
output ainda não gasto — sobre um único nó local de consenso
(`corroborated=False` pelo nome; 7 testes unitários conferem que
toda regra ainda recusa), e o POST de broadcast é
`sendrawtransaction`. Nenhum "ready" simulado aparece em lugar
nenhum.

Preços sintéticos exatamente nos passos da grade, o cofre SATUSD
fixado do protótipo (US$ 100 a US$ 90.000, 111.111 sats por lado,
cada UTXO de carteira com 300.000 sats). 33 checagens, todo
valor lido de volta da transação confirmada na cadeia:

1. **Roll de top-up a −30% (passo 40).** Financiamento de
   222.222 para o cofre mais 188.689 de troco para cada lado,
   taxa 400 (200 por lado). CET usuário 158.730 / HP 63.292, a
   taxa de 200 sats saindo da parte do HP. O roll-plan do driver
   deriva o top-up exato do HP, 95.738 = bruto 95.238 + 200 de
   taxa da CET + 300 de taxa do roll; o PSBT dele gasta o troco
   de financiamento do HP (188.689) em 95.738 + 92.751 de troco
   de volta + 200 de taxa. O roll (226 vB) gasta os dois
   pagamentos da CET mais esse UTXO no cofre reaberto de
   317.460 sats, taxa 300, toda do HP. A grade pré-assinada do
   cofre reaberto é então exercitada contra o output do roll:
   uma atestação nova no par completa a CET do passo 100
   (158.730 / 158.530) e o consenso a confirma — o sucessor é
   um cofre vivo, não um registro.
2. **Roll de saque a +30% (passo 160).** CET usuário 85.470 /
   HP 136.552 líquidos; topup-setup recusa pelo nome; os dois
   pagamentos sozinhos financiam o cofre reaberto de 170.940
   sats e 50.782 sats voltam para o script de pagamento do HP
   (212 vB), a taxa de 300 sats do roll saindo do excesso do
   HP. O refund pré-assinado do cofre reaberto é non-final
   antes do locktime e confirma depois dele, devolvendo 85.370
   sats a cada lado.

Controles negativos contra a cadeia real: um setup cujo UTXO é
afirmado 100 sats mais rico que a cadeia (o erro de operador de
2026-12-15) recusa antes de qualquer arquivo existir;
confirm-funding antes do broadcast e confirm-roll antes da
mineração recusam e deixam o estado intacto; um segundo
roll-setup recusa.

## Limites honestos

Um único nó local é consenso, nunca o quórum público
corroborado que a aceitação em Signet usa. O oráculo de teste
atesta preços sintéticos exatamente nos passos da grade, não um
conjunto de limiar nem um feed. As duas chaves das partes e as
duas carteiras vivem neste único ensaio, então a co-assinatura
não é uma sessão MuSig2 interativa entre desconhecidos. As
taxas fixas de 200/300 sats do driver confirmam numa mempool
regtest vazia, o que não prova nada sobre mercado de taxas (a
A12 é essa fatia) — a 226/212 vB, a taxa de 300 sats do roll é
cerca de 1,3–1,4 sat/vB, então um pico real de taxas ainda
precisa do caminho de bump da A12 ligado ao driver. O driver
não tem comando de segundo ciclo: a CET e o refund do cofre
reaberto acima são checagens de consenso pelo binário Rust e
pelo hex registrado, rotuladas como tais, não comandos do
driver. Mocktime, moedas de regtest. O roll em Signet em
2026-12-22 continua uma observação datada: se ele falhar, a A8
reabre. Sem mainnet, sem fundos reais, sem token.
