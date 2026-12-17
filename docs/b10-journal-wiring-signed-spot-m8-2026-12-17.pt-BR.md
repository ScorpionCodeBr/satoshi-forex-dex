# B10: funding no journal, repasse com teto, spot assinado e M8

2026-12-17, modo hard. Emulação em um processo, offline: sem
dinheiro real, sem mainnet, sem token, nenhuma transação montada
ou transmitida. Código: `prototype/economics_wiring.py`, novas
formas no journal do seguro em `prototype/insurance.py`, spot
assinado em `prototype/oracle/attestation_v2.py`; 15 testes em
`prototype/tests/test_economics_wiring.py`.

## O que está ligado

1. **Acréscimo de funding no journal.** A cunhagem reserva antes
   a capacidade caucionada do HP, precificada pela rodada sendo
   registrada e filtrada à chave do próprio HP do cofre; sem
   capacidade, cunhagem pausada. O funding acumula em forma
   própria (`funding_accrual`) na curva com teto decidida sobre a
   utilização do registry, sem alargar o teto de 800 bp da
   governança (teste prova que 985 bp continua recusado nesse
   caminho). O replay reconstrói o registry dos compromissos
   assinados e exige que cada par reservado/capacidade iguale o
   estado do registry naquele ponto; capacidade forjada falha no
   carregamento. Se toda oferta expirou ou foi revogada sob um
   cofre grandfathered, a capacidade efetiva é o próprio
   reservado: 100%, teto de 12%, nunca cofre grátis nem saída
   bloqueada. No roll o detentor paga o devido inteiro (20% fundo,
   resto HP); no resgate o keeper desconta dos proventos; no gap
   fica não pago conforme a seção 19.
2. **Repasse de mineração com teto.** Surcharges de CET e roll são
   entradas do journal creditando o HP, teto lido do compromisso
   assinado e reconferido no replay, conservação por assert.
   Formas seguem a entrada do motor. Sem surcharge no gap.
3. **Spot assinado + M8.** O builder v2 assina o par de spot
   mediano que já calculava (ambos ou nenhum, mesma assinatura;
   rodadas legadas sem spot validam, o motor ligado as recusa).
   Cunhagem pausa além de 10% de divergência assinada, antes de
   registrar; o M8 lê o spot da rodada registrada, banda livre de
   100 bp, inclinação 100%, teto 2.000 bp, proventos ao fundo.

Números rodados (10.000 de nocional, 10.500 de capacidade, preço
90.000): utilização 9.523 bp, funding 985 bp, uma semana 20.989
sats sobre 11.111.111 sats; spot 85.500 dá 500 bp de divergência,
400 bp de M8, 444.444 sats ao fundo; roll a 100 sat/vB contra teto
20 cobra 7.320 sats do detentor, HP arca 29.280 acima do teto,
mineradores recebem 36.600.

## Limites

A taxa real de mineração é observação do keeper: o teto limita o
que uma taxa mentirosa cobra do detentor, não a autentica.
Pagamentos do detentor são linhas de ledger; ninguém é provado
ter pago, e recusa é o shrink da seção 25, não imposto aqui.
Reconferência de bonds no carregamento exige chain view que ainda
os mostre. Assinar o spot autentica o que o conjunto de oráculos
atestou, não a verdade das venues. Só USD/EUR 2x.

## Restante exato do B10

A classe 1.5x nos termos L1/grade CET (lock do HP 200%, piso
-66,7%, forma da grade a decidir) e no journal do motor, mais
suas regressões; precificação de divergência em BRL se um
conselho a quiser (cunhagem/resgate já executam na perna viva).
O B10 fica parcial só nesse bit.
