# Régua da v1.0 do SFD — denominador fechado (2026-12-17)

[English](V1_RULER.md)

Este arquivo fixa o que "100% da v1.0" significa, para que o progresso seja
uma contagem de fatias nomeadas com evidência, nunca uma impressão. Ele foi
inventariado a partir da árvore em `f7dab1d` (incluídas a remediação da
auditoria adversarial e a DECISIONS 23) em três frentes paralelas: L1/oráculo,
engine/economia, docs/portões.

## Duas réguas, sempre lado a lado

- **v1.0 (este arquivo): 37/37 fatias fechadas = 100% (condição da DECISIONS 53 cumprida, 2026-12-18: o primeiro push hospedado foi inexequível e o C7 reabriu em 36/37 pelo próprio gatilho da seção 53; o push corrigido em `17d4fe4` foi verde em `ci.yml` e `regtest.yml`, job a job em `GATES_C7_C8.pt-BR.md`, última seção).** Escopo: o desenho
  Tier-1 bilateral, não fungível, decidido na DECISIONS 23, para USD/EUR/BRL —
  desenho, motor e simulações alcançáveis só com nós e código: offline,
  regtest, Signet e emulação rotulada. Emulação conta, e diz que é emulação.
- **Visão completa, Fases 0–5 (`ROADMAP.md`): 40,8%, derivado.** A fatia C3
  publicou pesos por fase e a conta reproduzíveis no `README.pt-BR.md`
  (2026-12-17), substituindo os ~39% herdados e não auditáveis; a diferença
  de ~1,8 ponto é contabilidade (meio crédito para entregas parciais do
  roadmap), não trabalho novo. Fechar A9/B5/C3 e depois B13/C5/C9 (com a metade
  consumidora da A10) não moveu esse número: a entrega de limiar segue
  parcial (sem operadores independentes, sem sessão de assinatura sobre
  transporte), o teto segue código, não imutável, o roteamento fracionário
  de backstop é emulação dentro da entrega já parcial de pool/AMM da
  Fase 2, e vitrine, lista de pendências e versionamento não são entregas
  do roadmap; nem B11/B12 moveram: a pausa classe-B é emulação não
  vinculada dentro dessa mesma entrega já parcial de pool/AMM da Fase 2
  (nenhum pool classe-B vinculado pode abrir), e a B12 é decisão do
  conselho rejeitando um mecanismo, não uma entrega; nem A11/A12/B8:
  SATBRL em regtest com oráculo de teste e fixings sintéticos exatamente
  no passo segue a mesma entrega SATBRL já parcial (0,5) da Fase 2, cujo
  critério não é um ensaio em regtest, e o construtor de mercado de
  taxas e o ABM de quem-paga são evidência de sobrevivência/economia
  dentro de entregas já parciais, não itens próprios do roadmap;
  nem A10/A14 ou a validação da B9: a entrega de limiar segue
  parcial (0,5) porque um processo ainda segura os operadores em
  loopback/portadores emulados — sem operadores independentes, rede
  real ou feed comercial — e a validação independente é evidência
  dentro da entrega já fechada de simulação da Fase 0; nem fechar a
  B9 ou a subfatia da B10: corrigir os 14 defeitos isolados é
  correção dentro dessa mesma entrega já fechada da Fase 0, não um
  item novo do roadmap, e o registro de capacidade bonded mais o
  repasse de taxas de mineração com teto são emulação e decisão do
  conselho dentro da entrega de economia já parcial, ainda sem
  ligação ao journal do engine; nem fechar a A13 ou as subfatias
  A15/B10: o roll do keeper em regtest (oráculo de teste, status de
  coassinatura fornecido por quem chama, passos exatos da grade) é
  evidência dentro da entrega já parcial (0,5) de auto-roll da
  Fase 2, cujo critério é auto-roll na testnet de limiar/rollup,
  não um ensaio em regtest; os baldes de coorte ficam dentro da
  entrega de limiar já parcial (faltam camada de transações,
  driver e transporte); e a ligação da B10 é emulação em um
  processo dentro da entrega de economia já parcial, faltando a
  1.5x; nem fechar a A8 ou a B10: o roll do driver em regtest é
  evidência dentro da entrega já parcial de roll manual da Fase 1,
  cujo critério on-chain é o roll datado em Signet de 2026-12-22,
  e a classe 1.5x é termos/grade de biblioteca mais emulação de
  journal em um processo dentro dessa mesma entrega de economia já
  parcial, sem capital HP vivo, modo de driver ou gasto em regtest;
  nem fechar A15/C4/C6: os baldes de coorte fechados em emulação
  (operadores lógicos em um processo físico, sem operadores
  independentes, rede viva ou feed comercial) ficam dentro da
  entrega de limiar já parcial (0,5), e o manual mais a aceitação
  do zero dele são portões da v1.0, não entregas do roadmap; nem
  construir as caudas (2026-12-17, DECISIONS 37-38): a liquidação
  fora da banda que faltava era um defeito dentro de fatias já
  fechadas e do portão C8, não uma fatia nova da v1.0, e as caudas
  são correção dentro das mesmas entregas já parciais de
  limiar/economia, sem gasto de cauda de coorte em regtest, operadores
  independentes, rede viva ou gap real (`GATES_C7_C8.pt-BR.md`).
  Redefinir
  a v1.0 nunca pode parecer um salto de progresso: os dois números são
  reportados juntos, toda vez.

Uma fatia só está **fechada** com código e testes/evidência na árvore. Parcial
nomeia exatamente o que falta. Os itens remanescentes de
`ADVERSARIAL_AUDIT_2026-12-17.md` vivem aqui como fatias ou limites honestos,
não como uma fila separada infinita. O calendário não se espera nem se finge:
o roll on-chain do WP6, com vencimento em 2026-12-22, é uma observação datada
pós-fatia, com gatilho de reabertura pré-registrado se ele falhar.

## A — L1 / DLC / oráculo (15/15)

| # | Fatia | Estado | Evidência / exatamente o que falta |
|---|---|---|---|
| A1 | Termos do cofre + grade de CETs, sats inteiros (USD/EUR/BRL) | fechada | `sfd-vault` terms/cet; regressão de deadlock do piso |
| A2 | Conjunto de transações DLC Taproot (assinaturas adaptadoras, 303 CETs por tier — grade de 301 passos mais as duas caudas da DECISIONS 37 — refund, formatos de roll, verificadores sem segredo) | fechada | módulo Rust de tx (113 testes Rust no fechamento; 142 `#[test]` na árvore em 2026-12-17 depois das caudas), vetor entre linguagens; caudas por cofre confirmadas em regtest no oráculo único 19/19, caudas de limiar só em biblioteca (resto do C8) |
| A3 | Ensaio de consenso em regtest (passo errado rejeitado, janela de prioridade, refund, rolls) | fechada | ensaio em regtest, 49/49 |
| A4 | WP5 em Signet, oráculo único (CETs SATUSD+SATEUR confirmadas, bloco 335268) | fechada | registro on-chain datado, 2026-12-15 |
| A5 | Visão da cadeia + segurança de broadcast / preflight | fechada | chainview, preflight, verificadores de propriedades |
| A6 | Rodadas de oráculo único + atestação DLC (TWAP, halt cruzado, registro de nonces) | fechada | oracle/dlc/bip340, registros de rodadas ao vivo |
| A7 | Criptografia de limiar por operador (DKG, FROST, transporte, bulletin board, segurança de QC) | fechada (loopback/emulação) | módulos frost/threshold/transport/consensus + testes |
| A8 | Roll do WP6 de ponta a ponta conduzido pelo próprio driver | fechada (regtest) | as próprias funções do driver na ordem do runbook contra um nó regtest descartável (`prototype/regtest/rehearse_driver_roll.py`, 33 checagens): setup, assinatura de PSBT em carteiras Core reais, confirmação de financiamento/CET por leituras de cadeia vinculadas (`regtest_chain.py` mantém as regras do chainview de conjuntos completos/prevouts/cabeçalho/sequências/não gasto sobre um único nó local, `corroborated=False` pelo nome, 7 testes), top-up exato de 95.738 sats derivado e financiado pelo driver a −30% no cofre reaberto de 317.460 sats, saque de 50.782 sats a +30% em 170.940, taxas e quem-paga exatos a partir de prevouts vinculados, grade do cofre reaberto liquidada no par e refund do reaberto confirmado depois do locktime (`prototype/regtest/DRIVER_ROLL.pt-BR.md`). Limites: um único nó local, não o quórum da Signet; oráculo de teste, passos sintéticos exatos; as duas chaves/carteiras em um ensaio, sem sessão MuSig2 interativa; taxas fixas de 200/300 sats em mempool vazia (roll ~1,3–1,4 sat/vB, bump da A12 não ligado ao driver); sem comando de segundo ciclo no driver (CET/refund do reaberto são checagens de consenso rotuladas). Roll em Signet em 2026-12-22 = observação datada, falha reabre a A8 |
| A9 | Shares de limiar completam uma CET real | fechada (regtest) | shares reais de DKG 5-of-7/6-of-7 completaram os dois CETs de tier, 21/21, o consenso rejeitou o segredo cross-tier; um processo segurava os operadores, independência não provada |
| A10 | Rodada de preço v2 assinada | fechada (emulação) | produtor, consumidor e sessão sobre transporte na árvore: rodada v2 assinada por shares FROST reais dos tiers (7/7 + 13/13), engine emite/resgata/confere roll fail-closed (4/4 + 7/7), e sessão de assinatura FROST por operador no `tier_operator` sobre transporte (5/5 testes novos; sessão vincula tier/época/pubkey/conjunto fixado/hash da rodada/assinantes/tentativa, tentativa durável antes de qualquer envelope sair, aborto identificável, recusas fail-closed; rodada em loopback consumida pelo engine real, tier de estresse resgata). Limites: um processo de teste segura os objetos dos operadores, loopback é emulação rotulada, rodada não assinada é fornecida pelo chamador (sem verificação independente de preço por operador), vivacidade da sessão de assinatura sob falha não provada (a A14 cobre a disseminação) |
| A11 | Cofre SATBRL liquidado | fechada (regtest) | financiado, liquidado e rolado nos dois formatos (top-up −30%, saque +30%), 23/23, fixings sintéticos rotulados pelo ponto médio da PTAX através da `brl_leg` real, o consenso rejeitou a atestação de passo errado (`prototype/regtest/SATBRL.pt-BR.md`). Limites: oráculo de teste, não conjunto de limiar nem rodada assinada; fixings sintéticos exatamente nos passos da grade; um único output de financiamento pago pelo minerador; mocktime; nada sobre Signet, feeds ao vivo ou peg real |
| A12 | Sobrevivência no mercado de taxas | fechada | construtor de bump CPFP v2 simples (`prototype/fee_market.py`, 21/21), quem-paga por linha, teto de taxa obrigatório com recusa além dele, roll planejado precificado como o próprio filho CPFP (bump avulso da CET recusado então), avaliação do prazo do refund; ensaio de congestionamento em regtest com mempool/RBF/seleção do minerador reais em escala emulada (DECISIONS 29). Limites: sem driver vivo de bump automático — transação não assinada, estado/mercado/relógio observados por quem chama; não ligado ao Rust/CLI; sat/vB inteiro; financiamento com inputs exatos sem troco e roll de top-up não têm caminho unilateral de bump |
| A13 | Keeper de auto-roll on-chain | fechada (regtest) | `keeper_chain.py` leva a decisão do keeper emulado a uma cadeia: rolls coassinados de top-up e saque confirmados em regtest (34 checagens, valores relidos das transações confirmadas), recusa/timeout de coassinatura liquida a CET atestada sozinha — correção do "recusa → refund" original da régua, que a −30% pagaria 47.719 sats a quem recusa (DECISIONS 25, 35) — refund pré-assinado só quando nenhuma atestação chega, liquidação por recusa do HP não é isenta de taxa na v1.0 (`prototype/regtest/KEEPER.pt-BR.md`, 13 testes). Limites: oráculo de teste, não conjunto de limiar; status de coassinatura fornecido por quem chama, não sessão MuSig2 interativa sobre transporte; passos exatos da grade ensaiados (divergência fora da grade registrada por nome, cadeia autoritativa, só teste unitário); engine sem transição de refund; um processo keeper, relógio do chamador, sem vigiar mempool nem bump de taxa, mocktime, moedas de regtest |
| A14 | Vivacidade do oráculo sob falha | fechada (emulação) | flood sem líder de evidência assinada (6+6 fases, DECISIONS 31) com harness de partição/perda/atraso/crash, 11/11: fronteiras de crash exaustivas (normal 21/21 com dois mortos, 0/35 com três; estresse 7/7 com um, 0/21 com dois), todas as 63 bipartições, equivocação excluída, voto forjado rejeitado na chegada, fora do limite declarado fail-closed e nunca dois preços. Limites: um processo, relógio virtual, falhas escolhidas pelo chamador; crash/partição/perda/atraso mais equivocação no início da rodada, não vivacidade bizantina completa (injeção adaptativa tardia pode custar uma rodada, medido fail-closed); sockets reais/skew/DoS/canal confidencial são limites de implantação |
| A15 | Decomposição em dígitos (vazamento do vault-id, C6/M4) | fechada (emulação) | decomposição em dígitos literal rejeitada com números, baldes de coorte construídos no lugar (DECISIONS 33, fechada na 36): um anúncio sem vault-id por coorte (moeda, vencimento), agenda diária, e os cinco restantes nomeados construídos — (1) pré-assinatura de coorte de comprimento variável em Rust (`cohort_tx.rs`: troca MuSig2 real de duas partes, portões sem segredos re-derivando plano/pontos/txs, codificação própria `SFDC` v1, caminho por cofre de 301 passos intocado; USD 278 CETs/tier a 2x, 360 a 1.5x), (2) gastos em regtest de CETs de coorte a partir de shares de limiar reais (`rehearse_cohort_cet.py`, 26/26 verificações: balde 3000 da almofada 1.5x fora da banda 2x e um balde 2x confirmados, negativos de consenso `non-final`/Schnorr inválida), (3) escolha de coorte pelo driver fixando `cohort_set_id` em journal encadeado por hash e re-julgado na reabertura, e setup do WP5 consumindo o pin (nenhum anúncio com vault-id criado), (4) transporte por operador: flood sem líder de anúncios/reveals mais DKG Joint-Feldman sem dealer, shares FROST do anúncio e shares de atestação por operador, equivocação como evidência criptográfica, (5) a banda de coorte 1.5x [P0/3, 2.0x] em Rust e Python com vetores fixados idênticos (359-360 CETs, 82 CETs de almofada USD). Defeitos corrigidos com regressão: coorte auto-assinada aceita, docstring de agenda não fundável, Python aplicando em silêncio a banda 2x a totais 1.5x, reuso determinístico de nonce MuSig2 sob termos de coorte padronizados. Testes: Rust 137 lib + 1 bin, 37 Python novos, regtest 26/26. Limites: emulação (operadores lógicos num processo físico, operador de coorte em memória sem persistência/board/reshare, mocktime), complete/roll de coorte no WP5 recusam pelo nome (o refund é a saída gravada; liquidação provada em regtest, roll a partir de CET de coorte não existe), driver só 2x, termos padronizados tornam o vault-id não único por coorte/termos/partes, nenhum oráculo vivo, liquidez ou peg provados. Privacidade com precisão: o oráculo não pode isolar um cofre, não anonimato — valores/horários de financiamento seguem públicos. Adição datada de 2026-12-17 (DECISIONS 38): caudas de coorte por enumeração completa, 5.501 baldes por tier em emulação, regressão do penhasco passando, cerca de 293 CPU-segundos em debug por setup completo contra 38,5 em release; **nenhum CET de cauda de coorte gasto em regtest** (resto do C8, `GATES_C7_C8.pt-BR.md`) |

## B — Engine / AMM / economia (13/13)

| # | Fatia | Estado | Evidência / exatamente o que falta |
|---|---|---|---|
| B1 | Ledger do ciclo de vida do cofre + máquina de estados (USD/EUR/BRL) | fechada | lifecycle + testes + verificador de propriedades |
| B2 | Mint/redeem/roll do engine, supply derivado | fechada (emulação) | engine + testes; o BRL não tem feed PTAX ao vivo no engine |
| B3 | AMM híbrido vinculado ao oráculo (centro/breaker derivados) | fechada (emulação) | amm/bound_amm/recentre + testes |
| B4 | Roteador AMM+backstop, cofres inteiros | fechada | router + testes + verificador |
| B5 | Seguro + taxa de estabilidade + escada de tetos | fechada (emulação) | teto efetivo min(tier, max(tier-0, fundo/2,5%)) em `check_mint` (DECISIONS 24); o composed passa o fundo derivado do ledger, journalizado e rejulgado no replay; regressão de promoção sem fundo |
| B6 | Auto-roll + composição (seguro+autoroll+roteador, journal/replay) | fechada (emulação) | autoroll/composed + testes |
| B7 | Forwards bilaterais, colateral 2x, banda [0.5x, 2.0x] | fechada (emulação) | forwards + testes |
| B8 | ABM de estresse com ledger completo de quem-paga | fechada (emulação) | `scripts/who_pays_abm.py`, 12 testes, taxas de mineração L1 dos vsizes reais das transações, custos da jornada inteira, churn corrigido para um sentido só (o fundo recebe 60% de mint/redeem, não 50%), haircut quantificado (fundo de 5% cobre um gap de 2x só até −51,46%; recuperação de 82,00% a −60%), asserts de conservação por caminho (DECISIONS 30). Achado duro: cofre de 10.000 a 20 sat/vB e 3% de funding faz o HP perder 161 pb com preço parado; nocional de equilíbrio das taxas de mineração 16.701. Limites: só a classe 2x no ledger, passos diários, funding/supply constantes, sem custo de hedge nem de capital do HP, cenários declarados, não medições; o tempo-ao-fundo inclui receita de troca de uma pool que o Tier 1 não tem (achado do C8), e o fundo não tem portador no L1 entre estranhos bilaterais |
| B9 | Validação independente de `simulate.py` (P7, prova não circular) | fechada | todas as 30 seções inline rederivadas de literais publicados sem importar `simulate`, e os 14 defeitos reais isolados estão corrigidos: retirada do keeper precificada só na pilha de swaps (balde 1.000, retirada de 5% mantida por raciocínio de conselho registrado), as duas contagens de recentramento da execução de cadência impressa (888 e 2.847 ao ano), a queda própria de cada moeda (SEK 4,52%, NOK 3,48%, MXN 6,0%), superlativos de faixa como larguras, preços exatos de cenário encerrando zero-negativo e erros de centavos, maior resto exato no agregado embora dividir ainda possa deslocar sats; as 14 falhas esperadas viraram regressões que passam em força total, números de DECISIONS/WHITEPAPER/PHASE1_PLAN EN+PT-BR e ROADMAP movidos junto, suíte da raiz 93 OK reexecutada na integração 7. Limites: cenários declarados, não medições; a correção da simulação não prova nada sobre um peg real |
| B10 | Ligar a economia já decidida (DECISIONS 21–22) | fechada (emulação) | os 4 subitens ligados: registro de capacidade HP bonded (DECISIONS 32), acúmulo de funding no journal sem alargar o limite de governança de 800 pb, repasse de mineração de CET/roll com teto rechecado no replay, par de spot v2 assinado com pausa de mint a 10% e M8 para o fundo (DECISIONS 34), e a classe 1.5x (HP 2C, total 3C, piso P0/3) nos termos L1/vault id em Rust, na grade por cofre de 301 CETs, conjuntos de oráculo, transações de funding/CET/refund/roll e no lifecycle, journal do engine, keepers, grades DLC/limiar e ligação econômica em Python; journals legados carregam como 2x, classe/total adulterados falham no replay, conservação afirmada por passo da grade e linha de ledger (23 testes Python novos; Rust 130 de biblioteca + 1 de binário; `scripts/b10_class_1_5x_stress.py`: a −60% o CET 1.5x ainda paga ao holder 100,00% contra 82,00% de recuperação de gap no 2x, a −70% 91,50% contra 61,50%, pior desvio de grade 79 pb contra 40 pb numa varredura de 10 em 10 pb — **correção datada de 2026-12-17 (C8): varrido a cada US$ 1, o pior é 83,0 pb na 1.5x e 50,4 pb no 2x, além do dedutível de 50 pb do fundo, questão aberta em `GATES_C7_C8.pt-BR.md`** —, participação de funding do HP pela metade sobre a trava, 1,20% contra 2,40% a 300 pb/ano). Limites: a taxa de mineração é observação do keeper (o teto limita, não autentica), pagamentos do holder são linhas de ledger, UTXO de bond é prova de fundos na checagem, não trava com slash, spot assinado não é verdade de mercado, motor ligado só USD/EUR (BRL fora dele), o driver WP5 continua só 2x (a banda de coorte 1.5x da A15 e um balde de coorte 1.5x em regtest vieram depois de esta linha ser escrita, 26/26; caudas de coorte são só emulação, DECISIONS 38), sem capital HP vivo, peg ou solvência provados |
| B11 | Pausa classe-B da SOL-04 + alargamento de CL (C4/G4/M3) | fechada (emulação) | pausa fail-closed de swaps+depósitos no fim de semana e com fixing de mais de 30 h, gênese larga (CL >= 200 bps, A <= 10), taxa de obsolescência por raiz da idade, saques/claims nunca pausam, 8/8; alargamento temporal de CL rejeitado com números (DECISIONS 27). Limites: emulação não vinculada — não existe pool classe-B vinculado, rodada classe-B assinada nem feed de fixing, então relógio e hora do fixing são afirmados por quem chama até a ligação ao oráculo derivá-los da rodada assinada; constantes escolhidas por cenário, não calibradas em gaps reais de fixing |
| B12 | Fator R corrigido da SOL-03 | fechada (decisão) | R global rejeitado para o Tier-1 bilateral com números do conselho (sem portador atômico, o corte paga o HP do cofre seguro, corrida manufaturada, par quebrado), candidato fixado desativado por teste, 5/5 (DECISIONS 28); portão de reabertura = portões Tier-2 da DECISIONS 23 mais ledger atômico, recebedor dentro da transação e regra de mint ao par, tudo com números |
| B13 | Roteamento fracionário (M11) | fechada (emulação) | escada de denominações + roteador de subconjunto exato de vários cofres, 13/13, ledger de quem-paga, sem pool de buffer (DECISIONS 26, conforme a 23); limites: exato só na unidade da escada, re-escadamento no roll não ligado, sem teste fracionário dedicado com hooks do composed, cofres de saída pré-abertos com HP casado |

Já decidido, não se reabre sem fato novo: funding dinâmico adotado em forma
modificada (teto rígido de 12%), classe 1.5x, tranche subordinada em BTC
rejeitada com números, taxa de divergência worst-of, Tier-1 bilateral /
BULL2 condicionado ao pool (DECISIONS 21–23). Churn, tempo-até-o-fundo-alvo e o
haircut quantificado além do fundo estão decididos com números na
DECISIONS 30 (B8). O achado das taxas de mineração em cofres pequenos da B8 está
decidido com números na DECISIONS 32 (repasse com teto; mínimo duro
e ciclo mais longo rejeitados); essa ligação agora está fechada na B10 (emulação, limites acima).

## C — Docs / aceitação / portões (9/9, C7 condicionado)

| # | Fatia | Estado | Evidência / exatamente o que falta |
|---|---|---|---|
| C1 | Fonte única da verdade + docs-sync | fechada | `spec/params.json`, docs-sync 106/106 |
| C2 | Paridade EN/PT-BR do whitepaper e correções de docs da auditoria | fechada | D1–D6, D8 corrigidos; D7 rotulado |
| C3 | README de vitrine | fechada | vitrine EN/PT-BR, diagrama provado/emulação/limite, pesos reproduzíveis das Fases 0–5 = 40,8%, exageros removidos, docs-sync 106/106 |
| C4 | Manual/runbook como produto | fechada | manual bilíngue como produto (`MANUAL.md`/`.pt-BR.md`: pré-requisitos exatos por trilha, trilhas do zero, diagrama de fluxo em texto marcado provado/emulação/limite, exemplo numérico real de regtest com quem paga cada taxa, erros comuns, o que cada prova prova e não prova, limites honestos) e runbook do operador agora bilíngue em paridade completa, todo comando/caminho documentado conferido contra a árvore e travado pelo docs-sync (paridade de seções, contagens PT, subcomandos e caminhos .py existem); defeitos reais de doc corrigidos (raízes de trabalho misturadas, comentário de CET sob `confirm-refund` com a linha de broadcast faltando, narrativa de contagens e faixa de DECISIONS obsoletas, README de regtest ainda dizendo que a Signet estava bloqueada, versão do desenho no README 0.3.0 vs 0.7.0). A C6 então executou do zero (2026-12-17, `ACCEPTANCE_C6.pt-BR.md`), defeitos corrigidos e travados por regressão, então a C4 fecha com a C6; os totais são do integrador |
| C5 | `DECISIONS_PENDING` como lista curta aberta com gatilhos | fechada | lista curta aberta com gatilhos EN/PT-BR, narrativa longa arquivada com data, docs-sync 106/106 |
| C6 | Aceitação do zero (clone limpo, só o manual) | fechada | executada em 2026-12-17 contra `4b92ccc`, registrada em `ACCEPTANCE_C6.md`/`.pt-BR.md`: trilha A 93 testes + docs-sync, trilha B cargo 130+1 em build limpa, protótipo 1.096 (a execução documentada FALHOU no próprio portão WP5: `cargo test` não deixa `wp5_setup`; linha explícita de build corrigida nos dois manuais/runbooks, módulo WP5 38/38 0 pulados), oráculo 483, trilha C regtest 49/49, ledger de ensaio não executável como escrito (placeholders/rodada velha/par do cross-check/roll não vencido) corrigido como replay rotulado na seção 4.1 do runbook e verificado; status velho de diagrama/script corrigido; 8 regressões de docs-sync falharam antes, 114/114 depois. Não executado, nomeado: repetição da trilha D Signet (faucet+calendário), ensaios irmãos, cache frio, passo do clone. A integração (2026-12-17) NÃO reexecutou a suíte Python pesada completa como bloco único: remediu as contagens após o merge da A15 (1.115 do protótipo, 501 do oráculo, Rust 138) e rodou suítes direcionadas de coorte/WP5/raiz mais o docs-sync, declarado no CHANGELOG 0.9.0 |
| C7 | Clientes ocultos rigorosos (só o manual, técnico rigoroso, usuário apressado) com notas | fechada (CI hospedada verde em `17d4fe4`, 2026-12-18, depois de reabrir em 36/37 no primeiro push inexequível) | executado em parte em 2026-12-17 (`GATES_C7_C8.pt-BR.md`): técnico rigoroso 7,5/10, usuário apressado 6/10, contagens exatas e suítes verdes em `c65e835`, oráculo completo 501/501 naquela cabeça pré-caudas; "Guaranteed"/faixa/veredito/`--help` do `simulate.py`, quickstart do README e superfície velha corrigidos e travados por regressão, nota datada de superação no whitepaper/arquitetura v0.3.0. Exatamente o que falta: nenhum relatório com nota do só-manual chegou à integração (nenhuma nota inventada), sem CI hospedada, sem corrida completa 1.128/507 nem regtest reexecutado na cabeça nova, reescrita do whitepaper/arquitetura, cobertura de coorte/caudas no manual e o `prototype/README.md` velho, mais a lista nomeada no registro dos portões; Adendo datado de 2026-12-17 (integração hard14/15, `GATES_C7_C8.pt-BR.md`): whitepaper/arquitetura reescritos EN+PT, manual e README do protótipo EN+PT atuais, workflows na árvore (nenhuma corrida hospedada ainda), varreduras fechadas com resíduo declarado, contagens 1.132/525/107/146 Rust; ainda aberto: corrida completa na cabeça final + CI hospedada verde, clientes ocultos de novo (incl. só-manual com nota), resíduo de nomes em formato assinado, traduções grandes, divisão do tx.rs; Adendo do ciclo 2, 2026-12-17 (hard16): ROADMAP PT completo, índice PT do DECISIONS travado por teste (42–45 indexadas), política de tradução e formato assinado v3 propostos, não decididos (DECISIONS 45), matriz da CI com catorze ensaios (fundo só por despacho), contagens 1.201/525/111/153 Rust, docs-sync 133; ainda aberto: corrida completa, CI hospedada verde, clientes ocultos de novo, traduções datadas/política, resíduo v3, tx.rs; Adendo do ciclo 3, 2026-12-17 (hard17): DECISIONS 46–49 indexadas em PT no mesmo commit, matriz da CI com quinze ensaios mais uma sonda (grade v2 e financiamento segurado no push, fundo só por despacho, tempos hospedados não medidos), contagens 1.237/535/111/163 Rust, docs-sync 133; ainda aberto: corrida completa, CI hospedada verde, clientes ocultos de novo, traduções datadas/política, resíduo v3, tx.rs  **Conselho de fechamento 2026-12-18 (DECISIONS 53):** clientes com notas só-manual 7,0/10, técnico 7,8/10, apressado 7,0/10 antes das correções; suítes completas inteiras no head final (Rust 165, protótipo 1.265, oráculo 538, raiz 113, zero pulos), matriz de regtest e ensaios afetados verdes; política de tradução adotada, resíduo do formato assinado e `tx.rs` limites nomeados. **Condição: a primeira corrida hospedada de push de `ci.yml`/`regtest.yml` no head publicado tem de ser verde; vermelha ou estourada reabre o C7 em 36/37 automaticamente** (cumprida em 2026-12-18 depois de o primeiro push inexequível reabri-lo, `GATES_C7_C8.pt-BR.md`). Adendo dos dispatches, mesmo dia (head `c642cb9`): dispatch de regtest 15/15 mais fundo 24/24 hospedado (96 s de parede do job), properties 14/18 verdes em segundos, quatro vermelhas corrigidas -- três scripts velhos, um defeito real menor de recusa no `complete()` do WP5 que não falsificou afirmação contada, então nenhuma fatia reabre; os dois workflows no push agora, protótipo com 1.266 por coleta, `docs/ci-and-verification.md`, seção 3 |
| C8 | Passada adversarial final + conselhão de fechamento sobre esta régua | fechada | passada adversarial executada em 2026-12-17 (`GATES_C7_C8.pt-BR.md`): crítico reproduzido — nenhuma liquidação L1 fora da banda, 49,9% da face por reembolso a −50,1%, US$ 4.000 a −60% contra os US$ 8.000 impressos — e as caudas construídas no mesmo dia: por cofre 303 CETs por tier, confirmadas em regtest no oráculo único 19/19 (DECISIONS 37), coorte por enumeração completa 5.501 baldes por tier em emulação (DECISIONS 38); ataques a conservação, quem-paga, janela do oráculo e teto falharam. Exatamente o que falta: gasto de cauda de coorte em regtest, cauda de limiar em regtest, liquidação antecipada unilateral em limiar/coorte, portador no L1 do fundo/taxas/teto, desvio de grade 50,4/83,0 pb contra o dedutível de 50 pb, conclusão do WP5 não ligada às caudas, recusa fora da banda da retaguarda do router, buraco de taxa lifecycle-vs-engine na 301, graça mínima no construtor do reembolso, atraso do catálogo da auditoria, e o conselhão de fechamento não realizado; Adendo datado de 2026-12-17 (hard14/15): caudas de coorte em regtest 47/47, de limiar 49/49, catálogo rechecado, carência/taxa da 301/pré-checagens WP5 fechadas (DECISIONS 40), grade v2 decidida não fiada (39), mecanismo de liquidação antecipada em regtest de limiar 11/11 (41); resto exato então: ligação da antecipada + gasto de checkpoint de coorte, portador L1, fiação da grade v2, roteador 302, conselho de fechamento; Adendo do ciclo 2, 2026-12-17 (hard16): grade v2 fiada (23,2/30,0 pb), cotação v2 do roteador admite a 302 e recusa a 301 pelo nome, funding numa fonte só (42), liquidação antecipada fiada com checkpoint de coorte 15/15 (44), fundo de época de coorte segurada fechada 24/24 ao lado da prova de que teto global, taxa compulsória e portador para não segurados são impossíveis (43); resto exato agora: transporte por operador (antecipada + montagem do fundo), saída de taxa v2 do fundo em Rust, liquidação antecipada na v2, regtest da v2, 301 roteada não construída, conselho de fechamento (C8-8); Adendo do ciclo 3, 2026-12-17 (hard17): transporte antecipado por operador construído em emulação local (46), borda antecipada da grade v2 por preço e as duas liquidações v2 12/12 (47), saída de taxa v2 do fundo em Rust 18/18 com a poeira de 84 sats do WP5 declarada (48), perna de mint da 301 roteada recusada com números e rota só-de-saída construída, penhasco de 28.614 sats medido (49); resto exato para o conselho: lotes de DKG/proponente de reserva, protocolo de montagem do fundo em pedaços, saída de taxa v2 do roll, penhasco e saque do livro-razão por ordem de chegada, teto global impossível, Noise_XX/viés do DKG, operadores independentes/rede viva pós-v1.0, conselho de fechamento (C8-8)  **Conselho de fechamento 2026-12-18 (DECISIONS 53):** restos 1-8 julgados um a um com critérios fixados antes; altos/médios do adversarial final corrigidos ou precificados (50-52), zero `expectedFailure`; profundidade nova (lotes DKG, montagem do fundo em pedaços, taxa v2 do roll, linhas do anúncio, driver da tranche, chaves na CLI, dupla contagem livro/L1 — os dois motores não podem rodar num cofre só — sucessor, binário 2x, saque por ordem de chegada) limites nomeados fora dos textos das fatias ou dentro do limite pós-v1.0 do fundo da própria régua, gatilhos em `GATES_C7_C8.pt-BR.md`. |
| C9 | Versionamento + rótulo honesto | fechada | desenho 0.2.0, 0.3.0 (B11/B12), 0.4.0 (A11/A12/B8) 0.5.0 (A10/A14, validação da B9, portão do binário WP5) 0.6.0 (B9 fechada, registro da B10 + DECISIONS 32) e depois 0.7.0 (A13 fechada, baldes de coorte da A15 + DECISIONS 33, ligação da B10 + DECISIONS 34–35) e depois 0.8.0 (A8 roll do driver em regtest fechada, B10 1.5x fechada em emulação, manual da C4 parcial), e depois 0.9.0 (A15 coorte fechada em emulação + DECISIONS 36, aceitação do zero C6 e a C4 com ela; portões C7/C8 ainda abertos), e depois 0.10.0 (mudança de desenho decidida, nenhuma fatia fechada: CETs de cauda por cofre DECISIONS 37, enumeração completa de coorte DECISIONS 38, registros dos portões C7/C8 com os dois ainda abertos; crate Rust de 0.4.0 para 0.10.0), changelog EN/PT-BR com regra de versionamento e rótulo honesto, e depois 0.11.0 (2026-12-18, DECISIONS 39-53, C8 fechado e C7 condicionado à CI hospedada verde; não 1.0.0, porque a corrida hospedada ainda estava à frente e 1.0.0 lê como produto estável), e depois 0.11.1 (2026-12-18, patch: dispatches hospedados medidos, uma correção menor de código, grades e fundo no push; versão decidida no mesmo dia -- manter 0.11.x, 1.0.0 reservado para operadores independentes, WP6 observado e liquidez real) |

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
pública/bug bounty com terceiros; a custódia/portador no L1 do fundo de seguro, a coleta de taxas de protocolo e a imposição do teto entre estranhos bilaterais (resto nomeado do C8, não pressuposto em silêncio); escala da Fase 4 e moedas de cauda longa da Fase 5 além de USD/EUR/BRL; tranche não-BTC (gatilho: um desenho que responda
custódia/emissor, ou receita de taxas 10x maior). O roll do WP6 em Signet em
2026-12-22 é uma observação datada: se ele falhar, a A8 reabre.

## Método e rótulo de fechamento

A velocidade vem só do paralelismo em frentes disjuntas com um integrador
sequencial; testes, aceitação, adversarial e clientes ocultos nunca são
cortados. Verificação exaustiva só quando ela bloqueia uma fatia, é uma falha
crítica ou é exposta pela fatia — fim das "partes" em série como rodada
inteira. Fechada em 2026-12-18 pelo conselho de fechamento (DECISIONS 53),
critérios fixados antes de julgar e cada resto julgado em aberto: C8
fechado, C7 condicionado à primeira corrida hospedada de push ser verde,
visão completa reavaliada imóvel em 40,8% (nenhuma entrega parcial
cumpriu seu critério do roadmap). O que fica são os limites nomeados
acima e em `GATES_C7_C8.pt-BR.md`, a própria corrida hospedada, e o roll
WP6 em Signet datado de 2026-12-22, cuja falha reabre a A8.

Rótulo obrigatório ao fechar: **100% do desenho/motor/simulações nesta régua
fechada, NÃO um produto — adoção zero, sem liquidez viva, estabilidade/peg
reais não provados, mainnet só com nova decisão expressa do dono.**
100% falso é proibido.
