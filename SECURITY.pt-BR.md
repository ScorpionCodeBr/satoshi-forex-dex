# Política de Segurança

[English](SECURITY.md)

## Estado: fase de desenho, sem auditoria

O Satoshi Forex DEX (SFD) é um **documento de desenho e uma
simulação**. Não há token implantado, contrato em mainnet, testnet
com valor real, e nenhuma auditoria foi feita. Não trate nenhuma
parte deste repositório como código pronto para produção, e não
envie fundos a nenhum endereço que alegue ser SATX.

## Como relatar uma vulnerabilidade

Se você encontrar uma falha no desenho (matemática de pagamento do
DLC, fórmula de taxa cruzada, limiar do oráculo, lógica de rolagem,
fundo de seguro, arbitragem do peg, recentragem do AMM, liquidação
de forwards) ou no `simulate.py`:

- **Não abra uma issue pública** para qualquer coisa que pudesse ser
  explorada se este desenho um dia for implantado.
- Abra um **aviso de segurança privado** no GitHub (aba Security →
  Report a vulnerability) com:
  1. A descrição da falha e qual seção do `WHITEPAPER.md` ela afeta.
  2. Um exemplo numérico concreto (preço de entrada, preço de
     liquidação, valores, par de moedas) mostrando a perda ou o
     invariante quebrado.
  3. A sua correção proposta, se tiver uma.
- Se os avisos privados não estiverem disponíveis no repositório,
  abra uma issue intitulada "Security: private report requested",
  sem detalhes do exploit, e um mantenedor entrará em contato para
  receber os detalhes em privado.

Nós confirmaremos o recebimento, avaliaremos o relato e publicaremos
uma correção e uma nota pública quando ele estiver entendido. Não há
programa de recompensa por bugs nesta fase.

## O que está no escopo

- As fórmulas de pagamento e rolagem do cofre DLC (`WHITEPAPER.md`
  §3, Apêndice A).
- A fórmula de taxa cruzada e os dois caminhos de troca (§4).
- O limiar do oráculo, a construção do cruzamento de câmbio e o
  desenho do disjuntor (§5).
- A lógica de mint / redeem / arbitragem do peg (§4, §7).
- Os fundos de seguro por moeda e os tetos de oferta em fases (§7,
  §8, §10).
- O desenho do contrato forward (§4.4).
- O `simulate.py` — qualquer caso em que a saída dele não bate com o
  whitepaper.

## Fora do escopo

- Qualquer endereço, site, token ou conta de rede social que alegue
  ser SATX. São golpes: o SATX não existe como token. Relate-os à
  plataforma onde aparecem.
- Projetos de terceiros mencionados para comparação (uma plataforma
  de câmbio de stablecoins permissionada, um protocolo de ativos
  sintéticos, o desenho stableswap, um AMM de stablecoins). Relate
  problemas aos mantenedores deles.

## Salvaguardas de implantação (planejadas, ainda não implementadas)

Antes de qualquer BTC real estar envolvido, o roadmap exige: um
protótipo de DLC em Signet sem valor real, uma testnet de oráculo de
limiar, duas auditorias independentes mais verificação formal das
fórmulas de pagamento e de taxa cruzada, e tetos de oferta por moeda
em fases em código imutável (equivalente a US$ 100 mil → US$ 1 milhão
→ US$ 10 milhões), com a escala pausada depois de qualquer saque do
fundo de seguro até um post-mortem público. Veja `WHITEPAPER.md` §10
e `ROADMAP.md`.
