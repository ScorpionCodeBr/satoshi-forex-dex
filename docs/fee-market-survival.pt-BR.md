# Sobrevivência ao mercado de taxas (V1_RULER A12)

Toda transação do cofre carrega a taxa do minerador fixada dentro de
assinaturas pré-assinadas ou coassinadas, então RBF não é uma saída
unilateral: substituir uma CET ou um reembolso exige assinaturas novas
que a parte perdedora não tem motivo para dar. A saída que o Bitcoin de
produção realmente oferece é o CPFP comum (o filho paga pelo pai),
construído e precificado em `prototype/fee_market.py` e ensaiado em
regtest em `prototype/regtest/rehearse_fee_market.py`.

## O que pode ser impulsionado, e por quem

| Transação | Impulso unilateral | Quem paga o filho |
|---|---|---|
| CET, liquidando | Qualquer parte gasta o próprio pagamento | Quem impulsiona, daquele pagamento |
| CET, rolando | Sem filho avulso: o roll gasta os dois pagamentos, então o próprio roll é o filho CPFP (`roll_cpfp_fee_sats`) | O HP, nas duas formas de roll (aporte maior, ou saque menor); o usuário paga 0 |
| Reembolso | Qualquer parte, saída própria | Quem impulsiona |
| Financiamento | Só a saída de troco da própria parte; a saída 2-de-2 do cofre não pode ser impulsionada sozinha | Quem impulsiona |
| Roll | Só a saída de saque do HP, quando existe | O HP |

Limites, ditos com clareza: um financiamento com entradas exatas e sem
troco, e um roll com aporte, **não têm caminho de impulso unilateral**.
Mantenha uma saída de troco, ou coassine uma substituição enquanto as
duas partes ainda cooperam. Num pico de taxas, o HP pode racionalmente
recusar rolar a preço de mercado, já que a taxa do roll é dele; a
alternativa é liquidar e o usuário fazer o próprio CPFP, não um roll
forçado.

## Números

Uma CET de duas saídas tem 154 vB; com a taxa acordada de 200 sats, são
1,30 sat/vB. Um filho P2TR de uma entrada e uma saída tem 111 vB, então
elevar o pacote a 50 sat/vB custa 13.050 sats a quem impulsiona, e a
100 sat/vB na CET de piso, de saída única, 22.000 sats — 9,9% de um
cofre de 222.222 sats. Um impulso CPFP é um vazamento do peg só para
quem impulsiona; a saída da contraparte nunca se move. Por isso o teto
de taxa é um argumento obrigatório de quem chama, sem padrão, e um
impulso além do teto é recusado nomeando a taxa alcançável, nunca
encolhido em silêncio.

O prazo que torna isso sobrevivência: o reembolso fica transmissível no
seu locktime (vencimento mais um dia de graça nos termos naturais). Uma
CET ainda não confirmada então corre contra um reembolso que a parte
que lucra desfazendo ao par pode impulsionar à vontade.
`assess_deadline` responde, com mercado e relógio observados por quem
chama, se o teto alcança o mercado a tempo — e diz `cap_insufficient`,
com o valor que falta, quando não alcança. Este módulo não busca taxa
nenhuma e não inventa nenhuma.

Recusas, todas com números: pai confirmado ou não visto, impulso avulso
de CET com roll planejado, teto excedido, poeira ou entradas
insuficientes, pacote já no alvo, moedas da contraparte, entradas
duplicadas, scripts que não são P2TR/P2WPKH, valores não inteiros. O
filho é v2 e sinaliza RBF, então quem impulsiona pode substituir o
próprio filho se o mercado se mover de novo — ao contrário do pai
pré-assinado.

## Honestidade de mecanismo

CPFP comum, retransmissível no Bitcoin de produção hoje. TRUC v3 e
Pay-to-Anchor também existem em produção e foram medidos no regtest do
Core 32.1.0 desta máquina (`prototype/regtest/probe_truc_p2a.py`), e
então recusados como padrão da CET: uma âncora efêmera não gasta é
poeira, então uma CET é só-pacote ou autorretransmissível, nunca as
duas. Nada aqui depende de v3, de retransmissão de pacotes, nem de
proposta não ativada.

O ensaio em regtest usa aceitação real de mempool, substituição RBF e
montagem de bloco pelo minerador, com o bloco encolhido
(`-blockmaxweight=7000`) para vinte concorrentes serem um pico em vez de
vinte mil: **seleção real, escala emulada**. A emulação de retrato nos
testes (`rehearse_congestion`) é gulosa por taxa do pacote, sem
chegadas, e é rotulada assim. Nenhuma das duas afirma nada sobre
profundidade de mempool em mainnet, ritmo de chegadas, nem a taxa que um
pico futuro alcançará. Nenhum driver ainda observa uma mempool viva e
dispara o impulso automaticamente; o construtor devolve uma transação
não assinada para a carteira de quem impulsiona. Só offline/regtest: sem
dinheiro real, sem mainnet, sem token.
