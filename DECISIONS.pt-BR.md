# Registro de decisões — ÍNDICE em português (não é tradução)

> **Este arquivo não decide nada e não é uma segunda fonte.**
> `DECISIONS.md` (seções 1–53 em 2026-12-18; a contagem de
> linhas não é repetida aqui, porque envelhece em silêncio — o
> teste do índice trava as linhas das seções) é o
> único registro normativo. Em qualquer divergência — de número, de
> alcance ou de interpretação — **o inglês governa, sempre**, e este
> índice está errado até ser corrigido. Nenhuma implementação,
> auditoria ou citação pode se apoiar neste arquivo: cite a seção do
> inglês.
>
> Por que só um índice: traduzir milhares de linhas de decisões vivas às
> pressas criaria exatamente o perigo que a varredura C7 nomeou —
> uma segunda fonte da verdade que deriva em silêncio, onde um leitor
> em português implementa o parâmetro velho com confiança. Um índice
> de títulos não pode derivar num parâmetro errado, porque ele não
> carrega parâmetro nenhum além dos que já estão no título inglês.
> Se um dia houver tradução completa, ela precisa de dono, de checagem
> mecânica de paridade (seções e números, como o docs-sync já faz para
> o whitepaper) e de atualização no mesmo commit de cada decisão
> nova — ver `docs/translation-policy.pt-BR.md`. Até lá, isto é o mapa.
>
> Cada linha abaixo é o título da seção, traduzido, mais onde ela
> começa no inglês. Resumos de corpo foram recusados de propósito:
> um resumo de duas linhas de uma decisão de 200 linhas é onde o
> alcance se perde. Decisões superadas continuam listadas, porque o
> registro é história; a superação está marcada onde o próprio
> título seguinte a declara.

| § | Título (tradução do título inglês) | Linha no EN |
|---|---|---|
| 1 | Rollup: o alvo decidido da Fase 2 (nomeado só no inglês, de propósito) | 10 |
| 2 | BULL2: negociável, um token por moeda (Fase 2) | 59 |
| 3 | Atraso do oráculo: TWAP de 15 minutos em horas de estresse | 106 |
| 4 | Próximo marco: rolagem do WP6 no vencimento | 142 |
| 5 | Taxa de protocolo de rolagem: 1 bp, usuário paga, divisão fundo/keeper | 165 |
| 6 | Oráculo: transporte autenticado antes de repartilha de shares | 248 |
| 7 | Parâmetros da pool: A = 50, faixa CL 25 bp, divisão de taxas 70/30/0 — **revisado pela §8** | 319 |
| 8 | Parâmetros da pool revisados: A = 25, faixa 50 bp escalada por volatilidade, divisão 80/20/0 | 483 |
| 9 | Divisão da reserva de gênese: CL 50% / stableswap 50% | 635 |
| 10 | Swaps durante um disjuntor: pausa até uma recentralização de nível de estresse | 806 |
| 11 | Cadência de recentralização: gatilho de 25 bp, idade máxima de centro de 24 h | 944 |
| 12 | Saldo de seguro em espécie: conta zero, nunca convertido | 1061 |
| 13 | Fatia LP da metade não alocada: atribuição taxa-por-parte em sats | 1202 |
| 14 | Quem paga o keeper de recentralização: o LP, por um balde pré-fundado cortado da fatia LP | 1372 |
| 15 | Aplicação da cadência de recentralização: parcial, só antiabuso | 1617 |
| 16 | Gatilho de reivindicação de seguro: sem permissão, não pago, cadência de carona do keeper, sem portão de aplicação | 1791 |
| 17 | Reivindicações atribuídas: gatilho sem permissão e não pago, amarração de destino, cadência consultiva, sem portão | 2025 |
| 18 | Alocação de haircut por detentor: maior resto | 2255 |
| 19 | Autorização e prova de draw / draw_in_kind: o evento de gap journalizado autoriza, gatilho só por referência, destino em escrow | 2431 |
| 20 | Lado da PTAX: o ponto médio exato de compra e venda | 2635 |
| 21 | Conselho de economia da auditoria: funding com quebra e teto, classe 1,5x, sem tranche BTC, taxa de divergência, BULL2 dependente da pool omnibus | 2794 |
| 22 | Conselho de economia SOL: teto fica, sem taxa de volatilidade, M8 sobre pior-de, forwards SATX com teto, fatia do oráculo desde a gênese | 2868 |
| 23 | SOL-09 Nível 2: Nível 1 bilateral, não fungível por ora; SATX fungível é limite pós-v1.0 | 2937 |
| 24 | Teto de mint condicionado ao fundo ligado, com o piso de bootstrap de nível 0 | 2988 |
| 25 | Encolhimento de supply no Nível 1: liquidar, não socializar; pré-requisitos do B10 nomeados | 3038 |
| 26 | Roteamento fracionário (M11): escada de denominações, sem pool de buffer | 3097 |
| 27 | Pausa de classe B, taxa de velhice e gênese larga (SOL-04, C4/G4/M3) | 3154 |
| 28 | Fator R global SOL-03 rejeitado para o Nível 1; candidato continua desligado | 3217 |
| 29 | Sobrevivência no mercado de taxas: CPFP simples, teto obrigatório, a rolagem é a filha (A12) | 3300 |
| 30 | Churn corrigido num sentido, haircut quantificado, taxas de mineração de cofres pequenos (B8) | 3361 |
| 31 | Transporte do oráculo: inundação de evidência assinada sem líder, sem líder, sem quadro no caminho crítico (A14) | 3422 |
| 32 | Taxas de mineração de cofres pequenos: repasse com teto, sem mínimo duro, ciclo semanal fica; registro de capacidade com bond construído (B10) | 3466 |
| 33 | Vazamento de vault-id (C6/M4): baldes de coorte, não decomposição em dígitos; agenda diária; limiar e grade Rust ligados (A15) | 3523 |
| 34 | Ligação de economia: funding journalizado, repasse com teto, spot assinado, M8 (B10) | 3576 |
| 35 | Recusa de coassinatura liquida a CET, e não é grátis na v1.0 (A13) | 3621 |
| 36 | Baldes de coorte fechados em emulação: pré-assinatura variável, shares em regtest, driver fixado, evento por operador, banda 1,5x (A15) | 3650 |
| 37 | CETs de cauda por cofre: o penhasco de reembolso está fechado, caudas de coorte não — **caudas de coorte depois na §38** | 3732 |
| 38 | Caudas de coorte: enumeração da tabela completa, 5.501 baldes por nível | 3830 |
| 39 | Desvio de grade não é trabalho da franquia: grade geométrica v2 adotada, primeira perda de gap de 50 bp fica | 3900 |
| 40 | Restos de código do C8: piso de graça de reembolso, sem taxa de redeem na 301, caudas do WP5 pré-checadas | 3969 |
| 41 | Liquidação antecipada unilateral: evento de primeira passagem por cofre, checkpoints de coorte a cada seis horas | 4033 |
| 42 | Cotação v2 do roteador admite a cauda 302; funding são duas quantidades nomeadas | 4068 |
| 43 | O portador do fundo na L1: fundo de época de coorte segurada fechada, e o que é impossível | 4114 |
| 44 | Liquidação antecipada fiada: checkpoint de coorte gasto, sessões, keeper, enchimento | 4178 |
| 45 | Proposto ao conselho de fechamento, não decidido: política de tradução e formato assinado v3 | 4215 |
| 46 | Liquidação antecipada por operador: processos separados, queima durável, revelação primeiro no quadro | 4242 |
| 47 | Borda antecipada da grade v2: o gatilho é um preço, então a zona é a imagem do seletor | 4280 |
| 48 | A saída de taxa v2 do fundo no construtor em Rust e nos drivers | 4315 |
| 49 | Cauda 301 roteada: a perna de mint é uma armadilha, a rota só-de-saída está construída — **caso de mint superado pela §52** | 4351 |
| 50 | O quadro verifica e o relógio tem teto: H1/M4 do adversarial final | 4392 |
| 51 | O fundo de época responde H2–H5 e M1/M2/M3/M6: fantasmas amarrados, dissolução com carência, só-no-vencimento impresso | 4433 |
| 52 | M5: a perna de mint roteada é removida sem exceção, o penhasco é só de livro e está precificado | 4497 |
| 53 | O conselho de fechamento: C7 e C8 julgados na régua como escrita, 37/37 condicionado à CI hospedada, desenho 0.11.0 | 4534 |

Desenho, motor e simulações, **NÃO um produto** — adoção zero, sem
liquidez viva, estabilidade/peg real não provados, mainnet só com
decisão expressa nova do autor.
