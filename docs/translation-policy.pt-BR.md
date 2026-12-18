# Política de tradução — o que ganha par em português, e o que não deve ganhar

2026-12-17 · Portão C7, resto das traduções grandes · Para o conselho
de fechamento julgar; este registro propõe, não decide. Desenho, motor
e simulações, NÃO um produto. Em conflito, o inglês
(`translation-policy.md`) governa.

## A regra proposta

**O inglês governa em qualquer conflito, em toda parte.** Um texto em
português é cópia de leitura. Onde os dois discordam num número, num
alcance ou numa recusa, o inglês está certo e o português é um defeito
a corrigir, nunca uma leitura alternativa.

Os documentos caem então em três classes, e a classe — não o
comprimento — decide:

1. **Documentos vivos de leitor ganham pares completos, atualizados no
   mesmo commit do inglês.** README, whitepaper, arquitetura, manual,
   manifesto, riscos, segurança, contribuição, régua, portões,
   changelog, plano de fase, e agora `ROADMAP.pt-BR.md` (completo,
   fiel, tokens numéricos comparados por máquina contra o inglês em
   `29e147c`; nomes de empresas ainda presentes nas seções inglesas da
   cauda longa ficam genéricos no português, pela convenção do autor,
   que é o único afastamento declarado do palavra-por-palavra). Um par
   atualizado "depois" é documento velho com data nova; mesmo-commit é
   o ponto inteiro.
2. **O registro normativo de decisões ganha índice, não tradução**
   (`DECISIONS.pt-BR.md`). 4.041 linhas que mudam a cada ciclo: uma
   tradução completa às pressas é uma segunda fonte da verdade que
   deriva em silêncio, e um resumo de duas linhas por decisão é onde o
   alcance se perde. O índice carrega só títulos e linhas, então não
   pode derivar num parâmetro errado. Tradução completa só fica segura
   com dono, checagens mecânicas de paridade e atualizações no mesmo
   commit — compromisso de governança, não digitação.
3. **Registros datados ficam em inglês.** Auditoria e revisão
   adversariais, registros de regtest com saída literal, registros de
   conselho, varreduras e CI de um dia nomeado. Razões, em ordem de
   peso: (a) são evidência — saída literal traduzida é saída
   falsificada, e auditoria traduzida convida citar a cópia contra o
   original; (b) são superados de propósito — o valor deles é o que era
   verdade naquele dia, e os documentos vivos já carregam o que
   sobreviveu, nas duas línguas; (c) custo contra benefício. Traduções
   de cortesia são permitidas, nunca exigidas, e devem ser rotuladas
   cópia de cortesia de registro datado, com o inglês governando.

## O que isso deixa, exatamente

Só em inglês depois desta rodada: o corpo do `DECISIONS.md` (índice
acima), os dois documentos adversariais datados, e os registros datados
deste ciclo (regtest de caudas de limiar, conselho de liquidação
antecipada, varreduras, CI e verificação, registro A15). Sob a regra
proposta, nenhum deles é defeito do C7; sob uma regra de "traduzir
tudo", são cerca de 5.900 linhas, das quais o registro de decisões é a
única parte perigosa em vez de apenas longa. O conselho deve escolher a
regra conhecendo esse preço, e não deve deixar um portão fechar sobre
uma tradução que ninguém vai manter.

Um custo honesto da regra proposta: um leitor só em português não pode
auditar as decisões nem as auditorias. O índice e os pares vivos dizem
a esse leitor o que foi decidido e onde; não o deixam conferir. Isso é
um limite real de acesso, declarado, não resolvido fingindo que um
resumo é o registro.
