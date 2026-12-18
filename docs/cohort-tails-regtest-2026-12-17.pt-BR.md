# Caudas da coorte gastas em regtest: resto 1a do C8 (2026-12-17)

[English](cohort-tails-regtest-2026-12-17.md) ·
Script: `prototype/regtest/rehearse_cohort_tails.py` · Travas
offline: `prototype/regtest/test_rehearse_cohort_tails.py`
(6 testes) · Decisão: `DECISIONS.md`, seção 38 · Portão:
`GATES_C7_C8.md`, resto 1 do C8

Desenho, motor e simulações, NÃO um produto — adoção zero, sem
liquidez viva, estabilidade/peg reais não provados. Só moedas de
regtest, nunca mainnet, sem token, sem deploy, sem hardware.

## O que faltava, e o que agora existe

A seção 38 de `DECISIONS.md` fechou o penhasco do refund da
coorte por enumeração completa (5.501 buckets por tier, caudas
com clamp) em emulação e testes de biblioteca, e
`GATES_C7_C8.md` manteve o C8 aberto nisso: nenhum gasto de
cauda de coorte em regtest. O rehearsal do A15 gasta linhas da
banda e da almofada. Esta rodada gasta as próprias caudas sob as
regras reais de consenso do Bitcoin (bitcoind 32.1.0, regtest
descartável, relógio mocktime emulado — nenhum tempo real passa),
completadas a partir de shares de threshold de verdade: DKGs
Joint-Feldman reais por coorte, 5-de-7 normal e 6-de-7 stress,
nenhum vault nomeado em nada que o oráculo assina, nenhum segredo
de tier inteiro em lugar nenhum.

**Nada foi reduzido.** Cada uma das cinco chamadas em Rust
pré-assinou a tabela completa real — os dois tiers, 5.501 buckets
cada, mais o refund — pelas sessões reais de duas partes e pelo
portão de recebimento sem segredos, e depois completou um bucket
a partir do reveal de threshold. A única economia é a que a
própria seção 38 recomenda: build em release (cerca de 38,5
CPU-segundos por vault contra cerca de 293 em debug). Os tempos
de relógio abaixo (318–455 s por chamada, 2.103 s a rodada) foram
medidos numa máquina compartilhada muito carregada e medem os
vizinhos tanto quanto o código; ficam registrados, não citados
como o custo de um vault.

## Os quatro gastos (protótipo USD, US$ 100 a P0 de 9.000.000 de centavos)

| perna | bucket | representante | tier | outputs confirmados (sats) | fee efetiva |
|---|---|---|---|---|---|
| cauda inferior, 2x | 3026 | 3.594.076 c (cerca de 0,399x P0) | normal 5-de-7 | 222.022 só ao usuário | 200 |
| cauda superior, 2x | 3488 | 36.000.438 c (cerca de 4,000x P0) | stress 6-de-7 | 55.556 / 166.466 | 200 |
| fronteira do piso, 2x | 3072 | 4.520.912 c | stress 6-de-7 | 221.194 / 828 | 200 |
| fronteira do piso, 1,5x | 2990 | 3.003.371 c | normal 5-de-7 | 332.959 só ao usuário | 374 |

A conservação é exata em cada perna: outputs mais a fee efetiva
igualam o valor do funding lido de volta da cadeia (222.222 sats
a 2x, 333.333 a 1,5x), cada CET gastando exatamente o seu output
de funding, no locktime do seu tier, não-final uma semana antes.

Quem paga, linha a linha. Fee acordada de 200 sats em tudo. Cauda
inferior: a linha do provedor é 0, então o usuário carrega os 200
inteiros a partir do vault todo (222.222 − 200) e o provedor não
recebe output nenhum. Cauda superior e fronteira 2x: a fee sai da
parte do provedor (166.666 − 200; 1.028 − 200) e a linha do
usuário é exata. Fronteira 1,5x: a linha do provedor é de 374
sats, abaixo da fee acordada mais o limiar de dust de 330 sats,
então a regra de dust omite o output do provedor e os mineradores
ficam com os 374 — a única perna em que fee efetiva e acordada
diferem, afirmada na cadeia, linha do usuário exata em 332.959. O
minerador do regtest paga a fee de rede de cada transação de
funding fora do razão do vault.

O controle negativo é o consenso, não a nossa guarda: dentro da
janela stress, para a finalidade não poder ser o motivo, o CET
stress do bucket 3026 adaptado cru com um atestado 6-de-7 real do
bucket vizinho 3027 foi recusado pelo próprio bitcoind
(`mempool-script-verify-flag-failed (Invalid Schnorr signature)`).
Os dois buckets fazem clamp para outputs byte a byte idênticos,
então só o ponto adaptador difere — o segredo do bucket errado
não abre a cauda. O atestado stress divergente é uma construção
de controle declarada; o CET 3027 dele teria sido válido e
deliberadamente não foi transmitido.

Continuidade na cadeia, não só numa tabela: o bucket 3071 faz
clamp para 222.222 brutos e o 3072 confirmado paga 221.194
brutos, um passo de 1.028 sats (0,46% do vault) onde o penhasco
antigo do refund era de 110.083 sats por uma borda de bucket; de
3349 para 3350 o passo é de 6 sats. Antes das caudas, o bucket
3026 devolvia 111.111 sats ao usuário pelo refund; agora confirma
222.022 líquidos. As caudas removem o penhasco, não criam
colateral: em 3026 o vault todo ainda vale cerca de 80% do valor
de face ao preço real, antes de qualquer fundo.

## Limites honestos

Um único processo detinha as shares dos sete operadores, então a
independência dos operadores não está provada aqui. Chaves de
teste do protótipo (um endereço de funding para todos os vaults),
grades pré-assinadas depois de conhecido o outpoint do funding,
buckets escolhidos e não medidos de um feed vivo, nenhuma rodada
de preço selecionando-os, só USD. Das caudas, só estes buckets
gastam: que todas as 5.501 linhas conservam e fazem clamp é a
regressão de biblioteca mais a rederivação independente deste
script, não 5.501 gastos em regtest. O fundo de seguro continua
sem carregador em L1, a liquidação antecipada unilateral no
caminho da coorte continua aberta (resto 2 do C8), as caudas de
threshold por vault na cadeia são a outra metade do resto 1 e não
são reivindicadas aqui, e nada sobre Signet, fees vivas,
liquidez, adoção ou um peg real se segue. Este registro fecha o
item de evidência do gasto das caudas da coorte; se o C8 fecha é
decisão do conselho de fechamento, não desta rodada.

## A rodada, literal (47/47 verificações, exit 0)

`python3 prototype/regtest/rehearse_cohort_tails.py`

```text
node: /Satoshi:32.1.0/ (regtest, emulated mocktime clock, rpcport 50735)
PASS  independent 2x plan: 5,501 buckets, every row conserves 222,222, buckets 0..3071 clamp to the whole vault, 3350..5500 to the 55,556/166,666 cap split, no one-bucket step reaches 1% of the total  (3071=(4498420, 222222, 0) 3072=(4520912, 221194, 1028) 3349=(17998040, 55562, 166660) 3350=(18088030, 55556, 166666))
PASS  independent 1.5x plan: 5,501 buckets, every row conserves 333,333, buckets 0..2989 clamp to the whole vault, 3350..5500 to 55,556/277,777  (2989=(2988429, 333333, 0) 2990=(3003371, 332959, 374))
PASS  continuity where the cliff was: 3071 to 3072 steps 1,028 sats gross, not the old 110,083-sat refund cliff; 3349 to 3350 steps 6
PASS  lower tail: pinned row is the independent bucket-3026 row and the pinned outputs/fee are the dust rule applied to it  (row=(3594076, 222222, 0) outputs=(222022,) fee=200)
PASS  upper tail: pinned row is the independent bucket-3488 row and the pinned outputs/fee are the dust rule applied to it  (row=(36000438, 55556, 166666) outputs=(55556, 166466) fee=200)
PASS  floor boundary: pinned row is the independent bucket-3072 row and the pinned outputs/fee are the dust rule applied to it  (row=(4520912, 221194, 1028) outputs=(221194, 828) fee=200)
PASS  1.5x floor boundary (dust): pinned row is the independent bucket-2990 row and the pinned outputs/fee are the dust rule applied to it  (row=(3003371, 332959, 374) outputs=(332959,) fee=374)

leg 1: lower tail, 2x bucket 3026, normal tier, maturity 1799971200
PASS  lower tail: Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  lower tail: cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=e3c6b440683741ec...)
PASS  lower tail: funding UTXO on chain is exactly 222222 sats at the cohort funding address  (0585bdc10da01432ac8af28250c9e1e93455c04b01c0f688f9ddefad1894c5db:0)
PASS  lower tail: the aggregate of the named normal shares verifies as bucket 3026 only, and its wire reveal verifies against the pinned cohort
PASS  lower tail: control secret is a real 6-of-7 stress attestation of neighbour bucket 3027, not of 3026, and both buckets clamp to identical rows
  pre-signed both 5,501-bucket tiers and completed bucket 3026 (stress, raw control) in 389 s wall, release
PASS  lower tail: control transaction is the bucket-3026 stress CET itself (same single output, stress locktime, bucket-3026 adaptor point), only the secret is the neighbour's
  pre-signed both 5,501-bucket tiers and completed bucket 3026 (normal) in 455 s wall, release
PASS  lower tail: Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=1 fee=200)
PASS  lower tail: completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  lower tail: bucket-3026 stress CET adapted with the real neighbour-bucket 3027 threshold secret rejected in its own window, identical outputs or not (consensus, guard bypassed)  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  lower tail: the normal CET is still non-final inside the stress window (consensus)  (non-final)
PASS  lower tail: normal CET accepted in its window (consensus)
PASS  lower tail: confirmed paying [222022] sats to exactly the user address alone, no provider output, locktime 1799974800  ([222022] confirmations=1 txid=3e8d45104732178eea9dbd034006aa055d972b160598d314cd35ef197f7928c5)
PASS  lower tail: spends exactly its funding output and conserves to the sat: outputs + 200 effective fee == 222222 funding, and the funding UTXO is gone

leg 2: upper tail, 2x bucket 3488, stress tier, maturity 1801180800
PASS  upper tail: Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  upper tail: cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=aecf8696d6e98207...)
PASS  upper tail: funding UTXO on chain is exactly 222222 sats at the cohort funding address  (12452e79d4fbdabf57e44c1645474284494e65e51bac264c1a131fcbfd713d3f:1)
PASS  upper tail: the aggregate of the named stress shares verifies as bucket 3488 only, and its wire reveal verifies against the pinned cohort
  pre-signed both 5,501-bucket tiers and completed bucket 3488 (stress) in 318 s wall, release
PASS  upper tail: Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=2 fee=200)
PASS  upper tail: completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  upper tail: stress CET accepted in its window (consensus)
PASS  upper tail: confirmed paying [55556, 166466] sats to exactly the user and provider payout addresses, locktime 1801180800  ([55556, 166466] confirmations=1 txid=550410727e555c1de26ef2c3dafabe5cf8c0bb93bcc7c5022e7b9cb11e1be310)
PASS  upper tail: spends exactly its funding output and conserves to the sat: outputs + 200 effective fee == 222222 funding, and the funding UTXO is gone

leg 3: floor boundary, 2x bucket 3072, stress tier, maturity 1802390400
PASS  floor boundary: Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  floor boundary: cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=4e67ee07738ab302...)
PASS  floor boundary: funding UTXO on chain is exactly 222222 sats at the cohort funding address  (0793f5a3377e906c837b492904527cf255ac627d7b239b0bc48ed7c615bd25aa:0)
PASS  floor boundary: the aggregate of the named stress shares verifies as bucket 3072 only, and its wire reveal verifies against the pinned cohort
  pre-signed both 5,501-bucket tiers and completed bucket 3072 (stress) in 401 s wall, release
PASS  floor boundary: Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=2 fee=200)
PASS  floor boundary: completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  floor boundary: stress CET accepted in its window (consensus)
PASS  floor boundary: confirmed paying [221194, 828] sats to exactly the user and provider payout addresses, locktime 1802390400  ([221194, 828] confirmations=1 txid=5f17b756b03b012768241a5850d67be6e68ba191583d82de7916729f67e9f384)
PASS  floor boundary: spends exactly its funding output and conserves to the sat: outputs + 200 effective fee == 222222 funding, and the funding UTXO is gone

leg 4: 1.5x floor boundary (dust), 1.5x bucket 2990, normal tier, maturity 1803600000
PASS  1.5x floor boundary (dust): Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  1.5x floor boundary (dust): cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=cf44685b4a4ad97e...)
PASS  1.5x floor boundary (dust): funding UTXO on chain is exactly 333333 sats at the cohort funding address  (bf1027ab1358a8c97d5b111b8e3354a5fc10730609071b0d260aeb76dbb36131:1)
PASS  1.5x floor boundary (dust): the aggregate of the named normal shares verifies as bucket 2990 only, and its wire reveal verifies against the pinned cohort
  pre-signed both 5,501-bucket tiers and completed bucket 2990 (normal) in 425 s wall, release
PASS  1.5x floor boundary (dust): Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=1 fee=374)
PASS  1.5x floor boundary (dust): completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  1.5x floor boundary (dust): normal CET accepted in its window (consensus)
PASS  1.5x floor boundary (dust): confirmed paying [332959] sats to exactly the user address alone, no provider output, locktime 1803603600  ([332959] confirmations=1 txid=2535a9875c8d92018abbba1be4a1d405e93b94d9d014252f3d5a2df2000ff9a0)
PASS  1.5x floor boundary (dust): spends exactly its funding output and conserves to the sat: outputs + 374 effective fee == 333333 funding, and the funding UTXO is gone

All 47/47 checks passed in 2103 s. Actual 5-of-7 and 6-of-7 cohort DKG shares spent the lower tail (bucket 3026, whole vault to the user), the upper tail (3488, cap split) and both floor boundaries (3072 and the 1.5x dust bucket 2990) under real regtest consensus on an emulated mocktime clock, each from the complete 5,501-bucket table pre-signed in release, and consensus refused the neighbour-bucket secret on the tail. One process held the operators, so operator independence is not proved here; no fund, Signet, live fee or peg claim follows.
```

Travas offline, rodadas no mesmo dia:
`python3 -m unittest prototype.regtest.test_rehearse_cohort_tails`
— 6 testes, OK. Elas julgam o plano independente do rehearsal
contra o plano Python de produção linha a linha (as duas
classes), as pernas fixadas, a regra de dust sobre cada bucket e
a forma do controle (mesma linha, mensagem diferente), sem nó e
sem build em Rust; como todo rehearsal daqui, nenhum dos dois
arquivos faz parte das contagens declaradas das suítes normais.
