# Changelog

[English](CHANGELOG.md)

**Versão atual do desenho: 0.2.0 (2026-12-17).**

> **Rótulo honesto, em toda versão:** isto é o desenho, o motor e as
> simulações na régua fechada de `V1_RULER.pt-BR.md`, **NÃO um
> produto** — adoção zero, sem liquidez viva, estabilidade/peg
> reais não provados, sem token, sem implantação em mainnet, sem
> auditoria independente, sem fundos reais. Mainnet só com decisão
> expressa nova do dono. Só redes de teste (regtest/Signet) e
> emulação rotulada.

## Regra de versionamento (a partir da 0.2.0)

Versões sucessivas, nunca um desenho diferente sob a mesma versão:
**major** para mudança de desenho que quebra (v1.0.0 só quando toda
fatia de `V1_RULER.pt-BR.md` estiver fechada pelos portões —
passagem adversarial, clientes ocultos rigorosos, aceitação do
zero, conselhão de fechamento; 100% falso é proibido), **minor**
para fatia fechada ou mudança de desenho decidida, **patch** para
correções e documentação que não mudam desenho. Cada bump ganha uma
entrada datada aqui, em inglês e português no mesmo commit,
ancorada nos commits que cobre. O manifesto mantém a própria versão
datada (0.1, 2026-12-07) porque o texto dele não mudou; snapshots
arquivados (`spec/archived_snapshots.toml`) mantêm a versão sob a
qual foram escritos, porque história não se edita no lugar.

## 0.2.0 — 2026-12-17

Por que um bump minor, sem rodeio: o desenho mudou muito sob
"v0.1" e ninguém subiu a versão. Esta entrada não inventa versões
retroativas para os dias no meio; registra, do `git log`, o que de
fato mudou, e começa a disciplina acima. Estado nesta versão:
21/37 fatias da v1.0 fechadas (57%) ao lado de 40,8% da visão
completa das Fases 0-5 (`V1_RULER.pt-BR.md`) — bump de versão é
escrituração, não progresso. A 0.2.0 foi fixada nesta mesma
integração, então ela cobre as fatias abaixo em vez de gerar um
segundo minor no mesmo dia.

- **2026-12-17 — régua fechada, remediação da auditoria, decisão
  Tier 1.** Auditoria adversarial publicada na íntegra, 34 achados
  (`d657a92`), e remediada/integrada (`fd2b258`): fonte única da
  verdade `spec/params.json`, verificador de sincronia de docs, CET
  de piso retransmissível, oferta derivada, funding com teto e
  classe 1,5x decididos, tranche subordinada em BTC rejeitada com
  números (DECISIONS 21-22). SOL-09 decidida (`998df87`, DECISIONS
  23): Tier 1 bilateral, não-fungível; SATX fungível de Tier 2 é
  limite pós-v1.0 com portões. Régua fechada da v1.0 (`bf43ec0`);
  README vitrine com pesos de fase reproduzíveis (`c5d7d5f`); teto
  de emissão condicionado ao fundo ligado e encolhimento de oferta
  precificado (`78986da`, DECISIONS 24-25); shares DKG reais 5-de-7
  e 6-de-7 completaram as CETs dos dois tiers em regtest
  (`6d72560`); rodada de preço v2 assinada por shares de limiar
  reais, lado do produtor (`ec791b0`); integração `eb9f9a0`.
- **2026-12-17, mesma integração — consumidor da A10, B13, C5, C9.**
  O engine emite/resgata/confere roll com rodadas v2 assinadas por
  FROST, fail-closed (`5135f01`; sessão de assinatura sobre transporte
  ainda falta, A10 parcial); roteamento fracionário por escada de
  denominações + subconjunto exato, sem pool de buffer (`e0d6916`,
  DECISIONS 26, emulação, limites na régua); lista curta de pendências
  e este versionamento (`e940f74`).
- **2026-12-16 — economia da pool e dos claims decidida e
  implementada em emulação.** Parâmetros da pool revistos (A = 25,
  50 bps escalados por volatilidade, 80/20/0; `715a83d`), reservas
  de gênese 50/50 (`9208f08`), pausa de swaps no breaker
  (`bdde814`), taxa de roll do protocolo de 1 bp (`0c3fe65`),
  pagamentos de claim de seguro/LP, crédito e saque em espécie,
  cadência de recentragem (`294c426`), em-espécie conta zero
  (`ca3a781`), atribuição a LPs (`50c0aab`), escada de tetos ligada
  opt-in (`519481e`), forwards compostos (`8c5fa90`). DECISIONS 5,
  8-19.
- **2026-12-15 — liquidação na Signet e o motor emulado.** Cofres
  USD e EUR financiados e liquidados na Signet, as duas CETs
  confirmadas no bloco 335268 (registro on-chain datado; top-up do
  WP6 confirmado no bloco 335277, `4bbfa8f`). Oráculo de limiar:
  DKG/assinatura FROST (`a597710`), grades de CET por tier,
  transporte (`2cdf138`). Motor emulado de emissão/resgate
  (`b1287c7`), AMM híbrida (`4f88055`), taxa da AMM vinculada,
  keeper de auto-roll (`d68510d`).
- **2026-12-13 a 2026-12-14 — protótipo L1 endurecido.** Lote do
  protótipo da Fase 1 (`1f5154f`), PSBT de financiamento, refund
  com timelock, grade inteira de 301 CETs pré-assinada,
  verificadores sem segredos, ensaio de consenso em regtest (passo
  errado rejeitado, refund, as duas formas de roll), parsing
  estrito em toda fronteira, visão da cadeia e preflight de
  transmissão.
- **2026-12-08 a 2026-12-10 — desenhos de moedas.** Desenhos de
  fixing/custo de SATBRL, SATJPY, SATGBP, SATCHF, SATAUD, SATCAD,
  SATNZD, SATSEK, SATNOK, SATMXN (a v1.0 depois foi escopada para
  USD/EUR/BRL; o resto é material da visão completa), plano da
  Fase 1 na Signet, protótipo de assinatura adaptadora Schnorr
  (`7fa8e9e`), revisão adversarial do desenho v0.1 (snapshot
  arquivado, 2026-12-09).

## 0.1 — 2026-12-07

Primeiro desenho (`85df9f5`): manifesto, whitepaper, simulação;
shoot-out de AMMs e decisão da AMM híbrida no mesmo dia
(`aeb1690`). Só desenho — sem protótipo, sem cofre em rede de
teste, sem motor. Tudo depois desta data saiu, erradamente, ainda
se chamando v0.1; a 0.2.0 acima é a correção, não a alegação de que
o trabalho no meio foi um lançamento só.
