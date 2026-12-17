# Keeper de auto-roll na cadeia (fatia A13 da v1.0)

[English](KEEPER.md)

O keeper emulado (`prototype/autoroll.py`) decide quando um cofre
observado está devido. `prototype/keeper_chain.py` leva essa
decisão a uma cadeia por meio de ações injetadas, e
`rehearse_keeper.py` as liga a um nó regtest descartável mais os
construtores de transação Rust existentes:

```
python3 prototype/regtest/rehearse_keeper.py
```

Preços sintéticos em degraus exatos da grade, o cofre SATUSD
fixado do protótipo (US$ 100 a US$ 90.000, 111.111 sats por
lado). Quatro pernas, todo valor lido de volta da transação
confirmada:

1. **Roll com top-up co-assinado a −30%.** Uma rodada de
   verificação registrada marca o cofre como devido; o keeper
   planeja o roll, inicia o relógio da co-assinatura e não
   transmite nada. Assinado a tempo: a CET confirma (usuário
   158.730 / HP 63.292 sats, a taxa de 200 sats da CET saindo da
   parte do HP) e o roll gasta os dois pagamentos mais o UTXO de
   top-up do HP no cofre reaberto de 317.460 sats. Desembolso do
   top-up exatamente 95.638 = top-up bruto 95.238 + 200 de taxa
   da CET + 200 de taxa do roll. O sucessor no motor é registrado
   com os mesmos valores.
2. **Roll com retirada co-assinado a +30%.** Os dois pagamentos
   sozinhos financiam o cofre reaberto de 170.940 sats; 50.882
   sats saem para o endereço de pagamento do HP.
3. **Silêncio na co-assinatura.** Antes do prazo o keeper espera
   e não transmite nada; passado o prazo, a CET atestada liquida
   sozinha e a oferta é queimada. Nenhum refund é enviado, e o
   consenso então rejeita o refund pré-assinado, cuja saída de
   financiamento a CET gastou.
4. **Silêncio do oráculo.** Nenhuma atestação chega; o keeper
   espera o locktime do refund (vencimento mais um dia) e o
   refund pré-assinado confirma devolvendo 111.011 sats a cada
   lado.

## Por que recusa não é refund

Um refund devolve a colateral original a cada lado; uma CET
atestada paga a divisão da grade. A −30%, a CET paga 158.730 sats
ao usuário e o refund pagaria 111.011, então um keeper que
respondesse a uma recusa ou timeout de co-assinatura com um
refund pagaria 47.719 sats à parte que recusou, por recusar, e
desfaria o cofre ao par. A tabela é, portanto: atestado e
co-assinado a tempo, roll; atestado e recusado, silencioso além
do prazo, ou assinado tarde demais, a CET liquida sozinha
(DECISIONS.md, seção 25); nenhuma atestação, o refund com
timelock, a única saída que um 2-de-2 então tem; atestado fora da
grade, bloqueado, nada transmitido.

O prazo da co-assinatura é o mais cedo entre o timeout de 240
segundos, a frescura de registro de 600 segundos da rodada
assinada menos uma margem, e o locktime do refund menos uma
margem de segurança de uma hora, para uma CET nunca ficar
correndo contra o refund. A ordem CET primeiro torna o
descumprimento seguro: os dois pagamentos já estão nas mãos dos
donos antes de o roll gastá-los.

Uma liquidação por recusa do HP não é isenta de taxa na v1.0, a
pergunta que a seção 25 de DECISIONS.md deixou para esta fatia:
um timeout não prova nada sobre quem ficou em silêncio, e uma
recusa não assinada e um timeout fabricado são indistinguíveis,
então dispensar a taxa de resgate de 0,10% em qualquer um dos
casos pagaria a quem aprendesse a falsificá-los. Uma recusa
assinada sobre um transporte de co-assinatura autenticado é o
gatilho de reabertura. Taxas de protocolo continuam números do
ledger; nenhuma saída de CET coleta uma na cadeia.

## Limites honestos

A resposta da co-assinatura é um status fornecido pelo chamador,
não uma sessão MuSig2 interativa sobre um transporte, e as duas
chaves de teste assinam dentro do exemplo Rust, como em A3/A11.
A atestação da CET é o oráculo de teste do rehearsal, não um
conjunto de limiar, e a rodada assinada do motor e a atestação
DLC são dois artefatos do mesmo preço sintético, não um ligado ao
outro. Degraus exatos da grade são ensaiados; fora da grade, o
sucessor da cadeia (preço do degrau) e o sucessor do motor
(preço exato) divergem, o que o keeper registra pelo nome com a
cadeia como autoridade, testado em unidade, não ensaiado. O motor
emulado não tem transição de refund, então um refund é terminal
no diário do keeper enquanto seu registro no motor continua
aberto. Um processo keeper, relógio fornecido pelo chamador, sem
observação de mempool nem aumento de taxa, mocktime, moedas de
regtest. Nada sobre Signet, feeds vivos, liquidez ou um peg real
decorre disso. Sem mainnet, sem fundos reais, sem token.
