# C7 clientes ocultos rigorosos — 2026-12-18, cabeça `d79223f`

Três personas, executadas como usuários, cada uma com nota. Estado em
tudo: **35/37 fatias da v1.0 = 94,6%, ao lado de 40,8% da visão
inteira; desenho, motor e simulações, NÃO um produto** — adoção zero,
sem liquidez viva, estabilidade/peg real não provados, mainnet só com
decisão expressa nova do autor. As suítes pesadas completas eram
frente própria e não foram reexecutadas aqui; coleta, superfície e
direcionados foram. Este relatório não corrige nada; dá nota.

| Persona | Nota | C7 anterior |
|---|---:|---|
| Só-manual | **7,0/10** | nenhum relatório com nota chegou à integração |
| Técnico rigoroso | **7,8/10** | 7,5/10 |
| Usuário apressado | **7,0/10** | 6/10 |

Nenhum defeito bloqueante na superfície executada. Dois defeitos
maiores de verdade: a regra de versionamento está violada a céu
aberto, e o `simulate.py` ainda cita seções do whitepaper que a
reescrita renumerou. Nenhum move a régua.

## 1. Só-manual — 7,0/10

Só `MANUAL.md`/`README.md` (e a seção do runbook para onde o próprio
manual manda), sem ler código. Track A de ponta a ponta:
`simulate.py` sai 0 em 2,9 s, faixa de laboratório primeiro e
veredito `OK:` por último; docs-sync 133/133; raiz 111 OK. O replay
do ledger (runbook 4.1) rodou como escrito: pin, mint EUR 240.588
sats/lado, USD 224.165, status, as duas liquidações no passo 103,
cross-check 0 bps dentro de 50 — exatamente os valores prometidos.
Recusas boas: mint duplicado, cofre desconhecido e `--broadcast`
recusados com motivo; re-pin idempotente.

Falhas: **maior** — o manual não contém o próprio procedimento do
ledger; manda ao runbook 4, cujo primeiro bloco é a forma do operador,
inexecutável (placeholders), e o replay executável vem depois (4.1).
**Maior** — nenhuma saída esperada do primeiro comando: 682 linhas,
30 seções, sem âncora para distinguir uma corrida certa de uma longa.
Menores: copiar dois `vault_id` de 64 hex à mão; tamanho padrão do
mint (100 unidades) nunca dito; `--now` em epoch sem explicação;
`status` num ledger inexistente sai 0 com conjunto vazio (caminho
errado parece livro vazio); o replay deixa `prototype/ledger/` fora
do `.gitignore`; Track A é "dez minutos" numa seção e "menos de um
minuto" noutra (medido: ~40 s); 822 linhas, só POSIX, Windows nativo
não testado. Melhorou: caudas e coorte cobertas (6.4–6.6), replay
existe e funciona, limites de cada prova explícitos.

## 2. Técnico rigoroso — 7,8/10 (era 7,5)

Verificado: coleta exata — **1.237 protótipo / 535 oráculo / 111 raiz
/ 163 `#[test]` Rust**, docs-sync 133/133, auditoria de moedas 167/167,
**0 links relativos quebrados**, sem segredos, chaves ou dados
pessoais na varredura; hostnames de APIs de venues restam no código
de feed (funcionais, resíduo já nomeado). Números econômicos
rederivados: tabela de US$ 10.000 ao sat, manual 6.1/6.2 (103.256 e
54.986), 35/37 = 94,59%, visão 40,83%, e "fundo de 5% cobre só até
−51,5%" — certo, porque o fundo em BTC cai junto (o README não diz;
uma cláusula evitaria o leitor calcular −52,5%). A matriz da CI tem
dezesseis scripts (quinze ensaios e uma sonda — "dezesseis ensaios"
exagera um pouco). Nenhum overclaim fora de negações explícitas.

Falhas: **maior** — a regra de versionamento ("nunca um desenho
diferente sob a mesma versão; minor para mudança decidida") está
violada: **0.10.0** ainda encabeça uma árvore com DECISIONS 39–49
(grade v2, liquidação antecipada e transporte, portador do fundo e
saída de taxa em Rust, roteador v2, 301 só-de-saída), e a entrada
0.10.0 afirma coisas hoje falsas ("limiar só em biblioteca", "nenhuma
cauda de coorte gasta em regtest", contagens 1.128/507). **Maior** — o
`simulate.py` cita o whitepaper pré-reescrita (swaps na "4.2", hoje
oráculo de limiar; forward na 4.4, hoje modelo de confiança; "All
rows match… 3.3, 4.2, 4.4, 6 and 7" já não vale como citado) e ainda
imprime "Saving, AMM vs bank: US$ 545" contra custo bancário com 3,5%
de IOF, enquanto o whitepaper diz que trocar on-chain não remove
dever tributário. Menores: linha velha do manual nas duas línguas
("saída de taxa em Rust e transporte abertos" — construídos, 48 e 46);
cabeçalho do índice PT do DECISIONS velho ("4.240 linhas, seções
1–45" sobre tabela que indexa 46–49 de 4.387 linhas). Conhecidos: sem
CI hospedada, sem corrida pesada completa nesta cabeça, `tx.rs` com
14.258 linhas. Melhorou desde 7,5: whitepaper/arquitetura reescritos
e coerentes, READMEs atuais, contagens e links exatos sob muito mais
código. Não é 8+: um projeto tão cuidadoso não pode deixar erradas a
própria regra de versão e as citações do primeiro script.

## 3. Usuário apressado — 7,0/10 (era 6)

Primeira tela: visão em duas linhas, "um laboratório, não esse
produto" logo em seguida, glossário curto e **Run it in 30 seconds**
por volta da linha 25 — antes o primeiro comando ficava a 84,3% do
README. O comando funciona; o veredito é a linha 682 de 682.

Falhas: **maior** — 682 linhas para dizer OK, trinta seções, sem
`--short` nem resumo no topo. **Maior** — o parágrafo "Cycles 2-3":
258 palavras de 301/302, DKG, escrow e 28.614 sats antes de "How it
works"; o glossário define DLC/CET/HP, mas não DKG, TWAP, CPFP, AMM,
bp nem os números de cauda. Menores: "30 segundos" depende do clone e
é só POSIX; duas réguas, três porcentagens e uma versão na primeira
tela é honesto e é muito. Melhorou desde 6: quickstart no topo,
glossário, faixa e veredito, `--help` de verdade, "Guaranteed"
sumiu, cauda contada em dólares.

## O que subiria cada nota

Só-manual: replay primeiro e no manual, última linha esperada,
ledger no `.gitignore`, recusa de ledger ausente. Técnico: subir a
versão com entrada datada cobrindo DECISIONS 39–49, corrigir citações
e a linha do IOF do `simulate.py`, a linha do manual e o cabeçalho PT,
ensinar o docs-sync a checar versão e citações. Apressado:
`simulate.py --short`, parágrafo de ciclos abaixo de "How it works",
glossário com mais seis termos.

Nada disso fecha o C7 sozinho, e nada aqui é produto: 35/37 = 94,6%
ao lado de 40,8%, adoção zero, sem liquidez viva, peg real não
provado.
