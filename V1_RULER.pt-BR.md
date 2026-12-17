# Régua da v1.0 do SFD — denominador fechado (2026-12-17)

[English](V1_RULER.md)

Este arquivo fixa o que "100% da v1.0" significa, para que o progresso seja
uma contagem de fatias nomeadas com evidência, nunca uma impressão. Ele foi
inventariado a partir da árvore em `f7dab1d` (incluídas a remediação da
auditoria adversarial e a DECISIONS 23) em três frentes paralelas: L1/oráculo,
engine/economia, docs/portões.

## Duas réguas, sempre lado a lado

- **v1.0 (este arquivo): 15/37 fatias fechadas = 41%.** Escopo: o desenho
  Tier-1 bilateral, não fungível, decidido na DECISIONS 23, para USD/EUR/BRL —
  desenho, motor e simulações alcançáveis só com nós e código: offline,
  regtest, Signet e emulação rotulada. Emulação conta, e diz que é emulação.
- **Visão completa, Fases 0–5 (`ROADMAP.md`): ~39%, estimativa herdada.** Esse
  número não tem derivação publicada no repositório (sem pesos por fase),
  então ele fica registrado aqui como não auditável e congelado até que a
  fatia C3 publique pesos reproduzíveis. Redefinir a v1.0 nunca pode parecer
  um salto de progresso: os dois números são reportados juntos, toda vez.

Uma fatia só está **fechada** com código e testes/evidência na árvore. Parcial
nomeia exatamente o que falta. Os itens remanescentes de
`ADVERSARIAL_AUDIT_2026-12-17.md` vivem aqui como fatias ou limites honestos,
não como uma fila separada infinita. O calendário não se espera nem se finge:
o roll on-chain do WP6, com vencimento em 2026-12-22, é uma observação datada
pós-fatia, com gatilho de reabertura pré-registrado se ele falhar.

## A — L1 / DLC / oráculo (7/15)

| # | Fatia | Estado | Evidência / exatamente o que falta |
|---|---|---|---|
| A1 | Termos do cofre + grade de CETs, sats inteiros (USD/EUR/BRL) | fechada | `sfd-vault` terms/cet; regressão de deadlock do piso |
| A2 | Conjunto de transações DLC Taproot (assinaturas adaptadoras, 301 CETs, refund, formatos de roll, verificadores sem segredo) | fechada | módulo Rust de tx, 113 testes Rust, vetor entre linguagens |
| A3 | Ensaio de consenso em regtest (passo errado rejeitado, janela de prioridade, refund, rolls) | fechada | ensaio em regtest, 49/49 |
| A4 | WP5 em Signet, oráculo único (CETs SATUSD+SATEUR confirmadas, bloco 335268) | fechada | registro on-chain datado, 2026-12-15 |
| A5 | Visão da cadeia + segurança de broadcast / preflight | fechada | chainview, preflight, verificadores de propriedades |
| A6 | Rodadas de oráculo único + atestação DLC (TWAP, halt cruzado, registro de nonces) | fechada | oracle/dlc/bip340, registros de rodadas ao vivo |
| A7 | Criptografia de limiar por operador (DKG, FROST, transporte, bulletin board, segurança de QC) | fechada (loopback/emulação) | módulos frost/threshold/transport/consensus + testes |
| A8 | Roll do WP6 de ponta a ponta conduzido pelo próprio driver | parcial | formatos provados via exemplo Rust; falta roll em regtest no nível do driver (top-up + saque). Roll em Signet em 2026-12-22 = observação datada |
| A9 | Shares de limiar completam uma CET real | parcial | a CET de tier em regtest usou segredos de teste; faltam shares reais 5-of-7/6-of-7, os dois tiers, janela de estresse |
| A10 | Rodada de preço v2 assinada | parcial | atestação v2 + TWAP de estresse construídos; não ligados à assinatura FROST → contabilização no engine |
| A11 | Cofre SATBRL liquidado | parcial | perna/feeds/caminho offline prontos, nunca financiado; falta liquidação + roll em regtest |
| A12 | Sobrevivência no mercado de taxas | parcial | sem construtor de bump CPFP, sem ensaio de congestionamento; quem-paga por linha exigido |
| A13 | Keeper de auto-roll on-chain | parcial | keeper fechado só sobre engine emulado; falta keeper → roll em regtest, recusa/timeout de coassinatura → refund |
| A14 | Vivacidade do oráculo sob falha | parcial | segurança/fail-closed provados; falta harness de partição/perda provando o limite de vivacidade declarado ou o fail-closed, decisão de transporte registrada |
| A15 | Decomposição em dígitos (vazamento do vault-id, C6/M4) | aberta | alcançável com nós e código; construir ou mover para os limites por decisão datada do conselho — nunca em silêncio |

## B — Engine / AMM / economia (6/13)

| # | Fatia | Estado | Evidência / exatamente o que falta |
|---|---|---|---|
| B1 | Ledger do ciclo de vida do cofre + máquina de estados (USD/EUR/BRL) | fechada | lifecycle + testes + verificador de propriedades |
| B2 | Mint/redeem/roll do engine, supply derivado | fechada (emulação) | engine + testes; o BRL não tem feed PTAX ao vivo no engine |
| B3 | AMM híbrido vinculado ao oráculo (centro/breaker derivados) | fechada (emulação) | amm/bound_amm/recentre + testes |
| B4 | Roteador AMM+backstop, cofres inteiros | fechada | router + testes + verificador |
| B5 | Seguro + taxa de estabilidade + escada de tetos | parcial | `dynamic_cap` não está em `check_mint`; ligar ou registrar uma exclusão fundamentada |
| B6 | Auto-roll + composição (seguro+autoroll+roteador, journal/replay) | fechada (emulação) | autoroll/composed + testes |
| B7 | Forwards bilaterais, colateral 2x, banda [0.5x, 2.0x] | fechada (emulação) | forwards + testes |
| B8 | ABM de estresse com ledger completo de quem-paga | parcial | faltam taxas de mineração L1 dos rolls, spread/slippage da jornada inteira; definição de churn a corrigir; asserts de conservação, pagador por linha |
| B9 | Validação independente de `simulate.py` (P7, prova não circular) | parcial | fatias 2–3 feitas; ~30 seções inline ainda autorreferentes |
| B10 | Ligar a economia já decidida (DECISIONS 21–22) | parcial | funding com kink, classe 1.5x, taxa de divergência codificados **desativados**; faltam ligação, divergência autenticada pelo oráculo (nunca afirmada), regra de encolhimento do supply, regressões |
| B11 | Pausa classe-B da SOL-04 + alargamento de CL (C4/G4/M3) | aberta | só existe a sobretaxa de fim de semana opt-in |
| B12 | Fator R corrigido da SOL-03 | parcial | candidato desativado testado, déficit exposto; falta decisão do conselho com números e, se adotado, ligação/anti-corrida-bancária |
| B13 | Roteamento fracionário (M11) | aberta | o roteador liquida só cofres inteiros |

Já decidido, não se reabre sem fato novo: funding dinâmico adotado em forma
modificada (teto rígido de 12%), classe 1.5x, tranche subordinada em BTC
rejeitada com números, taxa de divergência worst-of, Tier-1 bilateral /
BULL2 condicionado ao pool (DECISIONS 21–23). Ainda precisam de decisões
internas do conselho com números: fator R (B12), desenho da SOL-04 (B11),
regra de encolhimento do supply (B10), churn e tempo-até-o-fundo-alvo (B8),
haircut quantificado além do fundo (um fundo de 5% cobre um gap de 2x só até
cerca de −51.5%).

## C — Docs / aceitação / portões (2/9)

| # | Fatia | Estado | Evidência / exatamente o que falta |
|---|---|---|---|
| C1 | Fonte única da verdade + docs-sync | fechada | `spec/params.json`, docs-sync 91/91 |
| C2 | Paridade EN/PT-BR do whitepaper e correções de docs da auditoria | fechada | D1–D6, D8 corrigidos; D7 rotulado |
| C3 | README de vitrine | parcial | sem diagrama do fluxo, status desatualizado, uma linha de forward com "guaranteed" exagerado, pesos reproduzíveis das Fases 0–5 não publicados |
| C4 | Manual/runbook como produto | parcial | runbook forte, só em inglês, nunca executado do zero seguindo só o manual |
| C5 | `DECISIONS_PENDING` como lista curta aberta com gatilhos | parcial | hoje, longa narrativa de implementação |
| C6 | Aceitação do zero (clone limpo, só o manual) | aberta | suítes de integração existem; sem execução em clone limpo só com o manual |
| C7 | Clientes ocultos rigorosos (só o manual, técnico rigoroso, usuário apressado) com notas | aberta | sem evidência na árvore |
| C8 | Passada adversarial final + conselhão de fechamento sobre esta régua | aberta | auditorias/conselhos anteriores existem; falta a passada pós-correções |
| C9 | Versionamento + rótulo honesto | aberta | o desenho mudou muito sob "v0.1"; faltam bump sucessivo de versão, changelog, rótulo abaixo |

## Limites honestos pós-v1.0 (nunca travas, nunca "esperando")

Mainnet e dinheiro real (só com nova decisão expressa do dono); SATX Tier-2
fungível / omnibus / autocustódia passiva / BULL2 negociável (gatilho: ponte
verificável madura, portões da DECISIONS 23); mint/redeem em rollup e contrato
TCB/ABI (gatilho: demonstração de saída forçada na testnet-alvo); imposição
absoluta 6-of-7 na L1 além da janela de 3,600 s (gatilho: nova capacidade de
covenant/introspecção no Bitcoin em produção); sete operadores independentes,
rede real, Noise_XX auditado, FX intradiário comercial (gatilho: operadores/
feeds reais); auditorias externas independentes e prova formal; adoção,
liquidez viva, capital real de Hedge Provider/LP, peg e solvência sob um gap
real, escada de tetos ao longo de 6+6 meses reais, forwards ao vivo, testnet
pública/bug bounty com terceiros; escala da Fase 4 e moedas de cauda longa da
Fase 5 além de USD/EUR/BRL; tranche não-BTC (gatilho: um desenho que responda
custódia/emissor, ou receita de taxas 10x maior). O roll do WP6 em Signet em
2026-12-22 é uma observação datada: se ele falhar, a A8 reabre.

## Método e rótulo de fechamento

A velocidade vem só do paralelismo em frentes disjuntas com um integrador
sequencial; testes, aceitação, adversarial e clientes ocultos nunca são
cortados. Verificação exaustiva só quando ela bloqueia uma fatia, é uma falha
crítica ou é exposta pela fatia — fim das "partes" em série como rodada
inteira. Gargalos atuais: A9/A10 (limiar → L1), B10 (economia decidida ainda
desativada), B9 (prova não circular).

Rótulo obrigatório ao fechar: **100% do desenho/motor/simulações nesta régua
fechada, NÃO um produto — adoção zero, sem liquidez viva, estabilidade/peg
reais não provados, mainnet só com nova decisão expressa do dono.**
100% falso é proibido.
