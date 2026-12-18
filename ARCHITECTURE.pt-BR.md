# Satoshi Forex DEX — Arquitetura (0.11.1)

Inglês: [ARCHITECTURE.md](ARCHITECTURE.md)

Reescrita para o desenho 0.10.0 (2026-12-17), costurada à 0.11.0 no
conselho de fechamento (2026-12-18, DECISIONS 53); a 0.11.1 do mesmo
dia é um patch sem mudança de arquitetura (dispatches hospedados
medidos, uma correção menor de recusa no WP5,
`docs/ci-and-verification.md`, seção 3). **37/37 fatias da v1.0
= 100%, ao lado de 40,8% da visão completa das Fases 0–5**
(`V1_RULER.pt-BR.md`, `GATES_C7_C8.pt-BR.md`; condição da DECISIONS 53
cumprida -- o primeiro push hospedado foi inexequível e o C7 reabriu
em 36/37, depois o push corrigido em `17d4fe4` foi verde nos dois
workflows). Desenho, motor e simulações, **NÃO um
produto** — adoção zero, sem liquidez viva, estabilidade/peg real não
provados, sem token, sem mainnet, sem auditoria independente. Mainnet só com
decisão expressa nova do autor. Onde este arquivo e `V1_RULER.md` /
`DECISIONS.md` discordarem, eles vencem. Nomes de empresas e de locais de
negociação ficam fora pela convenção do autor; o registro de decisões nomeia
o que decidiu.

## 1. Visão geral — o que está construído, emulado e não construído

```
Chave do usuário ──┐
                   ├─ Cofre DLC bilateral Taproot (L1)   CONSTRUÍDO (redes de teste)
Chave do HP ───────┘    303 CETs por nível (301 de grade + caudas 301/302)
                        ou coorte com 5.501 buckets por nível
                        + reembolso com timelock, formas de roll
                             ▲ atestação (uma revelação)
        ┌────────────────────┼──────────────────┐
  oráculo único        limiar 5/7+6/7      evento de coorte
  Signet+regtest       regtest/emulação    emulação
                             │
   Motor · livro-razão de seguro · teto · auto-roll · AMM · roteador · forwards
                             EMULAÇÃO, um só processo, números de livro-razão
                             │
   SATX fungível · omnibus · rollup · portador para não segurados (impossível) · mainnet
                             LIMITE PÓS-v1.0, não construído
```

A v1.0 (DECISIONS.md seção 23) é as duas linhas de cima, para USD/EUR/BRL.
Não há rollup na v1.0, não há token, e nada guarda o bitcoin do usuário além
da própria saída 2-de-2 do cofre.

## 2. O cofre (L1)

- Termos: valor de face `M`, entrada `P0` (TWAP de 1 hora), classe 2x
  (`C+C`, faixa [0,5x, 2,0x]) ou 1,5x (`C+2C`, piso `P0/3`, teto 2,0x), roll
  de 7 dias, gatilho antecipado a ±30%. Sats inteiros em toda parte;
  conservação afirmada por resultado.
- Resultados: DLC de resultados enumerados, não decomposição em dígitos. A
  mensagem de resultado amarra (id do cofre, passo, price_bps, sats do
  usuário, sats do HP); ponto adaptador `T_m = R + e_m*P`; o oráculo revela
  exatamente um `s_m`. **303 CETs por nível**: grade de 301 passos mais a
  cauda 301 (abaixo do piso: cofre inteiro ao usuário) e a 302 (acima do
  teto: exatamente a divisão do teto), `price_bps` sentinela, contínuo nas
  duas fronteiras (DECISIONS.md seção 37; números na seção 3.2 do
  `WHITEPAPER.pt-BR.md`). Anúncios anteriores às caudas falham fechados pelo
  id do conjunto. Um roll a partir de uma cauda é recusado pelo nome.
- Reembolso: com timelock, o colateral de cada lado, a saída só para silêncio
  do oráculo. A carência de 86.400 s dos drivers é o piso do construtor desde
  2026-12-17 (DECISIONS.md seção 40); timelocks mais curtos recusam pelo nome
  nos três caminhos.
- Taxas: regra existente por resultado (301 com uma saída, taxa do usuário;
  302 com taxa da parte do HP); construtor simples de aumento CPFP v2 com teto
  obrigatório (seção 29), sem driver vivo de aumento automático.
- Código: crate Rust `sfd-vault` (termos, grade, conjunto de transações
  Taproot, assinaturas adaptadoras, verificadores sem segredo, camada de
  transações de coorte) com vetor entre linguagens contra o ciclo de vida em
  Python.

## 3. Caminhos de atestação

### 3.1 Oráculo único

Uma chave, rodadas de TWAP, parada de cruzamento, registro de nonces. USD/EUR
liquidados na Signet (bloco 335268, antes das caudas); caudas confirmadas em
regtest 19/19, o consenso recusando o segredo de piso/teto na cauda. Recusa ou
tempo esgotado num roll liquida a CET atestada sozinha. Confiança: naquela
única chave, total.

### 3.2 Limiar (threshold)

Sete operadores, **duas chaves de grupo FROST distintas** — normal 5-de-7,
estresse 6-de-7 (>20% em 1 hora) — grades de CETs disjuntas, DKG de nonce novo
por evento de cofre, DKG Joint-Feldman sem dealer (limite de viés declarado),
transporte por inundação de evidência assinada sem líder (seção 31), quadro de
avisos, segurança de QC. CETs de estresse finais no vencimento, normais no
vencimento+3.600 s: uma janela de prioridade de uma hora, não imposição
absoluta. Partes reais completaram as CETs dos dois níveis em regtest (21/21), e as duas caudas nos dois níveis desde então (49/49, partes reais de DKG, mocktime);
rodada assinada v2 produzida, consumida falhando fechado pelo motor, assinada
por operador sobre loopback. Fronteiras: um só processo detinha os operadores
(independência não provada), Noise_XX vetado não construído, rodada não assinada fornecida por quem chama
no teste de sessão.

### 3.3 Coorte

Um anúncio sem id de cofre por (moeda, vencimento), agenda diária; cada cofre
assina todos os **5.501 buckets por nível**, mesmo clamp, um nonce e uma
revelação, contagens e tamanhos em bytes idênticos (seção 38). Troca MuSig2 real
entre duas partes, portões sem segredo re-derivando plano/pontos/transações,
codificação própria `SFDC` v1, driver fixando `cohort_set_id` num diário
encadeado por hash e re-julgado ao reabrir. Custo medido: cerca de 38,5 segundos
de CPU por cofre em release, 759.340 bytes guardados, cerca de 293 segundos de
CPU em debug por montagem. Fronteiras: caudas gastas em regtest **47/47**
(inferior, superior, as duas fronteiras de piso, tabelas completas de 5.501
buckets, partes reais de DKG; só esses buckets, um só processo, USD, mocktime;
faixa/almofada 26/26 ao lado); completar/rolar
coorte no WP5 recusa pelo nome, o reembolso é a sua saída registrada; driver só
2x; termos padronizados tornam o id do cofre não único por coorte/termos/partes;
não singularização, não anonimato.

### 3.4 Rolls, por caminho

Cofres sucessores co-assinados com complemento/retirada exatos; rolls no driver
(A8) e no keeper (A13) confirmados em regtest; o roll na Signet de 2026-12-22 é
uma observação datada. Recusa no oráculo único liquida a CET atestada sozinha. As
CETs de nível de limiar/coorte carregam `lock_time = vencimento` ou +3.600 s,
então um roll antecipado a ±30% em si continua cooperativo. Liquidação
antecipada *unilateral* (DECISIONS.md seção 41): evento de primeira passagem no
caminho de limiar, provado por consenso em regtest **11/11** (CET a −40% cerca de
sete dias antes do vencimento, seis partes reais de DKG); checkpoints de estresse
de coorte de seis em seis horas gastos em regtest **15/15**, com
sessões/codificação, keeper, enchimento e runbook construídos (seção 44).
Transporte por operador construído em emulação local — processos separados,
queima durável, revelação primeiro no quadro, keeper do quadro (seção 46) — e
liquidação antecipada na grade v2 na borda por preço, regtest 12/12 (seção 47).
Aberto: lotes de DKG de nonces de dígito e um proponente de reserva sobre
esses processos, o sucessor nomeado, não executado, operadores independentes
(pós-v1.0 por natureza). Tira a contraparte da saída, nunca o oráculo.

## 4. Dados do oráculo

Conjunto público mediano à vista para BTC/USD; BTC/X direto onde líquido, senão
`BTC/USD × USD/X` a partir de referência de banco central mais dois feeds
comerciais; rejeição de extremos de 0,5% em cruzamentos, 1% em BTC; TWAP de 1
hora, 15 minutos numa hora de estresse, 5 minutos para recentrar a AMM (modelo);
BRL no ponto médio exato da PTAX, lado faltando recusa pelo nome. Não existem
operadores independentes, rede real nem câmbio comercial intradiário; assinar
spot não é verdade de local de negociação.

## 5. Motor e mercado (emulação)

Um só processo, diário encadeado por hash, o replay re-julga cada linha: livro-razão
de ciclo de vida, cunhagem/resgate/roll com oferta derivada, teto condicionado ao
fundo `min(nível, max(nível-0, fundo/2,5%))`, funding com dobra e teto no diário
(teto duro de 12%; limite de governança de 800 pb nunca alargado), repasse de taxa
de mineração com teto, registro de capacidade de HP com caução (prova de fundos,
não trava confiscável), spot v2 assinado com pausa de cunhagem a 10%, keeper de
auto-roll, AMM híbrida amarrada ao oráculo (CL de 50 pb de meia-largura, stableswap
A = 25, 50% CL / 50% stableswap, taxa de 0,05% dividida 80/20/0, pausa de disjuntor,
retiradas nunca pausam), roteador de cofres inteiros e de subconjuntos fracionários
(cotação v2 admitindo a 302 plana no teto, 301 recusada pelo nome, seção 42;
a rota 301 só-de-saída construída e a perna de mint recusada com números, um
penhasco de 28.614 sats declarado, seção 49),
pausa de velhice de classe B (não amarrada), forwards bilaterais com teto, ABM de
estresse de quem-paga. A grade v2 está fiada e versionada (23,2/30,0 pb contra
50,4/83,0 da v1; as duas liquidações v2 gastas em regtest 12/12). **O único portador possível do fundo na
L1 é uma época de coorte segurada fechada** (seção 43: membros n-de-n, taxas na
cadeia nos termos segurados v2, saques enumerados, teto na inscrição, regtest
24/24); entre estranhos bilaterais não segurados um portador, um teto global e uma
taxa compulsória estão provados impossíveis. O construtor em Rust e os drivers
emitem a saída de taxa v2 (seção 48, regtest 18/18; 84 sats de poeira na escala
do WP5); a transação de roll não carrega nenhuma, e o protocolo de montagem em
pedaços está precificado, não construído. A cobertura base é **só no
vencimento -- sair antes a perde** -- ao lado de uma tranche antecipada
paramétrica opcional (seção 51; nenhum driver liga checkpoints a uma
sessão de setup ainda). Motor ligado USD/EUR; o BRL não
tem feed vivo no motor.

## 6. Não construído — pós-v1.0, com gatilhos

SATX fungível de Nível 2, rolls omnibus, autocustódia passiva, BULL2 negociável (um
por moeda e classe, condicionado à pool omnibus; gatilho: ponte madura e verificável
ou demanda demonstrada, portões da seção 23); cunhagem/resgate em rollup e saída
forçada (um alvo de rollup da Fase 2 e uma reserva estão decididos na seção 1 do
DECISIONS.md, interface agnóstica de rollup mantida; gatilho: demonstração de saída
forçada na testnet do alvo); qualquer portador do fundo, teto global ou taxa compulsória entre estranhos não segurados (provado impossível, seção 43), capital de subscritores; imposição absoluta do
6-de-7 (gatilho: capacidade de covenant em produção); operadores e feeds
independentes; auditorias, prova formal, liquidez viva, peg sob gap real. A
arquitetura anterior desenhava o rollup como se estivesse presente; não está, e esta
seção é a correção.

## 7. Propriedades de segurança e não propriedades

- Sem custodiante: a liquidação precisa da revelação do oráculo e das condições do
  script DLC; qualquer parte transmite a CET atestada sozinha.
- Conservação e clamp valem para todos os 303 resultados e 5.501 buckets; revelações
  de resultado errado são recusadas pelo consenso onde ensaiado.
- Não é sem confiança: o conjunto do oráculo é o ponto residual de confiança, por
  caminho na seção 4.4 do `WHITEPAPER.pt-BR.md`. Silêncio numa queda reembolsa só o
  próprio colateral — o pior caso, dito.
- Não auditado, não anônimo (valores e tempos públicos), não passivo (co-assinatura
  semanal), sem valor de face assegurado abaixo do piso, e o fundo é um livro-razão.
  Trate isto como um desenho para ser quebrado, não um sistema em que confiar fundos.

## 8. Decisões

Registro numerado: `DECISIONS.md` (1–20 indexadas em `spec/params.json`; 21–22
conselhos de economia; 23 Nível 1 bilateral; 24–36 teto, roteamento, pausa, mercado
de taxas, quem-paga, transporte, coorte, ligação; 37 caudas por cofre; 38 enumeração
completa de coorte; 39 grade v2/franquia; 40 carência de reembolso, taxa da 301, caudas no WP5; 41 liquidação antecipada unilateral; 42 cotação v2 do roteador e funding; 43 fundo
de coorte segurada fechada e a prova de impossibilidade; 44 liquidação antecipada
fiada; 45 tradução/v3 propostos, não decididos; 46 transporte antecipado por
operador; 47 borda antecipada da grade v2 por preço; 48 saída de taxa do fundo
em Rust; 49 rota 301 só-de-saída; 50 quadro verifica/teto de relógio; 51 fundo
H2-H5/M1/M2/M3/M6, só-no-vencimento impresso; 52 M5, perna de mint removida). Aberto: lista curta de
`DECISIONS_PENDING.md` com gatilhos, mais os restos C7/C8 em `GATES_C7_C8.md` —
lotes de DKG e proponente de reserva, protocolo de montagem do fundo em
pedaços, saída de taxa v2 do roll, o penhasco de 28.614 sats e o saque do
livro-razão por ordem de chegada, corrida completa, CI hospedada verde,
clientes ocultos, conselho de fechamento. Regtest de caudas
de coorte/limiar (47/47, 49/49), pré-checagens de cauda no WP5 e a carência no
construtor de reembolso fecharam em 2026-12-17. Nada aqui autoriza
mainnet.
