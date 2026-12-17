# Ensaio regtest do SATBRL (fatia A11 da v1.0)

`rehearse_satbrl.py` financia, liquida e rola o cofre SATBRL
protótipo pinado (emissão de R$ 10.000 à mediana spot viva de
R$ 513.000,00 à qual uma emissão se vincula; 1.949.317 sats por
lado, 3.898.634 no total) num bitcoind regtest descartável, sob
regras de consenso reais. Os preços são preços sintéticos de
regtest, nunca dado de mercado nem publicação da PTAX; o preço
de liquidação/roll ainda assim passa pela perna real do ponto
médio da PTAX (`prototype/oracle/brl_leg.py`, os dois lados
exigidos, DECISIONS.md seção 20, trava cruzada de 0,5%).

1. **-30% (step 40), roll com aporte.** BTC/USD sintético de
   US$ 63.000 x ponto médio sintético da PTAX de 5,70 = fix de
   R$ 359.100,00. Uma perna com divergência cruzada trava e não
   seleciona preço nenhum; a CET do step 40 adaptada com a
   atestação do step 41 é rejeitada pelo consenso. A CET atestada
   confirma pagando usuário 2.784.740 / HP 1.113.694 sats (taxa
   de 200 sats da CET tirada da parte do HP); o roll gasta os
   dois pagamentos mais um UTXO de aporte do HP no cofre
   reaberto (5.569.478 sats). Aporte bruto de 1.670.845; gasto
   do HP de 1.671.244 = aporte + 200 de taxa da CET + 200 de
   taxa do roll - o excesso de arredondamento de 1 sat do
   usuário.
2. **+30% (step 160), roll com saque.** BTC/USD sintético de
   US$ 117.000 x o mesmo ponto médio = fix de R$ 666.900,00. A
   CET confirma pagando usuário 1.499.475 / HP 2.398.959
   líquidos; os dois pagamentos sozinhos financiam o cofre
   reaberto (2.998.950 sats) e o saque do HP é de exatamente
   899.284 sats = excesso bruto do HP de 899.684 + excesso do
   usuário de 0 - 200 de taxa da CET - 200 de taxa do roll.

Os dois rolls assinados passam pelo portão de recepção sem
segredos em Rust antes de qualquer hex ser emitido. Rode:

```
python3 prototype/regtest/rehearse_satbrl.py
```

Código de saída 0 só se as 23 checagens passarem (verificado em
2026-12-17, Bitcoin Core 32.1 regtest). Limites: a atestação é o
oráculo de teste do ensaio A3, não um conjunto de limiar (A9)
nem uma rodada de preço assinada (A10); os fixes sintéticos
caem exatamente em steps da grade, enquanto um fix real em
geral quantiza para a CET de 0,5% mais próxima; um único output
de financiamento pago pelo minerador, então contribuições
separadas das partes e a troca de setup não são provadas aqui.
Nada se segue sobre Signet, feeds vivos, liquidez ou peg real.
Sem mainnet, sem fundos reais, sem token.
