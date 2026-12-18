# Manual do SFD — Satoshi Forex DEX

[American English](MANUAL.md) · [README](README.pt-BR.md) ·
[Régua da v1.0](V1_RULER.pt-BR.md) · [Runbook do operador](prototype/runbook.pt-BR.md)

Este manual é para quem não construiu o SFD e quer rodar, conferir e
entender o que existe nesta árvore — e, tão importante quanto, o que
não existe. É um guia de um laboratório. Não há produto para instalar,
token para comprar, conta para abrir, nem dinheiro real em lugar
nenhum.

**Este manual foi executado do zero.** A aceitação do zero —
partindo de um clone limpo e seguindo só este manual — é a fatia
**C6** de [V1_RULER.pt-BR.md](V1_RULER.pt-BR.md), executada em
2026-12-17 contra o commit `4b92ccc` e registrada, defeitos
incluídos, em [ACCEPTANCE_C6.pt-BR.md](ACCEPTANCE_C6.pt-BR.md).
Ela achou defeitos reais (a suíte documentada não construía o
binário WP5 que ela mesma exigia; o ledger de ensaio não tinha
exemplo executável), corrigidos nesta edição e travados pelo
docs-sync. A trilha D (Signet) não foi repetida: precisa de moedas
de faucet e tempo de calendário, e o relatório diz isso com
clareza. Se um passo ainda falhar para você, reporte (seção 11)
em vez de presumir que o erro foi seu.

## 1. O que o SFD é, e o que ele não é

O SFD, Satoshi Forex DEX, é um desenho para exposição a moedas
fiduciárias com lastro em bitcoin, sem um emissor guardando o seu
dinheiro. A visão — toda moeda fiduciária lastreada em bitcoin, todo
par negociável a qualquer hora, cada detentor o seu próprio banco —
está em [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md) e em
[WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md). A visão não é a entrega.

O que existe nesta árvore, com precisão:

- **Um desenho de cofre bilateral Tier-1, não-fungível, para USD, EUR
  e BRL** (DECISIONS.md, seção 23). Para um valor de face `M` ao preço
  de BTC `P0`, um usuário e um provedor de hedge (HP) travam, cada um,
  `M / P0` BTC num DLC (discreet log contract) Taproot 2-de-2. Antes
  do financiamento, as duas partes pré-assinam **303 transações de
  execução do contrato (CETs)**: uma grade de 301 passos cobrindo
  preços de BTC de 0,5x a 2,0x de `P0`, dois resultados de cauda fora
  dela (passo 301 abaixo do piso, passo 302 acima do teto; seção 6.4),
  mais um reembolso com timelock para o silêncio do oráculo. Um
  atestado do oráculo para um resultado torna completável exatamente a
  CET correspondente. Dentro da grade, a liquidação paga ao usuário
  `M` em BTC ao preço atestado, antes de taxas e até o arredondamento
  da grade e do satoshi; o HP fica com o resto, que é uma exposição
  comprada em BTC de 2x. Na classe 1,5x o HP trava o dobro do lado do
  usuário e a grade alcança [P0/3, 2,0x]. Uma segunda forma, a coorte,
  atesta um balde público de preço por moeda e dia em vez de nomear um
  cofre (seção 6.5).
- **Nenhum token transferível é emitido contra esses cofres.** Um
  detentor secundário não teria a chave do cofre e não poderia
  coassinar os rolls semanais nem uma saída L1, então a v1.0
  deliberadamente não finge o contrário. SATX fungível Tier-2, rolls
  omnibus e BULL2 negociável são limites honestos pós-v1.0 (seção 10),
  não funcionalidades que você possa ligar.
- **Um protótipo funcionando em redes de teste.** Cofres de USD e EUR
  foram financiados e liquidados na Signet sob uma rodada de oráculo,
  com as duas CETs confirmadas no bloco 335268, em 2026-12-15. O
  conjunto de transações, o reembolso e as formas de roll passam num
  ensaio de consenso local em regtest. Cotas de oráculo de limiar já
  completaram CETs em regtest, com um único processo segurando os
  operadores — independência não está provada. A rodada na Signet é
  anterior às CETs de cauda: as duas caudas por cofre estão
  confirmadas em regtest no caminho de oráculo único (19/19), nos dois
  níveis de limiar (49/49) e como caudas de coorte de tabelas completas
  de 5.501 baldes (47/47) — um processo segurou os operadores, mocktime,
  baldes escolhidos (seções 6.4–6.5, 9).
- **Um motor e um mercado emulados.** A contabilidade de
  emissão/resgate/roll, o AMM atrelado ao oráculo, o roteador, o
  seguro, a escada de tetos e os forwards bilaterais rodam como
  números de livro-razão num único processo. Eles testam contabilidade
  e incentivos sob premissas declaradas. Não são uma DEX onde alguém
  possa negociar.

O que o SFD **não** é:

- **Não é um produto.** Desenho, motor e simulações numa régua fechada
  — adoção zero, sem liquidez viva, e estabilidade/peg reais não
  provados.
- **Nunca mainnet, nunca dinheiro real, nunca um token.** Não existe
  token SATX. Nada aqui está implantado em mainnet, auditado de forma
  independente, ou é promessa de que números simulados se sustentem em
  produção. Mainnet ou dinheiro real exigiriam uma nova decisão
  expressa do autor e os portões do roadmap. **Nunca envie fundos a
  qualquer endereço que diga ser SATX.**
- **Não é trustless, nem "você sempre recebe a face de volta".** Um
  preço fiduciário é dado externo, então o oráculo é minimizado em
  confiança, nunca eliminado. Abaixo de 0,5x de `P0` não há BTC
  suficiente no cofre para pagar a face: o rombo é real, o fundo de
  seguro do modelo é finito, e além dele o desenho declara um haircut
  pro-rata. Quem paga é o lastro, não uma promessa.
- **Não é consultoria financeira, jurídica ou tributária**, nem um
  jeito de remover obrigações tributárias ou de declaração onde você
  mora.

O projeto é publicado por ScorpionCodeBr sob a licença MIT
([LICENSE](LICENSE)) para que alguém capaz possa conferi-lo,
contestá-lo ou construir sobre ele.

## 2. Estado em duas réguas

Os dois números são sempre reportados juntos, para que fechar o
escopo da v1.0 nunca pareça um salto de progresso. Como registrado em
[V1_RULER.pt-BR.md](V1_RULER.pt-BR.md) em 2026-12-17:

| Régua | Progresso | Denominador |
|---|---|---|
| **v1.0** | **36/37 fatias fechadas = 97,3%, C7 reaberto** (DECISIONS 53 aplicada: a primeira corrida hospedada de push foi inexequível -- defeito de arquivo de workflow, zero jobs, 2026-12-18 -- então o C7 reabriu automaticamente; só fecha de novo com corrida hospedada de push verde, `GATES_C7_C8.pt-BR.md`) | Desenho Tier-1 bilateral, não-fungível, para USD/EUR/BRL — desenho, motor e simulações alcançáveis offline, em regtest/Signet e em emulação rotulada. Só fatia fechada conta; parcial conta zero. |
| **Visão completa, Fases 0–5** | **40,8%** | Tudo o que o [ROADMAP.md](ROADMAP.md) promete, incluindo auditorias, mainnet guardada, anos de operação limpa e a cauda longa. Pesos e aritmética estão no [README.pt-BR.md](README.pt-BR.md); entrega parcial conta 0,5. |

Não infle nenhum dos dois números, e não cite um sem o outro. O
arquivo da régua, não este manual, é a autoridade se um dia os dois
discordarem; este manual copia a contagem, não a reconta.

O conselho de fechamento se reuniu em 2026-12-18 (DECISIONS 53). A
passagem C8 tinha achado um defeito crítico reproduzido — não existia
liquidação fora da banda no L1 — e as caudas exigidas foram
construídas, os altos do adversarial final corrigidos, os clientes
ocultos avaliados e as suítes completas rodadas inteiras; o C8 fecha, e
o C7 fecha **condicionado à primeira corrida hospedada de push de
`ci.yml`/`regtest.yml` ser verde** (vermelha ou estourada no tempo
reabre em 36/37 automaticamente). Não cite o 100% sem a condição, nem
largue os limites nomeados em
[GATES_C7_C8.pt-BR.md](GATES_C7_C8.pt-BR.md). A A15 (baldes de
coorte, emulação), a fatia C4 deste manual e a aceitação do zero C6
fecharam em 2026-12-17. O roll WP6 na Signet que vence em **2026-12-22** é
uma **observação datada, não um resultado**: ninguém pode reivindicá-lo
antes da hora, e se ele falhar a régua diz qual fatia reabre.

## 3. Pré-requisitos, por trilha

Escolha a trilha mais leve que responda à sua pergunta. Você não
precisa de um nó de Bitcoin para conferir a matemática, nem de moedas
de teste para rodar as suítes. Os comandos deste manual presumem um
shell no estilo POSIX; o ambiente de referência registrado em
`prototype/WP1_ENVIRONMENT.md` é Linux. Nenhuma outra plataforma é
declarada como testada aqui.

| Trilha | Você consegue | Você precisa de |
|---|---|---|
| **A — só Python** | Aritmética do whitepaper, docs-sync, testes da raiz, a maior parte da leitura da emulação | `python3`, só a biblioteca padrão. Nenhuma instalação de pacote, nenhuma chamada de rede em `simulate.py`. Ambiente de referência: Python **3.12.3**. |
| **B — Python + Rust** | A suíte completa da seção 6 do runbook, incluindo o portão do binário WP5 | Trilha A mais `cargo` / `rustc` (o ambiente de referência registra 1.100.1). A crate é Rust edição 2021; as dependências estão fixadas em `prototype/Cargo.lock` (veja `prototype/sfd-vault/Cargo.toml`). **A primeira build do cargo precisa dessas crates já no seu cache local ou de rede para buscá-las**; o `--offline` depois prova que nenhuma outra rede é usada. |
| **C — + nó regtest** | Ensaios de consenso locais com moedas grátis | Trilha B mais `bitcoind` e `bitcoin-cli` no `PATH`. Ambiente de referência: **v32.1.0**. Só regtest; uma cadeia local descartável. |
| **D — operador Signet** | Repetir a corrida registrada da Fase 1 | Trilha C mais carteiras Signet, moedas de teste de faucet, uma chave de oráculo mantida **fora do repositório** (modo 0600), APIs públicas corroboradas para a visão da cadeia, e tempo de calendário — rolls vencem em datas, não sob demanda. É um procedimento de operador, não uma primeira tarde. Veja [prototype/runbook.pt-BR.md](prototype/runbook.pt-BR.md). |

Pontos exatos que mordem as pessoas:

- **O Python é só biblioteca padrão.** Se um passo parecer pedir a
  instalação de um pacote Python, pare e releia; isso não é esta
  árvore.
- **`bitcoind`/`bitcoin-cli` e `cargo`/`rustc` são só para as trilhas
  de regtest e de Rust.** A trilha A não precisa de nenhum deles.
- **Dê à suíte completa um `TMPDIR` espaçoso, fora de um tmpfs
  pequeno.** Os 24 testes WP5 de ida e volta de setup/complete são
  lentos — uma grade inteira de CETs por setup — e em 2026-12-17 um
  `/tmp` em tmpfs de 512 MB encheu e os derrubou com um
  `No space left on device` real. Isso é um limite do ambiente, não um
  passe nem um veredito sobre o código. Aponte o `TMPDIR` para um disco
  de verdade antes da suíte completa (seção 4).
- **Skip nunca é passe.** Numa árvore nova, os testes WP5 pulavam em
  silêncio quando o binário Rust faltava, e um binário velho de uma
  build anterior era aceito só por existir. Agora binário ausente ou
  velho pula com o motivo nomeado, e `SFD_REQUIRE_WP5_BIN=1` — como
  escrito na seção 4 — transforma qualquer um dos dois em falha alta.
  Mantenha essa variável definida.
- **Nenhum segredo na árvore, nunca.** Chaves de oráculo, segredos de
  nonce, arquivos de carteira e registros vivem fora do repositório.
  Se você estiver prestes a colar material privado numa issue, num log
  ou num commit, pare.

## 4. Do zero, trilha por trilha

### 4.1 Clonar

Clone o repositório de onde você o encontrou e fique na raiz do
repositório, salvo quando um passo disser o contrário. A raiz é o
diretório que contém `README.md`, `simulate.py` e `prototype/`.

```bash
git clone https://github.com/ScorpionCodeBr/satoshi-forex-dex.git sfd
cd sfd
```

Regra do diretório de trabalho, aprendida de um defeito real numa
edição anterior do runbook que misturava raízes em silêncio: caminhos
`scripts/...` e toda a descoberta de testes Python rodam **da raiz do
repositório**; `cli.py`, `wp5.py` e `preflight.py` rodam **de
`prototype/`**. A linha do cargo abaixo é um subshell exatamente por
isso — vários testes do oráculo importam `prototype.*`, então descobrir
testes de dentro de `prototype/` não é a invocação documentada.

### 4.2 Trilha A — a conferência de um minuto

Medido cerca de 40 segundos no total na máquina de referência
(2026-12-18: `simulate.py` uns 3 s, docs-sync uns 13 s, testes da
raiz uns 23 s); dependente da máquina, sem garantia. Sem rede, sem
nó, sem Rust:

```bash
python3 simulate.py --short
python3 scripts/check_docs_sync.py
python3 -m unittest discover -s tests
```

O que você deve ver, e o que isso significa:

1. `simulate.py --short` roda todas as seções e asserções e imprime
   cerca de uma dúzia de linhas: a faixa de laboratório, o exemplo
   do cofre, a contagem de seções e a última linha, que é a âncora —
   `OK: arithmetic checks passed (emulation only; no peg,
   liquidity, solvency or payment proved).` Saída 0 mais essa linha
   é uma corrida correta. Sem `--short`, a mesma corrida imprime as
   tabelas completas (30 seções, umas 680 linhas) e termina com a
   mesma linha `OK:`. Taxas ilustrativas, sem rede, sem fundos, sem
   provar peg, liquidez nem solvência.
2. `scripts/check_docs_sync.py` rederiva contagens e parâmetros
   declarados a partir da árvore (roda a auditoria da matemática das
   moedas, conta testes Python por descoberta e testes Rust a partir
   do fonte) e falha se os documentos declararem outra coisa. Contagem
   de descoberta não é passe; ela prova que os documentos e a árvore
   concordam, nada mais.
3. A suíte `tests/` da raiz rederiva os números da simulação de forma
   independente, a partir dos literais publicados, sem importar a
   simulação. É a conferência não-circular: se o paper e o script
   compartilhassem um erro, é aqui que ele deveria aparecer.

Se qualquer um dos três sair com código diferente de zero num clone
limpo, você encontrou algo real. Anote o comando exato, o código de
saída e a saída, e reporte (seção 11).

### 4.3 Trilha B — a suíte completa, na ordem

É a seção 6 de `prototype/runbook.pt-BR.md`, rodada da raiz do repositório,
nessa ordem. A ordem importa, e a linha explícita de build não é
opcional: a aceitação do zero (C6) provou que `cargo test
--offline` sozinho **não** deixa `target/debug/wp5_setup` numa
árvore limpa, e a suíte falhou no próprio portão do binário.

```bash
export TMPDIR="$HOME/sfd-tmp"
mkdir -p "$TMPDIR"
python3 simulate.py
python3 scripts/audit_currency_math.py
(cd prototype && cargo test --offline)
(cd prototype && cargo build --offline --bin wp5_setup)
SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests
python3 -m unittest discover -s prototype/oracle/tests
python3 -m unittest discover -s tests
python3 scripts/check_docs_sync.py
```

Notas antes de rodar:

- A primeira build do cargo pode precisar de rede ou de um cache local
  já aquecido para as crates de `prototype/Cargo.lock` (seção 3). Se o
  `--offline` falhar num cache frio, o problema é o cache, não o
  código: busque as crates fixadas uma vez e rode offline de novo.
- Reserve tempo real. Medido na C6 no ambiente de referência
  (máquina compartilhada, build Rust limpa): testes cargo 665 s,
  suíte do protótipo 431 s mais 263 s das idas e voltas WP5, suíte
  do oráculo 717 s. A trilha A levou menos de um minuto (uns 40 s medidos em 2026-12-18). Espere que a suíte do protótipo demore. Os 24 testes WP5 de ida e
  volta constroem, cada um, uma grade inteira de CETs. Lento é normal;
  `No space left on device` significa que o seu `TMPDIR` continua
  pequeno demais.
- Leia os skips, não só a palavra final. Com
  `SFD_REQUIRE_WP5_BIN=1`, binário WP5 ausente ou velho falha alto em
  vez de pular. Qualquer outro skip deve nomear o motivo; skip nunca é
  passe, e uma suíte que você não rodou de verdade, com o código de
  saída dela, não é evidência.
- As contagens de testes deliberadamente não são copiadas para este
  manual como metas. Contagens se movem conforme fatias fecham;
  `check_docs_sync.py` é o mecanismo que mantém as contagens declaradas
  honestas, e o runbook registra as contagens da edição dele, com data.

### 4.4 Trilha C — ensaio em regtest (rotulado)

Com `bitcoind`/`bitcoin-cli` no `PATH` e o exemplo Rust construído, da
raiz do repositório:

```bash
python3 prototype/regtest/rehearse_wp5.py
```

O script ensaia as pernas exatas on-chain num nó regtest descartável,
onde as moedas são grátis, e diz o que está faltando em vez de passar
em silêncio. Código de saída 0 só se toda conferência que ele imprime
passar — a contagem impressa é a autoridade, não um número copiado
para um documento. As pernas incluem: um segredo de atestado do passo
errado rejeitado pelo consenso antes de a CET correta confirmar; o
reembolso com timelock não-final antes do locktime e confirmando
depois dele, sem nenhum atestado do oráculo; o roll manual nas duas
formas (seção 6); a janela de prioridade entre camadas; e a liquidação
no piso. Veja [prototype/regtest/README.md](prototype/regtest/README.md).

Rotule corretamente ao falar disso: **consenso local**. Regras de
consenso reais, testemunhas reais, uma cadeia que só você está rodando,
moedas grátis, um relógio que você pode mover. Isso prova as formas das
transações; não prova nada sobre taxas vivas, pares, liquidez ou peg.

Ensaios irmãos vivem ao lado, cada um com o seu documento e os seus
limites — leia o documento antes de rodar o script:
`prototype/regtest/SATBRL.md` (cofre de BRL liquidado e rolado em
regtest com oráculo de teste e fixings sintéticos) e
`prototype/regtest/KEEPER.md` (keeper de auto-roll em regtest, incluindo
recusa de coassinatura). Os ensaios de CET de limiar e de mercado de
taxas estão no mesmo diretório. Nenhum deles é um feed vivo, um mercado
vivo ou um peg.

### 4.5 Livro-razão em dry-run — o replay executável, aqui

O livro-razão de emissão / liquidação / roll funciona hoje e não
transmite nada. Ele vive em `prototype/cli.py` e roda **de
`prototype/`**. Este replay é executável como está escrito
(executado em 2026-12-18, saída 0); a forma de operador, com
espaços reservados, é a seção 4 de
[prototype/runbook.pt-BR.md](prototype/runbook.pt-BR.md), e este
bloco é a seção 4.1 dela com os ids dos cofres capturados em vez de
copiados à mão.

O que os números são: a emissão padrão é **10.000 centavos = 100
unidades** por cofre; `--now 1797313668` é 2026-12-15 05:47:48 UTC
e `1797334553` é 11:35:53 UTC do mesmo dia — os instantes das duas
rodadas assinadas já na árvore, para uma rodada registrada não ser
recusada como velha (replay rotulado, nunca preço vivo). `U`/`H`
são chaves públicas só de teste (o gerador da curva e o dobro dele;
nunca use para nada real).

```bash
cd prototype
K=40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
U=0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798
H=02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5
A1=oracle/runs/attestation-2026-12-15T054748Z.json
A2=oracle/runs/attestation-2026-12-15T113553Z.json
L=ledger/replay.jsonl
id_of() { python3 -c 'import json,sys; print(json.load(sys.stdin)["vault_id"])'; }
python3 cli.py --ledger $L pin-oracle --oracle-pubkey $K
EUR=$(python3 cli.py --ledger $L mint --currency EUR --p0-cents 4156483 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668 | id_of)
USD=$(python3 cli.py --ledger $L mint --currency USD --p0-cents 4460987 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668 | id_of)
python3 cli.py --ledger $L status
python3 cli.py --ledger $L settle --vault-id $EUR --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger $L settle --vault-id $USD --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger $L cross-check
```

Esperado, resumido: emissão EUR 240.588 sats por lado, USD 224.165
(visível no `status`); as duas liquidações no passo CET 103; o
`cross-check` termina com `"deviation_bps": 0,
"within_tolerance": true`. O livro cai em `prototype/ledger/`, que
o `.gitignore` cobre — nunca comite livro nem material de chave.
Um `status` num livro que não existe recusa com saída diferente de
zero (caminho digitado errado não é livro vazio). Um roll desses
cofres é corretamente recusado como não devido; a aritmética de
roll é provada pelas suítes e pelo ensaio em regtest, não por este
replay.

As regras por trás: emissão, liquidação e roll atestados recusam
sem chave de oráculo fixada e recusam qualquer outro assinante; o
preço de emissão precisa ser exatamente o atestado, e um preço de
fixture afirmado pelo operador exige flag explícita e fica rotulado
assim para sempre; o roll imprime o top-up do HP antes de qualquer
coisa ser registrada. Essa camada não constrói transação, não
assina nada, não transmite nada — `--broadcast` é recusado
explicitamente (seção 8).

### 4.6 Trilha D — Signet, para operadores

Repetir a corrida da Fase 1 na Signet é um procedimento de operador com
tempo de calendário de verdade dentro, e a casa dele são as seções 0–5
de [prototype/runbook.pt-BR.md](prototype/runbook.pt-BR.md), com a rodada do
oráculo em `prototype/oracle/RUNBOOK.md`. Não improvise a partir deste
manual. Só em linhas gerais: preflight (ferramentas, portão de
financiamento sobre sats confirmados via APIs públicas corroboradas,
replay do livro-razão, presença da chave do oráculo sem ler o segredo);
ambiente e carteiras; financiamento por faucet; uma rodada de oráculo e
um anúncio assinado por cofre, com nonce novo por cofre; financiamento
só depois de toda a grade de CETs pré-assinada e do reembolso assinado
em mãos; liquidação revelando o segredo de atestado só do passo
atestado; e confirmação por leituras da cadeia amarradas e corroboradas
— nunca no olho, num explorador.

O que já rodou, para você conferir a sua repetição contra um registro:
o financiamento e a liquidação do WP5 rodaram em **2026-12-15**, com as
duas CETs confirmadas no bloco **335268** da Signet, sob **um** oráculo.
O roll WP6 devido em **2026-12-22** é uma observação datada, não um
resultado. Só Signet, só moedas de teste, e faucet seca é reportada como
bloqueio — nunca contornada com fundos de mainnet ou moedas de outra
pessoa.

## 5. O fluxo, num único diagrama

Leia os rótulos como parte do diagrama. `PROVADO` diz onde; `EMULAÇÃO`
significa um processo e números de livro-razão; `LIMITE` significa não
construído, por melhor que o texto do desenho soe.

```text
  APIs publicas / venues              usuario (chave propria)   provedor de hedge (chave propria)
        |                                   \                    /
        v                                    \                  /
  +-------------------+                       v                v
  | rodada do oraculo |              +----------------------------------+
  | TWAP, regras de   |              | termos acordados: face M, preco  |
  | outlier e de halt |              | P0, grade [0.5x, 2.0x], vencim.  |
  | PROVADO: 1 oraculo|              +----------------------------------+
  | na Signet; cotas  |                               |
  | de limiar EMULACAO|                               v
  | / regtest,        |              +----------------------------------+
  | 1 processo        |              | anuncio: um anuncio assinado do  |
  +-------------------+              | oraculo POR COFRE, nonce novo,   |
        |                            | nunca reusado                    |
        +--------------------------> +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | pre-assinatura: 303 CETs (grade  |
                                     | + caudas 301/302) + reembolso,   |
                                     | em maos ANTES do financiamento   |
                                     | PROVADO: regtest; Signet pre-    |
                                     | cauda; coorte 5.501 EMULACAO     |
                                     +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | financiamento: cada lado trava   |
                                     | M/P0 BTC num DLC Taproot 2-de-2  |
                                     | PROVADO: regtest + Signet USD/EUR|
                                     +----------------------------------+
                                                     |
                        atestado: passo, cauda       |     oraculo em silencio
                        301/302, ou balde            |     (so reembolso)
                                   |                 |              |
                                   v                 v              v
                                     +----------------------------------+
                                     | a CET liquida em BTC (cauda =     |
                                     | divisao com teto, nao peg), ou o |
                                     | reembolso devolve cada lado      |
                                     | PROVADO: caudas regtest 1 oraculo|
                                     | caudas de coorte regtest 47/47  |
                                     +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | roll: 7 dias, ou antes a +-30%   |
                                     | (limiar/coorte: so cooperativo;   |
                                     | roll de cauda recusado),         |
                                     | para um cofre sucessor; top-up ou|
                                     | saque do HP, sats exatos         |
                                     | formas PROVADAS em regtest;      |
                                     | rolls driver+keeper regtest;    |
                                     | Signet 2026-12-22 = observacao   |
                                     +----------------------------------+
                                                     |
              so contabilidade, nenhuma moeda se move|
                                   +-----------------+
                                   v
  +------------------------------------------------------------------+
  | motor + seguro + auto-roll + AMM atrelado ao oraculo + roteador +|
  | forwards: EMULACAO, um processo, cenarios declarados             |
  +------------------------------------------------------------------+
                                   |
                                   v
  +------------------------------------------------------------------+
  | SATX fungivel / omnibus / emissao-resgate em rollup / liquidez   |
  | viva / mainnet: LIMITE POS-v1.0, nao construido                  |
  +------------------------------------------------------------------+
```

Duas propriedades de segurança para notar. Primeiro, ninguém financia
nada antes de as transações de saída existirem: a grade de CETs e o
reembolso são assinados primeiro, então uma contraparte que some depois
do financiamento não consegue prender as moedas. Segundo, um halt é um
desfecho de verdade, não um erro para contornar com novas tentativas: se
a rodada do oráculo diverge, nenhuma assinatura é emitida e nada pode
liquidar sobre aquela rodada.

## 6. Um exemplo com números reais, e quem paga cada taxa

Estes são os números do próprio ensaio em regtest
([prototype/regtest/README.md](prototype/regtest/README.md)), não uma
ilustração inventada para este manual. Um cofre SATEUR é financiado com
**240.000 sats: 120.000 do usuário, 120.000 do HP**. A taxa de CET e a
taxa de roll acordadas no ensaio são **200 sats cada**. São taxas
acordadas de ensaio, não cotações vivas de mercado de taxas, e este
exemplo não contém taxa de emissão, taxa de funding/estabilidade, spread
nem taxa de protocolo — a contabilidade mais ampla de quem paga está na
emulação do motor e nos documentos dela, e não deve ser lida dentro
destas linhas.

### 6.1 O BTC cai 30% — passo 40, depois um roll com top-up

| Linha | Sats | Quem paga / recebe |
|---|---:|---|
| Cofre financiado | 240.000 | 120.000 usuário + 120.000 HP |
| Parte do usuário no passo 40 (−30%) | 171.429 | Ao usuário, por inteiro |
| Parte do HP antes da taxa | 68.571 | O resto do cofre |
| Taxa de mineração da CET | −200 | **Tirada da parte do HP**, não da do usuário |
| Pagamento ao HP, líquido | **68.371** | Ao HP |
| Cofre reaberto | 342.856 | 2 x 171.428 ao novo preço |
| Top-up bruto necessário | 102.857 | O HP precisa acrescentar lastro: o cofre cresceu em sats porque o BTC caiu |
| Taxa de mineração do roll | 200 | Financiada dentro do desembolso do HP |
| Excesso de arredondamento do usuário | −1 | Parte do usuário 171.429 contra novo lastro 171.428; o 1 sat compensa o desembolso em vez de sumir em silêncio |
| **Desembolso total do HP** | **103.256** | = 102.857 + 200 de taxa da CET + 200 de taxa do roll − 1 sat de arredondamento |

Leitura: a −30% o usuário é recomposto em termos de euro, antes das
taxas que este exemplo exclui, e o HP — que ficou com o lado comprado
2x — perdeu sats e precisa trazer mais 103.256 para manter a mesma face
viva no cofre sucessor. Esse top-up, exatamente no momento em que o BTC
caiu, é o coração econômico do desenho e a pergunta mais difícil dele.
O ensaio prova a aritmética e a transação; não prova que um HP aparece
com o dinheiro numa queda real.

### 6.2 O BTC sobe 30% — passo 160, depois um roll com saque

| Linha | Sats | Quem paga / recebe |
|---|---:|---|
| Cofre financiado | 240.000 | 120.000 usuário + 120.000 HP |
| Parte do usuário no passo 160 (+30%) | 92.308 | Ao usuário, por inteiro |
| Pagamento ao HP, líquido da taxa de CET de 200 sats | 147.492 | Ao HP; taxa da CET de novo da parte do HP |
| Cofre reaberto | 184.614 | 2 x 92.307; os dois pagamentos sozinhos o financiam |
| Excesso bruto do HP | 55.385 | Mais do que o cofre sucessor precisa |
| **Saída de saque do HP** | **54.986** | = 55.385 + 1 sat de excesso de arredondamento do usuário − 200 de taxa da CET − 200 de taxa do roll, paga ao endereço de pagamento do HP |

Leitura: a imagem no espelho. O usuário continua com o valor de face,
agora em menos sats; o lado comprado 2x do HP ganhou, e o excesso sai
como uma saída de saque exata em vez de ficar preso num cofre grande
demais. O ensaio roda o verificador de roll sem segredos antes de emitir
a transação.

### 6.3 As linhas que ninguém deve pular

- **Reembolso:** sem nenhum atestado do oráculo, o reembolso coassinado
  com timelock é não-final antes do locktime e confirma depois dele,
  devolvendo **119.900 sats a cada lado** do cofre de 240.000 sats —
  cada lado arca com a sua parte de 100 sats dessa taxa. O silêncio do
  oráculo custa tempo e taxas, não o lastro.
- **O piso:** a 0,5x a parte do HP é zero e o usuário leva o cofre
  inteiro menos a taxa acordada. Abaixo de 0,5x não há BTC suficiente
  no cofre para pagar a face; desde 2026-12-17 uma CET de cauda (passo
  301, seção 6.4) paga ao usuário esse cofre inteiro em vez de deixar o
  reembolso como única saída — ainda menos que a face, antes de qualquer
  fundo de seguro, e o fundo é finito e só existe na L1 dentro de uma época
  de coorte segurada fechada (DECISIONS 43). A cobertura base ali é
  **só no vencimento: sair antes a perde**, salvo se a época comprou a
  tranche antecipada paramétrica opcional (DECISIONS 51). Nunca cite a
  seção 6.1 sem esta linha.

### 6.4 As caudas: passos 301 e 302, e o penhasco que elas fecharam

Esta seção existe por causa de um defeito crítico, e o histórico fica
para a correção continuar auditável. Até 2026-12-17 não existia CET de
cauda em nenhum caminho. No exemplo do README — face de US$ 10.000,
`P0` US$ 90.000, 11.111.111 sats por lado no 2x — a CET do piso pagava
100% da face a −50,0%, e a **−50,1% não havia CET nenhuma**: a única
saída no L1 era o reembolso com timelock, o lastro de cada lado,
**49,9% da face** ao usuário. Cerca de 50 pontos cavalgavam uma
impressão de 0,1%, um incentivo direto a suborno no piso; a −60% o
reembolso pagava US$ 4.000 (40%) enquanto um README anterior imprimia
o modelo com clamp pretendido, US$ 8.000; a +100,1% o reembolso
entregava ao usuário BTC valendo 200,1% da face. A passagem adversarial
C8 reproduziu tudo isso a partir do código
([GATES_C7_C8.pt-BR.md](GATES_C7_C8.pt-BR.md)).

O que foi construído então (DECISIONS 37): mais dois resultados
anunciados, ou seja **303 CETs por nível** nos caminhos de oráculo
único e dos dois níveis de limiar. Nenhuma criptografia nova e nenhum
mecanismo que o Bitcoin de hoje não tenha — o evento por cofre é um DLC
de resultados enumerados, e as caudas são mais dois resultados sob o
mesmo nonce anunciado.

- **Passo 301**, preço estritamente abaixo do piso: o cofre inteiro ao
  usuário, HP zero, uma saída, a taxa de mineração saindo do usuário
  porque a parte do HP é zero.
- **Passo 302**, preço estritamente acima do teto: exatamente a divisão
  do teto, a taxa saindo da parte do HP como de costume.
- Os preços de fronteira em si ainda liquidam os passos 0/300; um
  centavo fora liquida a cauda. Os valores `price_bps` das caudas são
  sentinelas (sem limite abaixo/acima), nunca preços nem gatilhos de
  roll. Anúncios e codificações anteriores às caudas falham fechados,
  nunca são atualizados em silêncio. A conservação, usuário + HP =
  total, vale para todos os 303 resultados nas duas classes.

O mesmo exemplo depois, antes de fundo e taxas: a −50,1% a cauda 301
paga 22.222.222 sats = **99,80% da face** (era 49,90% pelo reembolso);
a −60%, os mesmos 22.222.222 sats = **US$ 8.000 = 80%** (era 40%); a
+100,1% a cauda 302 paga 5.555.556 / 16.666.666 (100,05% ao usuário,
era 200,10%); no 1,5x a −70%, 33.333.333 sats = 90,00% (era 30,00%).
Contínuo nas duas fronteiras, e o reembolso volta a ser o que devia
ser: a saída só para o silêncio do oráculo.

Evidência, com sua fronteira: **confirmadas em regtest no caminho de
oráculo único, 2x USD, 19/19 checagens**
(`prototype/regtest/rehearse_tail_cets.py`) — no cofre-protótipo de
US$ 100, a 301 confirmou como uma única saída de 222.022 sats depois da
taxa de 200 sats, a 302 como 55.556 / 166.466, e o próprio consenso
recusou o segredo do piso/teto na cauda, então uma revelação do passo 0
não completa a 301. **As caudas de limiar desde então foram gastas nos dois níveis,
49/49** (`docs/threshold-tail-regtest-2026-12-17.md`: 301/302 estresse
6-de-7 na janela e normal 5-de-7 depois de +3.600 s, controles de
fronteira, cotas reais de DKG; um processo, mocktime). Uma cauda é uma divisão com
teto, não um peg: abaixo do piso o cofre vale menos que a face, a
obrigação de seguro é real e o fundo só paga dentro de uma época segurada (DECISIONS 43; estranhos não segurados: provado impossível), e
acima do teto o usuário ganha além da face (125% a +150%) enquanto o
ganho do HP tem teto — um HP precifica isso no funding. Das lacunas de fiação da DECISIONS 37, a conclusão de caudas no WP5
(pré-checagem sem segredo antes de queimar o nonce) e a taxa de resgate
da 301 (ninguém paga na 301) fecharam na DECISIONS 40, com o piso de
86.400 s no construtor do reembolso; a cotação v2 do roteador (DECISIONS 42)
agora admite a 302 plana no teto e recusa a 301 pelo nome (`gap_settle` é essa
saída; a rota 301 só-de-saída está construída e a perna de mint novo recusada
com números — um penhasco de fronteira medido de 28.614 sats, escrow não é
produto, DECISIONS 49). A grade v2 está fiada e versionada (pior 23,2/30,0 pb
contra 50,4/83,0 da v1, bilateral; liquidação antecipada na borda por preço e
as duas liquidações v2 gastas em regtest 12/12, DECISIONS 47), e um cofre é cotado na versão
de grade fixada nele.

### 6.5 A coorte, de verdade: 5.501 baldes, caudas em regtest

A forma por cofre tem um custo de privacidade: o anúncio do oráculo
nomeia um cofre. A forma de coorte (DECISIONS 33, 36, 38) remove o
nome. Um anúncio por (moeda, vencimento diário às 00:00 UTC), sem id de
cofre — o verificador recusa o campo — e os níveis atestam um fato
público: em qual balde geométrico global de 50 pb caiu o preço de
liquidação. Cada cofre da coorte pré-assina contra esse mesmo anúncio,
então uma revelação liquida a coorte e uma recusa censura todo mundo
visivelmente ou ninguém. Privacidade, com precisão: os níveis não
aprendem id de cofre, entrada, nocional nem parte e não conseguem
isolar um cofre; valores e tempos de financiamento continuam públicos,
uma coorte de um cofre só não esconde nada de um observador da cadeia,
e isso **não é anonimato**.

Originalmente um cofre de coorte assinava só a sua banda — protótipos
USD, US$ 100 a 90.000: baldes 3072..3349 no 2x, 2990..3349 no 1,5x —
então um balde abaixo do piso não completava nada e o reembolso pagava
111.111 de 222.222 sats onde o balde do piso pagava 221.194: o mesmo
penhasco, metade do cofre 2x cavalgando a borda de um balde. A decisão
do conselho (DECISIONS 38, `docs/cohort-tail-council.pt-BR.md`,
critérios fixados antes de contar) foi a **enumeração completa: cada
cofre de coorte assina todos os 5.501 baldes por nível (0..5500)** — a
banda nos seus representantes exatamente como antes, abaixo do piso o
total inteiro ao usuário, acima do teto a divisão do teto
(55.556/166.666 sats no protótipo 2x, 55.556/277.777 no 1,5x). O mesmo
clamp da seção 6.4, para um mesmo crash nunca liquidar de dois jeitos;
um nonce, uma revelação; contagens e tamanhos em bytes idênticos para
cada cofre de cada classe e entrada, o que também ajuda a privacidade.

O preço medido é real e declarado, não escondido: cerca de 38,5
segundos de CPU de pré-assinatura por cofre em release, 759.340 bytes
guardados, cerca de 1,08 MB por parte no fio; um provedor com 10.000
cofres de coorte assina cerca de 53 horas de CPU por semana e guarda
7,6 GB. Setups em debug custam cerca de 293 segundos de CPU cada, então
suítes de coorte pertencem ao release. Um celular barato não foi medido
— não existe hardware físico neste projeto, então tempo de celular é um
limite não medido. Exatamente uma CET confirma um dia, então as taxas de
rede não diferem por forma; cada parte paga sua própria CPU, armazenamento
e fio.

O que é emulação e o que é cadeia, exatamente. CETs de banda da coorte e
do colchão 1,5x **foram gastas em regtest** a partir de cotas de limiar
(26/26 checagens, DECISIONS 36), saídas conferidas contra um plano
re-derivado sem importar o código sob teste. As caudas da tabela inteira
estão implementadas em Python e Rust **em emulação**: a regressão do
penhasco falhava no código velho e passa agora (cada balde liquida e
conserva, clamps exatos, nenhum salto de um balde alcança 1% do total,
planos só de banda recusam pelo nome). **As caudas de coorte foram então gastas em
regtest, 47/47** (`docs/cohort-tails-regtest-2026-12-17.pt-BR.md`):
inferior, superior e as duas fronteiras de piso, cada uma da tabela
completa de 5.501 baldes pré-assinada em release, cotas reais de DKG
5-de-7/6-de-7, consenso recusando o segredo do balde vizinho. Só esses
baldes foram gastos — a conservação dos 5.501 fica na regressão de
biblioteca; só USD, baldes escolhidos, mocktime. O operador
de coorte vive em memória num processo, a conclusão e o roll de coorte
do WP5 recusam pelo nome, e o driver continua só 2x (DECISIONS 36).

### 6.6 Rolls, por caminho — quem pode forçar o quê

Um roll precisa de co-assinaturas, e o que acontece na recusa depende do
caminho. Esta é a tabela para citar, não um slogan sobre saídas:

| Caminho | Roll antecipado de ±30% | Se o outro lado recusar |
|---|---|---|
| Oráculo único | Construído; rolls de driver e de keeper fechados em regtest | A CET atestada pode ser liquidada sozinha; recusa não é grátis em taxas na v1.0 (DECISIONS 35) |
| Níveis de limiar | Roll **só cooperativo**: as CETs de nível carregam `lock_time = vencimento` (estresse) ou +3.600 s (normal) | Liquidação antecipada fiada e provada em regtest (11/11, grade v2 12/12); transporte construído em emulação local, lotes de DKG/proponente de reserva e sucessor executado, não |
| Coorte | Roll **só cooperativo**, mesmos locktimes de nível; o roll de coorte do WP5 recusa pelo nome hoje | Mesmo clamp no vencimento (caudas em regtest 47/47, seção 6.5); checkpoint antecipado gasto em regtest 15/15, transporte em emulação local |
| Qualquer cauda (301/302, balde de cauda) | **Recusado pelo nome em toda parte** | O preço real é desconhecido, só a fronteira, então nenhum sucessor pode ser precificado a partir dela: liquide a cauda, reabra em termos novos |

Liquidação antecipada unilateral: o mecanismo está decidido e construído
nas camadas de oráculo e de transação (DECISIONS 41,
`docs/early-settlement-council.md`) e provado por consenso no caminho de
limiar em regtest, 11/11 (CET a −40% cerca de sete dias antes do
vencimento, seis cotas reais de DKG); checkpoints de coorte de seis em
seis horas gastos em regtest, **15/15**. Sessões/codificação, keeper,
enchimento e o runbook estão construídos (DECISIONS 44); o transporte por
operador em si está construído desde o ciclo 3 (46): processos separados, queima com fsync
antes de qualquer cota ir ao fio, revelação primeiro no quadro, um keeper
varrendo o quadro com CPFP só para parte — emulação local numa máquina só,
nenhum operador independente. Não construídos: os lotes de DKG de nonces de
dígito e um proponente de reserva sobre esses processos, e o sucessor é
nomeado, não executado. O roll do WP6
na Signet que vence em 2026-12-22 é uma observação datada no caminho de
oráculo único, e os cofres da Signet a que ele diz respeito são anteriores
às caudas.

## 7. Mapa da árvore

| Caminho | O que é |
|---|---|
| `README.md` / `README.pt-BR.md` | Vitrine: estado em duas réguas, diagrama, exemplo trabalhado, pesos da visão completa |
| `MANUAL.md` / `MANUAL.pt-BR.md` | Este manual |
| `V1_RULER.md` / `V1_RULER.pt-BR.md` | Denominador fechado da v1.0: 37 fatias, evidências, limites honestos. A autoridade sobre progresso |
| `WHITEPAPER.md` / `WHITEPAPER.pt-BR.md` | Desenho completo, incluindo as seções de moedas posteriores |
| `MANIFESTO.md` / `MANIFESTO.pt-BR.md` | Por que isto existe, em linguagem simples |
| `ROADMAP.md` | Fases 0–5 e portões duros |
| `DECISIONS.md` | Registro numerado de decisões; o arquivo em si é a autoridade, nenhuma contagem é fixada em outro lugar |
| `DECISIONS_PENDING.md` / `.pt-BR.md` | Lista aberta curta, com gatilhos |
| `ADVERSARIAL_AUDIT_2026-12-17.md` | Catálogo público de erros da auditoria adversarial externa |
| `ARCHITECTURE.md`, `RISKS.md`, `SECURITY.md` | Arquitetura, riscos, reporte |
| `PHASE1_PLAN.md` / `.pt-BR.md` | Registro do protótipo na Signet |
| `CHANGELOG.md` / `.pt-BR.md` | Versões do desenho, regra de versionamento, rótulo honesto |
| `CONTRIBUTING.md`, `LICENSE` | Como contribuir; MIT |
| `spec/params.json` | Fonte única de verdade dos parâmetros decididos |
| `simulate.py` | Aritmética do whitepaper, offline, só biblioteca padrão |
| `tests/` | Rederivação independente da matemática da simulação e do whitepaper |
| `scripts/` | Docs-sync, auditoria da matemática das moedas, verificadores de propriedades, ABM de estresse, conferência de ambiente |
| `docs/` | Notas de desenho datadas e registros de conselho, EN/PT-BR quando em par |
| `prototype/runbook.pt-BR.md` | Procedimento do operador: preflight, corrida na Signet, livro-razão em dry-run, suíte completa na seção 6 |
| `prototype/sfd-vault/` | Crate Rust: termos, grade de CETs, transações DLC Taproot, assinaturas adaptadoras, verificadores, binário de setup do WP5 |
| `prototype/oracle/` | Rodadas do oráculo, atestado DLC, módulos de limiar/FROST, transporte, testes, rodadas registradas |
| `prototype/*.py` | Livro-razão do ciclo de vida, motor, AMM, roteador, seguro, forwards, keeper, mercado de taxas, CLI, driver WP5 — emulação, salvo quando um documento diz cadeia |
| `prototype/regtest/` | Ensaios de consenso e os documentos deles (WP5/WP6, SATBRL, keeper, limiar, mercado de taxas) |
| `prototype/tests/`, `prototype/oracle/tests/` | As suítes do protótipo e do oráculo da seção 4.3 |
| `prototype/WP1_ENVIRONMENT.md` | Registro do ambiente de referência: versões das ferramentas, carteiras, histórico de financiamento |

Uma ordem de leitura que funciona: README, este manual, a régua, depois
o whitepaper com o `simulate.py` aberto ao lado, e então o DECISIONS.md
para qualquer parâmetro com o qual você queira discutir.

## 8. Erros comuns — todos aconteceram de verdade

- **Diretório errado.** Descoberta de testes ou um caminho `scripts/...`
  rodado de dentro de `prototype/`, ou `cli.py` rodado da raiz. Vários
  testes do oráculo importam `prototype.*`, então a raiz não é uma
  preferência, é a invocação documentada. Uma edição anterior do runbook
  misturava raízes em silêncio; isso foi um defeito do documento, e é por
  isso que todo bloco agora diz onde roda.
- **`No space left on device` nos testes WP5.** O seu `TMPDIR` é um tmpfs
  pequeno. Isso derrubou de verdade os 24 testes de ida e volta em
  2026-12-17. Aponte o `TMPDIR` para um disco real e espaçoso (seção 4.3)
  e rode de novo; não registre a corrida como passe nem como falha de
  código.
- **Binário WP5 velho ou ausente.** Um binário sobrado de uma build
  anterior pode fazer a suíte passar contra código Rust que já não está
  na árvore. Mantenha `SFD_REQUIRE_WP5_BIN=1` definido para que ausente
  ou velho falhe alto, e reconstrua pela linha do cargo em vez de apagar
  o portão.
- **Uma rodada de oráculo com mais de 600 segundos falha na verificação.**
  Corretamente. A janela de frescor é uma regra de segurança, não
  instabilidade: verifique logo, ou tome uma rodada nova. Nunca alargue a
  janela para fazer uma rodada velha passar.
- **Halt, saída 2.** Um arquivo de halt significa que nenhuma assinatura
  foi emitida e nada pode liquidar sobre aquela rodada. É o oráculo se
  recusando a atestar um preço divergente. Investigue a divergência; não
  tente de novo até ele assinar.
- **Erro RPC -28, "Loading wallet…".** Espere. Depois de um reinício o
  daemon está fora do ar e as carteiras descarregadas, e carregar
  carteira pode levar minutos. -28 significa ainda não, não falha.
- **Um UTXO copiado à mão.** Um valor errado por 100 sats assina bem e só
  falha na transmissão — isso aconteceu, e o setup agora verifica cada
  especificação de UTXO na cadeia antes de construir. Tome os outpoints
  da visão corroborada da cadeia, nunca à mão de um explorador ou do hex
  de uma transação.
- **Reusar um nonce do oráculo.** Nunca. Duas revelações sob um nonce
  recuperam a chave do oráculo, e é também por isso que dois cofres nunca
  compartilham um nonce. O registro queima o nonce antes de a revelação
  sair do processo e recusa qualquer atestado diferente sob ele; se a
  saída se perder depois da queima, o atestado idêntico registrado pode
  ser recuperado — um desfecho diferente, nunca. Não contorne uma recusa
  aqui, e nunca sobrescreva um nonce cujo anúncio já pode ter sido
  compartilhado.
- **`--broadcast` recusado pelo `cli.py`.** Por desenho. O livro-razão em
  dry-run não constrói transação, não assina nada e não transmite nada;
  os passos on-chain pertencem ao driver WP5 e ao runbook, com os portões
  de confirmação deles. Uma recusa é a fronteira funcionando.
- **Ler um skip, uma contagem ou um status como resultado.** Skip nunca é
  passe, contagem de descoberta não é uma corrida, transmissão não é
  confirmação, e uma CET completada mas nunca transmitida não é uma
  liquidação. Esta árvore é pedante com essas palavras porque cada uma
  delas já foi quase reivindicada antes da hora.

## 9. O que cada prova prova, e o que ela não prova

| Evidência | Prova | Não prova |
|---|---|---|
| `simulate.py` | A aritmética declarada, sobre taxas ilustrativas, de forma reproduzível | Peg, liquidez, solvência, ou que alguém pague |
| `tests/` da raiz + auditoria da matemática das moedas | Os números rederivados de forma independente; erros compartilhados aparecem | Que cenários declarados se pareçam com um mercado real |
| `check_docs_sync.py` | Documentos, parâmetros e contagens declaradas concordam com a árvore | Que qualquer suíte tenha passado; contagens não são corridas |
| Testes Rust | Termos, grade de CETs, formas de transação, assinaturas adaptadoras e verificadores se comportam como especificado, incluindo as recusas | Aceitação pelo consenso, retransmissão, ou taxas vivas |
| Suítes do protótipo / oráculo | Contabilidade, máquinas de estado, criptografia de limiar e lógica de transporte sob premissas declaradas | Independência: um processo segura os operadores; loopback é emulação |
| Ensaios em regtest | Regras de consenso reais aceitam as transações corretas e rejeitam as do passo errado, as antecipadas e as de outra camada, numa cadeia local | Taxas vivas, pares, comportamento de mempool em escala, liquidez, peg. Moedas grátis, relógio móvel, oráculo de teste onde declarado |
| WP5 na Signet, bloco 335268 | Cofres de USD e EUR financiados e liquidados numa rede de teste pública sob **uma** rodada de oráculo, pagamentos conferidos contra a aritmética | Operação de limiar, operadores independentes, um roll (devido em 2026-12-22, uma observação), capital real, peg |
| CETs de limiar em regtest | Cotas reais de DKG 5-de-7 / 6-de-7 conseguem completar as CETs das duas camadas; o consenso rejeita o segredo da outra camada | Que sete operadores independentes existam, uma rede real, ou um feed comercial. Um processo segurou os operadores |
| Ensaios das caudas (19/19, 49/49, 47/47) | Passos 301/302 no oráculo único; os dois níveis de limiar; baldes inferior/superior/fronteira da coorte de tabelas completas — consenso real, cotas reais de DKG, segredos errados recusados | Independência dos operadores (um processo), feed vivo, caudas na Signet, gap real, taxas vivas, ou que o fundo pague fora de uma época segurada (fundo de coorte fechada: regtest 24/24, saída de taxa v2 em Rust construída 18/18 e transporte antecipado construído em emulação local, DECISIONS 48/46; protocolo de setup do fundo em pedaços e saída de taxa da tx de roll ainda abertos) |
| Banda/colchão da coorte em regtest (26/26) | Cotas de limiar gastaram CETs de banda da coorte e do colchão 1,5x; saídas conferidas contra um plano re-derivado de forma independente | Independência de operadores ou uma coorte viva (caudas: a linha acima) |
| Emulação da tabela inteira da coorte | Todos os 5.501 baldes por nível liquidam e conservam; clamps exatos; nenhum salto de um balde alcança 1% do total; planos só de banda recusam pelo nome | Os 5.501 baldes gastos em cadeia (quatro de cauda foram), custo em celular (não medido — sem hardware físico), liquidez ou peg |
| ABM de estresse e livro de quem paga | Consequências de **cenários declarados**: haircuts quantificados, equilíbrios de taxa de cofre pequeno, conservação por caminho | Medições. Passos diários, funding constante, sem hedge nem custo de capital do HP onde o documento diz isso |
| Arnês de vivacidade do oráculo | Comportamento fail-closed dentro do limite de falhas declarado, em emulação | Vivacidade bizantina completa, sockets reais, desvio de relógio, negação de serviço |

A versão de uma frase: o caminho do protótipo em redes de teste está
provado; um peg, solvência sob um gap real, capital de provedor de hedge
ou de LP aparecendo, e sete operadores independentes existindo, não
estão.

## 10. Limites honestos pós-v1.0

Resumidos aqui; a autoridade, com os gatilhos, é a seção de limites de
[V1_RULER.pt-BR.md](V1_RULER.pt-BR.md). Os restos abertos dos portões
C7/C8 — lotes de DKG e um proponente de reserva, o protocolo de montagem do
fundo em pedaços, a saída de taxa v2 do roll, o penhasco de 28.614 sats e o
saque do livro-razão por ordem de chegada, corrida completa, CI
hospedada verde, clientes ocultos, conselho de fechamento — **não** estão nesta lista: são itens abertos de
portão em [GATES_C7_C8.pt-BR.md](GATES_C7_C8.pt-BR.md), e chamá-los de
limites pós-v1.0 para fechar uma porcentagem seria um 100% falso. São limites, nunca portões
vestidos de progresso e nunca itens "em espera" que fazem a porcentagem
parecer bloqueada em vez de limitada:

- **Mainnet e dinheiro real** — só numa nova decisão expressa do autor,
  mais os portões do roadmap. Nada neste manual é um passo para implantar
  fundos reais.
- **SATX fungível Tier-2, cofres omnibus, autocustódia passiva, BULL2
  negociável** — reabertos só com evidência: uma ponte verificável madura
  ou demanda demonstrada, mais os portões do DECISIONS 23.
- **Emissão/resgate em rollup e a camada de contrato dela** — gatilho:
  uma demonstração de saída forçada na testnet de destino.
- **Imposição L1 absoluta do 6-de-7** além da janela de prioridade de
  3.600 segundos — gatilho: nova capacidade de covenant ou introspecção
  no Bitcoin em produção.
- **Sete operadores independentes, uma rede real, um canal seguro
  examinado, câmbio intradiário comercial** — gatilho: operadores e feeds
  reais. Hoje: um oráculo na Signet, cotas de limiar num único processo.
- **Auditorias externas independentes e prova formal.** Grades de
  propriedades e passagens adversariais são evidência, não uma auditoria
  nem uma prova.
- **Adoção, liquidez viva, capital real de HP/LP, peg e solvência sob um
  gap real, a escada de tetos ao longo de meses reais, forwards vivos, uma
  testnet pública ou bug bounty com terceiros.**
- **A escala da Fase 4 e as moedas de cauda longa da Fase 5** além de
  USD/EUR/BRL, e uma tranche não-BTC, salvo se um desenho responder a
  custódia e emissor, ou a receita de taxas crescer uma ordem de grandeza.

E o rótulo obrigatório, quando a v1.0 fechar: **100% do
desenho/motor/simulações na régua fechada, NÃO um produto — adoção zero,
sem liquidez viva, estabilidade/peg reais não provados, mainnet só numa
nova decisão expressa do autor.** Um 100% falso é proibido. Hoje a
contagem é 36/37 = 97,3%, C7 reaberto porque a primeira corrida
hospedada de push foi inexequível (DECISIONS 53 aplicada,
2026-12-18; só fecha de novo com corrida hospedada de push verde),
com a visão completa em 40,8%.

## 11. Reportar um defeito, ou contribuir

As regras completas estão em [CONTRIBUTING.md](CONTRIBUTING.md); esta é a
forma curta. Nesta etapa, as contribuições mais úteis são conferir a
matemática, contestar as premissas de confiança e o desenho do AMM,
acrescentar uma moeda com a revisão de diversidade de oráculo dela,
melhorar a simulação com números reproduzíveis e corrigir documentação ou
deriva de tradução. Uma correção curta e conferida vale mais que uma
proposta longa e não verificada.

Para um defeito — incluindo "este manual me mandou fazer X e X falhou",
que segue um defeito de primeira classe depois da C6 —
inclua:

- a trilha (A, B, C ou D), o comando exato, o diretório de onde você
  rodou, o código de saída e a saída, cortada até a falha;
- a sua plataforma e as versões das ferramentas, e se o `TMPDIR` era um
  tmpfs;
- a árvore exata que você rodou, para que a falha possa ser reproduzida ou
  mostrada já corrigida;
- o que você esperava, e qual documento levou você a esperar isso.

```bash
python3 --version
git rev-parse HEAD
```

Depois, conforme o [CONTRIBUTING.md](CONTRIBUTING.md): abra primeiro uma
issue para qualquer coisa maior que um erro de digitação, descrevendo o
problema e a mudança proposta; faça fork, branch, e abra um pull request
contra `main`; mantenha os documentos públicos em inglês americano e
atualize a versão em português no mesmo pull request quando mudar um
documento em par; e nunca mude números, parâmetros ou lógica de pagamento
sem mostrar a saída da simulação recomputada que sustenta a mudança. Se a
sua mudança alterar qualquer número impresso, diga isso explicitamente e
explique por quê.

Regras de base que não dobram: nada de fundos reais, nunca, nesta etapa, e
nunca peça a outros que enviem; nada de promessas de que o SFD está vivo,
auditado, trustless ou certo no peg; nada de consultoria financeira,
jurídica ou tributária; nada de chaves privadas, segredos de nonce,
arquivos de carteira ou dados pessoais em issues, logs ou commits.
Reportes sensíveis de segurança seguem o [SECURITY.md](SECURITY.md).

Obrigado por conferir em vez de acreditar. É para isso que este
laboratório existe.
