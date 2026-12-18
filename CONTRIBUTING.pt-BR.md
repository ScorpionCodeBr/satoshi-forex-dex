# Contribuindo para o Satoshi Forex DEX (SFD)

[English](CONTRIBUTING.md)

Obrigado pelo seu interesse. O SFD é um projeto em fase de desenho:
não há token implantado, nem mainnet, nem fundos reais envolvidos.
Contribuições nesta fase são sobre tornar o desenho correto, honesto
e verificável.

## O que é mais útil agora

- **Confira a matemática.** Reproduza os números de pagamento do DLC,
  taxa cruzada, troca, comparação de custos, forward e taxas do
  `WHITEPAPER.md` (§3.3, §4.2, §4.4, §6, §7) e relate qualquer
  divergência. Rode `python3 simulate.py` primeiro — todo número do
  artigo precisa sair desse script.
- **Desafie as hipóteses de confiança.** O desenho do oráculo (§5) —
  um único feed BTC/USD corrompendo todas as moedas de uma vez — e a
  ponte rollup / BitVM2 são os pontos mais fracos. Ataques concretos
  ou construções melhores são bem-vindos.
- **Desafie o desenho do AMM.** Liquidez concentrada recentrada pelo
  oráculo contra stableswap: construa a comparação por simulação que
  o whitepaper pede na §12.
- **Adicione uma moeda.** Um SATX novo é um feed de preço e um
  conjunto de parâmetros, não um sistema confiável novo — mas precisa
  da sua revisão de diversidade de oráculo: quais corretoras cotam
  BTC/X diretamente, qual referência de banco central cobre USD/X, e
  quais são os custos locais de câmbio hoje.
- **Melhore a simulação.** Estenda o `simulate.py` com caminhos de
  preço novos (quedas com gap, atrasos de oráculo, secas de liquidez
  de HP, slippage em pool fino), desde que todo número novo seja
  reproduzível a partir da saída do script.
- **Corrija os documentos.** Erros de digitação, explicações pouco
  claras e deriva de tradução entre as versões em inglês e português.

## Como contribuir

1. Abra uma issue primeiro para qualquer coisa maior que um erro de
   digitação, descrevendo o problema e a mudança proposta.
2. Faça fork do repositório, faça a sua mudança numa branch e abra um
   pull request contra `main`.
3. Mantenha os documentos públicos em inglês americano. Se mudar o
   whitepaper, o README ou o manifesto em inglês, atualize a versão
   em português no mesmo pull request.
4. Não mude números, parâmetros ou lógica de pagamento sem mostrar a
   saída da simulação recalculada que sustenta a mudança.

## Rodando a simulação

Nenhuma dependência além de Python 3. Sem chamadas de rede, sem
fundos reais.

```bash
python3 simulate.py
```

Saída esperada: a tabela de liquidação do SATEUR, as três trocas do
AMM (10.794,60 USD / 53.973,00 BRL / 58.290,84 BRL), a troca
mint/redeem (10.778,41 USD), a comparação banco-contra-SFD de US$
545, o hedge forward de € 100.000 (R$ 583.200) e o total de taxas de
€ 44,66 — tudo batendo com o whitepaper. Se a sua mudança alterar
qualquer número impresso, diga isso explicitamente no pull request e
explique por quê.

## Regras básicas

- **Sem fundos reais, nunca, nesta fase.** Não envie BTC nem qualquer
  outro ativo a nenhum endereço que alegue ser SATX. Não peça isso a
  ninguém.
- **Sem promessas.** Não alegue que o SFD está vivo, auditado, sem
  confiança ou garantido no seu peg. Ele é minimizado em confiança
  por desenho, com os riscos residuais declarados no
  `WHITEPAPER.md` §9 e no `RISKS.md`.
- **Sem conselho financeiro, jurídico ou tributário** em issues ou
  pull requests. Em particular, não apresente trocas on-chain como
  forma de remover obrigações tributárias.
- Seja direto e específico. Uma correção curta e conferida vale mais
  que uma proposta longa e não verificada.

## Código de conduta

Seja respeitoso e presuma boa-fé. Discordância sobre o desenho é
esperada — mantenha-a sobre a matemática e o modelo de confiança,
com números anexados.
