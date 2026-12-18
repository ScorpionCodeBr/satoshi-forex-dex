# Conselho M5: o penhasco coletável e a re-alavancagem da banda dedutível (2026-12-18)

[American English](m5-cliff-and-relever-council-2026-12-18.md)

Conselho curto sobre o M5 de `docs/final-adversarial-2026-12-18.md`.
Só emulação: desenho, motor e simulações, NÃO um produto; sem
fundos reais, sem mainnet. Fixture: face de US$ 10.000, P0
9.000.000 centavos, total 2x de 22.222.222 sats, piso 4.500.000.
Todo número abaixo está travado em
`prototype/tests/test_route301.py` (`M5CliffPricedTest`). Quem
integra numera qualquer seção do DECISIONS; nenhum percentual se
move aqui.

## O que o M5 provou, dito com o lugar onde ele vive

**O penhasco é só de livro-razão, e isso muda a correção.** Na L1
nenhuma saída de CET coleta taxa de protocolo em desfecho algum
(DECISIONS 35): o passo 0 e a cauda 301 pagam os dois o cofre
inteiro, 22.222.222 sats brutos, na fixture, então a fronteira na
cadeia é plana. Os 28.614 sats só existem onde taxas de livro são
realmente coletadas — livro gerido ou omnibus — porque o resgate
deduz a taxa de 10 pb (22.222) e liquida o pagável de estabilidade,
enquanto a liquidação de gap dispensa os dois. E ele cresce: o
pagável a 300 pb/ano do lado do usuário é 6.392 sats em 7 dias
(penhasco de 28.614, uns 12,9 pb do cofre) e 333.333 num ano com o
mesmo colateral (penhasco de 355.555, uns 160 pb), e os rolls
carregam o pagável, então a idade da linhagem é o multiplicador.
Esperar abaixo do piso não tem desvantagem em satoshis no modelo
de livro (o cofre inteiro é constante em sats; o valor em fiat
continua caindo), então quem quer sats coleta o penhasco atrasando.
Isso é real, precificado e limitado pela taxa mais o pagável
acumulado — não é colateral novo e não rouba cofre nenhum; quem
perde é o fundo e o provedor, que nunca coletam o pagável.

**A re-alavancagem da banda era a contribuição da própria rota.**
No piso menos um centavo, o produto financia uma face nova de
999.000 dos antigos 1.000.000 de centavos (99,9%, colateral
22.200.004, taxa 22.200); um segundo -60% apresenta uma obrigação
de 10.822.523 sats. Um centavo abaixo de 4.477.501 o rombo é
exatamente 1 sat e a emissão pausa até um post-mortem. Um gatilho
de 1 satoshi decidindo entre seguro novo sem fricção e pausa da
moeda não é defesa, e a frase do conselho original — anexar uma
posição segurada nova ao lado sacado pagaria gente para coletar o
penhasco — vale também para o lado não sacado.

## Formas contadas

- **(A) Cobrar taxa e pagável também no gap.** Remove o penhasco
  do livro, e recusada: inexequível na L1 (a CET 301 já paga o
  cofre inteiro ao detentor; o livro reivindicaria sats que a
  cadeia entregou), tira 22.222 sats mais o pagável inteiro de um
  detentor já prejudicado (a -60% a taxa sozinha é uns US$ 8 de uma
  recuperação de US$ 8.000, o pagável sem teto com a idade), a
  fórmula do rombo é bruta então o seguro não cobre nada disso, e
  reescreve as formas de diário e o replay das seções 19/37. Se um
  portador de taxa um dia for construído, ele precisa ser uniforme
  ou afunilado através da fronteira por desenho — esse é o momento
  ao qual esta decisão pertence.
- **(B) Dispensar taxa/pagável no passo 0.** Move o penhasco para o
  ponto médio entre os passos 1 e 0 em vez de removê-lo, quebra o
  replay de diários velhos que registraram a taxa do passo 0, e
  continua só de livro. Recusada.
- **(C) Pausar a moeda em qualquer saída de gap.** O fundo não é
  tocado na banda dedutível, e um cofre de US$ 100 (222.222 sats no
  total) um centavo abaixo do próprio piso pararia a emissão de uma
  moeda inteira até um post-mortem manual — uma alavanca de
  sabotagem precificada em um cofre velho pequeno. Recusada como
  desproporcional; uma versão com prazo é decisão do conselho de
  fechamento, não desta fatia.
- **(D) Limitar a face nova.** Qualquer teto é arbitrário, e o
  caminho manual de emissão o contorna igual. Recusada.
- **(E) Remover a perna de mint roteada; precificar o resto.
  Escolhida.**

## O que mudou

`prototype/route301.py`: toda perna de mint agora recusa pelo nome
(M5), rombo zero incluído; a saída na mesma rodada não queimada
continua funcionando, e o replay ainda aceita entradas históricas
da versão 1 que carregam um mint, então diários velhos carregam. A
rota é só-de-saída sem exceção.

## Resto honesto

Isso remove a re-alavancagem atômica sem fricção, não a
re-alavancagem: um detentor ainda pode emitir pelo caminho normal
na banda dedutível, com montagem de cofre, casamento de provedor e
rodadas próprios — fricção real numa queda, não um muro. Capacidade
de provedor com caução e prêmios precificados por risco (M6) são as
defesas reais e nenhuma está composta. O penhasco fica, precificado
acima e em teste: só de livro, 12,9 pb numa semana crescendo com a
idade da linhagem, plano em bruto na L1, e nenhum documento pode
chamar a fronteira de livro da 301 de plana. O saque do livro por
ordem de chegada não muda e continua sendo a maior injustiça fora
de uma coorte.
