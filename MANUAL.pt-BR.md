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
  do financiamento, as duas partes pré-assinam uma grade de transações
  de execução do contrato (CETs) cobrindo preços de BTC de 0,5x a 2,0x
  de `P0`, mais um reembolso com timelock. Um atestado do oráculo para
  um passo de preço torna completável exatamente a CET correspondente.
  Dentro da grade, a liquidação paga ao usuário `M` em BTC ao preço
  atestado, antes de taxas e até o arredondamento da grade e do
  satoshi; o HP fica com o resto, que é uma exposição comprada em BTC
  de 2x.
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
  operadores — independência não está provada.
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
| **v1.0** | **32/37 fatias fechadas = 86% (86,5%)** | Desenho Tier-1 bilateral, não-fungível, para USD/EUR/BRL — desenho, motor e simulações alcançáveis offline, em regtest/Signet e em emulação rotulada. Só fatia fechada conta; parcial conta zero. |
| **Visão completa, Fases 0–5** | **40,8%** | Tudo o que o [ROADMAP.md](ROADMAP.md) promete, incluindo auditorias, mainnet guardada, anos de operação limpa e a cauda longa. Pesos e aritmética estão no [README.pt-BR.md](README.pt-BR.md); entrega parcial conta 0,5. |

Não infle nenhum dos dois números, e não cite um sem o outro. O
arquivo da régua, não este manual, é a autoridade se um dia os dois
discordarem; este manual copia a contagem, não a reconta.

O trabalho aberto da v1.0 é exatamente: A15 pré-assinatura de coorte
de tamanho variável (depois regtest/driver/transporte e a banda de
coorte 1,5x), a fatia C4 deste próprio manual (resta só a C6 para
ela), a aceitação do zero C6, os clientes rigorosos ocultos C7 e a
passagem adversarial final C8 com conselhão de fechamento. O roll WP6 na Signet que vence em **2026-12-22** é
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

### 4.2 Trilha A — a conferência de dez minutos

Cerca de dez minutos numa máquina comum, dependente da máquina e sem
garantia. Sem rede, sem nó, sem Rust:

```bash
python3 simulate.py
python3 scripts/check_docs_sync.py
python3 -m unittest discover -s tests
```

O que você deve ver, e o que isso significa:

1. `simulate.py` imprime a aritmética do whitepaper — tabelas de
   liquidação, crosses, swaps, o exemplo de forward, taxas — e sai com
   0. Todo número do paper precisa sair desse script. Ele usa taxas
   ilustrativas, não faz chamadas de rede, não toca em fundos e não
   prova peg, liquidez nem solvência.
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
  do oráculo 717 s. A trilha A levou menos de um minuto. Espere que a suíte do protótipo demore. Os 24 testes WP5 de ida e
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

### 4.5 Livro-razão em dry-run

O livro-razão de emissão / liquidação / roll funciona hoje e não
transmite nada. Ele vive em `prototype/cli.py`, roda **de
`prototype/`**, e o procedimento exato — fixar primeiro a chave do
oráculo, depois emitir, status, liquidar, rolar, conferência cruzada,
com todas as flags — é a **seção 4 de
[prototype/runbook.pt-BR.md](prototype/runbook.pt-BR.md)**. Este manual aponta para
lá em vez de duplicar, para que os dois nunca se afastem.

A forma da coisa, para você saber o que está prestes a fazer: emissão,
liquidação e roll atestados recusam sem uma chave de oráculo fixada e
recusam qualquer outro assinante; o preço de emissão precisa ser
exatamente o preço atestado, e um preço de fixture afirmado pelo
operador exige uma flag explícita e fica rotulado assim para sempre; o
roll imprime o top-up do HP antes de qualquer coisa ser registrada.
Essa camada não constrói transação, não assina nada, não transmite
nada — `--broadcast` é recusado explicitamente (seção 8).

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
                                     | pre-assinatura: grade inteira de |
                                     | CETs + reembolso com timelock em |
                                     | maos ANTES de qualquer financia- |
                                     | mento ser transmitido            |
                                     | PROVADO: regtest + Signet USD/EUR|
                                     +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | financiamento: cada lado trava   |
                                     | M/P0 BTC num DLC Taproot 2-de-2  |
                                     | PROVADO: regtest + Signet USD/EUR|
                                     +----------------------------------+
                                                     |
                        atestado de um passo         |     oraculo em silencio /
                        (ou halt: sem assinatura)    |     preco fora da grade
                                   |                 |              |
                                   v                 v              v
                                     +----------------------------------+
                                     | a CET liquida em BTC, ou o reem- |
                                     | bolso com timelock devolve cada  |
                                     | lado menos a sua parte da taxa   |
                                     | PROVADO: regtest; CETs na Signet |
                                     +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | roll: 7 dias, ou antes a +-30%,  |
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
  inteiro menos a taxa acordada. Abaixo de 0,5x não há CET e não há BTC
  suficiente para pagar a face. O [README.pt-BR.md](README.pt-BR.md)
  trabalha por inteiro a linha do gap de −60%: a face fica curta antes
  de qualquer fundo de seguro, e o fundo do modelo é finito. Nunca cite
  a seção 6.1 sem esta linha.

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
| ABM de estresse e livro de quem paga | Consequências de **cenários declarados**: haircuts quantificados, equilíbrios de taxa de cofre pequeno, conservação por caminho | Medições. Passos diários, funding constante, sem hedge nem custo de capital do HP onde o documento diz isso |
| Arnês de vivacidade do oráculo | Comportamento fail-closed dentro do limite de falhas declarado, em emulação | Vivacidade bizantina completa, sockets reais, desvio de relógio, negação de serviço |

A versão de uma frase: o caminho do protótipo em redes de teste está
provado; um peg, solvência sob um gap real, capital de provedor de hedge
ou de LP aparecendo, e sete operadores independentes existindo, não
estão.

## 10. Limites honestos pós-v1.0

Resumidos aqui; a autoridade, com os gatilhos, é a seção de limites de
[V1_RULER.pt-BR.md](V1_RULER.pt-BR.md). São limites, nunca portões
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
contagem é 32/37, com a visão completa em 40,8%.

## 11. Reportar um defeito, ou contribuir

As regras completas estão em [CONTRIBUTING.md](CONTRIBUTING.md); esta é a
forma curta. Nesta etapa, as contribuições mais úteis são conferir a
matemática, contestar as premissas de confiança e o desenho do AMM,
acrescentar uma moeda com a revisão de diversidade de oráculo dela,
melhorar a simulação com números reproduzíveis e corrigir documentação ou
deriva de tradução. Uma correção curta e conferida vale mais que uma
proposta longa e não verificada.

Para um defeito — incluindo "este manual me mandou fazer X e X falhou",
que é um defeito de primeira classe enquanto a C6 estiver aberta —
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
auditado, trustless ou garantido no peg; nada de consultoria financeira,
jurídica ou tributária; nada de chaves privadas, segredos de nonce,
arquivos de carteira ou dados pessoais em issues, logs ou commits.
Reportes sensíveis de segurança seguem o [SECURITY.md](SECURITY.md).

Obrigado por conferir em vez de acreditar. É para isso que este
laboratório existe.
