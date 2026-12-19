# Changelog

[English](CHANGELOG.md)

**Versão atual do desenho: 0.11.3 (2026-12-18).**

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
qual foram escritos, porque história não se edita no lugar. Decidido
em 2026-12-18, depois de a régua fechar: o desenho **fica em 0.11.x
de propósito** -- 1.0.0 está reservado até existirem operadores
independentes, a rolagem Signet do WP6 ter sido observada e haver
liquidez real. Não é mais decisão posterior aberta, e nenhum
percentual o ganha cedo.

## 0.11.3 — 2026-12-18

Patch: a fila nomeada da rodada de rapidez, fechada onde o desenho
era claro e mantida honesta onde não é. Sem mudança de desenho,
nenhuma fatia movida: **37/37 fatias da v1.0 = 100% do
desenho/motor/simulações, ao lado de 40,8% da visão completa das
Fases 0-5. NÃO um produto** -- adoção zero, sem liquidez viva,
estabilidade/peg reais não provados, mainnet só com decisão
expressa nova do autor. O roll WP6 na Signet continua observação
datada em 2026-12-22, sem mudança. Emenda datada em
`docs/speed-round-2026-12-18.pt-BR.md`.

- **O ledger carrega em streaming e fail-fast.** Linhas binárias,
  decodificadas, parseadas e verificadas na cadeia uma a uma, de
  modo que o primeiro defeito na ordem do arquivo é o reportado (a
  precedência de erro muda de propósito; cada recusa e mensagem
  fica igual quando o defeito dela é o primeiro). 50.000 linhas
  com a cadeia quebrada na entrada 0: 0,886-0,918 s de CPU antes,
  0,000 s agora; 50.000 linhas válidas iguais (cerca de 1,84-1,88 s
  de CPU dos dois jeitos -- sem regressão, e nenhuma reivindicada
  como ganho). Teto por linha `MAX_LEDGER_LINE_BYTES = 131072`,
  cerca de 127x a maior linha de escritor medida (1.033 bytes, um
  roll), deliberadamente sem teto total: um ledger legítimo cresce
  sem limite, uma linha de escritor não. Uma linha única de 50 MB
  recusa em 0,001 s; o `append` recusa escrever linha que a carga
  recusaria. Regressões fail-fast determinísticas (+7 testes).
- **O `verify_cap_ladder` declara a escala esperada e imprime
  progresso.** 1.613.004 checagens em 14,3 s no runner hospedado
  (2026-12-18, medição datada, não promessa) declaradas na frente;
  progresso de estágio e de sequências com tempo decorrido só no
  stderr, stdout e código de saída sem mudança. Corrida reduzida
  A/B idêntica: 49.901 checagens, 0 falhas (+4 testes).
- **Cabeça anterior confirmada verde:** `ebe9502` (0.11.2) passou
  nos três workflows hospedados -- CI corrida 50358861873,
  Properties corrida 50358861869, Regtest corrida 50358861774 --
  reivindicado só para aquela cabeça.
- Limites honestos mantidos: o `Ledger.append` continua O(n) por
  append de propósito (a releitura é o que pega instância velha,
  adulteração em disco e lista em memória mutada numa comparação
  só), as entradas ficam em memória O(n), um arquivo só-CR além do
  teto por linha agora é uma linha física longa demais, e uma
  entrada adulterada à mão acima do teto recusa na carga. Fila
  restante: progresso do `verify_autoroll` (grade hospedada mais
  lenta, 23,8 s) e os outros scripts `verify_*` silenciosos; tetos
  de tamanho para os outros arquivos locais, ainda não pregados
  sem forma medida.

## 0.11.2 — 2026-12-18

Patch: a primeira rodada de rapidez (rapidez de resposta é
qualidade, regra permanente do autor deste dia). Caminhos
principais e custos hostis medidos em máquina carregada -- tetos
ruidosos, não benchmark limpo; Rust/regtest não medidos. Sem
mudança de desenho, nenhuma fatia movida: **37/37 fatias da v1.0 =
100% do desenho/motor/simulações, ao lado de 40,8% da visão
completa das Fases 0-5. NÃO um produto** -- adoção zero, sem
liquidez viva, estabilidade/peg reais não provados, mainnet só com
decisão expressa nova do autor. Números completos, condições e
limites em `docs/speed-round-2026-12-18.pt-BR.md`.

- **Aninhamento JSON profundo não vaza mais `RecursionError` em
  lugar nenhum com contrato de recusa.** O `chainview.py` já
  recusava; um frame de 60.001 bytes aninhado 10.000 de
  profundidade cabe em `MAX_FRAME` e matava a thread do socket em
  silêncio, e parsers de quarentena quebravam em vez de
  quarentenar. Reproduzido em seis fronteiras, corrigido como
  classe (socket, payloads DKG/tier, lifecycle, oráculo, PTAX,
  registro DLC, transporte antecipado, estado do operador,
  arquivos WP5), regressões prendendo as fronteiras. Internos sem
  contrato de recusa ficam deliberadamente sem embrulho.
- **A auditoria de mints não é mais quadrática:** `rolled_from in
  (None, *seen)` construía uma tupla de todos os ids vistos por
  mint (20.000 ids: 108,6 s só a expressão contra 0,017 s como
  busca em conjunto), não-hasháveis divergindo exatamente como
  antes.
- **`cli._short` trunca antes de sanitizar** (eco de 5 MB era
  ~1.252 ms), saída idêntica byte a byte presa contra o código
  antigo.
- Medido limpo: sem ReDoS, sem caminho exponencial, tetos de rede
  já no lugar; CLI ~0,6-1,4 s/comando, `simulate.py` 0,8 s, grade
  CET (303) 5,88-12,06 ms. Limites honestos mantidos como fila
  nomeada, não pregados às pressas: arquivos locais ilimitados e o
  ledger parseia antes de verificar (50.000 linhas, 2,5 s, cadeia
  quebrada na entrada 0), `Ledger.append` O(n),
  `verify_cap_ladder` sem tempo esperado declarado.

## 0.11.1 — 2026-12-18

Patch: uma correção real de código, três grades de propriedade
velhas atualizadas, e os workflows só-dispatch medidos e postos no
push. Sem mudança de desenho, nenhuma fatia movida: **37/37 fatias da
v1.0 = 100% do desenho/motor/simulações, ao lado de 40,8% da visão
completa das Fases 0-5. NÃO um produto** -- adoção zero, sem liquidez
viva, estabilidade/peg reais não provados, mainnet só com decisão
expressa nova do dono. Registro com corridas, contagens e tempos em
`docs/ci-and-verification.md`, seção 3; adendo dos portões em
`GATES_C7_C8.pt-BR.md`.

- **Os dispatches hospedados (head `c642cb9`).** `regtest.yml`,
  corrida 50314490280, verde, 15/15 da matriz mais o fundo **24/24
  hospedado** -- a tabela inteira de 3.071 baldes por 3 membros,
  23,6 s de assinatura + 40,7 s de verificação em Python puro, 96 s
  de parede do job (o lento foi o CET de coorte, 15 min 28 s).
  `properties.yml`, corrida 50314480850: 14/18 grades completas
  verdes, todas em segundos (a mais lenta, autoroll, 23,8 s;
  cap_ladder, 1.613.004 checagens em 14,3 s), 4 vermelhas.
- **Três vermelhas eram scripts velhos**, cada um anterior a uma
  decisão contra a qual ninguém o tinha rodado de novo: lifecycle
  pré-DECISIONS 40 (ninguém paga a taxa de resgate no 301; agora
  29.650 checagens / 414 recusas / 0, a regra nos 303 resultados),
  CLI pré-DECISIONS 53 (livro ausente é recusa nomeada código 1, não
  sucesso vazio; 1.330 / 0), policy pré-piso P3 da auditoria (piso de
  meia-largura de 25 bp, mínimo duro de 18,75 bp, espera termina no
  gatilho de 15 bp; 14.376 / 571 / 0).
- **Uma vermelha era defeito real menor de código:** o `complete()`
  do WP5 vazava um `KeyError 'user_pubkey'` num registro parcial que
  as caudas tornaram alcançável. Agora recusa tipado, pelo nome,
  antes de qualquer coisa rodar ou queimar; regressão unitária nova
  (protótipo com 1.266 testes por coleta), grade 5.288 / 237 / 0.
  Não falsificou nenhuma afirmação contada da v1.0 -- nenhuma fatia
  contava essa recusa, as grades estavam fora da condição da
  DECISIONS 53 e não reivindicadas, o comportamento contado das
  caudas estava certo -- então 37/37 continua, e o defeito fica
  nomeado aqui em vez de escondido.
- **O mecanismo, corrigido:** grade só-dispatch não acompanha decisão
  se ninguém a despacha. Tudo mediu segundos ou poucos minutos, então
  `properties.yml` agora roda também em push na main e o `fund_l1`
  deixou de ser só-dispatch; nenhuma cobertura cortada, timeouts
  continuam tetos. As quatro grades corrigidas estão verdes
  localmente; a reexecução hospedada delas é a próxima corrida de
  push, e nenhum verde hospedado é reivindicado para elas até ela
  acontecer.
- **Versão decidida, não deixada aberta:** manter 0.11.x; 1.0.0
  reservado para operadores independentes, WP6 observado e liquidez
  real (veja a regra de versionamento acima). Parâmetros inalterados
  neste patch.

## Correção — 2026-12-18 (sem mudança de desenho; a versão fica 0.11.0)

A primeira corrida hospedada de push foi inexequível (defeito de
arquivo de workflow, zero jobs), então pelo próprio gatilho da
DECISIONS 53 o C7 reabriu automaticamente: **36/37 = 97,3%, ao lado de
40,8%, NÃO um produto**, até corrida hospedada de push verde. Workflows
corrigidos sem mudança de cobertura ou timeout; registro em
`GATES_C7_C8.pt-BR.md`, última seção. A entrada 0.11.0 abaixo fica como
escrita no seu dia.

Verde no mesmo dia: o push corrigido `17d4fe4` passou nos dois
workflows que portam (CI 4/4, regtest 15/15 ensaios do push), então o
C7 está fechado de novo -- **37/37 = 100%, ao lado de 40,8%, NÃO um
produto**; a versão fica 0.11.0, 1.0.0 então ainda a decisão posterior
que a seção 53 deixou aberta -- decidida no mesmo dia, veja a 0.11.1
acima: manter 0.11.x.

## 0.11.0 — 2026-12-18

Bump menor: mudanças de desenho decididas DECISIONS 39-52, que a 0.10.0
ficou encabeçando em aberto (o maior do técnico oculto), mais o conselho
de fechamento, seção 53. Estado: **37/37 fatias da v1.0 = 100% do
desenho/motor/simulações, condicionado à CI hospedada verde, ao lado de
40,8% da visão completa das Fases 0-5. NÃO um produto** — adoção zero,
sem liquidez viva, estabilidade/peg reais não provados, mainnet só com
decisão expressa nova do dono. Não 1.0.0: a corrida hospedada do C7
ainda está à frente do portão dele, e 1.0.0 lê como produto estável.

- **39, grade v2.** A franquia de 50 bp é primeira perda só de gap,
  nunca ruído de grade dentro da banda; grade v2 de razão constante,
  os mesmos 301 CETs, pior desvio 23,2/30,0 bp contra 50,4/83,0 da v1,
  fiada versionada por Python, oráculo, Rust, limiar e WP5; v1 bit a
  bit.
- **40, restos de código do C8.** Piso de graça de reembolso de 86.400 s
  nos três caminhos; ninguém paga a taxa de redeem na 301, uma regra
  uma fonte; conclusão de cauda do WP5 pré-checada sem segredo antes de
  o nonce do oráculo queimar.
- **41 + 44 + 46 + 47, liquidação antecipada unilateral.** Evento de
  primeira passagem por cofre, checkpoints de coorte a cada seis horas
  (limiar 11/11, coorte 15/15 em regtest), sessões `SFDE`, keeper,
  transporte por operador em processos separados com queima durável e
  revelação primeiro no quadro, borda de zona de preço da grade v2 com
  as duas liquidações v2 gastas 12/12. Tira a contraparte da saída,
  nunca o oráculo.
- **42, cotação v2 do roteador e funding.** 302 plana no teto, 301
  recusada pelo nome antes de registrar; funding reconciliado numa
  curva com joelho e teto, limite legado nomeado.
- **43 + 48, o portador do fundo no L1.** Fundo de época de coorte
  segurada fechada: membros n-de-n, taxas na cadeia nos termos
  segurados v2, saques enumerados com o haircut nas saídas assinadas,
  teto na entrada, tabela inteira de 3.071 baldes pré-assinada e
  recomputada sem segredo, regtest 24/24; saída de taxa v2 em Rust e
  drivers 18/18 (84 sats de poeira na escala WP5, recusada pelo nome).
  Teto global, taxa compulsória e qualquer portador entre estranhos
  não segurados provados impossíveis no Bitcoin de hoje.
- **45, proposto e depois decidido na 53.** Política de tradução
  adotada (documentos vivos em par no mesmo commit, decisões como
  índice em português travado por teste, evidência datada em inglês);
  resíduo de nomes do formato assinado limite nomeado com o plano v3
  escrito.
- **49 + 52, 301 roteada.** Gap mais saque mais mint novo contado e
  recusado; rota só-de-saída construída, depois a perna de mint de
  shortfall zero removida sem exceção após o M5 mostrar realavancagem
  de 99,9%. O penhasco de 28.614 sats é só de livro, plano no L1 bruto,
  precificado.
- **50, quadro e relógio (H1/M4).** Anúncios fixados verificados antes
  de qualquer vaga, vagas amarradas a autor/carga, quarentena por
  entrada, teto de relógio no vencimento mais uma hora de TWAP,
  propostas venenosas como candidatas persistidas, estado persistido
  entre reinícios, revelação privada corrigida para um assinante.
- **51, o fundo responde H2-H5 e M1/M2/M3/M6.** Fantasmas amarrados por
  prêmios derivados, consolidação, teto, moeda e vencimento; carência
  de dissolução e dissoluções do resto pré-assinadas; **cobertura base
  só no vencimento, impressa em todo lugar**, ao lado da tranche
  antecipada paramétrica opcional; poeira realocada para o crash mais
  fundo sacar; faixa da curva até 1.200 bp; n-de-n derivado das chaves
  de membro; sobretaxa por risco, parâmetro declarado, não ciência
  atuarial.
- **Evidência e clientes.** Caudas de coorte 47/47 e de limiar 49/49 em
  regtest; whitepaper/arquitetura/manual reescritos EN+PT-BR; workflows
  de CI na árvore; clientes ocultos com notas só-manual 7,0/10, técnico
  7,8/10, apressado 7,0/10 antes das correções, maiores corrigidos;
  suítes completas inteiras no head final `8f54a14` (Rust 165,
  protótipo 1.265, oráculo 538, raiz 113, docs-sync 133, zero pulos,
  zero `expectedFailure`), matriz de regtest e ensaios afetados verdes.
  Nenhuma corrida de CI hospedada existe ainda — essa é a condição.
- **53, o conselho de fechamento.** Critérios fixados antes de julgar,
  da régua como escrita; C7 1-4 e C8 1-8 julgados um a um; C8 fechado,
  C7 condicionado à primeira corrida hospedada de push de
  `ci.yml`/`regtest.yml` ser verde (vermelha reabre em 36/37); limites
  nomeados mantidos em `GATES_C7_C8.pt-BR.md` (lotes DKG, montagem do
  fundo em pedaços, taxa v2 do roll, os dois motores não podem rodar num
  cofre só, saque do livro por ordem de chegada, `tx.rs`, resíduo de
  nomes); visão completa reavaliada imóvel, 40,8%. Roll WP6 em Signet
  de 2026-12-22 observação datada; falha reabre a A8.

## 0.10.0 — 2026-12-17

Bump minor: uma mudança de desenho decidida, nenhuma fatia fechada.
Estado: 35/37 fatias da v1.0 fechadas (94,6%; A 15/15, B 13/13, C 7/9)
ao lado de 40,8% da visão completa das Fases 0-5, os dois sem mudança —
as caudas que faltavam eram um defeito dentro de fatias já fechadas e
do portão C8, não uma fatia nova, e correção dentro de entregas do
roadmap já parciais (`GATES_C7_C8.pt-BR.md`). Aberto exatamente: C7 e
C8, restos nomeados ali. Não é 100%, não é um produto.

- **Passada adversarial do C8 executada; crítico reproduzido.** Não
  existia liquidação L1 fora da banda em caminho nenhum: 49,9% da face
  por reembolso a -50,1% contra 100% a -50,0%, US$ 4.000 (40%) a -60%
  onde o README imprimia os US$ 8.000 pretendidos, 200,1% ao usuário a
  +100,1%. Desvio da grade corrigido para 50,4 pb (2x) / 83,0 pb (1.5x)
  contra o dedutível de 50 pb do fundo.
- **CETs de cauda por cofre construídos (DECISIONS 37).** 303 CETs por
  tier, passo 301 cofre inteiro ao usuário abaixo do piso, passo 302 o
  split do teto acima do teto, oráculo único e limiar; confirmado em
  regtest no oráculo único 19/19 (saída única de 222.022 sats;
  55.556/166.466; o consenso recusou o segredo errado), limiar só em
  biblioteca. Limites: conclusão do WP5 não ligada às caudas,
  retaguarda do router recusa cotações fora da banda, buraco de taxa
  lifecycle-vs-engine na 301, rolagem antecipada só cooperativa em
  limiar/coorte, fundo sem portador no L1.
- **Caudas de coorte decididas e construídas em emulação (DECISIONS 38,
  `docs/cohort-tail-council.pt-BR.md`).** Enumeração completa, 5.501
  baldes por tier, mesmo clamp, regressão do penhasco passando; cerca
  de 38,5 CPU-segundos por cofre em release, 759.340 bytes, cerca de
  293 CPU-segundos em debug por setup. **Nenhum CET de cauda de coorte
  gasto em regtest** — resto nomeado do C8.
- **Clientes ocultos do C7, em parte.** Técnico rigoroso 7,5/10, usuário
  apressado 6/10; nenhum relatório com nota do só-manual chegou à
  integração, então nenhuma nota é reivindicada. O `simulate.py` não
  imprime mais "Guaranteed" para o forward com teto,
  faixa/veredito/`--help` corrigidos e travados por regressão; quickstart
  do README e superfície de cauda verdadeira EN/PT-BR; nota datada de
  superação no whitepaper e na arquitetura v0.3.0 (reescrita ainda
  aberta). O oráculo completo 501/501 foi na cabeça pré-caudas
  `c65e835`, não nesta árvore; sem CI hospedada, sem corrida completa na
  cabeça nova.
- Contagens remedidas por coleta na árvore mesclada: 1.128 do protótipo,
  507 do oráculo, 142 `#[test]` em Rust, 98 da raiz. Rodado na
  integração: raiz 98 OK, direcionados de cauda/lifecycle/engine 76 OK,
  Python de coorte 26 OK, docs-sync e testes de superfície dos portões
  depois da passada de documentação; Rust completo em release:
  141 da lib + 1 do bin passaram, 0 falhas (`cargo test --offline --release` completo na árvore integrada; a primeira corrida completa pegou uma asserção de coorte velha -- balde 3071 esperado ausente, agora a cauda limitada -- corrigida para afirmar a divisão exata da cauda e a recusa além da tabela fixada, e a suíte completa reexecutada verde). Não rodado por inteiro na cabeça nova: as suítes
  1.128/507 e os ensaios em regtest. Crate Rust de 0.4.0 para 0.10.0 (a
  entrada 0.4.0 declarou que a crate segue a versão do desenho; cinco
  bumps tinham sido perdidos).

## 0.9.0 — 2026-12-17

Bump minor: três fatias fechadas. Estado: 35/37 fatias da v1.0
fechadas (95%, 94,6%; A 15/15, B 13/13, C 7/9) ao lado de 40,8% da
visão completa das Fases 0-5 (`V1_RULER.pt-BR.md`), sem mudança: os
baldes de coorte fechados em emulação (operadores lógicos em um
processo físico, sem operadores independentes, rede viva ou feed
comercial) ficam dentro da entrega de limiar já parcial, e o manual
mais a aceitação do zero dele são portões da v1.0, não entregas do
roadmap. Abertas exatamente: C7 clientes rigorosos ocultos e C8
passagem adversarial final com conselhão de fechamento. Isto não é
100% nem um produto.

- **A15 fechada (emulação, DECISIONS 36).** Pré-assinatura de coorte
  de tamanho variável em Rust (troca MuSig2 real entre duas partes,
  portões sem segredos, codificação própria `SFDC` v1; o caminho de
  301 passos por cofre intocado), gastos de CET de coorte em regtest
  a partir de shares de limiar reais (26/26 checagens, incluindo o
  balde de folga 1.5x fora da banda 2x), escolha de coorte do driver
  fixando `cohort_set_id` em journal encadeado por hash e o setup
  WP5 consumindo a fixação, transporte sem líder por operador com
  DKG Joint-Feldman sem dealer, e a banda de coorte 1.5x
  [P0/3, 2,0x] com vetores idênticos em Rust e Python. Limites
  nomeados na régua: emulação, operador de coorte em memória,
  complete/roll de coorte no WP5 recusam pelo nome, driver só 2x,
  sem oráculo vivo, liquidez ou peg provados. Privacidade com
  precisão: não-individualização pelo oráculo, não anonimato.
- **C6 fechada, e a C4 com ela.** O manual foi executado do zero em
  clone limpo contra `4b92ccc`, só o manual
  (`ACCEPTANCE_C6.pt-BR.md`): a suíte documentada falhou no próprio
  portão WP5 porque `cargo test` não deixa `wp5_setup` — linha
  explícita de build corrigida nos dois manuais e runbooks, módulo
  WP5 38/38, 0 pulados — o ledger de ensaio virou um replay
  rotulado e verificado, o status velho foi corrigido, e 8
  regressões de docs-sync falharam antes e passam depois. Não
  executado, nomeado ali: repetição da trilha D Signet (faucet mais
  calendário), ensaios irmãos, cache frio, o próprio passo do clone.
- Checagens de integração na árvore mesclada: `cargo test --offline`
  completo com 137 de biblioteca + 1 de binário aprovados, Python
  direcionado com coorte do oráculo 33 OK, coorte do protótipo 19
  OK, WP5 38 OK com o portão do binário, raiz 93 OK, docs-sync
  reexecutado limpo após remediar as contagens (1115 de
  prototype/tests, 501 do oráculo, Rust 138). Não se afirma na
  integração reexecução da suíte Python pesada completa como bloco
  único nem de ensaio em regtest; a evidência em regtest das frentes
  (A15 26/26, trilha C da C6 49/49) vale como registrada. O roll WP6
  na Signet que vence em 2026-12-22 segue uma observação datada,
  não um resultado.

## 0.8.0 — 2026-12-17

Bump minor: duas fatias fechadas e o manual como produto dentro de
uma fatia que segue parcial. Estado: 32/37 fatias da v1.0 fechadas
(86%, 86,5%; A 14/15, B 13/13, C 5/9) ao lado de 40,8% da visão
completa das Fases 0-5 (`V1_RULER.pt-BR.md`), sem mudança: o roll
em regtest pelo driver fica dentro da entrega já parcial de roll
manual da Fase 1 (critério on-chain: o roll datado em Signet de
2026-12-22), e a classe 1.5x é termos/grade de biblioteca mais
emulação de journal em um processo dentro da entrega de economia
já parcial. Abertas exatamente: A15, C4 (resta só C6), C6, C7, C8.

- **A8 fechada (regtest).** As próprias funções do driver, na ordem
  do runbook, contra um nó regtest descartável (33 checagens):
  setup, assinatura PSBT real de carteira, leituras de cadeia
  vinculadas, aporte exato de 95.738 sats a -30% e saque de
  50.782 sats a +30%, quem-paga exato a partir de prevouts
  vinculados, grade reaberta liquidada e reembolso reaberto
  confirmado (`prototype/regtest/DRIVER_ROLL.pt-BR.md`). Um nó
  local, oráculo de teste, passos exatos, sem sessão MuSig2
  interativa; o roll em Signet em 2026-12-22 é observação datada e
  a falha reabre a A8.
- **B10 fechada (emulação).** A classe 1.5x (HP 2C, total 3C, piso
  P0/3) em termos L1/id de cofre em Rust, grade de 301 CETs por
  cofre, conjuntos de oráculo, transações e lifecycle, journal do
  engine, keepers e ligação econômica em Python; journals legados
  carregam como 2x, adulteração falha no replay. A -60% o CET 1.5x
  ainda paga 100,00% contra 82,00% de recuperação de gap a 2x.
  Limites nomeados: driver WP5 ainda só 2x, banda de coorte da A15
  recusa 1.5x pelo nome, sem gasto 1.5x em regtest, sem capital HP
  vivo nem peg provados.
- **C4 parcial, resta só C6.** Manual e runbook bilíngues como
  produto, comandos documentados travados pelo docs-sync; ninguém
  ainda executou do zero seguindo só o manual, então a C4 não
  fecha.
- Checagens de integração rodadas pelo integrador: Python
  direcionado 45 + 190 OK, `cargo test --offline` completo 130 de
  biblioteca + 1 de binário aprovados, docs-sync reexecutado limpo
  após remediar as contagens (1096 em prototype/tests); sem
  afirmar reexecução completa do Python pesado nem do ensaio em
  regtest.

## 0.7.0 — 2026-12-17

Bump minor: uma fatia fechada e dois desenhos decididos dentro de
fatias que seguem parciais. Estado: 30/37 fatias da v1.0 fechadas
(81%, 81,1%; A 13/15, B 12/13, C 5/9) ao lado de 40,8% da visão
completa das Fases 0-5 (`V1_RULER.pt-BR.md`), sem mudança: o roll
do keeper em regtest é evidência dentro da entrega já parcial de
auto-roll da Fase 2 (cujo critério é a testnet de limiar/rollup),
os baldes de coorte ficam dentro da entrega de limiar já parcial,
e a ligação da B10 é emulação em um processo, faltando a 1.5x.

- **A13 fechada (regtest, DECISIONS 35).** O keeper de auto-roll
  conduz rolls coassinados de top-up e saque confirmados em regtest
  (34 checagens); recusa/timeout de coassinatura liquida a CET
  atestada sozinha — corrigindo "recusa → refund", que pagaria
  47.719 sats a quem recusa a -30% — e o refund pré-assinado só
  roda sob silêncio do oráculo. Liquidação por recusa do HP não é
  isenta de taxa na v1.0; gatilho de reabertura: recusa assinada
  sobre transporte de coassinatura autenticado. Oráculo de teste,
  status de coassinatura fornecido por quem chama, passos exatos
  da grade; limites em `prototype/regtest/KEEPER.pt-BR.md`.
- **A15 parcial (DECISIONS 33).** Decomposição em dígitos literal
  rejeitada com números (2.932+ CETs/tier); baldes de coorte sem
  vault-id construídos (~278 CETs/tier, 2 DKGs de nonce por
  coorte), os dois tiers de limiar e a grade Rust ligados. Restam:
  pré-assinatura de coorte de comprimento variável na camada de
  transações, gasto de coorte em regtest, escolha de coorte pelo
  driver, transporte por operador.
- **B10 parcial, 3 de 4 (DECISIONS 34).** Acúmulo de funding no
  journal sem alargar o limite de governança de 800 pb, replay
  checado contra o registro, repasse de mineração com teto, par de
  spot assinado, pausa de mint a 10%, M8 para o fundo. Resta
  sozinha: a classe 1.5x na L1 e no journal do engine.
- Contagens remedidas por descoberta na integração: 1066 testes do
  protótipo (1038 + 13 + 15), 483 do oráculo (461 + 22), 116
  `#[test]` Rust no código-fonte, 93 da raiz. Só execuções
  direcionadas (28 + 22 OK) mais docs-sync; nenhuma reexecução
  completa da suíte pesada nem do regtest é afirmada.

## 0.6.0 — 2026-12-17

Bump minor pela regra acima: uma fatia fechada e um desenho
econômico decidido dentro de uma fatia que segue parcial. Estado
nesta versão: 29/37 fatias da v1.0 fechadas (78%, 78,4%; A 12/15,
B 12/13, C 5/9) ao lado de 40,8% da visão completa das Fases 0-5
(`V1_RULER.pt-BR.md`), sem mudança: a B9 é correção dentro da
entrega já fechada de simulação da Fase 0, e o registro/repasse da
B10 são emulação e decisão do conselho dentro de entrega já
parcial, ainda sem ligação ao journal do engine.

- **B9 fechada.** Os 14 defeitos de `simulate.py` isolados pela
  validação independente e não circular estão corrigidos (retirada
  do keeper só na pilha de swaps, contagens de cadência da execução
  impressa, queda própria de cada moeda, larguras de faixa, preços
  exatos de cenário, exatidão agregada do maior resto); as 14 falhas
  esperadas agora são regressões que passam em força total e os
  números dos documentos que elas moveram estão atualizados
  EN/PT-BR. Suíte da raiz 93 OK.
- **Subfatia da B10, ainda parcial (DECISIONS 32).** Registro de
  capacidade HP bonded (compromissos assinados em BIP340, UTXO do
  bond checado no registro e na reserva, utilização por
  moeda/classe, curva com teto pós-reserva, pausa além da
  capacidade) e repasse de taxas de mineração com teto decidido com
  números medidos; mínimo duro e ciclo mais longo rejeitados. Um
  UTXO de bond é prova de fundos no momento da checagem, não trava
  com slash. Restante exato: ligação ao journal do engine/seguro,
  spot assinado v2 mais M8, 1.5x em L1/journal, regressões da
  ligação. A integração achou e corrigiu um defeito de import que
  fazia o módulo de teste novo falhar só na descoberta completa;
  contagens: 1038 testes do protótipo (1018 + 20), docs-sync verde.

## 0.5.0 — 2026-12-17

Bump minor pela regra acima: duas fatias fechadas, um desenho de
transporte decidido e uma validação que deliberadamente não fechou
a própria fatia. Estado nesta versão: 28/37 fatias da v1.0 fechadas
(76%) ao lado de 40,8% da visão completa das Fases 0-5
(`V1_RULER.pt-BR.md`) — a entrega de limiar do roadmap segue parcial
(um processo, loopback e portadores emulados, sem operadores
independentes ou rede real), e a validação independente é evidência
dentro da entrega já fechada de simulação da Fase 0.

- **A10 (emulação).** Sessão de assinatura FROST por operador para a
  rodada de preço v2 no `tier_operator` sobre transporte (5/5 testes
  novos): a sessão vincula tier, época, pubkey, conjunto fixado,
  hash da rodada, assinantes e tentativa; tentativa durável antes de
  qualquer envelope sair; aborto identificável e recusas
  fail-closed; uma rodada em loopback é consumida pelo engine real e
  o tier de estresse resgata. Limites: um processo de teste segura os
  operadores, a rodada não assinada é fornecida pelo chamador,
  vivacidade da sessão de assinatura sob falha não provada.
- **A14 / DECISIONS 31 (emulação).** Flood sem líder de evidência
  assinada (6+6 fases, sem líder, sem quadro no caminho crítico) com
  harness de partição/perda/atraso/crash (11/11): fronteiras de
  crash exaustivas e todas as 63 bipartições, equivocação excluída,
  voto forjado rejeitado, fail-closed fora do limite declarado,
  nunca dois preços. Limites: relógio virtual, falhas escolhidas
  pelo chamador, não é vivacidade bizantina completa (uma injeção
  adaptativa tardia pode custar uma rodada, medido fail-closed).
- **B9, ainda parcial de propósito.** Todas as 30 seções inline de
  `simulate.py` validadas independentemente (saída em subprocesso
  rederivada de literais publicados; suíte da raiz 93 testes OK),
  isolando 14 defeitos reais como regressões nomeadas de falha
  esperada. A fatia só fecha quando esses defeitos e os números dos
  documentos que eles movem forem corrigidos por decisão do
  conselho.
- **Portão do binário WP5.** `SFD_REQUIRE_WP5_BIN=1` transforma um
  binário `wp5_setup` ausente ou defasado em falha alta, em vez de
  24 pulos silenciosos ou Rust velho testado como se fosse a árvore;
  testes independentes da raiz na suíte documentada; contagem da
  DECISIONS desfixada no README.

## 0.4.0 — 2026-12-17

Bump minor pela regra acima: três fatias fechadas e duas mudanças
de desenho decididas. Estado nesta versão: 26/37 fatias da v1.0
fechadas (70%) ao lado de 40,8% da visão completa das Fases 0-5
(`V1_RULER.pt-BR.md`) — nenhuma das três moveu a régua do roadmap:
SATBRL em regtest com oráculo de teste segue a entrega SATBRL já
parcial da Fase 2, e o construtor de mercado de taxas e o ABM de
quem-paga são evidência dentro de entregas já parciais, não itens
do roadmap.

- **A11 (regtest).** O cofre SATBRL fixado foi financiado,
  liquidado e rolado nos dois formatos (top-up a -30%, saque a
  +30%), 23/23, fixings sintéticos rotulados pelo ponto médio da
  PTAX através da `brl_leg` real, com o consenso rejeitando a
  atestação de passo errado. Limites: oráculo de teste, fixings
  sintéticos exatamente no passo, um único output de financiamento
  pago pelo minerador, mocktime; nada sobre Signet ou peg real.
- **A12 / DECISIONS 29.** Construtor de bump CPFP v2 simples com
  teto de taxa obrigatório e quem-paga por linha (21/21 testes);
  roll planejado precificado como o próprio filho CPFP, pago pelo
  HP nos dois formatos; avaliação do prazo do refund; ensaio de
  congestionamento em regtest com mempool/RBF/seleção do minerador
  reais em escala emulada. Limites: sem driver vivo de bump
  automático (transação não assinada, estado/mercado/relógio
  observados por quem chama), não ligado ao Rust/CLI, sat/vB
  inteiro, e financiamento com inputs exatos ou roll de top-up não
  têm caminho unilateral de bump.
- **B8 / DECISIONS 30 (emulação).** ABM de estresse de quem-paga
  com taxas de mineração L1 dos vsizes reais das transações e
  custos da jornada inteira (12 testes, asserts de conservação);
  churn corrigido para um sentido só (fundo com 60% de
  mint/redeem, não 50%); fundo de 5% cobre um gap de 2x só até
  -51,46% (recuperação de 82,00% a -60%) e é divulgado como
  franquia-e-um-pouco, nunca seguro de gap. Achado duro: cofre de
  10.000 a 20 sat/vB e 3% de funding faz o HP perder 161 pb com
  preço parado (nocional de equilíbrio 16.701); nocional mínimo,
  repasse da taxa ou ciclo mais longo é item aberto de conselho
  dentro da B10, não decidido em silêncio.
- A versão da crate Rust passa a acompanhar a versão do desenho
  (tinha ficado 0.2.0 durante a 0.3.0); nenhum código mudou com
  esse alinhamento.
- A aceitação do zero (C6) segue pendente; nada aqui a afirma.

## 0.3.0 — 2026-12-17

Bump minor pela regra acima: duas fatias fechadas e duas mudanças
de desenho decididas. Estado nesta versão: 23/37 fatias da v1.0
fechadas (62%) ao lado de 40,8% da visão completa das Fases 0-5
(`V1_RULER.pt-BR.md`) — nenhuma das fatias moveu a régua do
roadmap: a B11 é emulação não vinculada dentro da entrega já
parcial de pool/AMM da Fase 2, a B12 é decisão rejeitando um
mecanismo.

- **B11 / DECISIONS 27 (SOL-04, C4/G4/M3).** Pools classe-B (só
  fixing diário) nascem largos ou são recusados (CL >= 200 bps,
  A <= 10), pausam swaps e depósitos fail-closed na janela de fim
  de semana e sempre que o fixing do centro passa de 30 h, cobram
  taxa de obsolescência por raiz da idade em dias úteis e nunca
  pausam saques ou claims (8/8 testes). Alargamento temporal de
  CL rejeitado com números. Limite nomeado: emulação não vinculada
  — não existe pool classe-B vinculado, rodada classe-B assinada
  nem feed de fixing, então relógio e hora do fixing são afirmados
  por quem chama até a ligação ao oráculo.
- **B12 / DECISIONS 28 (SOL-03).** O fator R global corrigido é
  rejeitado para o Tier-1 bilateral com números do conselho (sem
  portador atômico sobre CETs independentes, o corte pagaria o
  hedge provider do cofre seguro, a corrida é manufaturada, o par
  quebra); o candidato corrigido fica construído, testado e fixado
  desativado (5/5 testes), com portão de reabertura em quatro
  partes.
- A aceitação do zero (C6) segue pendente; nada aqui a alega.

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
