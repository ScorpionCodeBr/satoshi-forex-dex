# Portões C7 e C8 — clientes ocultos e passada adversarial final (2026-12-17)

[English](GATES_C7_C8.md)

**C7 FECHADO DE NOVO, 2026-12-18 (condição da DECISIONS 53 cumprida,
última seção deste arquivo): o primeiro push hospedado foi inexequível
e o C7 reabriu em 36/37 pelo próprio gatilho da seção 53; o push
corrigido em `17d4fe4` foi verde em `ci.yml` (4/4 jobs) e
`regtest.yml` (15/15 ensaios do push, fundo pulado como só-dispatch
naquela corrida), então a contagem é 37/37 = 100% do
desenho/motor/simulações, ao lado de 40,8% da visão completa, NÃO um
produto. No mesmo dia, os dispatches hospedados mediram o fundo 24/24
e as grades completas de propriedade, quatro vermelhas corrigidas
(três scripts velhos, um defeito real menor), os dois workflows
postos no push, desenho 0.11.1 -- última seção deste arquivo. O
registro datado abaixo fica como evidência dos seus dias; onde
discordar, governa a última seção.**

**Veredito: nenhum dos dois portões fecha nesta rodada. 35/37 fatias da
v1.0 = 94,6%, ao lado de 40,8% da visão completa das Fases 0–5
(`V1_RULER.pt-BR.md`). Desenho, motor e simulações, NÃO um produto —
adoção zero, sem liquidez viva, estabilidade/peg reais não provados,
mainnet só com decisão expressa nova do dono.** A passada adversarial
achou um defeito crítico reproduzido exatamente no cenário que o
projeto inteiro diz temer; as caudas que ela exigiu foram construídas
no mesmo dia (DECISIONS 37–38), e os restos abaixo são a razão de os
portões ainda não fecharem. Rebaixá-los a limites pós-v1.0 para fechar
100% seria o 100% falso que a régua proíbe.

Por que as réguas não se mexeram: as caudas que faltavam eram um
defeito dentro de fatias já fechadas e do portão C8, não uma fatia nova
da v1.0, então construí-las não fecha fatia nenhuma (35/37 = 94,6%
fica); e são correção dentro de entregas do roadmap já parciais (limiar,
economia), sem operadores independentes, rede viva, liquidez ou gap
real, então a visão completa fica em 40,8%.

As frentes de clientes e adversarial rodaram em cópias limpas de
`c65e835`; as frentes de cauda e esta integração vieram por cima dele.
Só offline, regtest e emulação rotulada; sem dinheiro real, mainnet,
implantação ou token.

## 1. C8 adversarial — crítico achado, caudas construídas, portão aberto

### Crítico, como reproduzido: a liquidação fora da banda não existia no L1

Não existia CET de cauda em caminho nenhum (por cofre, limiar, coorte).
Além da banda, a única saída era o reembolso com timelock, o colateral
de cada lado de volta. No exemplo do próprio README (face US$ 10.000,
`P0` US$ 90.000, 11.111.111 sats por lado): a −50,0% o CET do piso
pagava 100% da face, a **−50,1% não havia CET** e o reembolso pagava
**49,9% da face** — cerca de 50 pontos por um print de 0,1%, e um
incentivo direto a suborno no piso. A −60% o reembolso no L1 era
**US$ 4.000 (40%)** enquanto o README imprimia o modelo pretendido com
clamp, US$ 8.000; a 1.5x a −70% reembolsava 30% antes de qualquer fundo
de livro-razão; a +100,1% o reembolso entregava ao usuário BTC valendo
200,1% da face e o provedor perdia o upside que tinha comprado. Os
baldes de coorte terminavam nas mesmas bordas. Era sabido nas
profundezas (DECISIONS 30 e 33 chamam o clamp de modelo, não prova de
liquidação) e tinha sumido da superfície — nenhum item pendente, limites
da régua em silêncio, README imprimindo o número pretendido como recibo.

### O que foi construído depois (2026-12-17)

- **Caudas por cofre (DECISIONS 37).** Dois desfechos anunciados a mais,
  **303 CETs por tier** nos caminhos de oráculo único e dos dois tiers
  de limiar: o passo 301 abaixo do piso paga o cofre inteiro ao
  usuário, o passo 302 acima do teto paga exatamente o split do teto;
  sentinelas, nunca preços; anúncios pré-caudas falham fechados;
  conservação nos 303 desfechos, nas duas classes. A −60% paga agora
  22.222.222 sats = US$ 8.000 = 80% da face antes de fundo/taxas, a
  −50,1% 99,80%, contínuo nas duas bordas. **Confirmado em regtest,
  oráculo único 2x USD, 19/19 checagens**
  (`prototype/regtest/rehearse_tail_cets.py`): no cofre protótipo de
  US$ 100 a 301 confirmou como uma saída de 222.022 sats depois da taxa
  de 200 sats, a 302 como 55.556 / 166.466, e o próprio consenso
  recusou o segredo do piso/teto na cauda. Caudas de limiar são só
  testadas em biblioteca.
- **Caudas de coorte (DECISIONS 38, `docs/cohort-tail-council.pt-BR.md`).**
  Conselho com critérios fixados antes de contar e todas as formas
  contadas escolheu a **enumeração completa, 5.501 baldes por tier**, o
  mesmo clamp, um nonce e uma revelação, contagens e tamanhos em bytes
  idênticos para todo cofre. Implementada em Python e Rust **em
  emulação**; a regressão do penhasco falhava no código velho e passa
  agora (todo balde liquida e conserva, nenhum salto de um balde chega
  a 1% do total, planos só-de-banda recusam pelo nome). O preço medido é
  real: cerca de 38,5 CPU-segundos de pré-assinatura por cofre em
  release, 759.340 bytes guardados, cerca de 293 CPU-segundos em debug
  por setup completo — suítes de coorte pertencem ao release. **Nenhum
  CET de cauda de coorte foi gasto em regtest.**

### Restos do C8, exatamente

1. **Nenhum gasto de cauda de coorte em regtest**, e **caudas de limiar
   não ensaiadas em cadeia** (só biblioteca).
2. **Não existe liquidação antecipada unilateral nos caminhos de limiar
   e de coorte.** Os CETs de tier têm `lock_time = maturidade`
   (estresse) ou +3.600 s (normal), então a rolagem antecipada de ±30% é
   só cooperativa: recusa mais nova queda agora liquida no clamp da
   cauda na maturidade, em vez do reembolso, mas nada pode ser travado
   antes. Só o caminho de oráculo único liquida o CET atestado sozinho.
3. **O fundo de seguro, as taxas de protocolo e o teto não têm portador
   no L1** entre dois estranhos bilaterais (DECISIONS 35: números de
   livro-razão; nenhuma saída de CET coleta taxa de protocolo em
   cadeia). Quem guarda o BTC do fundo, paga o saque ou impõe o teto
   não está construído.
4. **O desvio da grade passa do dedutível do fundo.** Varrido a cada
   US$ 1, o pior desvio é **50,4 pb no 2x e 83,0 pb na 1.5x**, não os
   40/79 pb de uma varredura de 10 em 10 pb (correção datada na régua);
   o dedutível de 50 pb do fundo, descrito como absorvendo o ruído da
   grade de CETs, não absorve 83,0 pb. **Decidido em 2026-12-17
   (DECISIONS 39, `docs/grid-deductible-council.pt-BR.md`), ainda não
   ligado:** o dedutível é só primeira perda do gap e nunca encontra o
   desvio dentro da banda (erro de categoria na redação da DECISIONS
   19); a grade v2 de razão constante, os mesmos 301 CETs, medida em
   emulação com pior exato de 23,2/30,0 pb, está adotada. Este resto só
   fecha quando a fatia v2 nomeada (termos versionados,
   Python/oráculo/Rust/limiar/WP5, vetores, regtest perto do piso 1.5x)
   pousar; tolerância interina de 50,4/83,0 pb, bilateral, o fundo não
   cobre.
5. **Buracos de ligação nomeados na DECISIONS 37 — dois de três
   fechados em 2026-12-17 (DECISIONS 40).** A conclusão do WP5 está
   ligada às caudas com a ordem invertida: um cross-check em Rust
   sem segredo (`check-cet`, setup inteiro re-derivado e
   verificado, linha e saídas reais) roda antes de o nonce do
   oráculo queimar, em todo desfecho; 301/302 e o piso da grade
   liquidam pelo binário real offline, setup adulterado recusa sem
   queimar, roll a partir de cauda recusa pelo nome. Nenhuma cauda
   foi transmitida por esse driver em rede nenhuma. A taxa de
   resgate da 301 é uma regra numa fonte só: ninguém paga na 301,
   o usuário paga 10 bp na grade e na 302, conservação por assert,
   o degrau limitado de 10 bp no piso declarado. **Segue aberto:**
   a retaguarda do router recusa cotações fora da banda (admitir a
   302 exige decisão de cotação versionada).
6. **Graça mínima no construtor do reembolso — fechada em
   2026-12-17 (DECISIONS 40).** O piso do construtor é os 86.400 s
   dos drivers; +1 s, +3.601 s (além da checagem de janela dos
   tiers, logo limiar e coorte tinham o mesmo furo) e +86.399 s
   recusam pelo nome em Rust e no registro do keeper em Python. Os
   dois ensaios de regtest que construíam reembolsos de +3.600 s
   foram atualizados, não re-rodados aqui.
7. **Atraso do catálogo da auditoria:** `ADVERSARIAL_AUDIT_2026-12-17.md`
   ainda lista fatias fechadas como abertas contra a própria regra de
   atualização; o viés do DKG Joint-Feldman e o Noise_XX revisado seguem
   limites reais. O tempo-ao-fundo da B8 também inclui receita de troca
   de uma pool que o Tier 1 não tem (cenário declarado, agora dito na
   régua).
8. **O conselhão de fechamento sobre esta régua não foi realizado.** O C8
   é a passada adversarial mais esse conselhão; passada sozinha não o
   fecha.

### Ataques que falharam (solidez, com evidência)

Conservação nos 301 passos da grade, 2x e 1.5x, sem exceção (e agora
nos 303 desfechos e nos 5.501 baldes de coorte); o quem-paga não é
provedor-lucrando-por-construção — o contrário, o provedor perde
161 pb/ano em preço parado nos termos declarados, pagador nomeado por
linha; a janela de 3.600 s do oráculo 6-de-7 é real no código e o limite
dela declarado com precisão; rolagem de coorte recusada pelo nome; pausa
classe-B, escada de tetos, 1.5x, ligação econômica, keeper: 84 testes
direcionados OK, AMM 18 OK (sem exaustão própria de invariantes da AMM —
limite declarado da passada); contagens exatas por coleta em `c65e835`;
nenhum "100%" de progresso fora do rótulo obrigatório. O defeito era a
cauda, não o miolo.

## 2. C7 clientes ocultos rigorosos — executado em parte, portão aberto

Notas como entregues: **técnico rigoroso 7,5/10, usuário apressado
6/10.** A frente só-manual deixou saídas de corrida, mas **nenhum
relatório com nota chegou à integração, então nenhuma nota de só-manual
é reivindicada aqui** — inventar uma seria exatamente o que os clientes
existem para pegar; esse relatório é ele próprio um resto do C7.

O que eles verificaram em `c65e835`: toda contagem declarada exata
(1.115 do protótipo com o portão do binário WP5 e zero pulados, rodados
por inteiro pelo técnico, Rust 137 de biblioteca + 1 de binário, raiz
93, docs-sync 114, auditoria de moedas 167, `simulate.py` byte a byte
idêntico entre sementes de hash); números econômicos reproduzem ao ponto
base; disciplina de inteiros real; 0 links quebrados; sem segredos,
dados pessoais ou lixo rastreado. As medições do apressado: primeiro
comando a 84,3% do README, 677 linhas de saída sem veredito, e
"Guaranteed" impresso para um forward com teto.

Corrigido e reverificado nesta rodada:

- `simulate.py`: sem "Guaranteed" para o forward com teto (valor do
  strike dentro da banda, NOT guaranteed, o pagamento tem teto além
  dela); faixa de laboratório primeiro, veredito `OK:` por último;
  `--help` é ajuda de verdade e argumento desconhecido sai com erro;
  toda linha de economia da AMM diz modelo, sem AMM/liquidez vivas;
  régua USD/EUR/BRL nomeada, o resto rotulado desenho de moedas
  posteriores. Travado por `tests/test_gate_surface_claims.py`.
- README EN/PT-BR: quickstart logo depois do parágrafo do laboratório,
  frase velha das duas réguas e contradição da 1.5x fora, a cauda
  contada nas duas metades (penhasco histórico e caudas construídas com
  a fronteira de evidência delas), rolagem por caminho, 94,6% sem 95%
  arredondado para cima.
- **Nota datada de superação** no topo do whitepaper (EN/PT-BR) e da
  arquitetura: o corpo é texto v0.3.0, quem manda é a régua e a
  DECISIONS. Nota não é a reescrita.
- Versões alinhadas (seção 4) e contagens remedidas (seção 3); gargalos
  da régua, limites da B10 e desvio da grade corrigidos.

### Restos do C7, exatamente

1. **Sem CI hospedada, e sem corrida completa registrada na cabeça
   nova.** A corrida completa do oráculo, **501/501, foi na cabeça
   pré-caudas `c65e835`** (2026-12-17, comando documentado, 0 falhas, 0
   pulados) — evidência real daquela árvore, não prova desta. Na árvore
   mesclada as contagens são 1.128 do protótipo / 507 do oráculo / 142
   `#[test]` em Rust / 98 da raiz, remedidas por coleta, e as suítes
   completas 1.128/507 e os ensaios em regtest **não** foram reexecutados
   por inteiro na cabeça nova. Rust completo em release na integração:
   141 da lib + 1 do bin passaram, 0 falhas (`cargo test --offline --release` completo na árvore integrada; a primeira corrida completa pegou uma asserção de coorte velha -- balde 3071 esperado ausente, agora a cauda limitada -- corrigida para afirmar a divisão exata da cauda e a recusa além da tabela fixada, e a suíte completa reexecutada verde).
2. **Reescrita do whitepaper/arquitetura** (corpo v0.3.0, zero baldes de
   coorte, sem caudas) — nota datada posta, reescrita aberta.
3. **O relatório com nota do cliente só-manual** (acima), e o próprio
   manual: ele quase não cobre a coorte e não cobre as caudas;
   `prototype/README.md` continua datado de 2026-12-10 na substância
   (bloqueio de faucet, contagens e layout velhos). Nenhum dos dois foi
   corrigido aqui.
4. Aberto nomeado, não corrigido aqui: um registro dedicado com saída do
   26/26 de regtest da A15; nomes reais de empresas/locais que restam em
   documentos públicos velhos e no código de feed, contra a convenção do
   autor (nomes não reproduzidos aqui; a varredura é item próprio); o
   docs-sync ainda não checa string de versão nenhuma; `tx.rs` com 13.807
   linhas antes das caudas; oito documentos da raiz só em inglês,
   incluindo `DECISIONS.md` e `ARCHITECTURE.md`; sem pin de
   `rust-toolchain`; custo de verificação (dezenas de minutos, setups de
   coorte em debug de cerca de 293 CPU-segundos cada, sem paralelismo nem
   CI); densidade de siglas na primeira tela do README.

## 3. Testes rodados e não rodados, exatamente

Em `c65e835`, pelas frentes: protótipo 1.115 OK por inteiro (zero
pulados, portão WP5 ligado), Rust 137+1 OK, raiz 93 OK, docs-sync
114/114, auditoria de moedas 167, módulos de coorte do oráculo 33 OK,
**oráculo completo 501/501 OK** (cabeça pré-caudas, seção 2),
direcionados adversariais 84+16+18 OK. Frentes de cauda: caudas por
cofre em regtest 19/19, regressão do penhasco de coorte e testes de
cauda da camada de transações em emulação. Na integração, na árvore
mesclada: contagens remedidas por coleta (1.128 / 507 / 142 Rust / 98 da
raiz), raiz 98 OK, direcionados de cauda/lifecycle/engine 76 OK, Python
de coorte 26 OK, docs-sync e os testes de superfície dos portões
reexecutados depois da passada de documentação; Rust completo em
release: 141 da lib + 1 do bin passaram, 0 falhas (`cargo test --offline --release` completo na árvore integrada; a primeira corrida completa pegou uma asserção de coorte velha -- balde 3071 esperado ausente, agora a cauda limitada -- corrigida para afirmar a divisão exata da cauda e a recusa além da tabela fixada, e a suíte completa reexecutada verde).

**Não rodado, nomeado:** as suítes completas de 1.128 do protótipo e 507
do oráculo na cabeça nova, os ensaios em regtest reexecutados na cabeça
nova (o ensaio de cauda 19/19 é da frente de cauda, na árvore dela),
qualquer gasto de cauda de coorte em regtest, Signet qualquer coisa. A
rolagem WP6 na Signet, com vencimento em 2026-12-22, é uma observação
datada, não um resultado.

## 4. Versão

**0.10.0, um minor** pela regra registrada: nenhuma fatia fechou, mas o
desenho mudou por decisão — desfechos de cauda por cofre (DECISIONS 37)
e enumeração de coorte da tabela inteira (DECISIONS 38) são um desenho
de liquidação diferente do 0.9.0, então um número de patch o
subestimaria. A crate Rust vai de 0.4.0 para 0.10.0 porque a própria
entrada 0.4.0 do changelog declarou que a versão da crate segue a versão
do desenho e depois perdeu cinco bumps. O corpo do whitepaper/arquitetura
continua rotulado texto v0.3.0 sob a nota datada de superação até a
reescrita — renumerar um corpo não reescrito seria a mentira que os
clientes apontaram.

Desenho, motor e simulações na régua fechada de `V1_RULER.pt-BR.md`,
**NÃO um produto** — adoção zero, sem liquidez viva, estabilidade/peg
reais não provados, mainnet só com decisão expressa nova do dono.

## 5. Adendo datado — integração hard14/15 (2026-12-17)

**Nenhum portão fecha. 35/37 fatias da v1.0 = 94,6%, ao lado de 40,8%
da visão completa; a versão de desenho fica 0.10.0 (a decisão de
versão é da integração final). Desenho, motor e simulações, NÃO um
produto.** Dez frentes paralelas sobre `8036f00` foram mescladas; este
adendo supera as listas de restos acima onde elas diferem, e aquelas
listas ficam como registro do seu dia. Numeração da DECISIONS na
integração: 39 grade v2/franquia, 40 restos de código do C8, 41
liquidação antecipada unilateral.

### Fechado neste ciclo, com evidência

- **Resto 1 do C8 — regtest das caudas, as duas metades.** Caudas de
  coorte **47/47** (`docs/cohort-tails-regtest-2026-12-17.pt-BR.md`):
  inferior, superior, as duas fronteiras de piso (2x e o balde de
  poeira 1,5x), cada uma da tabela completa de 5.501 baldes
  pré-assinada em release, cotas reais de DKG 5-de-7/6-de-7, consenso
  recusando o segredo do balde vizinho. Caudas de limiar **49/49**
  (`docs/threshold-tail-regtest-2026-12-17.md`): 301/302 nos dois
  níveis mais controles de fronteira, cotas reais de DKG. Bordas
  honestas mantidas: um processo segurou os operadores, mocktime,
  baldes escolhidos, USD, só os baldes gastos são evidência de cadeia.
- **Resto 6 do C8 e dois do 5 (DECISIONS 40).** Piso de 86.400 s no
  construtor do reembolso nos três caminhos; ninguém paga a taxa de
  resgate na 301, uma regra numa fonte só; conclusão de caudas no WP5
  pré-checada sem segredo antes de queimar o nonce do oráculo
  (offline, UTXOs falsos; nenhuma cauda transmitida por esse driver).
- **Resto 7 do C8, metade do catálogo.** O catálogo da auditoria foi
  rechecado linha a linha em `8036f00`; fatias fechadas não constam
  mais como abertas, o crítico do C8 fica como adendo datado. O limite
  de viés do Joint-Feldman e o Noise_XX vetado continuam limites reais.
- **Reescrita e manual do C7.** Whitepaper e arquitetura reescritos
  EN+PT-BR (caudas, coorte, confiança por caminho, fronteiras de
  evidência); manual e `prototype/README.md` EN+PT-BR atuais; glossário
  curto nos dois READMEs. Uma nota não faz mais o trabalho de reescrita.
- **Varreduras do C7, até onde o código alcança**
  (`docs/c7-sweeps-and-closings-2026-12-17.md`): 379 ocorrências de
  empresas/locais genericizadas em 17 arquivos, endpoints
  configuráveis; docs-sync checa a string de versão (123 checagens);
  `rust-toolchain.toml` fixa 1.100.1; o regtest A15 26/26 foi
  reexecutado com a saída completa registrada
  (`docs/a15-regtest-record-2026-12-17.md`); `scripts/verify.py` tira
  os multiplicadores de debug e de série; SECURITY, CONTRIBUTING e
  RISKS ganharam pares em português.
- **Workflows de CI existem** (`.github/workflows/ci.yml`,
  `regtest.yml` — doze ensaios, os três do hard15 adicionados na
  integração —, `properties.yml`; `docs/ci-and-verification.md`).
  Workflows na árvore **não** são CI hospedada verde: nenhuma corrida
  hospedada existe ainda.

### Decidido ou mecanismo provado, não fechado

- **Grade v2 (DECISIONS 39):** franquia é primeira perda só de gap;
  grade de razão constante, as mesmas 301 CETs, pior 23,2/30,0 pb em
  emulação, adotada. **Não fiada** — tolerância provisória 50,4/83,0
  pb, bilateral.
- **Liquidação antecipada unilateral (DECISIONS 41):** evento de
  primeira passagem por cofre, checkpoints de coorte de seis em seis
  horas; caminho de limiar provado por consenso em regtest **11/11**.
  Tira a contraparte da saída, nunca o oráculo.

### Resto exato

C8: **(2)** sessões/codificação da liquidação antecipada, ligação em
driver/keeper/autoroll e um gasto de checkpoint de coorte em regtest;
**(3)** o fundo de seguro, as taxas de protocolo e o teto ainda não
têm portador no L1 entre estranhos bilaterais; **(4)** fiação da grade
v2 (termos versionados, Python/oráculo/Rust/limiar/WP5, vetores,
regtest perto do piso 1,5x); **(5)** o backstop do roteador ainda
recusa cotações fora da banda (a 302 precisa de decisão de cotação
versionada); **(8)** o conselho de fechamento sobre esta régua não foi
realizado.

C7: a corrida completa na cabeça final mais CI hospedada verde; os
clientes ocultos rigorosos de novo nessa cabeça, incluindo o relatório
só-manual com nota (ainda nenhuma nota inventada); o resíduo de nomes
em formato assinado, exatamente como declarado no registro de
varreduras (cerca de 470 rótulos de locais no fio assinado, cuja
renomeação é um formato assinado v2, 47 rótulos de locais brasileiros,
90 domínios de explorador como padrões funcionais, 11 comentários de
código, 27 citações datadas de tabelas de taxas de bancos); as
traduções grandes restantes (`DECISIONS.md`, `ROADMAP.md`, a auditoria
e a revisão datadas, e os novos registros só em inglês deste ciclo —
regtest de cauda de limiar, conselho de liquidação antecipada,
varreduras, CI, registro A15); `tx.rs` com 14.056 linhas, 54% testes
próprios, divisão avaliada e deliberadamente não feita no meio do
ciclo. Também registrado, indecidido de propósito: os parâmetros de
funding discordam em três lugares e a agulha 1–8%/3% do docs-sync
ainda fixa o parâmetro velho até o texto do conselho e a agulha se
moverem juntos (registro de varreduras, seção 7).

### Contagens e corridas nesta integração, exatamente

Contagens por coleta na árvore mesclada: **1.132 protótipo / 525
oráculo / 107 raiz / 6 regtest-offline / 146 `#[test]` em Rust**;
docs-sync com 123 checagens. Rodado aqui: docs-sync 123/123, raiz 107
OK, regtest-offline 6 OK, auditoria de moedas 167, `simulate.py` com
saída 0, direcionados do oráculo (liquidação antecipada + cauda de
limiar) 18 OK, direcionados do protótipo (caudas + cadeia do keeper)
28 OK, módulo WP5 com o portão do binário ligado 40 OK (binário release no caminho do portão), YAML dos workflows interpretado (doze ensaios), e Rust completo em release na árvore mesclada: 145 de biblioteca + 1 de binário aprovados, 0 falhas (761,92 s para a suíte de biblioteca sob carga compartilhada pesada).
**Não rodado aqui, nomeado:** as suítes completas de 1.132 do protótipo
e 525 do oráculo, os ensaios em regtest reexecutados na cabeça
mesclada (47/47, 49/49, 11/11 e o A15 26/26 são corridas das frentes
nas árvores delas), qualquer CI hospedada, qualquer coisa na Signet. Isso é da integração final;
reivindicar aqui seria a evidência falsa que estes portões existem para
pegar. O roll do WP6 na Signet que vence em 2026-12-22 continua
observação datada.

## Adendo datado, 2026-12-17 — integração hard16 ciclo 2 (C7/C8 ainda abertos)

Cinco frentes sobre a base `29e147c` mescladas: documentos rodada 2, cotação
v2 do roteador e funding, fiação da liquidação antecipada, o portador do
fundo na L1, grade v2. Dois conflitos, os dois costuras reais:
`prototype/router.py` (cotação v2 e a versão de grade fixada na mesma
chamada — resolvido passando `grid_version` pela grade, teto, piso e
pagamento de cauda, a recusa legada bit a bit porque os centavos de
fronteira são compartilhados, e travado por um teste de costura novo: um
cofre v2 cota a sua linha geométrica dentro da faixa e a 302 no teto
compartilhado) e `lib.rs` (os dois módulos novos mantidos). **35/37 = 94,6%
ao lado de 40,8% da visão completa, desenho 0.10.0, C7 e C8 ainda abertos.**
Fiação não move a régua; o conselho de fechamento julga.

### Construído e evidenciado neste ciclo

- **C8 (4) grade v2 fiada** (DECISIONS 39, estado): termos/id versionados,
  tabelas ppm fixadas, seletor por ponto médio exato, anúncios, sessões,
  livro-razão/motor/keeper/roteador/seguro, Rust e WP5; v1 bit a bit e ainda
  todo padrão. Pior **23,2/30,0 pb** a cada US$ 1 contra 50,4/83,0 da v1,
  bilateral, absoluto médio sem mudança.
- **C8 (5) cotação v2 do roteador** (DECISIONS 42): 302 plana no teto (0 sats
  para moer), 301 recusada pelo nome antes de reservar, diários da versão 1
  bit a bit. Funding reconciliado: uma curva com dobra e teto, o limite
  legado de [100, 800] pb nomeado, a agulha do docs-sync construída dos
  parâmetros.
- **C8 (2) liquidação antecipada fiada** (DECISIONS 44): checkpoint de coorte
  gasto **15/15** em regtest (dentro da faixa não completa nada, prefixo de
  cauda), sessões/codificação `SFDE`, keeper nomeando o sucessor cooperativo,
  enchimento, runbook.
- **C8 (3) o portador do fundo, e a prova de impossibilidade** (DECISIONS 43):
  fundo de época de coorte segurada fechada, membros n-de-n, taxas na cadeia
  nos termos segurados v2, saques enumerados com o corte nas saídas assinadas,
  teto na inscrição; regtest **24/24**, a tabela inteira de 3.071 buckets
  pré-assinada e recalculada sem segredo. Um teto global, uma taxa compulsória
  e qualquer portador entre estranhos não segurados estão **provados
  impossíveis** no Bitcoin de hoje — um emissor ou um covenant, não uma fatia.
- **C7 documentos:** `ROADMAP.pt-BR.md` completo, `DECISIONS.pt-BR.md` um
  índice travado por teste (seções 42–45 indexadas no mesmo commit), política
  de tradução e resíduo de formato assinado **v3** registrados como
  **propostos ao conselho, não decididos** (DECISIONS 45). Matriz da CI:
  `rehearse_cohort_early.py` no push; `rehearse_fund_l1.py` **só por
  despacho, 350 minutos**, declarado (3.071 buckets em Python puro; um
  primeiro despacho o mede hospedado).

### Resto exato

C8: **(2)** transporte por operador para a liquidação antecipada
(especificado, não construído; cotas num só processo, sessões provadas em
biblioteca, não dirigidas por fio em regtest), varredura do
quadro/mempool/disparo de CPFP, o sucessor do auto-roll nomeado, não
executado; **(3)** o construtor em Rust e os drivers não emitem a saída de
taxa v2 do fundo nem carregam a sua sessão de montagem, sem transporte de
montagem do fundo, a tabela de saques do nível normal não gasta na cadeia, o
par em português do registro do fundo — e a escolha do conselho sobre a
fronteira provada; **(4)** liquidação antecipada na grade v2 (recusa pelo
nome; a borda de gatilho é escolha de conselho) e nenhuma liquidação v2 em
regtest; **(5)** uma 301 roteada (liquidação de gap mais saque para uma
cunhagem nova) não está construída; **(8)** o conselho de fechamento não foi
realizado. O integrador não fiou a saída de taxa em Rust nem a liquidação
antecipada na v2 na costura: a primeira precisa de termos/id versionados,
drivers e uma sessão de montagem através da camada voltada ao consenso, a
segunda é explicitamente escolha de conselho — nenhuma é pequena e segura
aqui; as duas são candidatas do ciclo 3 se o conselho as exigir.

C7: a corrida completa na cabeça final; CI hospedada verde (nenhuma corrida
hospedada existe); os clientes ocultos rigorosos de novo, incluindo o
relatório com nota do só-manual (ainda nenhuma nota inventada); traduções
datadas e a própria política de tradução (proposta, seção 45); o resíduo de
nomes do formato assinado v3, exatamente como precificado; `tx.rs` ainda sem
divisão, de propósito.

### Contagens e corridas nesta integração, exatamente

Contagens por coleta na árvore mesclada: **1.201 protótipo / 525 oráculo /
111 raiz / 6 regtest-offline / 153 `#[test]` em Rust**; docs-sync 133
checagens. Rodado aqui: docs-sync 133/133, raiz 111 OK (um teste de
superfície de portão primeiro falhou na agulha velha "sem portador na L1" e
foi movido para a verdade nova, as duas metades travadas), regtest-offline 6
OK, auditoria de moedas 167, `simulate.py` saída 0, direcionados do protótipo
cotação-v2-do-roteador + fonte única do funding + curva de funding + grade v2
+ keeper antecipado + fundo na L1, 81 OK, o teste de costura novo
grade-v2/cotação-v2 1 OK, roteador + CETs de cauda 29 OK, Rust release
direcionado (early_wire, early_settle, cet, grid_v2, oracle_set) 33 passaram,
119 filtrados, YAML do workflow analisado (catorze ensaios). **Não rodado
aqui, nomeado:** as suítes completas de 1.201 do protótipo e 525 do oráculo, a
suíte Rust completa, qualquer ensaio em regtest reexecutado na cabeça mesclada
(15/15 e 24/24 são corridas das frentes nas árvores delas), qualquer CI
hospedada, qualquer coisa na Signet. Isso é de frentes próprias, depois desta
costura; reivindicar aqui seria a evidência falsa que estes portões existem
para pegar. O roll do WP6 na Signet que vence em 2026-12-22 continua
observação datada.

Desenho, motor e simulações, NÃO um produto — adoção zero, sem liquidez viva,
estabilidade/peg real não provados, mainnet só com decisão expressa nova do
autor.

## Adendo datado, 2026-12-17 — integração hard17 ciclo 3 (C7/C8 ainda abertos)

Quatro frentes sobre a base `5cb3f21` mescladas: rota 301 só-de-saída,
transporte antecipado por operador, borda antecipada da grade v2, saída de
taxa do fundo em Rust. Nenhum conflito textual (`lib.rs`, `tx.rs` e `wp5.py`
mesclaram sozinhos), então as costuras foram julgadas em vez de confiadas: um
teste de costura novo trava o transporte na grade assinada (o passo 73 admite
num anúncio v2, o 74 e o gêmeo v1 recusam — nenhuma tabela de passos do lado
do transporte) e a v2 segurada contra a grade v2 (seguro sem pin de coorte
recusa antes de qualquer leitura de cadeia, seja qual for a grade). **35/37 =
94,6% ao lado de 40,8% da visão completa, desenho 0.10.0, C7 e C8 ainda
abertos.** Nenhum portão fecha aqui; o conselho de fechamento julga.

### Construído e evidenciado neste ciclo

- **C8 (2) transporte antecipado por operador** (DECISIONS 46): processos
  separados em loopback, só a própria observação, queima com fsync antes de
  qualquer cota ir ao fio e recusada de novo depois de SIGKILL, cotas
  criptografadas par a par, agregação atômica com o slot de escrita única do
  quadro, keeper do quadro com CPFP só para parte (10 + 6 testes). Emulação
  local, uma máquina só.
- **C8 (4) borda antecipada da grade v2** (47): a zona por preço, 170/200
  resultados, um representante 6,02 pb de P0 dentro da linha declarado,
  buraco e clamp de +37,7 pb contados e rejeitados; campo de grade assinado,
  construtores de roll julgando o conjunto de passos, as duas liquidações v2
  gastas em regtest **12/12**.
- **C8 (3) saída de taxa v2 do fundo em Rust** (48): prêmio exato do
  livro-razão, id segurado, um construtor compartilhado, PSBT v1 bit a bit
  igual ao vetor da base, drivers reprecificando satoshi a satoshi, regtest
  **18/18** com um saque do nível normal gasto na cadeia. **84 sats de poeira
  na escala do WP5** — os cofres WP5 entregues recusam seguro pelo nome,
  dito em toda parte onde a fiação é reivindicada.
- **C8 (5) 301 roteada contada** (49): gap+saque+mint novo recusado quatro
  vezes com números (não se financia na mesma face, escrow não é produto,
  pausas do saque/disjuntor, fundo fino por ordem de chegada); rota
  só-de-saída construída, mint só com rombo zero, 0 sats sobre a manual,
  replay versionado que falha fechado, 11 testes. O **penhasco de fronteira
  de 28.614 sats está medido, não removido**; a 301 não é plana.
  Correção datada de 2026-12-18 (M5): a perna de mint com rombo zero
  acima foi removida -- a banda re-alavancava 99,9% da face um centavo
  acima de um gatilho de pausa de 1 satoshi; o penhasco é só de livro,
  plano em bruto na L1, precificado em
  `docs/m5-cliff-and-relever-council-2026-12-18.pt-BR.md`.
- **C7:** DECISIONS 46–49, índice em português no mesmo commit; matriz da CI
  com dezesseis scripts -- quinze ensaios mais uma sonda (`rehearse_grid_v2.py` e
  `rehearse_insured_funding.py` no push, 180 minutos como teto com folga,
  tempos hospedados não medidos; o ensaio do fundo continua só por despacho);
  o "especificado, não construído" do runbook antecipado trocado pelo que
  existe e pelo que ele ainda deve.

### Resto exato para o conselho de fechamento

Dentro de "só nós e código", não construído: os lotes de DKG de nonces de
dígito (84 por dia, transcrições por dígito, um dia assinado só quando o dia
inteiro verifica) e um proponente de reserva sobre os processos de operador —
o provisionamento não é a cerimônia de DKG, um proponente designado pode
desperdiçar um nonce equivocando; o protocolo de montagem do fundo em pedaços,
precificado (mais de 390 KB por membro, mais de 25 MB e mais de 384.000
verificações de adaptor por membro no teto de 64 membros, assinatura rápida
primeiro, nenhuma demo de subconjunto); a saída de taxa v2 da transação de
roll (e a gêmea de retirada); o sucessor do auto-roll nomeado, não executado;
a tabela de saques do nível normal inteira enumerada, não reassinada; o
binário só 2x; o `tx.rs` ainda não dividido, de propósito.

Decisões, não fatias: o penhasco de 28.614 sats da 301 (removê-lo revisita a
dispensa de taxa ou o pagável não pago) e o saque do livro-razão por ordem de
chegada, de uso único e final fora de uma coorte (mais o `draw()` manual não
registrando pausa própria, e o escrow não pagável por detentor); a política de
tradução e o formato assinado v3, propostos na seção 45 e ainda não decididos;
traduções datadas. Provado impossível, não resto: um teto global, uma taxa
compulsória e qualquer portador entre estranhos não segurados (seção 43).
Limites declarados: Noise_XX vetado, o viés de aborto seletivo do DKG
Joint-Feldman, envelopes em Python puro de grau de protótipo. Pós-v1.0 por
natureza: operadores independentes, rede viva e quadro público, descoberta de
pares, defesas contra spam, fontes reais de preço, liquidez, um peg real.
Evidência ainda à frente: a corrida completa na cabeça final, CI hospedada
verde (nenhuma corrida hospedada existe), os clientes ocultos rigorosos de
novo incluindo o relatório só-manual com nota, e o próprio conselho de
fechamento (C8-8). O roll do WP6 na Signet que vence em 2026-12-22 continua
observação datada.

### Contagens e corridas nesta integração, exatamente

Contagens por coleta na árvore mesclada: **1.237 protótipo / 535 oráculo /
111 raiz / 6 regtest-offline / 163 `#[test]` em Rust**; docs-sync 133
checagens. Rodado aqui: docs-sync 133/133, raiz 111 OK (a agulha de superfície
dos portões saiu de "uma 301 roteada não está construída" para a rota
só-de-saída e o penhasco de 28.614 sats, os dois travados), regtest-offline 6
OK, auditoria de moedas 167, `simulate.py` saída 0, direcionados das frentes
novas com o portão do binário ligado (rota 301, keeper do quadro, grade v2
antecipada, fiação da taxa do fundo, os dois testes de costura) 36 OK,
transporte antecipado 10 OK, vizinhos de conflito (cotação v2 do roteador,
keeper antecipado, liquidação antecipada) 27 OK, Rust em release direcionado
(fund_fee, early_settle) 14 passados, 148 filtrados, YAML dos workflows
analisado (quinze ensaios mais uma sonda). **Não rodado aqui, nomeado:** as suítes
completas de 1.237 do protótipo e 535 do oráculo, a suíte Rust inteira,
qualquer ensaio em regtest reexecutado na cabeça mesclada (12/12 e 18/18 são
as corridas das frentes nas árvores delas), qualquer CI hospedada, qualquer
coisa na Signet. Isso é de frentes próprias, depois desta costura.

## Adendo das correções finais, 2026-12-18 (DECISIONS 50-52; C7/C8 ainda abertos)

O adversarial final em `d79223f` (`docs/final-adversarial-2026-12-18.md`)
e os clientes ocultos rigorosos na mesma cabeça
(`docs/hidden-clients-2026-12-18.pt-BR.md`: só-manual **7,0/10**, técnico
rigoroso **7,8/10**, usuário apressado **7,0/10**, notas de antes das
correções) foram respondidos em três frentes paralelas e mesclados aqui.
**Nenhum portão fecha e nenhuma versão sobe neste adendo** -- o conselho
de fechamento julga depois da evidência completa, e o bump da versão do
desenho que o técnico nomeou defeito maior de verdade (0.10.0 encabeçando
uma árvore com DECISIONS 39-52) é ato datado desse conselho, não de uma
costura. 35/37 = 94,6% ao lado de 40,8% da visão completa, sem mudança.

- **H1/M4 quadro e relógio (50):** anúncios fixados verificados antes de
  qualquer vaga, vagas amarradas a autor e carga, quarentena por entrada,
  recusa nunca contada como sucesso; teto no vencimento mais uma hora de
  TWAP (próximo checkpoint para checkpoints), nenhuma queima nova depois
  dele; propostas venenosas como candidatas persistidas com seleção
  verificada; caixa de entrada, observações, shares e equivocação
  persistidos entre reinícios; revelação privada corrigida para **um
  assinante** no módulo, no registro de transporte, no runbook, na
  DECISIONS 46 e no conselho antecipado.
- **H2-H5, M1/M2/M3/M6 fundo (51):** fantasmas amarrados por prêmios
  derivados, consolidação, teto, moeda e vencimento no
  `verify_epoch_package`; carência de 7 dias da dissolução depois do saque
  normal; dissoluções do resto pré-assinadas; **cobertura base só no
  vencimento, impressa nos termos e em README, whitepaper, arquitetura e
  manual, nas duas línguas**, ao lado da tranche antecipada paramétrica
  opcional de checkpoints; poeira realocada para a queda mais funda sacar;
  faixa da curva até 1.200 pb em Python e Rust; n-de-n derivado das chaves
  dos membros; sobretaxa por risco com números. Uma corrida curta em
  regtest confirmou as formas mudadas no consenso; o ensaio completo de
  3.071 buckets não foi reexecutado até o fim.
- **M5 penhasco (52) e a superfície C7:** toda perna de mint roteada recusa
  pelo nome, rombo zero incluído, replay histórico mantido; o penhasco
  precificado só de livro (12,9 pb numa semana, cerca de 160 pb num ano,
  plano em bruto na L1). Citações do `simulate.py` atuais e IOF nunca
  economia, `--short`, replay do manual embutido e executado, livro
  inexistente recusado pelo nome, glossário estendido, quinze ensaios mais
  uma sonda ditos exatamente. Dos maiores dos clientes restou: o bump de
  versão, acima.

### Resto exato, redito inteiro

Dentro de "só nós e código", não construído: os lotes de DKG de nonces de
dígito (84 por dia, transcrições por dígito, um dia assinado só quando o
dia inteiro verifica) e um proponente de reserva sobre os processos de
operador -- o provisionamento não é a cerimônia de DKG, dois conjuntos
viáveis de assinantes na queima ainda podem desperdiçar um nonce; o
protocolo de montagem do fundo em pedaços, precificado (mais de 390 KB por
membro, mais de 25 MB e mais de 384.000 verificações de adaptor por membro
no teto de 64 membros, assinatura rápida primeiro, nenhuma demo de
subconjunto); a saída de taxa v2 da transação de roll e a gêmea de
retirada, de modo que rolagem e seguro continuam mutuamente exclusivos no
driver; as linhas amarradas no anúncio antecipado, sem as quais o
`validate_outcome` aceita quaisquer sats de usuário/HP para um passo
válido e uma coorte mal configurada pode queimar um nonce numa revelação
que nenhuma CET gasta (mudança de forma, do conselho de fechamento); a
tranche paramétrica fiada num driver e numa sessão de setup, a consolidação
do financiamento dela ainda de quem chama; as chaves dos membros fiadas pela
CLI do WP5, cujo bloco ainda carrega só o hex do script do fundo, de modo
que os termos em Python são o portão; o código que liga a fatia de
estabilidade adiantada na L1 ao acúmulo de funding do livro, sem o qual os
dois motores num cofre contam em dobro; o sucessor do auto-roll nomeado,
não executado; o binário só 2x; o `tx.rs` com 14.258 linhas, ainda não
dividido, de propósito.

Decisões, não fatias: a política de tradução e o formato assinado v3,
propostos na DECISIONS 45 e ainda não decididos, com as traduções datadas e
o DECISIONS em português só como índice; o penhasco de livro precificado na
52, não removido; o saque do livro por ordem de chegada, de uso único e
final fora de uma coorte -- ainda a maior injustiça do livro -- mais o
`draw()` manual não registrando pausa própria e o escrow não pagável por
detentor; capacidade de provedor com caução não composta, a defesa real
contra re-alavancar pelo caminho normal; o nível da sobretaxa M6 (5%/ano de
um proxy de estresse) parâmetro declarado, não ciência atuarial calibrada.
Provado impossível, não resto: teto global, taxa compulsória, qualquer
portador entre estranhos não segurados (43), e cobertura por indenização no
teto de membros (51). Limites declarados: Noise_XX vetado, o viés de aborto
seletivo do DKG Joint-Feldman, envelopes em Python puro de grau de
protótipo, `observed_at` como afirmação do próprio assinante. Pós-v1.0 por
natureza: operadores independentes, rede viva e quadro público, descoberta
de pares, defesas contra spam, fontes reais de preço, liquidez, um peg
real. Evidência ainda à frente: as suítes completas nesta cabeça, o ensaio
completo do fundo reexecutado, CI hospedada verde (nenhuma corrida
hospedada existe), o próprio conselho de fechamento (C8-8) com o bump de
versão. O roll do WP6 na Signet que vence em 2026-12-22 continua observação
datada, não portão.

### Contagens e corridas nesta integração, exatamente

Contagens por coleta na árvore mesclada: **1.265 protótipo / 538 oráculo /
113 raiz / 6 regtest-offline / 165 `#[test]` em Rust**; docs-sync 133
checagens. **Zero testes `expectedFailure` restantes** -- os sete
marcadores de defeito reproduzido aposentados, confirmados por grep e pela
corrida. Rodado aqui, direcionado: docs-sync 133/133; o adversarial final
inteiro, 11 OK; correções finais do fundo, rota 301 e keeper do quadro 33
OK; fundo na L1 36 OK; transporte antecipado 13 OK; costuras hard17 e
propriedades da CLI 14 OK; Rust em release `fund_fee` 10 passados, 154
filtrados; raiz 113 OK na árvore final (uma falha de
deriva do índice no meio da costura, o índice em português atualizado
neste mesmo commit). **Não rodado aqui, nomeado:** as suítes completas de 1.265 do
protótipo e 538 do oráculo e a suíte Rust inteira (uma frente paralela é
dona das corridas pesadas; esta costura não as duplicou), qualquer ensaio em
regtest na cabeça mesclada, qualquer CI hospedada, qualquer coisa na Signet.

Desenho, motor e simulações, NÃO um produto — adoção zero, sem liquidez viva,
estabilidade/peg real não provados, mainnet só com decisão expressa nova do
autor.

## Conselho de fechamento, 2026-12-18 (DECISIONS 53): C8 fechado, C7 condicionado

O conselho se reuniu sobre a evidência mesclada: corridas completas em
`d79223f` e no head final `8f54a14` (Rust release 165, protótipo 1.265
com o portão do binário WP5 ligado, oráculo 538, raiz 113, docs-sync
133, zero pulos, zero `expectedFailure`), a matriz de regtest 15 de 16
verde em `d79223f` e os cinco ensaios afetados pelo código ou
incompletos verdes em `8f54a14` (tabela inteira do fundo 24/24,
segurado 18/18, antecipado 11/11, antecipado de coorte 15/15, CET de
coorte 26/26 em release rotulado; os outros onze não tocam módulo
mudado, por análise de imports, e não são reivindicados de novo nesse
head).

Os critérios foram fixados antes de julgar, da régua como escrita
(DECISIONS 53, na íntegra lá): os textos das fatias governam e restos
são lista de evidência, não fatias novas; emulação conta e diz que é;
os limites pós-v1.0 da própria régua — incluindo o portador do fundo
no L1 — nunca são portões, e construir além de um limite não converte
sua profundidade inacabada em portão; defeito que falsifica afirmação
contada bloqueia, profundidade nomeada não; calendário e mundo externo
não são esperados nem fingidos (o precedente A8/WP6); provado
impossível não é resto; notas como entregues.

**Veredito: 37/37 = 100% do desenho/motor/simulações, condicionado à
CI hospedada verde, ao lado de 40,8% da visão completa, desenho
0.11.0. NÃO um produto — adoção zero, sem liquidez viva,
estabilidade/peg reais não provados, mainnet só com decisão expressa
nova do dono.** Os restos 1-4 do C7 e 1-8 do C8 são julgados um a um na
DECISIONS 53. **A condição, exata:** a primeira corrida hospedada de
push de `ci.yml` e `regtest.yml` no head publicado tem de ser verde;
vermelha, estourada no tempo ou não rodável reabre o C7
automaticamente em 36/37 (97,3%) no commit seguinte, fechando de novo
só com corrida hospedada verde. O ensaio do fundo só-por-dispatch e as
grades de propriedades não são portão (fundo rodado inteiro local,
24/24). Quem publicar tem de conferir essa corrida e registrá-la; até
lá nenhuma frase cita o 100% sem a condição. O roll WP6 em Signet de
2026-12-22 fica observação datada cuja falha reabre a A8.

Limites nomeados que ficam, com gatilhos, nenhum largado: lotes de
nonces DKG e proponente de reserva, linhas não amarradas no anúncio
antecipado (ambos vivacidade de um evento antecipado, vencimento
intacto; gatilho: operadores reais / próxima mudança comportamental de
formato); protocolo de montagem do fundo em pedaços, taxa v2 do roll
(rolagem e seguro mutuamente exclusivos no driver), driver da tranche
paramétrica, chaves de membro pela CLI do WP5, ligação livro/L1 (**os
dois motores não podem rodar num cofre só**); sucessor do autoroll
nomeado, não executado; binário só 2x; penhasco do livro e saque único
por ordem de chegada fora de época segurada, pausa do `draw()` manual,
escrow não pagável por detentor, capacidade com bond não composta,
sobretaxa M6 não calibrada; `tx.rs` com 14.258 linhas sem divisão;
resíduo de nomes do formato assinado exatamente como precificado
(uns 470 rótulos assinados, 47 rótulos brasileiros, 90 domínios de
explorador, 11 comentários, 27 citações datadas — plano v3 escrito, o
dono pode ordená-lo, a próxima mudança comportamental de formato tem
de carregá-lo); DECISIONS em português como índice travado por teste,
evidência datada em inglês, pela política de tradução adotada na seção
53. Pós-v1.0 por natureza, sem mudança: operadores independentes, rede
viva e quadro público, descoberta de pares, defesas contra spam,
Noise_XX auditado, viés de aborto seletivo do DKG, fontes reais de
preço, liquidez, peg real, auditoria independente.

Visão completa reavaliada na mesma tabela e imóvel: nenhuma entrega
parcial cumpriu seu critério do roadmap, 10,00 + 11,25 + 8,33 + 5,00 +
5,00 + 1,25 = 40,83, impresso 40,8%. Versão 0.11.0, não 1.0.0: a
corrida hospedada ainda está à frente do portão do C7, e 1.0.0 lê como
produto estável, que isto não é em porcentagem nenhuma.

## O primeiro push hospedado, 2026-12-18: inexequível, C7 reaberto em 36/37

O que aconteceu, exatamente. O head de fechamento `d2e5d85` foi
publicado na `main` e os três workflows voltaram em zero segundos como
problema de arquivo de workflow, sem jobs e sem check runs: `ci.yml`
corrida 50235374423, `regtest.yml` corrida 50235373192,
`properties.yml` corrida 50235371641. Nenhum teste rodou, então isso é
evidência sobre os arquivos de workflow e sobre nada mais -- nem falha
do código nem passe, e as corridas locais completas que a seção 53
julgou ficam intocadas.

Os defeitos, confirmados com `actionlint` 1.7.12 contra os arquivos
publicados (cinco achados, duas causas), ambos erros de disponibilidade
de contexto da linguagem de workflow hospedada:

1. **`runner` num `env` de job** (`ci.yml` duas vezes, `regtest.yml`,
   `properties.yml`): `TMPDIR: ${{ runner.temp }}/sfd-tmp`. O contexto
   runner não existe enquanto o job está sendo planejado, então o
   arquivo inteiro é rejeitado antes de qualquer coisa rodar.
2. **`matrix` num `if` de job** (`regtest.yml`): o ensaio do fundo,
   só por dispatch, era filtrado dentro da matriz, mas a condição do
   job é avaliada antes de a matriz ser aplicada, então `matrix`
   também não existe ali.

A correção não muda cobertura nem timeout: o `TMPDIR` espaçoso agora é
posto por um primeiro passo (`$RUNNER_TEMP` no `$GITHUB_ENV`), e o
ensaio do fundo é job próprio só por dispatch (`fund_l1`, 350 minutos,
aparecendo como pulado no push) ao lado da matriz de quinze ensaios no
push, 180 minutos cada, passos duplicados de propósito porque a
linguagem de workflow não tem âncoras YAML e um pulo em nível de passo
dentro da matriz reportaria job verde que não rodou nada.
`properties.yml` mantém as dezoito grades completas, só por dispatch,
350 minutos. O `actionlint` está limpo nos arquivos corrigidos; isso é
checagem de schema, não corrida verde, e não é reivindicado como tal.

**A decisão, pelas próprias palavras da seção 53, não por
conveniência:** se `ci.yml` ou `regtest.yml` no push voltasse vermelha,
estourada no tempo ou inexequível no head publicado, o C7 reabriria
automaticamente, a contagem voltaria a 36/37 (97,3%) no commit seguinte
e só fecharia de novo com corrida hospedada verde. Inexequível foi o
que aconteceu, nomeado de antemão, então este commit -- o commit
seguinte -- imprime **36/37 = 97,3%, C7 reaberto, ao lado de 40,8% da
visão completa, desenho 0.11.0, NÃO um produto**, em todo lugar onde os
documentos vivos carregam a contagem. Manter "100% condicionado"
argumentando que a tentativa não contou seria exatamente o
re-etiquetamento que estes portões existem para recusar. O C8 fica
fechado; nenhuma fatia além do C7 se move; a rolagem Signet do WP6 em
2026-12-22 fica observação datada cuja falha reabre o A8. Quem ler a
corrida corrigida de push a registra aqui, job a job, com contagens e
pulos dos logs; verde fecha o C7 de novo naquele commit, e qualquer
outra coisa deixa 36/37 de pé com o motivo nomeado.

## O push hospedado corrigido, 2026-12-18: verde, C7 fechado de novo em 37/37

Head `17d4fe4` (o commit de reabertura acima), push na `main`. Os dois
workflows que portam verdes; contagens e pulos abaixo vêm dos logs das
corridas, não das cores dos jobs. `properties.yml` é só por dispatch e
não foi disparado: não porta (seção 53), o arquivo passa a mesma
checagem de schema, e nenhuma corrida hospedada de grades de
propriedade é reivindicada.

**`ci.yml`, corrida 50235736960, sucesso, 4/4 jobs, zero pulos:**
Superfície (`simulate.py` OK; auditoria de moedas 167 checagens, 0
falhas; raiz 113 testes OK; regtest-offline 6 OK; docs-sync 133, 0
falhas) em 9 s; Rust (`cargo test --release --locked`: 164 + 1
passados, 0 falhas, 0 ignorados) em 2 min 20 s; Protótipo, portão WP5
ligado, 1.265 testes em 198,2 s, OK sem linha de pulo, 4 min 02 s;
Oráculo, 538 testes em 234,4 s, OK sem linha de pulo, 4 min.

**`regtest.yml`, corrida 50235737057, sucesso, 15/15 ensaios do push,
job do fundo pulado visivelmente como só-dispatch** (tabela inteira
rodada localmente, 24/24, seção 53; pulo nunca é passe e não conta como
um): WP5 49 checagens, CETs de cauda 19/19, CET limiar 21, CET de
coorte 26 em 474 s (o job lento, 8 min 45 s de parede, grades debug e
tudo), rolagem do driver 33, keeper 34, SATBRL 23, mercado de taxas
todos os vereditos de pé, sonda TRUC/P2A todos os vereditos batem,
caudas de coorte 47/47 em 142 s, caudas limiar 49/49, liquidação
antecipada 11/11, coorte antecipada 15/15, grade v2 12/12,
financiamento segurado 18/18. Todo o resto terminou dentro de uns
noventa segundos, setup incluído -- os timeouts (180/300/350 minutos)
se mostraram tetos com uma ordem de grandeza de folga num runner
hospedado limpo, fato medido agora, datado, e nenhum motivo para cortar
cobertura.

**Decisão:** a seção 53 disse que o C7 só fecharia de novo com corrida
hospedada verde. Esta é essa corrida, para o head exato que ela baixou,
então **o C7 está fechado de novo: 37/37 = 100% do
desenho/motor/simulações na régua fechada, ao lado de 40,8% da visão
completa das Fases 0-5, desenho 0.11.0, NÃO um produto** -- adoção
zero, sem liquidez viva, estabilidade/peg reais não provados, mainnet
só com decisão expressa nova do dono. A condição foi cumprida, não
dispensada, e a reabertura acima fica no registro: portão que esquece
quieto que reabriu não vale nada. CI verde prova que o código de
laboratório faz o que os testes dizem numa máquina limpa; não prova
nada sobre operadores, liquidez, peg ou mainnet, e moveu a visão
completa em exatamente nada. A rolagem Signet do WP6 em 2026-12-22 fica
observação datada cuja falha reabre o A8; corrida vermelha futura é
defeito a corrigir e registrar, e se falsificar afirmação contada a
fatia falsificada reabre. A versão fica 0.11.0 neste commit: levar o
desenho a 1.0.0 ficou, pela seção 53, decisão posterior, nem devida nem
tomada aqui.

## Adendo, 2026-12-18: os dispatches hospedados, 0.11.1, 37/37 continua

Registro completo em `docs/ci-and-verification.md`, seção 3; esta é a
nota dos portões. Head `c642cb9`, por ordem do dono: `regtest.yml`,
corrida 50314490280, verde, 15/15 da matriz mais o fundo **24/24
hospedado** (tabela inteira de 3.071 baldes por 3 membros, 23,6 s de
assinatura + 40,7 s de verificação, 96 s de parede do job; o CET de
coorte foi o lento, 15 min 28 s) -- o fundo está medido agora, nunca
mais "pulado, não contado" como medição, e o job dele roda no push.
`properties.yml`, corrida 50314480850: 14/18 grades completas verdes,
todas em segundos (a mais lenta, autoroll, 23,8 s; cap_ladder,
1.613.004 checagens em 14,3 s), 4 vermelhas. Três eram scripts velhos,
anteriores a decisões contra as quais ninguém os tinha rodado de novo
(lifecycle pré-40, CLI pré-53, policy pré-piso P3), corrigidos em
29.650 / 1.330 / 14.376 checagens, 0 falhas. Uma era defeito real menor
de código: o `complete()` do WP5 vazava um `KeyError 'user_pubkey'`
num registro parcial que as caudas tornaram alcançável; recusa tipada
pelo nome antes de qualquer burn, regressão unitária (protótipo com
1.266 por coleta), grade 5.288 / 237 / 0. Julgamento: não falsificou
nenhuma afirmação contada da v1.0 -- nenhuma fatia contava essa
recusa, as grades estavam expressamente fora da condição da seção 53
e não reivindicadas, o comportamento contado das caudas estava certo
-- então nenhuma fatia reabre e **37/37 = 100% do laboratório, ao lado
de 40,8% da visão completa, NÃO um produto** continua, com o defeito
nomeado em vez de escondido. O mecanismo também foi corrigido:
`properties.yml` roda em push na main além de sob demanda, porque
grade só-dispatch não acompanha decisão se ninguém a despacha; as
quatro grades corrigidas estão verdes localmente e a reexecução
hospedada delas é a próxima corrida de push, não reivindicada até ela
acontecer. Versão 0.11.1, e a questão de versão que a seção 53 deixou
aberta foi **decidida em 2026-12-18: manter 0.11.x**, 1.0.0 reservado
para operadores independentes, WP6 observado e liquidez real. A
rolagem Signet do WP6 em 2026-12-22 continua observação datada cuja
falha reabre o A8.
