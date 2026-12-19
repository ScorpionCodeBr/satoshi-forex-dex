# SFD Phase 1 read-only Signet chain view (PHASE1_PLAN.md WP4/WP5).
#
# The local node cannot sync on this VM (P2P egress blocked, see
# WP1_ENVIRONMENT.md), so the chain view comes from a public Esplora
# API: blockstream.info, mempool.space, and rbitcoin.space (all serve
# the same Esplora shape; rbitcoin.space's Signet API was verified
# 2026-12-15 to serve the same genesis block and tip as
# blockstream.info). This module only reads: it builds,
# signs, and broadcasts nothing. Its job is to answer the WP1/WP5
# funding question -- have faucet coins arrived, and are they enough
# for the two prototype vaults? -- without trusting a single endpoint
# or a hand-copied balance.
#
# Funding need per wallet (PHASE1_PLAN.md WP1/WP5, verified in
# simulate.py): 231,111 sats collateral (111,111 SATUSD + 120,000
# SATEUR) + 10,000 sats fee budget = 241,111 sats. Readiness is judged
# on the confirmed balance only; mempool funds are reported but never
# counted, so an unconfirmed faucet drip cannot green-light WP5.
#
# The gate is about two distinct wallets, not any funded address:
# funding_status requires exactly the sfd-user and sfd-hp roles at
# two different, checksum-valid Signet (tb1) addresses. The same
# address in both roles would count one 241,111-sat balance twice
# and green-light WP5 with half the coins; an empty or single-wallet
# mapping was vacuously "ready" the same way (all() of nothing).
# Both reproduced before the guard. Address validation also keeps a
# mainnet (bc1) address or a path-shaped string out of the API URL.
#
# The figures must also be internally possible: an Esplora payload
# claiming 241,111 funded sats in zero transactions / zero funded
# outputs, one with the txo counts missing entirely, and one whose
# mempool spends more outputs and sats than ever funded the address
# all read "ready" before the consistency checks in
# parse_address_stats (reproduced 2026-12-13). Sums without the
# outputs and transactions that carry them are not a balance.
#
# And no single endpoint decides: address_status used to return the
# first valid answer, so one endpoint claiming 241,111 confirmed
# sats green-lit WP5 while the other endpoint -- never asked --
# reported an empty wallet (reproduced 2026-12-13). Every endpoint
# is now asked and the verdict is the lowest confirmed balance any
# of them reports: disagreement can only block, never fund. The
# per-endpoint figures travel in "sources" so the preflight can
# re-derive that minimum instead of trusting it. A lone answering
# endpoint still reports its balance and shortfall (useful while
# waiting for faucet coins), but it cannot read ready: with the
# other endpoint erroring instead of disagreeing, one claim of
# 241,111 still green-lit WP5 (reproduced 2026-12-13), against
# the plan's "never depend on one" mitigation. Readiness requires
# a quorum of MIN_CORROBORATING_SOURCES independent endpoints to
# answer validly and agree; duplicate labels or bases are refused,
# so one endpoint listed twice is not corroboration either. The
# quorum is two of the three configured endpoints (2026-12-15):
# with both wallets funded at exactly the need, mempool.space
# timed out repeatedly from this VM and the old every-endpoint
# rule kept WP5 waiting on one flaky host even though two
# independent endpoints agreed exactly. Silence from one endpoint
# no longer blocks; disagreement from any answering endpoint
# still does, and a lone answer still never reads ready -- the
# assurance is the same two agreeing sources as before, without
# the single-host availability failure.
#
# And the read itself is bounded and pinned to the endpoint asked:
# the fetch used to follow redirects and read the body unbounded, so
# a 30x to another host serving a plausible funded payload answered
# as the named endpoint, and a 5 MiB body was buffered whole before
# any content gate ran (both reproduced 2026-12-14; the live address
# payload is 272 bytes). Redirects now refuse, the final URL must be
# the URL asked, the body is chunk-read under a 64 KiB cap and a
# total deadline (the socket timeout alone is per-recv, so a
# slow-drip could hold the funding gate open indefinitely), and
# invalid UTF-8 refuses instead of replacement-decoding.
#
# A transient transport failure is not a disagreement, though:
# mempool.space is flaky from this VM (timed out twice, then
# answered, 2026-12-10; repeated timeouts beside a funded
# blockstream.info view, 2026-12-14), and one timed-out read used
# to fail the whole endpoint, so corroboration -- and WP5 -- waited
# on a coin flip even with both wallets funded at exactly the
# need (reproduced 2026-12-14). Each read now retries a bounded
# number of times on transient failures only (timeout, connection
# reset, HTTP 429/5xx); a redirect, another 4xx, an oversized or
# slow-drip body, and a wrong final URL never retry, because those
# are answers, not accidents. Every attempt is pinned, capped, and
# deadline-bound exactly as before, and readiness still requires
# a quorum to answer and agree: retry can only turn "did not
# answer" into an answer that must still corroborate.
#
# The fetch also names itself: rbitcoin.space answers HTTP 403 to
# urllib's default Python-urllib User-Agent while serving the same
# URL to an identified client (reproduced 2026-12-15: 403 with no
# header, 200 with one, same minute), which silently removed the
# third endpoint from the quorum and left WP5 waiting on the two
# flaky hosts. Every read now carries an explicit User-Agent; it
# identifies the prototype, carries no personal data, and changes
# nothing about pinning, caps, or agreement.
#
# Balances alone cannot build the WP5 funding PSBT: funding_psbt
# takes explicit wallet UTXOs (outpoint, value, script) and its
# receiving gate is explicit that those inputs must come from the
# party's own wallet or the corroborated chain view -- but this
# view only ever read balances, so the corroborated source it
# names did not exist and the operator's only route was copying
# outpoints by hand from an explorer (reproduced 2026-12-14: a
# ready funding view carries no outpoint at all). address_utxos /
# utxo_status below are that source: every endpoint is asked for
# the UTXO set and the address stats, the confirmed set must sum
# and count exactly to that endpoint's own confirmed balance, all
# endpoints must agree on the confirmed set exactly, and mempool
# UTXOs are reported (intersection of what endpoints see) but
# never count toward readiness. Disagreement can only block.
#
# The same gap existed after broadcast: WP5 acceptance must verify
# every txid through the public API and, before a CET or refund is
# broadcast, that the funding output is still unspent (the Rust
# completed-transaction gates say explicitly that they do not
# check that) -- but no tool read a transaction at all, so the
# operator's only route was eyeballing an explorer (reproduced
# 2026-12-14: `cli.py chain-tx` was not a command). tx_status
# below is that read: every endpoint is asked for the transaction,
# its outspends, and the tip height; the fee must re-derive from
# inputs minus outputs, confirmations from tip minus block
# height, and all endpoints must agree on the canonical view
# exactly before it reads corroborated. A lone or disagreeing
# (e.g. still-mempool on one endpoint) answer reports the
# conservative view but never reads ready.
#
# The address label must also be the script's address, and a
# spender must sit in a possible place in time: parse_tx accepted
# an output whose scriptpubkey_address named sfd-user while its
# script paid a different witness program (so the corroborated
# view could read "change back to sfd-user" for coins the script
# sends elsewhere), and a spender confirmed at height 999 against
# a tip of 105 still read ready (both reproduced 2026-12-14). A
# present address must now re-derive exactly from the script
# (P2PKH/P2SH base58check, witness bech32/bech32m; a script with
# no address form may not carry one), and per endpoint a
# confirmed spender requires the transaction confirmed at or
# below the spender's height, itself at or below the tip.
#
# Corroboration alone does not say the transaction is the agreed
# one: a confirmed, unspent output 0 paying a different Taproot
# program (or 2*C minus a shave) read ready, leaving the operator
# to eyeball script and value against the vault terms -- exactly
# the manual step tx_status exists to remove (reproduced
# 2026-12-14). expected_output binds one output to the agreed
# scriptPubKey and value; readiness requires an exact match.
#
# Exact outputs still do not say the agreed coins were spent: a
# CET-shaped transaction paying both payouts exactly while
# spending an unrelated UTXO instead of the funding outpoint --
# or spending the funding outpoint plus an extra 100,000-sat
# input burned into the fee -- read ready (both reproduced
# 2026-12-14). expected_inputs binds the complete input set the
# same way: every vin named exactly (prev txid/vout, prevout
# script, value), so a wrong or extra input is never ready and
# the fee is pinned by the agreed inputs minus agreed outputs.
#
# Exact inputs and outputs still do not say the agreed timing
# held: a refund-shaped transaction spending the funding outpoint
# and paying both sides exactly, but with locktime 0 and a final
# sequence (0xffffffff, which disables nLockTime entirely)
# instead of the agreed maturity locktime and 0xfffffffe, read
# ready -- an early unwind at par indistinguishable in the
# acceptance check from the agreed refund (reproduced
# 2026-12-14; the Rust builders fix version 2, locktime 0 and
# final sequences for funding/CET/roll, and the maturity
# locktime with 0xfffffffe for the refund). expected_version /
# expected_locktime / expected_sequences bind the header the
# same way, sequences naming every input exactly.
#
# The UTXO read had the spender-chronology gap one level up: it
# never asked for the tip, so a "confirmed" faucet UTXO at block
# height 999,999,999 -- a block no chain has reached -- summed
# and counted exactly to the stats on both endpoints and read
# ready, green-lighting WP5 on coins that cannot exist yet
# (reproduced 2026-12-14). address_utxos now asks every endpoint
# for its tip height too and fails that endpoint when a
# confirmed UTXO sits above it; the per-endpoint tips travel in
# "tip_heights" so confirmations re-derive instead of trusting.
#
# Chronology still did not say the blocks were the same blocks:
# one faucet transaction confirmed at two heights (its two
# outputs in two different blocks), and two UTXOs at one height
# under two different block hashes, both summed and counted
# exactly to the stats on both endpoints and read ready -- a
# chain has one block per height and a transaction sits in at
# most one of them (both reproduced 2026-12-14). Block identity
# is now bound wherever statuses meet: within a UTXO set, across
# the two wallets, and between a transaction and its spenders,
# one height names one (hash, time) and one txid names one
# status; a spender input claimed for two outputs refuses too.
#
# Identity still did not say the block is in the best chain: a
# faucet UTXO (or a funding transaction) "confirmed" in an
# invented or orphaned block -- plausible height at or below the
# tip, any hex64 hash -- summed exactly and read ready, because
# nobody asked the endpoint which block its best chain actually
# has at that height (reproduced 2026-12-14). Every distinct
# confirmed (height, hash) is now bound to that endpoint's own
# /block-height/<height> answer; a mismatch (orphan, reorg race,
# invention) fails that endpoint, so it can only block.
#
# Ancestry still did not say the transaction is in that block, or
# that the payload is the transaction: a wholly invented
# transaction -- fake txid, exact agreed inputs/outputs/header --
# "confirmed" under a real best-chain block hash read ready,
# because the contents were never hashed and no inclusion proof
# was ever checked (reproduced 2026-12-14). tx_status now also
# fetches the raw transaction (/tx/<txid>/hex) and requires its
# stripped serialization to hash to the txid asked for and to
# carry exactly the version/locktime/inputs/outputs/size/weight
# the JSON payload claims, and for a confirmed transaction the
# Electrum-format merkle proof (/tx/<txid>/merkle-proof) folded
# to the merkle root of the block header (/block/<hash>/header),
# whose double-SHA256 must be the claimed block hash and whose
# timestamp must be the claimed block time. An unspent claim is
# an absence and no proof can bind it -- corroboration is what
# stands there.
#
# Contents and inclusion still left the prevouts as pure claim:
# prevout scripts and values are not in the raw transaction, so
# inflating the funding prevout by 100,000 sats and the fee by
# the same amount re-derived exactly and read ready -- the fee
# the operator would book was whatever the endpoints said the
# spent coins were worth (reproduced 2026-12-14). Every input's
# prevout is now bound to the previous transaction's own raw
# contents (/tx/<prev_txid>/hex must hash to the prev txid and
# its named output must carry exactly the claimed script and
# value); given this transaction's inclusion, consensus already
# fixes those outputs, so a mismatch is an endpoint invention
# and fails that endpoint.
#
# The UTXO set itself was still pure claim one level down:
# ancestry bound the block hash, but an invented faucet txid
# carrying exactly the funding need, "confirmed" under a real
# best-chain hash and summing exactly to both endpoints' stats,
# read ready -- the funding PSBT would be built on a coin no
# transaction ever created (reproduced 2026-12-14). Every UTXO
# (confirmed and mempool) is now bound to its transaction's raw
# contents: /tx/<txid>/hex must hash to the claimed txid and its
# named output must pay exactly this address's script exactly
# the claimed value; a confirmed UTXO must also carry the merkle
# proof folding to the claimed block header, as tx_status
# already required of a transaction. That a UTXO is still
# unspent remains an absence no proof can bind -- corroboration
# and the stats reconciliation stand there.
#
# The spender claim was still pure claim in the other direction:
# an invented spender txid (mempool, vin 0) against the funding
# output read corroborated on both endpoints, so "the CET spent
# the vault" -- or "something spent it, here is the txid to
# chase" -- could name a transaction that spends nothing at all
# (reproduced 2026-12-14). Every claimed spender is now bound
# to its own raw contents: /tx/<spender>/hex must hash to the
# spender txid and its named input must spend exactly this
# outpoint; a confirmed spender must also prove inclusion in
# its claimed block, as the transaction itself must. That an
# output is unspent remains an absence corroboration stands on.
#
# Contents and inclusion still did not say a listed UTXO is
# unspent: a confirmed coin carrying exactly the funding need
# read ready while the same endpoints' own /tx/<txid>/outspends
# said a mempool transaction already spends it -- a stale UTXO
# index (or a mempool spend the index has not folded in) would
# green-light a funding PSBT built on a coin already gone
# (reproduced 2026-12-14). Every listed UTXO must now also read
# unspent in its own transaction's outspends on that endpoint;
# a spent answer contradicts the UTXO list and fails that
# endpoint, so it can only block. Unspent remains an absence no
# proof can bind -- this binds the endpoint to itself, and
# corroboration stands on the rest.
#
# Contents, inclusion, and unspent still did not say a listed
# coin can be spent yet: a coinbase UTXO carrying exactly the
# funding need, confirmed 51 blocks deep with contents, inclusion,
# and unspent all bound, read ready -- but consensus rejects a
# spend of a coinbase output until the spending block sits at
# least COINBASE_MATURITY (100) heights above its creation block
# (bad-txns-premature-spend-of-coinbase), so the funding PSBT
# would be built on a coin no node accepts yet (reproduced
# 2026-12-14). A confirmed coinbase UTXO must now carry at least
# 100 confirmations against that endpoint's own tip (the next
# block is then a legal spending height), and a coinbase-shaped
# transaction listed as a mempool UTXO refuses outright -- a
# coinbase exists only inside a block. Ordinary faucet coins are
# unaffected: maturity is a coinbase rule, not a confirmation
# rule for every payment.
#
# Header binding still did not say the locktime had been
# reached: a refund-shaped transaction -- agreed maturity
# locktime, sequence 0xfffffffe, exact inputs and outputs --
# "confirmed" a hundred blocks BEFORE its locktime height read
# ready, because nobody judged the claimed block against the
# locktime the header binding had just pinned (reproduced
# 2026-12-14). Consensus never mines a non-final transaction:
# with any sequence below SEQUENCE_FINAL, a height-type
# locktime (below 500,000,000) must sit below the block height
# (it is the last invalid height), and a timestamp-type
# locktime must sit below the block's median time past, which
# the header timestamp itself must exceed -- so a timestamp
# locktime at or above the claimed block time is non-final in
# that block too. Every confirmed transaction this view binds
# (the transaction itself, a claimed spender, a listed UTXO's
# transaction) must now be final in its claimed block; a
# locktime-0 or all-final-sequence transaction is unaffected,
# and a mempool transaction is not judged -- not yet final is
# exactly what mempool means.
#
# Finality still did not say the raw transaction is one
# consensus accepts at all: a listed UTXO's transaction spending
# the same prevout twice, a coinbase-shaped input beside an
# ordinary one, a coinbase with an empty scriptSig, and a
# transaction whose outputs total more than the whole supply
# (the wallet's 241,111 sats beside a second output of
# MAX_MONEY) all read ready (reproduced 2026-12-14) -- the JSON
# payload path already refused some of these shapes, but the
# raw-only paths (a UTXO's, a spender's, a prevout's
# transaction) never judged them. parse_raw_tx now applies the
# context-free CheckTransaction rules to every raw transaction
# this view binds: no duplicate inputs
# (bad-txns-inputs-duplicate, CVE-2018-17144), a null prevout
# only as the sole coinbase input (bad-txns-prevout-null), a
# coinbase scriptSig of 2..100 bytes
# (bad-cb-length), and outputs totalling at most MAX_MONEY
# (bad-txns-txouttotal-toolarge).
#
# Validity still did not say the serialization is one a node
# can even read, or that the transaction fits a block: counts
# and lengths written in a non-canonical CompactSize form
# (input count 1 as fd0100, output count 1 as fe01000000), a
# stripped transaction over 1,000,000 bytes (sixty 20,000-byte
# output scripts), and a segwit transaction whose weight
# exceeds the whole block weight all parsed and could read
# ready (reproduced 2026-12-14). Bitcoin Core's
# ReadCompactSize rejects every non-canonical encoding at
# deserialization, CheckTransaction rejects a stripped size
# whose quadruple exceeds MAX_BLOCK_WEIGHT
# (bad-txns-oversize), and no block can contain a transaction
# heavier than MAX_BLOCK_WEIGHT itself. parse_raw_tx now
# enforces all three on every raw transaction it binds.
#
# Validity still did not say a coinbase sits in the block it
# claims: since BIP 34 -- enforced on Signet from the block
# after genesis -- a coinbase scriptSig must open with the
# minimally encoded push of its own block height (OP_1..OP_16
# at heights 1..16), so a coinbase committing height 335,000
# claimed confirmed at 335,200, mature and inclusion-bound,
# read ready although no block at 335,200 contains it
# (reproduced 2026-12-14). Every confirmed coinbase this view
# binds (a listed UTXO's transaction, the transaction itself)
# must now commit exactly its claimed height
# (bad-cb-height); the genesis block is exempt, as BIP 34
# never applies to it. A prevout's coinbase is not judged --
# its height is not fetched -- and a spender cannot be a
# coinbase at all, since it spends an outpoint.
#
# Value conservation still did not say the spend itself is one
# consensus accepts: a listed UTXO's transaction spending a
# P2WPKH prevout in legacy serialization with no witness at
# all, and the transaction itself spending one under a
# one-item witness, both read ready (reproduced 2026-12-14) --
# scriptSig and witness were never judged against the prevout
# script they spend. BIP 141/341 bind that shape: a native
# witness program requires an exactly empty scriptSig and its
# version's witness (v0 20-byte: exactly two items of at most
# 520 bytes; v0 32-byte: a witnessScript of at most 10,000
# bytes under stack items of at most 520; v0 other lengths
# fail outright; v1 32-byte Taproot: a non-empty witness), a
# P2SH prevout whose scriptSig is a single push of a witness
# program is the nested form of the same rules, and every
# other prevout requires an empty witness field. A coinbase
# carrying witness serialization must carry exactly the
# single 32-byte witness reserved value. Every input whose
# prevout script this view binds -- the transaction's own, a
# listed UTXO transaction's, a claimed spender's -- is now
# judged; a prevout transaction's own inputs are not, as their
# prevouts are not fetched. Signature validity itself is not
# judged here: shape is necessary, not sufficient, and the
# inclusion proof is what places the transaction in a block.
#
# The Taproot shape was the weakest of those: any non-empty
# witness passed, so a claimed spender of the funding output
# under a one-byte witness -- or a 63-byte "signature", or a
# two-item stack whose control block is ten bytes -- read
# corroborated, although BIP 341 defines the stack exactly
# (reproduced 2026-12-14). The native v1 32-byte stack is now
# judged in full shape: an annex (at least two items, the
# last opening 0x50) is set aside first; one remaining item
# is the key path and must be a 64-byte signature or a
# 65-byte one whose sighash byte is a defined non-default
# type; two or more remaining items are the script path and
# the last must be a control block of 33 + 32m bytes with
# m at most 128. The same check also refused a P2SH-wrapped
# v1 program spent with an empty witness, which BIP 341
# leaves unencumbered (only the native form carries the
# rules) -- an over-refusal, now corrected. Signature and
# control-block commitment validity are still not judged.
#
# Shape still did not bind the witness contents to the
# program they spend: a P2WPKH prevout spent under a public
# key whose HASH160 is not the program, a P2WSH prevout whose
# witnessScript does not SHA256 to the program, and a P2SH
# prevout whose redeemScript does not HASH160 to the script
# hash (or whose scriptSig is not push-only at all) all read
# ready (reproduced 2026-12-14), although BIP 141/16 make
# those hashes the whole commitment -- a spend revealing
# contents that do not hash to the prevout is in no block.
# The v0 witness contents and the P2SH redeemScript (the last
# item of a push-only scriptSig; exactly one push when the
# redeemScript is itself a witness program) are now hash-bound
# to the prevout, nested forms included. Signature validity
# and the Taproot control-block commitment are still not
# judged.
#
# Hash binding still did not judge the sizes consensus caps:
# a P2SH prevout spent revealing a 600-byte redeemScript whose
# HASH160 is exactly the script hash, a P2PKH prevout spent
# under a scriptSig pushing 600 bytes, and a Taproot
# script-path spend whose initial stack carries a 600-byte
# item all read ready (reproduced 2026-12-14), although no
# stack element may exceed MAX_SCRIPT_ELEMENT_SIZE (520
# bytes, SCRIPT_ERR_PUSH_SIZE -- which is also why a
# redeemScript, pushed as one element, caps at 520), and a
# scriptSig or a legacy scriptPubKey over MAX_SCRIPT_SIZE
# (10,000 bytes, SCRIPT_ERR_SCRIPT_SIZE) fails before it
# executes. Every bound spend is now judged: scriptSig and
# prevout scriptPubKey at most 10,000 bytes, every scriptSig
# push and P2SH push at most 520, and a Taproot script-path
# initial stack item at most 520 -- the last only for a
# tapscript leaf (0xc0) carrying no OP_SUCCESSx opcode,
# since BIP 342 lets OP_SUCCESSx succeed before the size
# check and other leaf versions are unencumbered. Output
# scripts are not judged: creating one over 10,000 bytes is
# consensus-valid, only spending it fails, and the spend is
# what this view binds.
#
# Size binding still judged only the containers, not the
# scripts consensus executes: a prevout scriptPubKey pushing
# 600 bytes (or carrying a truncated push, or 202 non-push
# operations), a scriptSig of 202 OP_NOPs, a P2WSH
# witnessScript pushing 600 bytes, and a tapscript pushing
# 600 bytes all read ready (reproduced 2026-12-14), although
# EvalScript refuses a push over 520 bytes and a truncated
# push in every script it runs -- scriptSig, scriptPubKey,
# redeemScript, witnessScript, tapscript -- executed branch
# or not, and caps a legacy/SegWit-v0 script at 201 non-push
# operations (SCRIPT_ERR_OP_COUNT; tapscript is exempt, and
# an OP_SUCCESSx opcode anywhere in it succeeds before any
# of these checks). Every executed script of a bound spend
# is now judged on exactly those terms.
#
# Executed-script binding still judged only sizes, not
# whether the script can execute at all: a scriptSig
# carrying OP_CAT, a scriptPubKey carrying a lone OP_ENDIF
# or a top-level OP_RETURN/OP_RESERVED, and a witnessScript
# carrying OP_VERIF all read ready (reproduced 2026-12-14).
# EvalScript refuses the fifteen disabled opcodes and
# OP_VERIF/OP_VERNOTIF before it asks whether the branch
# executes, refuses an OP_ELSE/OP_ENDIF with no open
# conditional and a conditional left open at the end
# (SCRIPT_ERR_UNBALANCED_CONDITIONAL), and fails a
# top-level -- therefore certainly executed -- OP_RETURN,
# OP_RESERVED, OP_VER, or OP_RESERVED1/2. In tapscript the
# disabled and reserved opcodes are OP_SUCCESSx and succeed
# before any of this (the caller already sets such a leaf
# aside), OP_VERIF/OP_VERNOTIF and the unbalanced-
# conditional rule still bind, and OP_CHECKMULTISIG(VERIFY)
# is disabled there (BIP 342), so a top-level one fails.
# The same opcode inside a conditional branch is not
# judged: whether that branch executes is the stack's
# business, and shape stays necessary, not sufficient.
#
# Never-executable binding still did not count the stack: a
# legacy prevout spent under a scriptSig of 1,001 OP_0 pushes,
# a P2SH prevout under 1,001 pushes ending in its redeemScript,
# a Taproot script-path spend carrying 1,001 initial stack
# items, and a P2WSH spend whose 1,000 initial items sit under
# a push-only witnessScript all read ready (reproduced
# 2026-12-14), although EvalScript refuses a stack plus
# altstack over MAX_STACK_SIZE (1,000 elements,
# SCRIPT_ERR_STACK_SIZE) after every opcode, and BIP 342
# extends that cap to the tapscript initial stack itself
# (OP_SUCCESSx still succeeding before it). Every bound spend
# is now judged where the count is certain without executing:
# a push-opcodes-only scriptSig, redeemScript, scriptPubKey,
# witnessScript, or tapscript whose pushes carry its known
# initial stack over 1,000, a P2SH scriptSig of over 1,000
# pushes, and a tapscript initial stack over 1,000 items. A
# script carrying any other opcode is not counted: what it
# drops or duplicates is execution's business, and shape
# stays necessary, not sufficient.
#
# Stack-size binding still did not judge the stack a spend
# ends with: a legacy prevout whose scriptPubKey is OP_0, an
# empty scriptPubKey under an empty scriptSig, a P2WSH spend
# whose empty witnessScript sits over two initial items (or
# whose OP_1 witnessScript sits over one), a tapscript OP_1
# over one initial item, and a future-version witness
# program of all zero bytes all read ready (reproduced
# 2026-12-14), although consensus ends every spend on a true
# top item (SCRIPT_ERR_EVAL_FALSE) and BIP 141/342 require
# SegWit-v0 and tapscript execution to leave exactly one
# true item (SCRIPT_ERR_CLEANSTACK), while BIP 141 fails
# every witness program whose CastToBool value is zero --
# empty, all-zero, or negative-zero (a trailing 0x80). Every
# bound spend is now judged where the final stack is certain
# without executing: a push-opcodes-only scriptSig,
# scriptPubKey, redeemScript, witnessScript, or tapscript
# over its known initial stack, a push-only scriptPubKey or
# redeemScript ending in a false item whatever sits below
# it, and the witness program's own CastToBool value. A
# script carrying any other opcode is not judged: what it
# leaves is execution's business, and shape stays necessary,
# not sufficient.
#
# The payload bytes must also determine one balance: the endpoint
# JSON was parsed last-wins on duplicate names, so a payload
# carrying an empty "chain_stats" first and a funded one second
# read ready at exactly 241,111 sats (reproduced 2026-12-13)
# while a first-wins reader audits an empty wallet -- and both
# endpoints serving the same ambiguous bytes would corroborate
# the funded reading. Duplicate names at any depth and the
# non-JSON constants NaN/Infinity now refuse at fetch time, the
# same strict load the ledger and the oracle registry already
# use; the endpoint counts as not answering, never as funded.
#
# Property verification (scripts/verify_chainview_properties.py,
# 2026-12-17) found the remaining shape leaks, all reproduced
# before the fix: nesting deep enough to exhaust the JSON
# parser leaked RecursionError from inside the body cap; only
# the confirmed balance was supply-bound, so a mempool (or
# confirmed-plus-mempool) balance above the whole supply, and
# a UTXO set summing above it, parsed clean; the coinbase
# marker 0xFFFFFFFF passed as a real vout; a transaction
# weight above four times its size (impossible under BIP 141)
# parsed; one endpoint listed twice with a trailing slash was
# two sources, and malformed endpoint lists or wallet mappings
# leaked TypeError/ValueError instead of refusing; outspends
# accepted a bool/float output count, an unvalidated txid and
# a spender vin past the input cap; a merkle proof accepted
# equal-valued type flips of the block height and leaked
# KeyError/ValueError on an unvalidated status or txid; and
# address_from_script named a payee for non-canonical hex
# (spaces, uppercase) bytes.fromhex tolerates. Each now
# refuses as ChainViewError (or names no payee), with
# regression tests; lifetime funded/spent sums stay unbounded,
# because coins revisit an address.

import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.request

_DEFAULT_ENDPOINTS = (
    ("blockstream.info", "https://blockstream.info/signet/api"),
    ("mempool.space", "https://mempool.space/signet/api"),
    ("rbitcoin.space", "https://rbitcoin.space/signet/api"),
)


def _configured_endpoints():
    """Explorer endpoints, overridable without editing code.

    SFD_CHAINVIEW_ENDPOINTS="label=https://host/api,label2=..."
    replaces the whole set (an operator running their own
    explorers, or a mirror, names them here). A malformed value
    refuses loudly rather than silently reading the defaults:
    quietly corroborating against hosts the operator did not
    choose is exactly what this module exists to prevent. The
    defaults stay the real public Signet explorers on purpose
    (the documented WP6 roll reads them; a placeholder default
    would break it) -- declared residue in
    docs/c7-sweeps-and-closings-2026-12-17.md.
    """
    raw = os.environ.get("SFD_CHAINVIEW_ENDPOINTS")
    if not raw:
        return _DEFAULT_ENDPOINTS
    endpoints = []
    for part in raw.split(","):
        label, sep, url = part.partition("=")
        if not sep or not label.strip() or not url.strip().startswith("https://"):
            raise ValueError(
                "SFD_CHAINVIEW_ENDPOINTS entries must be "
                f"label=https://... , got {part!r}")
        endpoints.append((label.strip(), url.strip().rstrip("/")))
    if len({label for label, _ in endpoints}) != len(endpoints):
        raise ValueError("SFD_CHAINVIEW_ENDPOINTS labels must be distinct")
    return tuple(endpoints)


ENDPOINTS = _configured_endpoints()

# Corroboration quorum: at least this many independent endpoints
# must answer validly (and agree, where agreement is judged) before
# any view reads corroborated/ready. Two agreeing sources is the
# assurance the gate always required; with three configured
# endpoints, one silent host no longer blocks WP5, while a lone
# answer or any disagreement still does.
MIN_CORROBORATING_SOURCES = 2

# Public Signet addresses from WP1_ENVIRONMENT.md (testnet only, no
# value, no private material). Overridable from the CLI.
DEFAULT_ADDRESSES = {
    "sfd-user": "tb1qg2zq3lc0jrzmsyq0wtrw59l775nvpx9kwl4sy2",
    "sfd-hp": "tb1q297wdy88t4d3k0a5cmgzlnl0hey7cftxkcrly6",
}

COLLATERAL_SATS_PER_WALLET = 111_111 + 120_000  # SATUSD + SATEUR
FEE_BUDGET_SATS = 10_000
FUNDING_NEED_SATS = COLLATERAL_SATS_PER_WALLET + FEE_BUDGET_SATS  # 241,111

# No address can hold more than the whole supply, on Signet either.
MAX_MONEY_SATS = 21_000_000 * 100_000_000

# Consensus coinbase maturity: a coinbase output is spendable
# only in a block at least this many heights above its creation
# block, i.e. once it carries this many confirmations the next
# block may spend it.
COINBASE_MATURITY = 100

# nLockTime below this is a block height, at or above it a Unix
# timestamp; SEQUENCE_FINAL on every input disables it entirely.
LOCKTIME_THRESHOLD = 500_000_000
SEQUENCE_FINAL = 0xFFFFFFFF

# Consensus block weight limit (BIP 141): no block -- and so
# no transaction in one -- weighs more than this, and
# CheckTransaction caps the stripped size at a quarter of it.
MAX_BLOCK_WEIGHT = 4_000_000

# Consensus script limits (legacy / SegWit v0 execution, and
# the Tapscript initial stack): a script over MAX_SCRIPT_SIZE
# fails before executing (SCRIPT_ERR_SCRIPT_SIZE), no stack
# element -- a scriptSig push, a P2SH redeemScript, a witness
# stack item -- and no push inside an executed script exceeds
# MAX_SCRIPT_ELEMENT_SIZE (SCRIPT_ERR_PUSH_SIZE), and a
# legacy/SegWit-v0 script carries at most MAX_OPS_PER_SCRIPT
# non-push operations, opcodes above OP_16
# (SCRIPT_ERR_OP_COUNT; tapscript exempt), and the stack plus
# altstack never exceed MAX_STACK_SIZE elements after an
# opcode (SCRIPT_ERR_STACK_SIZE; BIP 342 extends the cap to
# the tapscript initial stack).
MAX_SCRIPT_SIZE = 10_000
MAX_SCRIPT_ELEMENT_SIZE = 520
MAX_OPS_PER_SCRIPT = 201
MAX_STACK_SIZE = 1_000


class ChainViewError(Exception):
    pass


# Bech32/bech32m (BIP 173/350) decoding, just enough to prove an
# address is a checksum-valid Signet witness address before it is
# put in an API URL or counted toward the funding gate.
_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32_CONST = 1
_BECH32M_CONST = 0x2BC830A3


def _bech32_polymod(values):
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ value
        for i, gen in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA,
                                 0x3D4233DD, 0x2A1462B3)):
            if (top >> i) & 1:
                chk ^= gen
    return chk


def _convertbits(data, frombits, tobits):
    acc = bits = 0
    out = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            out.append((acc >> bits) & maxv)
    if bits >= frombits or ((acc << (tobits - bits)) & maxv):
        return None
    return out


def validate_signet_address(address):
    """Return `address` if it is a canonical Signet witness address.

    Lowercase tb1 only (the WP1 wallets are P2WPKH; P2WSH and P2TR
    shapes are accepted, nothing else): witness v0 must carry the
    bech32 checksum and a 20- or 32-byte program, v1 the bech32m
    checksum and a 32-byte program. Raises ChainViewError otherwise
    -- a mainnet address, a typo'd checksum, or a string shaped
    like a URL path must never reach the API or the gate.
    """
    if not isinstance(address, str) or address != address.lower() \
            or not address.startswith("tb1") or len(address) > 90:
        raise ChainViewError(f"not a Signet tb1 address: {address!r}")
    data = []
    for char in address[3:]:
        value = _BECH32_CHARSET.find(char)
        if value < 0:
            raise ChainViewError(
                f"bad bech32 character in address: {address!r}")
        data.append(value)
    if len(data) < 6:
        raise ChainViewError(f"address too short: {address!r}")
    hrp_expand = [ord(c) >> 5 for c in "tb"] + [0] \
        + [ord(c) & 31 for c in "tb"]
    checksum = _bech32_polymod(hrp_expand + data)
    version = data[0]
    program = _convertbits(data[1:-6], 5, 8)
    if program is None:
        raise ChainViewError(f"bad witness program: {address!r}")
    if version == 0 and checksum == _BECH32_CONST \
            and len(program) in (20, 32):
        return address
    if version == 1 and checksum == _BECH32M_CONST \
            and len(program) == 32:
        return address
    raise ChainViewError(
        f"not a v0/v1 Signet witness address: {address!r}")


def strict_json_loads(text, what="endpoint payload"):
    """Parse endpoint JSON refusing duplicate names and constants.

    Python's default parser is last-wins on duplicate object
    names and accepts NaN/Infinity (RFC 8259 section 4 leaves
    duplicate behaviour unpredictable). A funding verdict must
    be a function of the bytes both endpoints served, not of
    which pair a parser kept, so ambiguity is a ChainViewError
    -- the endpoint did not answer validly.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ChainViewError(
                    f"{what} carries duplicate key {key!r}; "
                    "refusing an ambiguous payload")
            obj[key] = value
        return obj

    def no_constants(name):
        raise ChainViewError(
            f"{what} carries non-JSON constant {name}; refusing")

    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except ChainViewError:
        raise
    except (ValueError, TypeError, RecursionError) as exc:
        # Nesting deep enough to exhaust the parser fits well
        # inside the body caps; it is a bad payload, not a
        # crash of the gate.
        raise ChainViewError(f"{what} is not valid JSON: {exc}") from exc


# Live address payload measured 2026-12-14: 272 bytes from both
# endpoints. The shape is fixed (two stat blocks), so 64 KiB is
# generous headroom, not a tight fit.
MAX_RESPONSE_BYTES = 64 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirect is a different answerer than the endpoint named in
    # "sources"; refusing surfaces as an HTTPError, i.e. that
    # endpoint did not answer.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)

# Explicit client identity for every read (see the header note):
# rbitcoin.space 403s urllib's default Python-urllib agent.
FETCH_USER_AGENT = "sfd-prototype/0.1 (Signet chain view)"

# Bounded retry for transient transport failures only (see the
# header note): mempool.space times out intermittently from this
# VM, and one timed-out read must not fail the whole endpoint.
# Three attempts total, short backoff between them; the per-attempt
# timeout, body cap, and URL pinning are unchanged, so the worst
# case for one read is attempts * timeout plus the backoffs.
FETCH_ATTEMPTS = 3
FETCH_BACKOFF_SECONDS = (0.5, 1.5)
# 429 (rate-limited) and 5xx (the endpoint or its proxy is having
# a moment) may answer on a retry; every other HTTP status --
# including the 3xx a refused redirect surfaces as -- is an answer
# and never retries.
_TRANSIENT_HTTP_CODES = frozenset({429, 500, 502, 503, 504})


def _is_transient_fetch_error(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in _TRANSIENT_HTTP_CODES
    # URLError covers DNS/connect/TLS failures; OSError covers
    # socket timeouts and resets mid-body; HTTPException covers a
    # connection dropped or truncated mid-response. ChainViewError
    # (pinning, cap, slow-drip deadline) is deliberately absent:
    # those are answers, not accidents.
    return isinstance(exc, (urllib.error.URLError, OSError,
                            http.client.HTTPException))


def _fetch_bytes_once(url, timeout, max_bytes):
    deadline = time.monotonic() + timeout
    request = urllib.request.Request(
        url, headers={"User-Agent": FETCH_USER_AGENT})
    with _OPENER.open(request, timeout=timeout) as resp:
        if resp.geturl() != url:
            raise ChainViewError(
                f"endpoint answered from {resp.geturl()!r}, "
                f"not {url!r}; refusing")
        chunks, total = [], 0
        while True:
            if time.monotonic() > deadline:
                raise ChainViewError(
                    f"endpoint body exceeded {timeout}s total; "
                    "refusing a slow-drip answer")
            chunk = resp.read1(8192) if hasattr(resp, "read1") \
                else resp.read(8192)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ChainViewError(
                    f"endpoint body over {max_bytes} bytes; "
                    "refusing")
            chunks.append(chunk)
    return b"".join(chunks)


def _fetch_bytes(url, timeout=15, max_bytes=MAX_RESPONSE_BYTES,
                 attempts=FETCH_ATTEMPTS):
    if not isinstance(attempts, int) or isinstance(attempts, bool) \
            or attempts < 1:
        raise ChainViewError(
            f"fetch attempts must be a positive integer, "
            f"got {attempts!r}")
    for attempt in range(attempts):
        try:
            return _fetch_bytes_once(url, timeout, max_bytes)
        except Exception as exc:
            if attempt + 1 >= attempts \
                    or not _is_transient_fetch_error(exc):
                raise
            backoff = FETCH_BACKOFF_SECONDS[
                min(attempt, len(FETCH_BACKOFF_SECONDS) - 1)]
            if backoff > 0:
                time.sleep(backoff)


def _fetch_text(url, timeout=15, max_bytes=MAX_RESPONSE_BYTES):
    # /block-height/<height> answers plain text (a bare hash),
    # not JSON; it gets the same pinning, cap, and deadline.
    try:
        return _fetch_bytes(url, timeout, max_bytes).decode(
            "utf-8").strip()
    except UnicodeDecodeError as exc:
        raise ChainViewError(f"endpoint body is not UTF-8: {exc}") \
            from exc


def _fetch_json(url, timeout=15, max_bytes=MAX_RESPONSE_BYTES):
    try:
        text = _fetch_bytes(url, timeout, max_bytes).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ChainViewError(f"endpoint body is not UTF-8: {exc}") \
            from exc
    return strict_json_loads(text)


def _balance(stats):
    return stats["funded_txo_sum"] - stats["spent_txo_sum"]


def parse_address_stats(payload, address):
    """Validate an Esplora /address payload; return the balance view.

    Fail closed on any shape surprise: a malformed or mismatched
    payload must never read as a zero (or funded) balance.
    """
    validate_signet_address(address)
    if not isinstance(payload, dict) or payload.get("address") != address:
        raise ChainViewError(f"address payload mismatch for {address}")
    view = {}
    for key in ("chain_stats", "mempool_stats"):
        stats = payload.get(key)
        if not isinstance(stats, dict):
            raise ChainViewError(f"missing {key} for {address}")
        for field in ("funded_txo_count", "funded_txo_sum",
                      "spent_txo_count", "spent_txo_sum", "tx_count"):
            value = stats.get(field)
            if not isinstance(value, int) or isinstance(value, bool) \
                    or value < 0:
                raise ChainViewError(
                    f"bad {key}.{field}={value!r} for {address}")
        # Sums travel in outputs inside transactions: a positive
        # sum with zero outputs, or outputs with zero transactions,
        # is a shape no chain produces.
        for side in ("funded", "spent"):
            if stats[f"{side}_txo_sum"] > 0 \
                    and stats[f"{side}_txo_count"] == 0:
                raise ChainViewError(
                    f"{key}.{side}_txo_sum without outputs "
                    f"for {address}")
            if stats[f"{side}_txo_count"] > 0 \
                    and stats["tx_count"] == 0:
                raise ChainViewError(
                    f"{key}.{side}_txo_count without transactions "
                    f"for {address}")
        view[key] = stats
    chain, mempool_stats = view["chain_stats"], view["mempool_stats"]
    # Confirmed spends cannot exceed confirmed funding; a payload
    # claiming otherwise is not a balance, it is a broken endpoint.
    # (Mempool spends may exceed mempool funding -- they spend
    # confirmed coins -- so only the chain side is held to this.)
    if chain["spent_txo_sum"] > chain["funded_txo_sum"] \
            or chain["spent_txo_count"] > chain["funded_txo_count"]:
        raise ChainViewError(
            f"chain spent exceeds funded for {address}")
    # Across both views nothing can be spent that never funded the
    # address: mempool spends draw on confirmed coins plus mempool
    # funding, never on more than the two together.
    for field in ("txo_count", "txo_sum"):
        if chain[f"spent_{field}"] + mempool_stats[f"spent_{field}"] \
                > chain[f"funded_{field}"] \
                + mempool_stats[f"funded_{field}"]:
            raise ChainViewError(
                f"total spent {field} exceeds funded for {address}")
    confirmed = _balance(chain)
    if confirmed > MAX_MONEY_SATS:
        raise ChainViewError(
            f"confirmed balance above total supply for {address}")
    mempool = _balance(mempool_stats)
    # The projected balance is supply-bound too: lifetime
    # funded/spent sums may exceed the supply (coins revisit
    # an address), but confirmed plus mempool net is coins
    # held at once, and no address holds more than exist.
    if confirmed + mempool > MAX_MONEY_SATS:
        raise ChainViewError(
            f"confirmed plus mempool balance above total "
            f"supply for {address}")
    return {
        "address": address,
        "confirmed_sats": confirmed,
        "mempool_sats": mempool,
        "tx_count": chain["tx_count"],
        "confirmed_utxo_count": chain["funded_txo_count"]
        - chain["spent_txo_count"],
        "mempool_tx_count": mempool_stats["tx_count"],
        "funding_need_sats": FUNDING_NEED_SATS,
        "shortfall_sats": max(0, FUNDING_NEED_SATS - confirmed),
        "ready": confirmed >= FUNDING_NEED_SATS,
    }


def address_status(address, fetch=_fetch_json, endpoints=ENDPOINTS):
    """Conservative balance view across every endpoint that answers.

    All endpoints are asked; the returned view is the one with the
    lowest confirmed balance (ties keep endpoint order), so an
    endpoint claiming funds the others do not see cannot green-light
    WP5 on its own. "source" names that conservative endpoint and
    "sources" carries every answering endpoint's confirmed figure
    for re-derivation. "ready" additionally requires a quorum of
    MIN_CORROBORATING_SOURCES endpoints to have answered validly
    ("corroborated"):
    a lone answer reports balance and shortfall but never reads
    ready, and "endpoint_errors" names who did not answer. Raises
    ChainViewError listing every failure when none answers validly
    (never fabricates a zero), and when the endpoint list itself
    repeats a label or a base (one endpoint twice is not two).
    """
    validate_signet_address(address)
    endpoints = _check_endpoints(endpoints)
    errors, views = [], []
    for label, base in endpoints:
        try:
            view = parse_address_stats(fetch(f"{base}/address/{address}"),
                                       address)
        except Exception as exc:  # network, HTTP, JSON, shape
            errors.append(f"{label}: {exc}")
            continue
        view["source"] = label
        views.append(view)
    if not views:
        raise ChainViewError(
            f"no Signet API answered for {address} "
            f"({'; '.join(errors)})")
    conservative = min(views, key=lambda v: v["confirmed_sats"])
    conservative["sources"] = {v["source"]: v["confirmed_sats"]
                               for v in views}
    conservative["corroborated"] = \
        len(views) >= MIN_CORROBORATING_SOURCES
    conservative["endpoint_errors"] = errors
    conservative["ready"] = conservative["corroborated"] \
        and conservative["confirmed_sats"] >= FUNDING_NEED_SATS
    return conservative


def funding_status(addresses=None, fetch=_fetch_json, endpoints=ENDPOINTS):
    """WP5 funding gate: both wallets ready on confirmed funds.

    Exactly the sfd-user and sfd-hp roles, at two distinct Signet
    addresses, checked before any network call: one address in
    both roles counts its balance twice, and an empty or
    single-wallet mapping is vacuously ready under all().
    """
    addresses = _validate_wallet_roles(
        DEFAULT_ADDRESSES if addresses is None else addresses)
    wallets = {name: address_status(addr, fetch=fetch, endpoints=endpoints)
               for name, addr in addresses.items()}
    return {"wallets": wallets,
            "ready": all(w["ready"] for w in wallets.values())}


# A faucet-funded wallet can hold many small UTXOs (241,111 sats at
# the 1,000-sat faucet floor is ~241 outputs, ~200 bytes each in
# Esplora shape), so the UTXO read gets a larger -- still bounded --
# cap than the fixed-shape address payload.
MAX_UTXO_RESPONSE_BYTES = 1024 * 1024
MAX_UTXOS = 5_000


def script_pubkey_hex(address):
    """Witness scriptPubKey for a validated Signet address.

    Derived from the address itself (version byte + program push),
    so a UTXO read for the address carries the exact script the
    funding PSBT's witness_utxo needs; nothing is taken on trust
    from the endpoint payload, which does not even carry it.
    """
    validate_signet_address(address)
    data = [_BECH32_CHARSET.find(c) for c in address[3:]]
    version = data[0]
    program = bytes(_convertbits(data[1:-6], 5, 8))
    opcode = 0x00 if version == 0 else 0x50 + version
    return (bytes([opcode, len(program)]) + program).hex()


def _is_hex64(value):
    return isinstance(value, str) and len(value) == 64 and all(
        c in "0123456789abcdef" for c in value)


def _check_block_identity(records, what):
    """One height, one block; one txid, one status.

    `records` is a sequence of (txid, status) with status in the
    canonical parsed shape. A chain has exactly one block per
    height, so two confirmed records at one height must name the
    same hash and time; a transaction sits in at most one block,
    so every record naming one txid must carry the identical
    status (never confirmed here and mempool there). Anything
    else is a view no chain produces, however exactly its sums
    corroborate. Raises ChainViewError.
    """
    by_height, by_txid = {}, {}
    for txid, status in records:
        signature = ((status["block_height"], status["block_hash"],
                      status["block_time"])
                     if status["confirmed"] else None)
        if txid in by_txid and by_txid[txid] != signature:
            raise ChainViewError(
                f"{what}: txid {txid} carries two statuses "
                f"({by_txid[txid]!r} and {signature!r}); one "
                "transaction sits in at most one block")
        by_txid[txid] = signature
        if signature is None:
            continue
        height, block = signature[0], signature[1:]
        if height in by_height and by_height[height] != block:
            raise ChainViewError(
                f"{what}: height {height} names two blocks "
                f"({by_height[height]!r} and {block!r}); one "
                "height is one block")
        by_height[height] = block


def _verify_block_ancestry(fetch, base, label, records):
    """Bind each confirmed (height, hash) to the best chain.

    `records` is a sequence of (height, hash). The endpoint is
    asked /block-height/<height> for every distinct height; its
    answer must be exactly the claimed hash. A confirmed status
    naming a block the endpoint's own best chain does not have
    at that height is an orphan, a reorg race, or an invention,
    and fails that endpoint. Raises ChainViewError.
    """
    for height, block_hash in sorted(set(records)):
        best = fetch(f"{base}/block-height/{height}")
        if not _is_hex64(best) or best != block_hash:
            raise ChainViewError(
                f"{label} best chain at height {height} is "
                f"{best!r}, not the claimed {block_hash}; the "
                "confirmed block is not in its best chain")


def _check_final_in_block(locktime, sequences, status, txid, what):
    """A confirmed transaction must be final in its claimed block.

    Consensus (IsFinalTx) never mines a non-final transaction:
    locktime 0, or SEQUENCE_FINAL on every input, is always
    final; otherwise a height-type locktime is the last invalid
    height and must sit below the block height, and a
    timestamp-type locktime must sit below the median time past
    the header timestamp must exceed, so at or above the claimed
    block time it is non-final in that block. A confirmed status
    violating this is a block no chain produces. Raises
    ChainViewError; mempool statuses are the caller's to skip.
    """
    if locktime == 0 or all(s == SEQUENCE_FINAL for s in sequences):
        return
    if locktime < LOCKTIME_THRESHOLD:
        if locktime >= status["block_height"]:
            raise ChainViewError(
                f"{what} {txid} carries height locktime "
                f"{locktime} but is claimed confirmed at height "
                f"{status['block_height']}; consensus never "
                "mines a transaction before its locktime, so "
                "the claimed block cannot contain it")
    elif locktime >= status["block_time"]:
        raise ChainViewError(
            f"{what} {txid} carries timestamp locktime "
            f"{locktime} but is claimed confirmed in a block "
            f"timestamped {status['block_time']}; the median "
            "time past that block must exceed sits below its "
            "timestamp, so the transaction was not final there")


def _bip34_height_push(height):
    """The scriptSig prefix BIP 34 requires at `height`.

    The minimally encoded serialized CScript of the height:
    OP_1..OP_16 (0x51..0x60) alone at heights 1..16 on chains
    enforcing BIP 34 from genesis (Signet does), otherwise a
    push of the height as a minimal little-endian sign-magnitude
    script number (a trailing 0x00 when the top bit would read
    as the sign).
    """
    if 1 <= height <= 16:
        return bytes([0x50 + height])
    body = height.to_bytes(
        max(1, (height.bit_length() + 8) // 8), "little")
    if len(body) < 0x4C:
        return bytes([len(body)]) + body
    return b"\x4c" + bytes([len(body)]) + body


def _check_coinbase_height(raw_inputs, height, txid, what):
    """A confirmed coinbase must commit its claimed height.

    BIP 34 (bad-cb-height), enforced on Signet from the block
    after genesis: the coinbase scriptSig opens with the
    minimally encoded push of its own block height, so a
    coinbase committing one height claimed confirmed at
    another is in no block at the claimed height, however exact
    its contents, inclusion, and maturity read. The genesis
    block (height 0) is exempt. Non-coinbase inputs are not
    judged. Raises ChainViewError.
    """
    for entry in raw_inputs:
        if not entry.get("coinbase") or height == 0:
            continue
        script_sig = bytes.fromhex(entry["script_sig"])
        push = _bip34_height_push(height)
        if not script_sig.startswith(push):
            raise ChainViewError(
                f"{what} {txid} is a coinbase whose scriptSig "
                f"{entry['script_sig']} does not open with the "
                f"BIP 34 height push {push.hex()} for claimed "
                f"height {height}; consensus rejects it "
                "(bad-cb-height), so no block at that height "
                "contains it")


def parse_utxos(payload, address):
    """Validate an Esplora /address/<addr>/utxo payload.

    Exact writer shape only: a list of {txid, vout, status, value}
    with canonical lowercase txids, no duplicate outpoint, and a
    status that is either exactly {confirmed: false} or carries
    block_height/block_hash/block_time, and block identity
    holds (one height, one block; one txid, one status).
    Anything else is a broken endpoint, never a UTXO set a
    funding PSBT may spend from.
    Returns {"confirmed": [...], "mempool": [...]}, each sorted by
    outpoint; mempool entries carry no block fields.
    """
    validate_signet_address(address)
    if not isinstance(payload, list) or len(payload) > MAX_UTXOS:
        raise ChainViewError(
            f"utxo payload for {address} is not a bounded list")
    seen, confirmed, mempool = set(), [], []
    for entry in payload:
        if not isinstance(entry, dict) \
                or set(entry) != {"txid", "vout", "status", "value"}:
            raise ChainViewError(
                f"utxo entry shape surprise for {address}: {entry!r}")
        txid, vout, value = entry["txid"], entry["vout"], entry["value"]
        if not _is_hex64(txid) \
                or not isinstance(vout, int) or isinstance(vout, bool) \
                or not 0 <= vout < 0xFFFFFFFF \
                or not isinstance(value, int) \
                or isinstance(value, bool) \
                or not 0 <= value <= MAX_MONEY_SATS:
            raise ChainViewError(
                f"bad utxo outpoint/value for {address}: {entry!r}")
        if (txid, vout) in seen:
            raise ChainViewError(
                f"duplicate utxo {txid}:{vout} for {address}")
        seen.add((txid, vout))
        status = entry["status"]
        if not isinstance(status, dict) \
                or not isinstance(status.get("confirmed"), bool):
            raise ChainViewError(
                f"bad utxo status for {address}: {entry!r}")
        base = {"txid": txid, "vout": vout, "value_sats": value}
        if not status["confirmed"]:
            if set(status) != {"confirmed"}:
                raise ChainViewError(
                    f"unconfirmed utxo carries block fields for "
                    f"{address}: {entry!r}")
            mempool.append(base)
            continue
        height = status.get("block_height")
        block_time = status.get("block_time")
        if set(status) != {"confirmed", "block_height", "block_hash",
                           "block_time"} \
                or not isinstance(height, int) \
                or isinstance(height, bool) \
                or not 0 <= height <= 10_000_000 \
                or not _is_hex64(status.get("block_hash")) \
                or not isinstance(block_time, int) \
                or isinstance(block_time, bool) \
                or not 1 <= block_time <= 2**32 - 1:
            raise ChainViewError(
                f"bad confirmed utxo status for {address}: {entry!r}")
        confirmed.append(dict(base, block_height=height,
                              block_hash=status["block_hash"],
                              block_time=block_time))
    _check_block_identity(
        [(u["txid"], {"confirmed": True,
                      "block_height": u["block_height"],
                      "block_hash": u["block_hash"],
                      "block_time": u["block_time"]})
         for u in confirmed]
        + [(u["txid"], {"confirmed": False}) for u in mempool],
        f"utxo set for {address}")
    for side, entries in (("confirmed", confirmed),
                          ("mempool", mempool)):
        if sum(u["value_sats"] for u in entries) > MAX_MONEY_SATS:
            raise ChainViewError(
                f"{side} utxos for {address} sum above the "
                "whole supply; no address holds more coins "
                "than exist")
    key = lambda u: (u["txid"], u["vout"])  # noqa: E731
    return {"confirmed": sorted(confirmed, key=key),
            "mempool": sorted(mempool, key=key)}


def _check_endpoints(endpoints):
    # A non-empty sequence of (label, base) string pairs, no
    # label or base twice -- a trailing slash does not make
    # one endpoint into a second corroborating source.
    if isinstance(endpoints, (str, bytes, dict)) or not endpoints:
        raise ChainViewError(
            f"endpoints must be a non-empty sequence of "
            f"(label, base) pairs, got {endpoints!r}")
    try:
        pairs = [pair if isinstance(pair, (str, bytes, dict))
                 else tuple(pair) for pair in endpoints]
    except TypeError as exc:
        raise ChainViewError(
            f"endpoints must be a sequence of (label, base) "
            f"pairs, got {endpoints!r}") from exc
    if not pairs or any(
            not isinstance(pair, tuple) or len(pair) != 2
           or not all(isinstance(part, str) and part
                      for part in pair)
           for pair in pairs):
        raise ChainViewError(
            f"each endpoint must be a (label, base) pair of "
            f"non-empty strings, got {endpoints!r}")
    labels = [label for label, _ in pairs]
    bases = [base.rstrip("/") for _, base in pairs]
    if len(set(labels)) != len(labels) \
            or len(set(bases)) != len(bases):
        raise ChainViewError(
            f"duplicate endpoint label or base: {endpoints!r}")
    # The caller reads the pairs, not the original iterable:
    # a one-shot generator consumed here must not read as
    # nobody answering there.
    return pairs


def address_utxos(address, fetch=None, endpoints=ENDPOINTS):
    """Corroborated UTXO set for one wallet, for funding_psbt inputs.

    Every endpoint is asked for the address stats, the UTXO set,
    and its tip height; per endpoint the confirmed UTXOs must sum
    and count exactly to its own confirmed balance (funded minus
    spent outputs) and each must sit at or below that endpoint's
    tip, and each confirmed block must be the block that
    endpoint's best chain has at that height, so a set that
    invents or drops an output -- or confirms one in a block
    the chain has not reached, or does not have -- fails that
    endpoint. Every UTXO is also bound to its transaction's raw
    contents (the named output pays this address's script exactly
    the claimed value) and, when confirmed, to the claimed block
    by merkle proof, so an invented txid under a real block hash
    fails that endpoint; and every listed UTXO must read unspent
    in its transaction's outspends on that endpoint, so a coin
    already spent (mempool or confirmed) fails that endpoint
    instead of funding from a stale list, and every listed coin
    must be spendable at that endpoint's tip -- an immature
    coinbase output (under COINBASE_MATURITY confirmations),
    or one whose scriptSig commits a different height than
    claimed (BIP 34), fails that endpoint instead of funding
    from a coin consensus will not let move yet, or that no
    block at the claimed height contains, a confirmed coin's
    transaction must be final in its claimed block (no locktime
    at or above that block), and a non-coinbase coin's
    transaction must conserve value (its inputs, bound to their
    previous transactions' raw contents, cover its outputs)
    under the scriptSig/witness shape and consensus size caps
    those prevout scripts demand (BIP 16/141/341/342).
    Readiness requires
    a quorum of MIN_CORROBORATING_SOURCES endpoints to answer and
    every answering endpoint to agree on the confirmed
    set exactly, with at least one of them having completed the
    binding reads for that set ("bound_sources"): an endpoint
    whose binding routes fail in transport (rbitcoin.space /tx/*
    hangs, 2026-12-15) still corroborates by agreement, but
    agreement with no bound view, a lone
    or disagreeing answer still reports the conservative
    (lowest-sum) set, but never reads ready. Mempool UTXOs are
    the intersection of what answering endpoints see and never
    count toward the need.
    """
    validate_signet_address(address)
    endpoints = _check_endpoints(endpoints)
    if fetch is None:
        def fetch(url):
            if "/block-height/" in url or url.endswith("/header"):
                return _fetch_text(url)
            if url.endswith("/hex"):
                return _fetch_text(
                    url, max_bytes=2 * 4_000_000 + 1024)
            cap = MAX_UTXO_RESPONSE_BYTES if url.endswith("/utxo") \
                else MAX_RESPONSE_BYTES
            return _fetch_json(url, max_bytes=cap)
    errors, views = [], []
    for label, base in endpoints:
        try:
            stats = parse_address_stats(
                fetch(f"{base}/address/{address}"), address)
            utxos = parse_utxos(
                fetch(f"{base}/address/{address}/utxo"), address)
            total = sum(u["value_sats"] for u in utxos["confirmed"])
            if total > MAX_MONEY_SATS \
                    or total != stats["confirmed_sats"]:
                raise ChainViewError(
                    f"{label} utxos sum {total} != confirmed "
                    f"balance {stats['confirmed_sats']} for {address}")
            if len(utxos["confirmed"]) \
                    != stats["confirmed_utxo_count"]:
                raise ChainViewError(
                    f"{label} lists {len(utxos['confirmed'])} "
                    f"confirmed utxos, its own stats imply "
                    f"{stats['confirmed_utxo_count']} for {address}")
            tip = fetch(f"{base}/blocks/tip/height")
            if not isinstance(tip, int) or isinstance(tip, bool) \
                    or not 0 <= tip <= 10_000_000:
                raise ChainViewError(
                    f"{label} tip height is not an integer: "
                    f"{tip!r}")
            for utxo in utxos["confirmed"]:
                if utxo["block_height"] > tip:
                    raise ChainViewError(
                        f"{label} confirms utxo "
                        f"{utxo['txid']}:{utxo['vout']} at height "
                        f"{utxo['block_height']}, above its own "
                        f"tip {tip} for {address}")
            _verify_block_ancestry(
                fetch, base, label,
                [(u["block_height"], u["block_hash"])
                 for u in utxos["confirmed"]])
        except Exception as exc:  # network, HTTP, JSON, shape
            errors.append(f"{label}: {exc}")
            continue
        # Binding reads (/tx/<txid>/hex, merkle proof, header,
        # outspends, prevout hexes) are the expensive half, and an
        # endpoint can serve the light reads while its tx routes
        # hang: rbitcoin.space answers address/utxo/tip/block-height
        # in under a second but /tx/* timed out at 15 s and at 60 s
        # (2026-12-15), so requiring every quorum member to bind
        # made corroboration wait on routes one endpoint does not
        # serve. A transport failure here downgrades this endpoint
        # to agreement-only -- its stats, UTXO set, tip, and block
        # ancestry above still had to be internally consistent --
        # while a validation failure (the endpoint's own tx data
        # contradicting its UTXO list) still kills the endpoint.
        # Readiness below requires at least one fully bound view of
        # the agreed set: the binding proofs are cryptographic
        # (raw tx hashes to the txid, merkle proof folds to the
        # header whose hash both endpoints' ancestry confirmed),
        # so one bound source plus one independent agreeing source
        # is the same two-source assurance as two bound sources;
        # an invented set still needs both endpoints to list it.
        try:
            bound = _bind_utxos(utxos, address, fetch, base, tip)
            views.append({"source": label, "utxos": utxos,
                          "confirmed_sats": total,
                          "tip_height": tip, "bound": True, **bound})
        except Exception as exc:
            # _is_transient_fetch_error is the exact split: timeouts,
            # resets, and HTTP 429/5xx downgrade; a 404 or any other
            # answer (HTTPError is an OSError subclass, so a plain
            # OSError check would downgrade answers too) and every
            # validation failure kill the endpoint.
            if not _is_transient_fetch_error(exc):
                errors.append(f"{label}: {exc}")
                continue
            errors.append(
                f"{label}: binding reads unavailable ({exc}); "
                f"agreement only")
            views.append({"source": label, "utxos": utxos,
                          "confirmed_sats": total,
                          "tip_height": tip, "bound": False,
                          "utxos_bound": 0,
                          "utxo_inclusions_bound": 0,
                          "utxos_unspent_bound": 0,
                          "utxos_mature_bound": 0,
                          "utxos_final_bound": 0,
                          "utxos_value_bound": 0,
                          "utxos_spend_shape_bound": 0})
    if not views:
        raise ChainViewError(
            f"no Signet API answered utxos for {address} "
            f"({'; '.join(errors)})")
    # Lowest confirmed sum wins; on a tie the fully bound view is
    # the conservative one, so the reported bound counts are the
    # proofs actually checked for the reported set.
    conservative = min(views, key=lambda v: (v["confirmed_sats"],
                                             not v["bound"]))
    agree = all(v["utxos"]["confirmed"]
                == views[0]["utxos"]["confirmed"] for v in views)
    bound_sources = [v["source"] for v in views if v["bound"]]
    corroborated = agree \
        and len(views) >= MIN_CORROBORATING_SOURCES \
        and bool(bound_sources)
    if not agree:
        errors.append("endpoints disagree on the confirmed utxo set")
    elif not bound_sources:
        errors.append(
            "no endpoint completed the binding reads; agreement "
            "without one bound view never reads ready")
    mempool_sets = [{(u["txid"], u["vout"]): u
                     for u in v["utxos"]["mempool"]} for v in views]
    common = set(mempool_sets[0])
    for s in mempool_sets[1:]:
        common &= set(s)
    confirmed_sats = conservative["confirmed_sats"]
    return {
        "address": address,
        "script_pubkey_hex": script_pubkey_hex(address),
        "confirmed_utxos": conservative["utxos"]["confirmed"],
        "mempool_utxos": [mempool_sets[0][k] for k in sorted(common)],
        "confirmed_sats": confirmed_sats,
        "funding_need_sats": FUNDING_NEED_SATS,
        "shortfall_sats": max(0, FUNDING_NEED_SATS - confirmed_sats),
        "source": conservative["source"],
        "sources": {v["source"]: v["confirmed_sats"] for v in views},
        "tip_heights": {v["source"]: v["tip_height"] for v in views},
        "utxos_bound": conservative["utxos_bound"],
        "utxo_inclusions_bound":
            conservative["utxo_inclusions_bound"],
        "utxos_unspent_bound":
            conservative["utxos_unspent_bound"],
        "utxos_mature_bound":
            conservative["utxos_mature_bound"],
        "utxos_final_bound":
            conservative["utxos_final_bound"],
        "utxos_value_bound":
            conservative["utxos_value_bound"],
        "utxos_spend_shape_bound":
            conservative["utxos_spend_shape_bound"],
        "corroborated": corroborated,
        "bound_sources": bound_sources,
        "endpoint_errors": errors,
        "ready": corroborated and confirmed_sats >= FUNDING_NEED_SATS,
    }


def _validate_wallet_roles(addresses):
    if not isinstance(addresses, dict) \
            or set(addresses) != set(DEFAULT_ADDRESSES):
        raise ChainViewError(
            "funding gate needs exactly the sfd-user and sfd-hp "
            f"wallets, got {list(addresses) if isinstance(addresses, dict) else addresses!r}")
    for addr in addresses.values():
        validate_signet_address(addr)
    if addresses["sfd-user"] == addresses["sfd-hp"]:
        raise ChainViewError(
            "sfd-user and sfd-hp are the same address; one balance "
            "cannot fund both sides of the vaults")
    return addresses


def utxo_status(addresses=None, fetch=None, endpoints=ENDPOINTS):
    """WP5 funding-input gate: corroborated UTXOs for both wallets.

    Exactly the sfd-user/sfd-hp roles at distinct Signet addresses
    (same gate as funding_status), no confirmed outpoint may
    appear in both wallets -- one UTXO cannot fund both sides,
    whatever an endpoint claims -- and block identity holds
    across both wallets: the faucet transaction that paid both
    sides sits in one block, at one height under one hash.
    """
    addresses = _validate_wallet_roles(
        DEFAULT_ADDRESSES if addresses is None else addresses)
    wallets = {name: address_utxos(addr, fetch=fetch,
                                   endpoints=endpoints)
               for name, addr in addresses.items()}
    seen = {}
    for name, wallet in wallets.items():
        for utxo in wallet["confirmed_utxos"]:
            outpoint = (utxo["txid"], utxo["vout"])
            if outpoint in seen:
                raise ChainViewError(
                    f"utxo {outpoint[0]}:{outpoint[1]} claimed by "
                    f"both {seen[outpoint]} and {name}; one utxo "
                    "cannot fund both sides")
            seen[outpoint] = name
    _check_block_identity(
        [(utxo["txid"], {"confirmed": True,
                         "block_height": utxo["block_height"],
                         "block_hash": utxo["block_hash"],
                         "block_time": utxo["block_time"]})
         for wallet in wallets.values()
         for utxo in wallet["confirmed_utxos"]],
        "both wallets' confirmed utxos")
    return {"wallets": wallets,
            "ready": all(w["ready"] for w in wallets.values())}


# A funding/CET transaction is small (154 vB signed), but the read
# must not assume the operator only ever asks about those: cap at
# the UTXO read's bound, still finite.
MAX_TX_RESPONSE_BYTES = 1024 * 1024
MAX_TX_IO = 10_000


def _is_int(value, lo, hi):
    return isinstance(value, int) and not isinstance(value, bool) \
        and lo <= value <= hi


def _parse_tx_status(status, txid):
    if not isinstance(status, dict) \
            or not isinstance(status.get("confirmed"), bool):
        raise ChainViewError(f"bad tx status for {txid}: {status!r}")
    if not status["confirmed"]:
        if set(status) != {"confirmed"}:
            raise ChainViewError(
                f"unconfirmed tx carries block fields for {txid}")
        return {"confirmed": False}
    if set(status) != {"confirmed", "block_height", "block_hash",
                       "block_time"} \
            or not _is_int(status["block_height"], 0, 10_000_000) \
            or not _is_hex64(status["block_hash"]) \
            or not _is_int(status["block_time"], 1, 2**32 - 1):
        raise ChainViewError(f"bad confirmed tx status for {txid}")
    return {"confirmed": True,
            "block_height": status["block_height"],
            "block_hash": status["block_hash"],
            "block_time": status["block_time"]}


_BASE58_ALPHABET = \
    "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _base58check_encode(payload):
    import hashlib
    check = hashlib.sha256(
        hashlib.sha256(payload).digest()).digest()[:4]
    raw = payload + check
    zeros = len(raw) - len(raw.lstrip(b"\x00"))
    number = int.from_bytes(raw, "big")
    chars = []
    while number:
        number, rem = divmod(number, 58)
        chars.append(_BASE58_ALPHABET[rem])
    return "1" * zeros + "".join(reversed(chars))


def _bech32_encode_witness(version, program):
    # Encode 8->5 with zero padding (BIP 173); _convertbits is
    # the strict 5->8 direction used when validating.
    acc = bits = 0
    converted = []
    for value in program:
        acc = (acc << 8) | value
        bits += 8
        while bits >= 5:
            bits -= 5
            converted.append((acc >> bits) & 31)
    if bits:
        converted.append((acc << (5 - bits)) & 31)
    data = [version] + converted
    const = _BECH32_CONST if version == 0 else _BECH32M_CONST
    hrp_expand = [ord(c) >> 5 for c in "tb"] + [0] \
        + [ord(c) & 31 for c in "tb"]
    polymod = _bech32_polymod(hrp_expand + data + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return "tb1" + "".join(
        _BECH32_CHARSET[d] for d in data + checksum)


def address_from_script(script_hex):
    """Signet address a scriptPubKey pays, or None if it has none.

    P2PKH/P2SH (testnet base58check prefixes) and witness v0-v16
    programs have exactly one address form; anything else
    (OP_RETURN, bare multisig, nonstandard) has none, so an
    endpoint attaching an address to it is inventing a payee.
    """
    # Canonical lowercase hex only: bytes.fromhex tolerates
    # spaces and uppercase, and a script no endpoint may
    # serve in that shape names no payee here either.
    if not isinstance(script_hex, str) or len(script_hex) % 2 \
            or any(c not in "0123456789abcdef"
                   for c in script_hex):
        return None
    script = bytes.fromhex(script_hex)
    if len(script) == 25 and script[:3] == bytes.fromhex("76a914") \
            and script[23:] == bytes.fromhex("88ac"):
        return _base58check_encode(b"\x6f" + script[3:23])
    if len(script) == 23 and script[:2] == bytes.fromhex("a914") \
            and script[22] == 0x87:
        return _base58check_encode(b"\xc4" + script[2:22])
    if len(script) >= 4 and script[1] == len(script) - 2:
        opcode, program = script[0], script[2:]
        if opcode == 0 and len(program) in (20, 32):
            return _bech32_encode_witness(0, program)
        if 0x51 <= opcode <= 0x60 and 2 <= len(program) <= 40:
            return _bech32_encode_witness(opcode - 0x50, program)
    return None


def _parse_script_value(entry, txid, what):
    script = entry.get("scriptpubkey") if isinstance(entry, dict) \
        else None
    if not isinstance(script, str) or len(script) % 2 \
            or len(script) > 20_000 or any(
                c not in "0123456789abcdef" for c in script) \
            or not _is_int(entry.get("value"), 0, MAX_MONEY_SATS):
        raise ChainViewError(
            f"bad {what} script/value for {txid}: {entry!r}")
    address = entry.get("scriptpubkey_address")
    if address is not None and (not isinstance(address, str)
                                or address_from_script(script)
                                != address):
        raise ChainViewError(
            f"{what} address {address!r} is not the address of "
            f"its script for {txid}; refusing an invented payee")
    return {"scriptpubkey": script, "value_sats": entry["value"],
            "address": address}


def parse_tx(payload, txid):
    """Validate an Esplora /tx payload; return the canonical view.

    The answer must name the txid asked for, inputs must be
    distinct outpoints that are not the transaction itself, and
    the claimed fee must re-derive exactly as inputs minus
    outputs (coinbase excepted: no prevouts, fee zero) -- a fee
    taken on trust is how a shaved settlement reads as agreed.
    """
    if not _is_hex64(txid):
        raise ChainViewError(f"not a canonical txid: {txid!r}")
    if not isinstance(payload, dict) or payload.get("txid") != txid:
        raise ChainViewError(f"tx payload mismatch for {txid}")
    if not _is_int(payload.get("version"), 1, 3) \
            or not _is_int(payload.get("locktime"), 0, 2**32 - 1) \
            or not _is_int(payload.get("size"), 1, 4_000_000) \
            or not _is_int(payload.get("weight"), 1, 4_000_000) \
            or not payload["size"] <= payload["weight"] \
            <= 4 * payload["size"] \
            or not _is_int(payload.get("fee"), 0, MAX_MONEY_SATS):
        raise ChainViewError(f"bad tx header fields for {txid}")
    vin, vout = payload.get("vin"), payload.get("vout")
    if not isinstance(vin, list) or not 1 <= len(vin) <= MAX_TX_IO \
            or not isinstance(vout, list) \
            or not 1 <= len(vout) <= MAX_TX_IO:
        raise ChainViewError(f"bad vin/vout for {txid}")
    inputs, seen, coinbase = [], set(), False
    for entry in vin:
        if not isinstance(entry, dict) \
                or not _is_int(entry.get("sequence"), 0, 2**32 - 1) \
                or not isinstance(entry.get("is_coinbase"), bool):
            raise ChainViewError(f"bad vin entry for {txid}")
        if entry["is_coinbase"]:
            if coinbase or len(vin) != 1 \
                    or entry.get("prevout") is not None:
                raise ChainViewError(f"bad coinbase vin for {txid}")
            coinbase = True
            inputs.append({"coinbase": True,
                           "sequence": entry["sequence"]})
            continue
        prev_txid, prev_vout = entry.get("txid"), entry.get("vout")
        if not _is_hex64(prev_txid) or prev_txid == txid \
                or not _is_int(prev_vout, 0, 0xFFFFFFFF - 1) \
                or (prev_txid, prev_vout) in seen:
            raise ChainViewError(
                f"bad or duplicate vin outpoint for {txid}")
        seen.add((prev_txid, prev_vout))
        inputs.append(dict(
            {"txid": prev_txid, "vout": prev_vout,
             "sequence": entry["sequence"]},
            **_parse_script_value(entry.get("prevout"), txid,
                                  "prevout")))
    outputs = [_parse_script_value(entry, txid, "vout")
               for entry in vout]
    total_out = sum(o["value_sats"] for o in outputs)
    if total_out > MAX_MONEY_SATS:
        raise ChainViewError(f"outputs above total supply for {txid}")
    if coinbase:
        if payload["fee"] != 0:
            raise ChainViewError(f"coinbase fee nonzero for {txid}")
        total_in = None
    else:
        total_in = sum(i["value_sats"] for i in inputs)
        if total_in > MAX_MONEY_SATS \
                or total_in - total_out != payload["fee"]:
            raise ChainViewError(
                f"fee does not re-derive for {txid}: inputs "
                f"{total_in} - outputs {total_out} != "
                f"{payload['fee']}")
    return {"txid": txid, "version": payload["version"],
            "locktime": payload["locktime"],
            "size": payload["size"], "weight": payload["weight"],
            "fee_sats": payload["fee"],
            "total_in_sats": total_in, "total_out_sats": total_out,
            "inputs": inputs, "outputs": outputs,
            "status": _parse_tx_status(payload.get("status"), txid)}


def parse_outspends(payload, txid, output_count):
    """Validate an Esplora /tx/<txid>/outspends payload.

    Exactly one entry per output: unspent is exactly
    {"spent": false}; spent names the spender txid/input and its
    status. A spender that is the transaction itself is a cycle
    no chain produces, one spender input spends exactly one
    outpoint (never two outputs), and block identity holds among
    the spenders. Mempool spends count as spent -- a funding
    output with a mempool CET against it is not unspent.
    """
    if not _is_hex64(txid) \
            or not _is_int(output_count, 1, MAX_TX_IO) \
            or not isinstance(payload, list) \
            or len(payload) != output_count:
        raise ChainViewError(
            f"outspends for {txid} do not cover {output_count} "
            "outputs")
    view = []
    for entry in payload:
        if not isinstance(entry, dict) \
                or not isinstance(entry.get("spent"), bool):
            raise ChainViewError(f"bad outspend for {txid}")
        if not entry["spent"]:
            if set(entry) != {"spent"}:
                raise ChainViewError(
                    f"unspent outspend carries spender for {txid}")
            view.append({"spent": False})
            continue
        if set(entry) != {"spent", "txid", "vin", "status"} \
                or not _is_hex64(entry["txid"]) \
                or entry["txid"] == txid \
                or not _is_int(entry["vin"], 0, MAX_TX_IO - 1):
            raise ChainViewError(f"bad spender for {txid}")
        view.append({"spent": True, "spender_txid": entry["txid"],
                     "spender_vin": entry["vin"],
                     "status": _parse_tx_status(entry["status"],
                                                 txid)})
    spender_inputs = [(e["spender_txid"], e["spender_vin"])
                      for e in view if e["spent"]]
    if len(set(spender_inputs)) != len(spender_inputs):
        raise ChainViewError(
            f"one spender input claimed for two outputs of {txid}")
    _check_block_identity(
        [(e["spender_txid"], e["status"])
         for e in view if e["spent"]],
        f"spenders of {txid}")
    return view



def _dsha256(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


class _Reader:
    """Bounds-checked cursor over raw transaction bytes."""

    def __init__(self, raw, txid):
        self.raw, self.txid, self.pos = raw, txid, 0

    def take(self, count):
        if count < 0 or self.pos + count > len(self.raw):
            raise ChainViewError(
                f"raw transaction for {self.txid} is truncated")
        chunk = self.raw[self.pos:self.pos + count]
        self.pos += count
        return chunk

    def u32(self):
        return int.from_bytes(self.take(4), "little")

    def varint(self):
        # CompactSize must be canonical: Bitcoin Core's
        # ReadCompactSize rejects a value written in a wider
        # form than it needs, at deserialization, so a
        # transaction carrying one is in no block however
        # exactly its stripped bytes hash to the claimed txid.
        first = self.take(1)[0]
        if first < 0xFD:
            return first
        width, floor = {0xFD: (2, 0xFD), 0xFE: (4, 0x10000),
                        0xFF: (8, 0x100000000)}[first]
        value = int.from_bytes(self.take(width), "little")
        if value < floor:
            raise ChainViewError(
                f"raw transaction for {self.txid} carries a "
                f"non-canonical CompactSize {value} in "
                f"{width + 1} bytes; consensus deserialization "
                "rejects it, so this transaction is in no block")
        return value

    def varbytes(self):
        return self.take(self.varint())


def parse_raw_tx(raw_hex, txid):
    """Parse /tx/<txid>/hex and bind it to the txid asked for.

    The stripped serialization (marker/flag/witness removed,
    original varint encodings preserved) must double-SHA256 to
    exactly `txid`; anything else is a different transaction
    than the one named, however exact its JSON payload reads.
    The context-free consensus rules (CheckTransaction) hold
    too: no duplicate inputs, a null prevout only as the sole
    coinbase input with a 2..100-byte scriptSig, outputs
    totalling at most MAX_MONEY, canonical CompactSize counts
    and lengths, a non-coinbase scriptSig of at most
    MAX_SCRIPT_SIZE bytes (a longer one fails script
    execution against every prevout type: exactly empty for
    a native witness program, size-capped for legacy and
    P2SH), and a weight no larger than a whole block
    (stripped size at most a quarter of it) -- a transaction
    consensus rejects cannot have created the coin, spent the
    output, or be the settlement, however exact its claimed
    place reads.
    Returns the canonical fields the payload must agree with:
    version, locktime, inputs (outpoint + sequence + scriptSig
    + witness item sizes, or coinbase with its scriptSig for
    the BIP 34 height check; witness_sizes is None under
    legacy serialization), outputs (script + value), size,
    and weight.
    """
    if not isinstance(raw_hex, str) or not raw_hex \
            or len(raw_hex) % 2 or len(raw_hex) > 8_000_000 \
            or any(c not in "0123456789abcdef" for c in raw_hex):
        raise ChainViewError(f"bad raw transaction hex for {txid}")
    raw = bytes.fromhex(raw_hex)
    reader = _Reader(raw, txid)
    version = reader.u32()
    segwit = raw[4:6] == b"\x00\x01"
    if segwit:
        reader.take(2)
    vin_start = reader.pos
    input_count = reader.varint()
    if not 1 <= input_count <= MAX_TX_IO:
        raise ChainViewError(
            f"raw transaction for {txid} has {input_count} inputs")
    inputs, seen_outpoints = [], set()
    for _ in range(input_count):
        prev_hash = reader.take(32)
        prev_vout = reader.u32()
        script_sig = reader.varbytes()
        sequence = reader.u32()
        if (prev_hash, prev_vout) in seen_outpoints:
            raise ChainViewError(
                f"raw transaction for {txid} spends "
                f"{prev_hash[::-1].hex()}:{prev_vout} twice; "
                "consensus rejects duplicate inputs "
                "(bad-txns-inputs-duplicate), so this "
                "transaction is in no block")
        seen_outpoints.add((prev_hash, prev_vout))
        if prev_hash == b"\x00" * 32 and prev_vout == 0xFFFFFFFF:
            if input_count != 1:
                raise ChainViewError(
                    f"raw transaction for {txid} carries a null "
                    "prevout beside other inputs; consensus "
                    "rejects it (bad-txns-prevout-null) -- a "
                    "coinbase is the sole input or it is "
                    "nothing")
            if not 2 <= len(script_sig) <= 100:
                raise ChainViewError(
                    f"coinbase transaction for {txid} carries a "
                    f"{len(script_sig)}-byte scriptSig; consensus "
                    "requires 2..100 bytes (bad-cb-length), so "
                    "this coinbase is in no block")
            inputs.append({"coinbase": True, "sequence": sequence,
                           "script_sig": script_sig.hex(),
                           "witness": None,
                           "witness_sizes": None})
        else:
            if len(script_sig) > MAX_SCRIPT_SIZE:
                raise ChainViewError(
                    f"raw transaction for {txid} carries a "
                    f"{len(script_sig)}-byte scriptSig; consensus "
                    f"caps a script at {MAX_SCRIPT_SIZE} bytes "
                    "(SCRIPT_ERR_SCRIPT_SIZE) and a native "
                    "witness program requires it empty, so this "
                    "transaction is in no block")
            inputs.append({"txid": prev_hash[::-1].hex(),
                           "vout": prev_vout,
                           "sequence": sequence,
                           "script_sig": script_sig.hex(),
                           "witness": None,
                           "witness_sizes": None})
    output_count = reader.varint()
    if not 1 <= output_count <= MAX_TX_IO:
        raise ChainViewError(
            f"raw transaction for {txid} has {output_count} outputs")
    outputs, total_out = [], 0
    for _ in range(output_count):
        value = int.from_bytes(reader.take(8), "little",
                               signed=True)
        script = reader.varbytes()
        if not 0 <= value <= MAX_MONEY_SATS \
                or len(script) > 20_000:
            raise ChainViewError(
                f"bad raw output for {txid}: value {value}, "
                f"script {len(script)} bytes")
        total_out += value
        if total_out > MAX_MONEY_SATS:
            raise ChainViewError(
                f"raw transaction for {txid} pays out "
                f"{total_out} sats in total, above the whole "
                "supply; consensus rejects it "
                "(bad-txns-txouttotal-toolarge), so this "
                "transaction is in no block")
        outputs.append({"scriptpubkey": script.hex(),
                        "value_sats": value})
    vin_vout_end = reader.pos
    if segwit:
        witness_items = 0
        for entry in inputs:
            items = [reader.varbytes()
                     for _ in range(reader.varint())]
            entry["witness"] = [item.hex() for item in items]
            sizes = [len(item) for item in items]
            entry["witness_sizes"] = sizes
            witness_items += len(sizes)
        if witness_items == 0:
            # Segwit serialization with no witness at all is not
            # a transaction consensus accepts.
            raise ChainViewError(
                f"raw transaction for {txid} carries the segwit "
                "marker but no witness")
        if inputs[0].get("coinbase") \
                and inputs[0]["witness_sizes"] != [32]:
            # A coinbase witness is exactly the single 32-byte
            # witness reserved value (BIP 141); anything else
            # is in no block.
            raise ChainViewError(
                f"coinbase transaction for {txid} carries "
                f"witness item sizes "
                f"{inputs[0]['witness_sizes']}; consensus "
                "requires exactly one 32-byte witness reserved "
                "value, so this coinbase is in no block")
    locktime = reader.u32()
    if reader.pos != len(raw):
        raise ChainViewError(
            f"raw transaction for {txid} has trailing bytes")
    stripped = raw[:4] + raw[vin_start:vin_vout_end] + raw[-4:]
    weight = 3 * len(stripped) + len(raw)
    if 4 * len(stripped) > MAX_BLOCK_WEIGHT \
            or weight > MAX_BLOCK_WEIGHT:
        raise ChainViewError(
            f"raw transaction for {txid} is {len(stripped)} "
            f"stripped bytes weighing {weight}, above the "
            f"{MAX_BLOCK_WEIGHT} block weight limit; consensus "
            "rejects it (bad-txns-oversize), so this "
            "transaction is in no block")
    if _dsha256(stripped)[::-1].hex() != txid:
        raise ChainViewError(
            f"raw transaction does not hash to {txid}; the "
            "payload contents are not the named transaction")
    return {"version": version, "locktime": locktime,
            "inputs": inputs, "outputs": outputs,
            "size": len(raw), "weight": weight}


def _hash160(data):
    """RIPEMD160(SHA256(data)), failing closed if unavailable.

    The P2WPKH/P2SH hash binding cannot be judged without it,
    and an unjudged binding must never read ready, so a
    platform whose OpenSSL lacks RIPEMD160 refuses the spend
    instead of waving it through.
    """
    try:
        return hashlib.new(
            "ripemd160", hashlib.sha256(data).digest()).digest()
    except (ValueError, TypeError) as exc:
        raise ChainViewError(
            "RIPEMD160 unavailable; the HASH160 binding of "
            "this spend cannot be judged, refusing") from exc


def _witness_program(script):
    """(version, program bytes) if script is a witness program.

    BIP 141 form exactly: OP_0 or OP_1..OP_16, a direct push
    of 2..40 bytes, and nothing else.
    """
    if 4 <= len(script) <= 42 \
            and (script[0] == 0x00 or 0x51 <= script[0] <= 0x60) \
            and 2 <= script[1] <= 40 \
            and len(script) == script[1] + 2:
        version = 0 if script[0] == 0x00 else script[0] - 0x50
        return version, script[2:]
    return None


def _push_items(data):
    """The pushed items if data is push-only, else None.

    BIP 16 form: OP_0 and direct/PUSHDATA pushes only; any
    other opcode, or a truncated push, is not push-only.
    """
    items, pos = [], 0
    while pos < len(data):
        opcode = data[pos]
        pos += 1
        if opcode == 0x00:
            items.append(b"")
            continue
        if 1 <= opcode <= 0x4B:
            size = opcode
        elif opcode in (0x4C, 0x4D, 0x4E):
            width = {0x4C: 1, 0x4D: 2, 0x4E: 4}[opcode]
            if pos + width > len(data):
                return None
            size = int.from_bytes(
                data[pos:pos + width], "little")
            pos += width
        else:
            return None
        if pos + size > len(data):
            return None
        items.append(data[pos:pos + size])
        pos += size
    return items


def _walk_script(data):
    """Yield (opcode, push bytes or None), or None if truncated.

    Push data is skipped as data, never read as opcodes, so a
    0x50 byte inside a signature is not an opcode. A push
    whose length field or data runs past the end yields a
    final None: script decoding fails there, and nothing
    after it is ever reached.
    """
    pos = 0
    while pos < len(data):
        opcode = data[pos]
        pos += 1
        if 1 <= opcode <= 0x4B:
            size = opcode
        elif opcode in (0x4C, 0x4D, 0x4E):
            width = {0x4C: 1, 0x4D: 2, 0x4E: 4}[opcode]
            if pos + width > len(data):
                yield None
                return
            size = int.from_bytes(
                data[pos:pos + width], "little")
            pos += width
        else:
            yield opcode, None
            continue
        if pos + size > len(data):
            yield None
            return
        yield opcode, data[pos:pos + size]
        pos += size


# BIP 342 OP_SUCCESSx opcode numbers: encountering one while
# decoding a tapscript succeeds unconditionally, before the
# initial-stack resource limits are judged.
_OP_SUCCESS = frozenset(
    [80, 98] + list(range(126, 130)) + list(range(131, 135))
    + [137, 138, 141, 142] + list(range(149, 154))
    + list(range(187, 255)))


def _tapscript_has_op_success(script):
    for step in _walk_script(script):
        if step is None:
            return False
        if step[0] in _OP_SUCCESS:
            return True
    return False


# The fifteen opcodes disabled since 2010 (splice, bitwise,
# multiplication): EvalScript refuses them before the
# execution test, in an unexecuted branch too. In tapscript
# every one is an OP_SUCCESSx opcode instead.
_DISABLED_OPCODES = {
    0x7E: "OP_CAT", 0x7F: "OP_SUBSTR", 0x80: "OP_LEFT",
    0x81: "OP_RIGHT", 0x83: "OP_INVERT", 0x84: "OP_AND",
    0x85: "OP_OR", 0x86: "OP_XOR", 0x8D: "OP_2MUL",
    0x8E: "OP_2DIV", 0x95: "OP_MUL", 0x96: "OP_DIV",
    0x97: "OP_MOD", 0x98: "OP_LSHIFT", 0x99: "OP_RSHIFT",
}

# Opcodes that fail the script when executed, harmless in a
# branch that is not: judged only at conditional depth zero,
# where execution is certain if the script is reached at all
# (and a confirmed spend reached every top-level opcode or
# failed earlier -- either way it is in no block). The
# reserved four are OP_SUCCESSx in tapscript.
_FAIL_IF_EXECUTED = {
    0x50: "OP_RESERVED", 0x62: "OP_VER", 0x6A: "OP_RETURN",
    0x89: "OP_RESERVED1", 0x8A: "OP_RESERVED2",
}


def _check_executed_script(data, label, prev_script_hex,
                           txid, what, count_ops=True,
                           tapscript=False):
    """One script consensus executes, judged as EvalScript does.

    Decoding is unconditional: a truncated push fails
    (SCRIPT_ERR_BAD_OPCODE) and a push over
    MAX_SCRIPT_ELEMENT_SIZE fails (SCRIPT_ERR_PUSH_SIZE)
    whether or not its branch executes, because both checks
    precede the execution test. So do the disabled opcodes
    (SCRIPT_ERR_DISABLED_OPCODE, legacy/SegWit-v0 only --
    tapscript renames them OP_SUCCESSx) and OP_VERIF /
    OP_VERNOTIF (SCRIPT_ERR_BAD_OPCODE). Conditionals must
    balance: OP_ELSE/OP_ENDIF with none open, or one left
    open at the end, fails
    (SCRIPT_ERR_UNBALANCED_CONDITIONAL). A fail-if-executed
    opcode (OP_RETURN, the reserved words, and in tapscript
    OP_CHECKMULTISIG/VERIFY) is judged at conditional depth
    zero only, where execution is certain. A
    legacy/SegWit-v0 script also caps at
    MAX_OPS_PER_SCRIPT non-push operations -- opcodes above
    OP_16, counted the same unconditional way
    (SCRIPT_ERR_OP_COUNT); tapscript is exempt from the op
    count, so its caller passes count_ops=False and
    tapscript=True. Raises ChainViewError.
    """
    ops = 0
    depth = 0
    for step in _walk_script(data):
        if step is None:
            raise ChainViewError(
                f"{what} {txid} spends prevout script "
                f"{prev_script_hex} under a {label} carrying "
                "a truncated push; script decoding fails "
                "there (SCRIPT_ERR_BAD_OPCODE), so this "
                "transaction is in no block")
        opcode, push = step
        if push is not None \
                and len(push) > MAX_SCRIPT_ELEMENT_SIZE:
            raise ChainViewError(
                f"{what} {txid} spends prevout script "
                f"{prev_script_hex} under a {label} pushing "
                f"{len(push)} bytes; consensus caps a stack "
                f"element at {MAX_SCRIPT_ELEMENT_SIZE} bytes "
                "(SCRIPT_ERR_PUSH_SIZE), executed branch or "
                "not, so this transaction is in no block")
        if count_ops and opcode > 0x60:
            ops += 1
            if ops > MAX_OPS_PER_SCRIPT:
                raise ChainViewError(
                    f"{what} {txid} spends prevout script "
                    f"{prev_script_hex} under a {label} "
                    f"carrying more than {MAX_OPS_PER_SCRIPT} "
                    "non-push operations; consensus caps a "
                    "legacy/SegWit-v0 script there "
                    "(SCRIPT_ERR_OP_COUNT), executed branch "
                    "or not, so this transaction is in no "
                    "block")
        if push is not None:
            continue
        if not tapscript and opcode in _DISABLED_OPCODES:
            raise ChainViewError(
                f"{what} {txid} spends prevout script "
                f"{prev_script_hex} under a {label} carrying "
                f"{_DISABLED_OPCODES[opcode]}; that opcode is "
                "disabled and EvalScript refuses it executed "
                "branch or not (SCRIPT_ERR_DISABLED_OPCODE), "
                "so this transaction is in no block")
        if opcode in (0x65, 0x66):
            raise ChainViewError(
                f"{what} {txid} spends prevout script "
                f"{prev_script_hex} under a {label} carrying "
                f"{'OP_VERIF' if opcode == 0x65 else 'OP_VERNOTIF'}"
                "; that opcode is invalid even in an "
                "unexecuted branch (SCRIPT_ERR_BAD_OPCODE), "
                "so this transaction is in no block")
        if opcode in (0x63, 0x64):  # OP_IF / OP_NOTIF
            depth += 1
        elif opcode == 0x67:  # OP_ELSE
            if depth == 0:
                raise ChainViewError(
                    f"{what} {txid} spends prevout script "
                    f"{prev_script_hex} under a {label} "
                    "carrying OP_ELSE with no open "
                    "conditional; EvalScript refuses it "
                    "(SCRIPT_ERR_UNBALANCED_CONDITIONAL), so "
                    "this transaction is in no block")
        elif opcode == 0x68:  # OP_ENDIF
            if depth == 0:
                raise ChainViewError(
                    f"{what} {txid} spends prevout script "
                    f"{prev_script_hex} under a {label} "
                    "carrying OP_ENDIF with no open "
                    "conditional; EvalScript refuses it "
                    "(SCRIPT_ERR_UNBALANCED_CONDITIONAL), so "
                    "this transaction is in no block")
            depth -= 1
        elif depth == 0 and opcode in _FAIL_IF_EXECUTED \
                and not (tapscript and opcode != 0x6A):
            raise ChainViewError(
                f"{what} {txid} spends prevout script "
                f"{prev_script_hex} under a {label} carrying "
                f"a top-level {_FAIL_IF_EXECUTED[opcode]}; "
                "that opcode fails the script when executed "
                "and a top-level one certainly executes, so "
                "this transaction is in no block")
        elif tapscript and depth == 0 \
                and opcode in (0xAE, 0xAF):
            raise ChainViewError(
                f"{what} {txid} spends prevout script "
                f"{prev_script_hex} under a {label} carrying "
                "a top-level "
                f"{'OP_CHECKMULTISIG' if opcode == 0xAE else 'OP_CHECKMULTISIGVERIFY'}"
                "; BIP 342 disables it in tapscript "
                "(SCRIPT_ERR_TAPSCRIPT_CHECKMULTISIG) and a "
                "top-level one certainly executes, so this "
                "transaction is in no block")
    if depth:
        raise ChainViewError(
            f"{what} {txid} spends prevout script "
            f"{prev_script_hex} under a {label} leaving "
            f"{depth} conditional(s) open at the end; "
            "EvalScript refuses it "
            "(SCRIPT_ERR_UNBALANCED_CONDITIONAL), so this "
            "transaction is in no block")


def _push_opcode_count(data):
    """Stack items a push-opcodes-only script adds, else None.

    OP_0, OP_1NEGATE, OP_1..OP_16, and direct/PUSHDATA pushes
    each add exactly one item and nothing is ever dropped, so
    the stack grows monotonically and its size after every
    opcode is certain. Any other opcode (or a truncated push,
    judged elsewhere) makes the count execution's business.
    """
    count = 0
    for step in _walk_script(data):
        if step is None:
            return None
        opcode, push = step
        if push is not None or opcode in (0x00, 0x4F) \
                or 0x51 <= opcode <= 0x60:
            count += 1
        else:
            return None
    return count


def _check_stack_limit(initial, data, label, prev_script_hex,
                       txid, what, judge_initial=False):
    """The 1,000-element stack cap, where the count is certain.

    EvalScript refuses stack plus altstack over
    MAX_STACK_SIZE after every opcode
    (SCRIPT_ERR_STACK_SIZE), so a push-opcodes-only script
    whose pushes carry its known initial stack over the cap
    crosses it mid-execution however exact its hashes read.
    judge_initial is the BIP 342 tapscript rule, where the
    cap binds the initial stack itself before any opcode;
    elsewhere an initial stack over the cap is not judged,
    since a first opcode may drop below it. Raises
    ChainViewError.
    """
    if judge_initial and initial > MAX_STACK_SIZE:
        raise ChainViewError(
            f"{what} {txid} spends prevout script "
            f"{prev_script_hex} under a {label} initial stack "
            f"of {initial} items; BIP 342 caps the stack at "
            f"{MAX_STACK_SIZE} elements "
            "(SCRIPT_ERR_STACK_SIZE), so this transaction is "
            "in no block")
    count = _push_opcode_count(data)
    if count is not None and initial + count > MAX_STACK_SIZE:
        raise ChainViewError(
            f"{what} {txid} spends prevout script "
            f"{prev_script_hex} under a push-only {label} "
            f"adding {count} items to a stack of {initial}; "
            f"consensus caps the stack at {MAX_STACK_SIZE} "
            "elements (SCRIPT_ERR_STACK_SIZE), so this "
            "transaction is in no block")


def _cast_to_bool(item):
    """CastToBool: false is empty, all-zero, or negative zero.

    A trailing 0x80 after only zero bytes is the sign bit of
    a zero script number, so it reads false; any other
    non-zero byte reads true.
    """
    return any(byte != 0 for byte in item[:-1]) or (
        bool(item) and item[-1] not in (0x00, 0x80))


def _push_opcode_items(data):
    """The items a push-opcodes-only script pushes, else None.

    OP_0, OP_1NEGATE, OP_1..OP_16, and direct/PUSHDATA pushes
    each add exactly the item named here and nothing is ever
    dropped, so the stack such a script leaves over a known
    initial stack is certain. Any other opcode (or a
    truncated push, judged elsewhere) makes the final stack
    execution's business.
    """
    items = []
    for step in _walk_script(data):
        if step is None:
            return None
        opcode, push = step
        if push is not None:
            items.append(push)
        elif opcode == 0x00:
            items.append(b"")
        elif opcode == 0x4F:
            items.append(b"\x81")
        elif 0x51 <= opcode <= 0x60:
            items.append(bytes([opcode - 0x50]))
        else:
            return None
    return items


def _check_final_stack(final, label, prev_script_hex,
                       txid, what, clean=False):
    """The stack a spend certainly ends with must read true.

    Consensus ends every spend on a true top item
    (SCRIPT_ERR_EVAL_FALSE; extra items below it are a
    legacy spend's business), and BIP 141/342 require
    SegWit-v0 and tapscript execution to leave exactly one
    true item (SCRIPT_ERR_CLEANSTACK) -- clean=True. Only a
    final stack certain without executing is passed here.
    Raises ChainViewError.
    """
    if clean and len(final) != 1:
        raise ChainViewError(
            f"{what} {txid} spends prevout script "
            f"{prev_script_hex} under a {label} leaving a "
            f"final stack of {len(final)} item(s); BIP "
            "141/342 require exactly one true item "
            "(SCRIPT_ERR_CLEANSTACK), so this transaction "
            "is in no block")
    if not final or not _cast_to_bool(final[-1]):
        raise ChainViewError(
            f"{what} {txid} spends prevout script "
            f"{prev_script_hex} under a {label} leaving a "
            "final stack with no true top item; consensus "
            "ends every spend on a true top "
            "(SCRIPT_ERR_EVAL_FALSE), so this transaction "
            "is in no block")


def _script_num(item):
    """CScriptNum value of an item, or None over 4 bytes.

    Little-endian sign-magnitude; an operand over the
    4-byte default cap throws in every context
    (SCRIPT_ERR_SCRIPTNUM), minimality aside.
    """
    if len(item) > 4:
        return None
    if not item:
        return 0
    value = int.from_bytes(item, "little") \
        & ((1 << (8 * len(item) - 1)) - 1)
    return -value if item[-1] & 0x80 else value


def _encode_script_num(value):
    """Minimal CScriptNum encoding (OP_DEPTH / OP_SIZE)."""
    if value == 0:
        return b""
    out = bytearray()
    rest = abs(value)
    while rest:
        out.append(rest & 0xFF)
        rest >>= 8
    if out[-1] & 0x80:
        out.append(0x80 if value < 0 else 0x00)
    elif value < 0:
        out[-1] |= 0x80
    return bytes(out)


def _simulate_stack(initial, data, label, prev_script_hex,
                    txid, what):
    """Final stack of a deterministic script, else None.

    Pushes, OP_NOP, the stack/altstack operations,
    OP_DEPTH, OP_SIZE, OP_EQUAL, OP_VERIFY, and
    OP_EQUALVERIFY have outcomes certain over a known
    initial stack, so a failure among them -- an operation
    on a stack too short for it
    (SCRIPT_ERR_INVALID_STACK_OPERATION, the altstack's
    own error), OP_VERIFY on a false top
    (SCRIPT_ERR_VERIFY), OP_EQUALVERIFY on unequal items
    (SCRIPT_ERR_EQUALVERIFY), an OP_PICK/OP_ROLL index
    over 4 bytes (SCRIPT_ERR_SCRIPTNUM) or outside the
    stack, a stack over MAX_STACK_SIZE after an opcode --
    is consensus's verdict however exact the hashes read.
    Any other opcode (a conditional, a signature or hash
    operation) ends the judgement: None, and the final
    stack is execution's business. A failure reached
    before such an opcode still refuses. Raises
    ChainViewError.
    """
    stack = list(initial)
    altstack = []

    def refuse(detail):
        raise ChainViewError(
            f"{what} {txid} spends prevout script "
            f"{prev_script_hex} under a {label} {detail}, "
            "so this transaction is in no block")

    def need(count, opcode):
        if len(stack) < count:
            refuse(
                f"running opcode 0x{opcode:02x} on a stack "
                f"of {len(stack)} item(s); consensus "
                "refuses an operation the stack is too "
                "short for "
                "(SCRIPT_ERR_INVALID_STACK_OPERATION)")

    for step in _walk_script(data):
        if step is None:
            return None
        opcode, push = step
        if push is not None:
            stack.append(push)
        elif opcode == 0x00:
            stack.append(b"")
        elif opcode == 0x4F:
            stack.append(b"\x81")
        elif 0x51 <= opcode <= 0x60:
            stack.append(bytes([opcode - 0x50]))
        elif opcode == 0x61:  # OP_NOP
            pass
        elif opcode == 0x69:  # OP_VERIFY
            need(1, opcode)
            if not _cast_to_bool(stack.pop()):
                refuse(
                    "whose OP_VERIFY pops a false top item; "
                    "consensus fails that spend "
                    "(SCRIPT_ERR_VERIFY)")
        elif opcode == 0x6B:  # OP_TOALTSTACK
            need(1, opcode)
            altstack.append(stack.pop())
        elif opcode == 0x6C:  # OP_FROMALTSTACK
            if not altstack:
                refuse(
                    "whose OP_FROMALTSTACK runs on an empty "
                    "altstack; consensus refuses that "
                    "(SCRIPT_ERR_INVALID_ALTSTACK_OPERATION)")
            stack.append(altstack.pop())
        elif opcode == 0x6D:  # OP_2DROP
            need(2, opcode)
            del stack[-2:]
        elif opcode == 0x6E:  # OP_2DUP
            need(2, opcode)
            stack += stack[-2:]
        elif opcode == 0x6F:  # OP_3DUP
            need(3, opcode)
            stack += stack[-3:]
        elif opcode == 0x70:  # OP_2OVER
            need(4, opcode)
            stack += stack[-4:-2]
        elif opcode == 0x71:  # OP_2ROT
            need(6, opcode)
            stack[-6:] = stack[-4:] + stack[-6:-4]
        elif opcode == 0x72:  # OP_2SWAP
            need(4, opcode)
            stack[-4:] = stack[-2:] + stack[-4:-2]
        elif opcode == 0x73:  # OP_IFDUP
            need(1, opcode)
            if _cast_to_bool(stack[-1]):
                stack.append(stack[-1])
        elif opcode == 0x74:  # OP_DEPTH
            stack.append(_encode_script_num(len(stack)))
        elif opcode == 0x75:  # OP_DROP
            need(1, opcode)
            stack.pop()
        elif opcode == 0x76:  # OP_DUP
            need(1, opcode)
            stack.append(stack[-1])
        elif opcode == 0x77:  # OP_NIP
            need(2, opcode)
            del stack[-2]
        elif opcode == 0x78:  # OP_OVER
            need(2, opcode)
            stack.append(stack[-2])
        elif opcode in (0x79, 0x7A):  # OP_PICK / OP_ROLL
            need(1, opcode)
            index = _script_num(stack.pop())
            if index is None:
                refuse(
                    "whose OP_PICK/OP_ROLL index is over 4 "
                    "bytes; a script number operand caps at "
                    "4 bytes (SCRIPT_ERR_SCRIPTNUM)")
            if index < 0 or index >= len(stack):
                refuse(
                    f"whose OP_PICK/OP_ROLL index {index} "
                    f"names no item of its {len(stack)}-item "
                    "stack; consensus refuses that "
                    "(SCRIPT_ERR_INVALID_STACK_OPERATION)")
            item = stack[-1 - index]
            if opcode == 0x7A:
                del stack[-1 - index]
            stack.append(item)
        elif opcode == 0x7B:  # OP_ROT
            need(3, opcode)
            stack[-3:] = stack[-2:] + stack[-3:-2]
        elif opcode == 0x7C:  # OP_SWAP
            need(2, opcode)
            stack[-2:] = stack[-1:] + stack[-2:-1]
        elif opcode == 0x7D:  # OP_TUCK
            need(2, opcode)
            stack.insert(-2, stack[-1])
        elif opcode == 0x82:  # OP_SIZE
            need(1, opcode)
            stack.append(
                _encode_script_num(len(stack[-1])))
        elif opcode == 0x87:  # OP_EQUAL
            need(2, opcode)
            top = stack.pop()
            stack.append(
                b"\x01" if stack.pop() == top else b"")
        elif opcode == 0x88:  # OP_EQUALVERIFY
            need(2, opcode)
            if stack.pop() != stack.pop():
                refuse(
                    "whose OP_EQUALVERIFY compares unequal "
                    "items; consensus fails that spend "
                    "(SCRIPT_ERR_EQUALVERIFY)")
        else:
            return None
        if len(stack) + len(altstack) > MAX_STACK_SIZE:
            refuse(
                f"leaving {len(stack) + len(altstack)} "
                "items on stack plus altstack; consensus "
                f"caps them at {MAX_STACK_SIZE} elements "
                "(SCRIPT_ERR_STACK_SIZE)")
    return stack


def _check_spend_shape(entry, prev_script_hex, txid, what):
    """scriptSig + witness must be the shape the prevout demands.

    BIP 16/141/341, judged against the prevout script this
    view has already bound to the previous transaction's raw
    contents: a native witness program requires an exactly
    empty scriptSig and its version's witness, its contents
    hash-bound to the program (HASH160 of the P2WPKH public
    key, SHA256 of the P2WSH witnessScript); a P2SH prevout
    requires a push-only scriptSig whose last item, the
    redeemScript, HASH160s to the script hash -- exactly one
    push when that redeemScript is itself a witness program,
    the nested form of the same rules; every other prevout
    requires an empty witness field. The consensus size caps
    hold too: a prevout scriptPubKey over MAX_SCRIPT_SIZE, a
    scriptSig or P2SH push over MAX_SCRIPT_ELEMENT_SIZE (the
    redeemScript included -- it is pushed as one element), a
    truncated scriptSig push, and a Taproot script-path
    initial stack item over MAX_SCRIPT_ELEMENT_SIZE under a
    tapscript leaf with no OP_SUCCESSx opcode all fail
    execution however exact their hashes read. So does every
    script consensus executes for the input -- scriptSig,
    prevout scriptPubKey, a non-witness redeemScript, the
    witnessScript, the tapscript -- carrying a truncated
    push or a push over MAX_SCRIPT_ELEMENT_SIZE, and every
    legacy/SegWit-v0 one carrying over MAX_OPS_PER_SCRIPT
    non-push operations (tapscript exempt, and an
    OP_SUCCESSx opcode in it succeeds before all of these).
    A disabled opcode or OP_VERIF/OP_VERNOTIF anywhere in
    one, an unbalanced conditional, and a top-level
    fail-if-executed opcode fail execution the same way.
    So does a stack over MAX_STACK_SIZE where the count is
    certain: a push-opcodes-only executed script carrying
    its known initial stack over the cap, a P2SH scriptSig
    of over MAX_STACK_SIZE pushes, and a tapscript initial
    stack over the cap (BIP 342; OP_SUCCESSx succeeding
    before it, as with the element size). So is the final
    stack where it is certain: a push-opcodes-only executed
    script over its known initial stack must end on a true
    top item (SCRIPT_ERR_EVAL_FALSE), exactly one true item
    for a witnessScript or tapscript (BIP 141/342,
    SCRIPT_ERR_CLEANSTACK), and a witness program whose
    CastToBool value is zero fails at every version
    (BIP 141). Signature validity is not judged -- shape is
    necessary, not sufficient. Raises ChainViewError.
    """
    script = bytes.fromhex(prev_script_hex)
    if len(script) > MAX_SCRIPT_SIZE:
        raise ChainViewError(
            f"{what} {txid} spends prevout script "
            f"{prev_script_hex[:64]}... of {len(script)} bytes; "
            f"consensus caps a script at {MAX_SCRIPT_SIZE} "
            "bytes (SCRIPT_ERR_SCRIPT_SIZE), so this "
            "transaction is in no block")
    # The prevout scriptPubKey is executed for every spend
    # (a witness program's single push and a P2SH script's
    # hash push pass trivially).
    _check_executed_script(script, "scriptPubKey",
                           prev_script_hex, txid, what)
    script_sig = bytes.fromhex(entry["script_sig"])
    sizes = entry["witness_sizes"] or []
    items = [bytes.fromhex(item)
             for item in entry.get("witness") or []]
    program = _witness_program(script)
    nested = False
    redeem = None
    if program is None and len(script) == 23 \
            and script[0] == 0xA9 and script[1] == 0x14 \
            and script[22] == 0x87:
        pushes = _push_items(script_sig)
        if not pushes:
            raise ChainViewError(
                f"{what} {txid} spends P2SH prevout "
                f"{prev_script_hex} under a scriptSig that "
                "is not push-only ending in a redeemScript; "
                "BIP 16 requires exactly that, so this "
                "transaction is in no block")
        redeem = pushes[-1]
        if _hash160(redeem) != script[2:22]:
            raise ChainViewError(
                f"{what} {txid} spends P2SH prevout "
                f"{prev_script_hex} revealing a "
                f"{len(redeem)}-byte redeemScript whose "
                "HASH160 is not the script hash; BIP 16 "
                "binds the redeemScript by that hash, so "
                "this transaction is in no block")
        for push in pushes:
            if len(push) > MAX_SCRIPT_ELEMENT_SIZE:
                raise ChainViewError(
                    f"{what} {txid} spends P2SH prevout "
                    f"{prev_script_hex} under a scriptSig "
                    f"pushing {len(push)} bytes"
                    + (" (the redeemScript itself)"
                       if push is redeem else "")
                    + f"; consensus caps a stack element at "
                    f"{MAX_SCRIPT_ELEMENT_SIZE} bytes "
                    "(SCRIPT_ERR_PUSH_SIZE), so this "
                    "transaction is in no block")
        # The scriptSig itself executes first, push-only, so
        # its pushes are the stack, counted exactly.
        _check_stack_limit(0, script_sig, "scriptSig",
                           prev_script_hex, txid, what)
        program = _witness_program(redeem)
        if program is not None:
            if len(pushes) != 1:
                raise ChainViewError(
                    f"{what} {txid} spends P2SH prevout "
                    f"{prev_script_hex} under a "
                    f"{len(pushes)}-push scriptSig revealing "
                    "a witness program; BIP 141 requires "
                    "exactly one push for the nested form, "
                    "so this transaction is in no block")
            nested = True
    if program is None:
        if sizes:
            raise ChainViewError(
                f"{what} {txid} spends prevout script "
                f"{prev_script_hex} under a {len(sizes)}-item "
                "witness; a non-witness-program input must "
                "carry an empty witness field (BIP 141), so "
                "this transaction is in no block")
        # The scriptSig is executed, and so is a non-witness
        # redeemScript (a witness-program redeem takes the
        # nested branch below instead).
        _check_executed_script(script_sig, "scriptSig",
                               prev_script_hex, txid, what)
        if redeem is not None:
            _check_executed_script(redeem, "redeemScript",
                                   prev_script_hex, txid, what)
            # The redeemScript executes on the scriptSig stack
            # minus the redeemScript item itself.
            _check_stack_limit(len(pushes) - 1, redeem,
                               "redeemScript", prev_script_hex,
                               txid, what)
            redeem_final = _simulate_stack(
                pushes[:-1], redeem, "redeemScript",
                prev_script_hex, txid, what)
            if redeem_final is not None:
                _check_final_stack(
                    redeem_final, "redeemScript",
                    prev_script_hex, txid, what)
        else:
            _check_stack_limit(0, script_sig, "scriptSig",
                               prev_script_hex, txid, what)
            sig_pushes = _push_opcode_count(script_sig)
            if sig_pushes is not None:
                # The scriptPubKey executes on whatever stack
                # a push-only scriptSig left it.
                _check_stack_limit(sig_pushes, script,
                                   "scriptPubKey",
                                   prev_script_hex, txid, what)
            sig_final = _simulate_stack(
                [], script_sig, "scriptSig",
                prev_script_hex, txid, what)
            script_items = _push_opcode_items(script)
            script_final = None
            if sig_final is not None:
                script_final = _simulate_stack(
                    sig_final, script, "scriptPubKey",
                    prev_script_hex, txid, what)
            if script_final is not None:
                _check_final_stack(
                    script_final, "scriptPubKey",
                    prev_script_hex, txid, what)
            elif script_items:
                # A push-only scriptPubKey ending in a false
                # item leaves that item on top whatever the
                # scriptSig left below it.
                _check_final_stack(
                    script_items[-1:], "scriptPubKey",
                    prev_script_hex, txid, what)
        return
    version, program_bytes = program
    program_len = len(program_bytes)
    if not _cast_to_bool(program_bytes):
        raise ChainViewError(
            f"{what} {txid} spends witness program "
            f"{prev_script_hex} whose program bytes read "
            "false under CastToBool; BIP 141 fails every "
            "witness program (versions 0 to 16, nested "
            "included) whose CastToBool value is zero, so "
            "this transaction is in no block")
    if not nested and script_sig:
        raise ChainViewError(
            f"{what} {txid} spends witness program "
            f"{prev_script_hex} under a {len(script_sig)}-byte "
            "scriptSig; BIP 141 requires the scriptSig of a "
            "native witness program to be exactly empty, so "
            "this transaction is in no block")
    if version == 0 and program_len == 20:
        if len(sizes) != 2 or max(sizes) > 520:
            raise ChainViewError(
                f"{what} {txid} spends P2WPKH prevout "
                f"{prev_script_hex} under witness item sizes "
                f"{sizes}; BIP 141 requires exactly two items "
                "of at most 520 bytes (signature, public key), "
                "so this transaction is in no block")
        if _hash160(items[1]) != program_bytes:
            raise ChainViewError(
                f"{what} {txid} spends P2WPKH prevout "
                f"{prev_script_hex} under a public key whose "
                "HASH160 is not the witness program; BIP 141 "
                "binds the key by that hash, so this "
                "transaction is in no block")
    elif version == 0 and program_len == 32:
        if not sizes or sizes[-1] > 10_000 \
                or any(s > 520 for s in sizes[:-1]):
            raise ChainViewError(
                f"{what} {txid} spends P2WSH prevout "
                f"{prev_script_hex} under witness item sizes "
                f"{sizes}; BIP 141 requires a witnessScript of "
                "at most 10,000 bytes under stack items of at "
                "most 520 bytes, so this transaction is in no "
                "block")
        if hashlib.sha256(items[-1]).digest() != program_bytes:
            raise ChainViewError(
                f"{what} {txid} spends P2WSH prevout "
                f"{prev_script_hex} revealing a "
                f"{sizes[-1]}-byte witnessScript whose "
                "SHA256 is not the witness program; BIP 141 "
                "binds the script by that hash, so this "
                "transaction is in no block")
        _check_executed_script(items[-1], "witnessScript",
                               prev_script_hex, txid, what)
        _check_stack_limit(len(sizes) - 1, items[-1],
                           "witnessScript", prev_script_hex,
                           txid, what)
        ws_final = _simulate_stack(
            items[:-1], items[-1], "witnessScript",
            prev_script_hex, txid, what)
        if ws_final is not None:
            _check_final_stack(
                ws_final, "witnessScript",
                prev_script_hex, txid, what, clean=True)
    elif version == 0:
        raise ChainViewError(
            f"{what} {txid} spends version-0 witness program "
            f"{prev_script_hex} of {program_len} bytes; BIP 141 "
            "defines only 20- and 32-byte version-0 programs "
            "and every other length fails, so this "
            "transaction is in no block")
    elif version == 1 and program_len == 32 and not nested:
        # BIP 341 binds only the native form; a P2SH-wrapped
        # v1 program is unencumbered. Annex first: at least
        # two items and the last opening 0x50 is set aside
        # before the path is decided.
        items = [bytes.fromhex(item)
                 for item in entry.get("witness") or []]
        if len(items) >= 2 and items[-1][:1] == b"\x50":
            items = items[:-1]
        if not items:
            raise ChainViewError(
                f"{what} {txid} spends Taproot prevout "
                f"{prev_script_hex} under an empty witness; "
                "BIP 341 key-path and script-path spends both "
                "carry a witness, so this transaction is in "
                "no block")
        if len(items) == 1:
            sig = items[0]
            if len(sig) != 64 and not (
                    len(sig) == 65 and sig[64] in
                    (0x01, 0x02, 0x03, 0x81, 0x82, 0x83)):
                raise ChainViewError(
                    f"{what} {txid} spends Taproot prevout "
                    f"{prev_script_hex} under a one-item "
                    f"witness of {len(sig)} bytes; BIP 341 "
                    "key-path spending requires a 64-byte "
                    "signature, or 65 bytes with a defined "
                    "non-default sighash byte, so this "
                    "transaction is in no block")
        else:
            control = items[-1]
            if len(control) < 33 \
                    or (len(control) - 33) % 32 \
                    or (len(control) - 33) // 32 > 128:
                raise ChainViewError(
                    f"{what} {txid} spends Taproot prevout "
                    f"{prev_script_hex} under a script-path "
                    f"witness whose control block is "
                    f"{len(control)} bytes; BIP 341 requires "
                    "33 + 32m bytes with m at most 128, so "
                    "this transaction is in no block")
            # BIP 342 resource limits bind the initial stack
            # of a tapscript leaf (0xc0/0xc1), and EvalScript
            # binds the tapscript's own pushes -- unless the
            # tapscript carries an OP_SUCCESSx opcode, which
            # succeeds while decoding, before either check.
            # Other leaf versions are unencumbered, and
            # tapscript carries no op-count cap.
            if control[0] & 0xFE == 0xC0 \
                    and not _tapscript_has_op_success(items[-2]):
                _check_stack_limit(len(items) - 2, items[-2],
                                   "tapscript", prev_script_hex,
                                   txid, what,
                                   judge_initial=True)
                if any(len(item) > MAX_SCRIPT_ELEMENT_SIZE
                       for item in items[:-2]):
                    raise ChainViewError(
                        f"{what} {txid} spends Taproot prevout "
                        f"{prev_script_hex} under a script-path "
                        "witness whose initial stack carries a "
                        f"{max(len(i) for i in items[:-2])}-byte "
                        f"item; BIP 342 caps a stack element at "
                        f"{MAX_SCRIPT_ELEMENT_SIZE} bytes, so "
                        "this transaction is in no block")
                _check_executed_script(
                    items[-2], "tapscript", prev_script_hex,
                    txid, what, count_ops=False,
                    tapscript=True)
                ts_final = _simulate_stack(
                    items[:-2], items[-2], "tapscript",
                    prev_script_hex, txid, what)
                if ts_final is not None:
                    _check_final_stack(
                        ts_final, "tapscript",
                        prev_script_hex, txid, what,
                        clean=True)
    # Other versions/lengths are anyone-can-spend by design
    # (future soft forks); only the empty-scriptSig and
    # CastToBool rules above bind them today.


def _bind_raw_tx(view, raw_hex, txid):
    """The JSON payload must describe the raw transaction exactly.

    Returns the parsed raw transaction for the caller's own
    bindings (finality, BIP 34 coinbase height).
    """
    raw = parse_raw_tx(raw_hex, txid)
    for field in ("version", "locktime", "size", "weight"):
        if view[field] != raw[field]:
            raise ChainViewError(
                f"payload {field} {view[field]} != raw "
                f"transaction {raw[field]} for {txid}")
    if len(view["inputs"]) != len(raw["inputs"]) \
            or len(view["outputs"]) != len(raw["outputs"]):
        raise ChainViewError(
            f"payload input/output count != raw transaction "
            f"for {txid}")
    for claimed, actual in zip(view["inputs"], raw["inputs"], strict=True):
        if bool(claimed.get("coinbase")) \
                != bool(actual.get("coinbase")) \
                or claimed["sequence"] != actual["sequence"] \
                or (not actual.get("coinbase") and (
                    claimed["txid"] != actual["txid"]
                    or claimed["vout"] != actual["vout"])):
            raise ChainViewError(
                f"payload input {claimed!r} != raw transaction "
                f"input {actual!r} for {txid}")
    for claimed, actual in zip(view["outputs"], raw["outputs"], strict=True):
        if claimed["scriptpubkey"] != actual["scriptpubkey"] \
                or claimed["value_sats"] != actual["value_sats"]:
            raise ChainViewError(
                f"payload output {claimed!r} != raw transaction "
                f"output {actual!r} for {txid}")
    return raw


def _bind_prevouts(view, raw, fetch, base, txid):
    """Each claimed prevout must be the prev transaction's output.

    The prev raw transaction must hash to the prev txid the
    (already hash-bound) input spends, and its named output
    must carry exactly the claimed script and value -- the two
    numbers the fee re-derivation and expected_inputs judge --
    and the raw input's scriptSig/witness must be the shape
    that prevout script demands (BIP 141/341).
    Returns how many prevouts were bound (0 for a coinbase).
    """
    cache = {}
    bound = 0
    for entry, raw_entry in zip(view["inputs"], raw["inputs"], strict=True):
        if entry.get("coinbase"):
            continue
        prev_txid = entry["txid"]
        if prev_txid not in cache:
            cache[prev_txid] = parse_raw_tx(
                fetch(f"{base}/tx/{prev_txid}/hex"), prev_txid)
        prev_outputs = cache[prev_txid]["outputs"]
        if entry["vout"] >= len(prev_outputs):
            raise ChainViewError(
                f"prevout {prev_txid}:{entry['vout']} does not "
                f"exist ({len(prev_outputs)} outputs) for {txid}")
        actual = prev_outputs[entry["vout"]]
        if actual["scriptpubkey"] != entry["scriptpubkey"] \
                or actual["value_sats"] != entry["value_sats"]:
            raise ChainViewError(
                f"claimed prevout {prev_txid}:{entry['vout']} "
                f"({entry['scriptpubkey']}, "
                f"{entry['value_sats']} sats) != previous "
                f"transaction output ({actual['scriptpubkey']}, "
                f"{actual['value_sats']} sats) for {txid}; the "
                "fee would re-derive from invented coins")
        _check_spend_shape(raw_entry, actual["scriptpubkey"],
                           txid, "transaction")
        bound += 1
    return bound


def _bind_value_conservation(raw, txid, fetch, base, cache, what):
    """A non-coinbase transaction cannot pay out more than it spends.

    Every input must name an output that exists in the previous
    transaction's raw contents (`/tx/<prev_txid>/hex` hashing to
    the prev txid), the input values must total at most
    MAX_MONEY (`bad-txns-inputvalues-outofrange`), and that total
    must cover the outputs (`bad-txns-in-belowout`) -- consensus
    creates no money inside a transaction, so one paying out
    more than its inputs is in no block, however exact its
    contents, inclusion, and claimed place read. A coinbase is
    exempt: its inputs are the subsidy and the block's fees,
    which this view does not fetch. Each input's
    scriptSig/witness must also be the shape its prevout
    script demands (BIP 141/341). Previous transactions are
    fetched once per distinct txid through `cache`. Raises
    ChainViewError.
    """
    if any(i.get("coinbase") for i in raw["inputs"]):
        return
    total_in = 0
    for entry in raw["inputs"]:
        prev_txid = entry["txid"]
        if prev_txid == txid:
            raise ChainViewError(
                f"{what} {txid} spends its own output "
                f"{prev_txid}:{entry['vout']}; a transaction "
                "cannot fund itself, so it is in no block")
        if prev_txid not in cache:
            cache[prev_txid] = parse_raw_tx(
                fetch(f"{base}/tx/{prev_txid}/hex"), prev_txid)
        prev_outputs = cache[prev_txid]["outputs"]
        if entry["vout"] >= len(prev_outputs):
            raise ChainViewError(
                f"{what} {txid} spends {prev_txid}:"
                f"{entry['vout']}, which does not exist "
                f"({len(prev_outputs)} outputs); consensus "
                "rejects spending a coin that was never "
                "created, so this transaction is in no block")
        _check_spend_shape(
            entry, prev_outputs[entry["vout"]]["scriptpubkey"],
            txid, what)
        total_in += prev_outputs[entry["vout"]]["value_sats"]
        if total_in > MAX_MONEY_SATS:
            raise ChainViewError(
                f"{what} {txid} spends {total_in} sats in "
                "total, above the whole supply; consensus "
                "rejects it (bad-txns-inputvalues-outofrange), "
                "so this transaction is in no block")
    total_out = sum(o["value_sats"] for o in raw["outputs"])
    if total_in < total_out:
        raise ChainViewError(
            f"{what} {txid} pays out {total_out} sats from "
            f"{total_in} sats of inputs; consensus rejects "
            "value out above value in "
            "(bad-txns-in-belowout), so this transaction is "
            "in no block")


def _bind_utxos(utxos, address, fetch, base, tip):
    """Each UTXO must be an output of the transaction it names.

    The raw transaction must hash to the claimed txid and its
    named output must pay exactly this address's scriptPubKey
    exactly the claimed value -- the outpoint, value, and script
    the funding PSBT is built from. A confirmed UTXO must also
    prove inclusion in its claimed block (merkle proof folding
    to that block's header), and every listed UTXO must read
    unspent in its transaction's own outspends on this
    endpoint -- a spent answer (mempool or confirmed) is the
    endpoint contradicting its UTXO list. And every listed UTXO
    must be spendable at `tip`: a coinbase output needs
    COINBASE_MATURITY confirmations before the next block may
    spend it, its scriptSig must commit its claimed height
    (BIP 34), and a coinbase-shaped mempool UTXO is a shape no
    chain produces; and a confirmed UTXO's transaction must be
    final in its claimed block -- a locktime at or above that
    block's height (or timestamp) is a confirmation consensus
    never produces; and a non-coinbase UTXO transaction must
    conserve value -- every input an existing output of its
    previous transaction's raw contents, input total at most
    MAX_MONEY and at least the output total -- so a coin
    created from inputs worth less than it pays (or naming
    outputs that do not exist) fails that endpoint; and each
    input's scriptSig/witness must be the shape its prevout
    script demands (BIP 141/341), so a coin created by a
    witness-less spend of a witness program fails it too. Raw
    transactions, proofs, headers, and outspends are fetched
    once per distinct txid/block however many outputs of it
    the wallet holds. Returns the bound counts: UTXOs bound to
    contents, confirmed UTXOs bound to their block, and UTXOs
    bound unspent.
    """
    script = script_pubkey_hex(address)
    raw_cache, proof_cache, header_cache = {}, {}, {}
    outspends_cache, prev_cache = {}, {}
    bound = inclusions = unspent = mature = final = value = 0
    spend_shape = 0
    for entry in utxos["confirmed"] + utxos["mempool"]:
        txid = entry["txid"]
        if txid not in raw_cache:
            raw_cache[txid] = parse_raw_tx(
                fetch(f"{base}/tx/{txid}/hex"), txid)
        outputs = raw_cache[txid]["outputs"]
        if entry["vout"] >= len(outputs):
            raise ChainViewError(
                f"utxo {txid}:{entry['vout']} does not exist "
                f"({len(outputs)} outputs) for {address}")
        actual = outputs[entry["vout"]]
        if actual["scriptpubkey"] != script \
                or actual["value_sats"] != entry["value_sats"]:
            raise ChainViewError(
                f"claimed utxo {txid}:{entry['vout']} "
                f"({entry['value_sats']} sats to {address}) != "
                f"transaction output ({actual['scriptpubkey']}, "
                f"{actual['value_sats']} sats); the funding "
                "input is not the coin the transaction created")
        bound += 1
        _bind_value_conservation(
            raw_cache[txid], txid, fetch, base, prev_cache,
            "listed utxo transaction")
        value += 1
        # A coinbase's shape is its witness reserved value,
        # judged in parse_raw_tx; a non-coinbase's inputs are
        # judged against their prevouts just above.
        spend_shape += 1
        if any(i.get("coinbase")
               for i in raw_cache[txid]["inputs"]):
            if "block_height" not in entry:
                raise ChainViewError(
                    f"listed utxo {txid}:{entry['vout']} for "
                    f"{address} is a coinbase output listed as "
                    "mempool; a coinbase exists only inside a "
                    "block, so the coin is not there to fund "
                    "from")
            _check_coinbase_height(
                raw_cache[txid]["inputs"], entry["block_height"],
                txid, "listed utxo transaction")
            confirmations = tip - entry["block_height"] + 1
            if confirmations < COINBASE_MATURITY:
                raise ChainViewError(
                    f"listed utxo {txid}:{entry['vout']} for "
                    f"{address} is an immature coinbase output "
                    f"({confirmations} confirmations at tip "
                    f"{tip}, maturity {COINBASE_MATURITY}); "
                    "consensus rejects spending it yet, so it "
                    "cannot fund WP5")
        mature += 1
        if txid not in outspends_cache:
            outspends_cache[txid] = parse_outspends(
                fetch(f"{base}/tx/{txid}/outspends"), txid,
                len(outputs))
        outspend = outspends_cache[txid][entry["vout"]]
        if outspend["spent"]:
            raise ChainViewError(
                f"listed utxo {txid}:{entry['vout']} for "
                f"{address} is spent by "
                f"{outspend['spender_txid']} on this endpoint; "
                "the UTXO list contradicts its own outspends, "
                "so the coin is not there to fund from")
        unspent += 1
        if "block_height" not in entry:
            continue
        if txid not in proof_cache:
            proof_cache[txid] = fetch(
                f"{base}/tx/{txid}/merkle-proof")
        block_hash = entry["block_hash"]
        if block_hash not in header_cache:
            header_cache[block_hash] = fetch(
                f"{base}/block/{block_hash}/header")
        verify_inclusion(
            txid,
            {"confirmed": True,
             "block_height": entry["block_height"],
             "block_hash": block_hash,
             "block_time": entry["block_time"]},
            proof_cache[txid], header_cache[block_hash])
        inclusions += 1
        raw = raw_cache[txid]
        _check_final_in_block(
            raw["locktime"],
            [i["sequence"] for i in raw["inputs"]],
            entry, txid, "listed utxo transaction")
        final += 1
    return {"utxos_bound": bound,
            "utxo_inclusions_bound": inclusions,
            "utxos_unspent_bound": unspent,
            "utxos_mature_bound": mature,
            "utxos_final_bound": final,
            "utxos_value_bound": value,
            "utxos_spend_shape_bound": spend_shape}


def _bind_spenders(view, fetch, base, txid):
    """Each claimed spender must spend exactly this outpoint.

    The spender's raw transaction must hash to the spender txid
    and its named input must be (txid, vout) -- not a coinbase,
    not another outpoint, not an input index it does not have --
    and it must conserve value under the scriptSig/witness
    shape its prevout scripts demand (BIP 141/341): its
    inputs, bound to their previous transactions' raw
    contents, cover its outputs, so
    a spender paying out more than the funding output (and any
    other input) is worth is in no block. A confirmed spender
    must also prove inclusion in its claimed block (merkle
    proof folding to that block's header), as the transaction
    itself must. Returns how many spenders were bound (0 when
    every output is unspent).
    """
    raw_cache, proof_cache, header_cache = {}, {}, {}
    prev_cache = {}
    bound = 0
    for vout, entry in enumerate(view["outspends"]):
        if not entry["spent"]:
            continue
        spender = entry["spender_txid"]
        if spender not in raw_cache:
            raw_cache[spender] = parse_raw_tx(
                fetch(f"{base}/tx/{spender}/hex"), spender)
            _bind_value_conservation(
                raw_cache[spender], spender, fetch, base,
                prev_cache, "claimed spender")
        inputs = raw_cache[spender]["inputs"]
        vin = entry["spender_vin"]
        if vin >= len(inputs):
            raise ChainViewError(
                f"spender {spender} has no input {vin} "
                f"({len(inputs)} inputs) for {txid}:{vout}")
        actual = inputs[vin]
        if actual.get("txid") != txid or actual.get("vout") != vout:
            raise ChainViewError(
                f"claimed spender {spender} input {vin} spends "
                f"{actual.get('txid')}:{actual.get('vout')}, not "
                f"{txid}:{vout}; the output was not spent by "
                "the transaction named")
        status = entry["status"]
        if status["confirmed"]:
            raw = raw_cache[spender]
            _check_final_in_block(
                raw["locktime"],
                [i["sequence"] for i in raw["inputs"]],
                status, spender, "claimed spender")
            if spender not in proof_cache:
                proof_cache[spender] = fetch(
                    f"{base}/tx/{spender}/merkle-proof")
            block_hash = status["block_hash"]
            if block_hash not in header_cache:
                header_cache[block_hash] = fetch(
                    f"{base}/block/{block_hash}/header")
            verify_inclusion(spender, status,
                             proof_cache[spender],
                             header_cache[block_hash])
        bound += 1
    return bound


def verify_inclusion(txid, status, proof, header_hex):
    """Fold the merkle proof to the claimed block's header root.

    The header must hash to the claimed block hash and carry the
    claimed block time; the Electrum-format branch (display-order
    hashes, position LSB-first) must fold the txid to that
    header's merkle root at the claimed height. Returns the
    inclusion record both endpoints must agree on.
    """
    if not _is_hex64(txid):
        raise ChainViewError(f"not a canonical txid: {txid!r}")
    # The claimed status is judged in the same canonical shape
    # as every parsed status, and only a confirmed one can be
    # proven in a block; an equal-valued type flip of the
    # height (true for 1, 1.0 for 1) is not the claimed block.
    status = _parse_tx_status(status, txid)
    if not status["confirmed"]:
        raise ChainViewError(
            f"unconfirmed transaction {txid} has no inclusion "
            "to prove")
    if not isinstance(proof, dict) \
            or set(proof) != {"block_height", "merkle", "pos"} \
            or not _is_int(proof["block_height"], 0, 10_000_000) \
            or proof["block_height"] != status["block_height"] \
            or not isinstance(proof["merkle"], list) \
            or len(proof["merkle"]) > 32 \
            or any(not _is_hex64(h) for h in proof["merkle"]) \
            or not _is_int(proof["pos"], 0,
                           (1 << len(proof["merkle"])) - 1):
        raise ChainViewError(
            f"bad merkle proof for {txid}: {proof!r}")
    if not isinstance(header_hex, str) or len(header_hex) != 160 \
            or any(c not in "0123456789abcdef" for c in header_hex):
        raise ChainViewError(
            f"bad block header for {txid}: {header_hex!r}")
    header = bytes.fromhex(header_hex)
    if _dsha256(header)[::-1].hex() != status["block_hash"]:
        raise ChainViewError(
            f"block header does not hash to "
            f"{status['block_hash']} for {txid}")
    if int.from_bytes(header[68:72], "little") \
            != status["block_time"]:
        raise ChainViewError(
            f"block header timestamp != claimed block time "
            f"for {txid}")
    node = bytes.fromhex(txid)[::-1]
    pos = proof["pos"]
    for sibling_hex in proof["merkle"]:
        sibling = bytes.fromhex(sibling_hex)[::-1]
        node = _dsha256(sibling + node) if pos & 1 \
            else _dsha256(node + sibling)
        pos >>= 1
    if node != header[36:68]:
        raise ChainViewError(
            f"merkle proof for {txid} does not fold to the "
            f"root of block {status['block_hash']}; the "
            "transaction is not proven in that block")
    return {"block_height": status["block_height"],
            "pos": proof["pos"],
            "merkle_root": header[36:68][::-1].hex()}


def tx_status(txid, fetch=None, endpoints=ENDPOINTS,
              require_unspent_vout=None, expected_output=None,
              expected_outputs=None, expected_inputs=None,
              expected_version=None, expected_locktime=None,
              expected_sequences=None):
    """Corroborated transaction view for WP5 acceptance.

    Every endpoint is asked for the transaction, its outspends,
    and the tip height, and each confirmed block (the
    transaction's and any spender's) must be the block that
    endpoint's best chain has at that height; per endpoint
    confirmations re-derive as
    tip - block_height + 1 (a tip below the block fails that
    endpoint). "ready" requires a quorum of
    MIN_CORROBORATING_SOURCES endpoints to answer and every
    answering endpoint to agree on the canonical view exactly,
    the transaction
    confirmed, and -- when require_unspent_vout names an output
    (0 for a vault funding output) -- that output unspent on the
    agreed view. When expected_output is (vout, scriptpubkey_hex,
    value_sats), that output must also pay exactly that script
    exactly that many sats (output 0 = 2*C to the vault key for a
    funding transaction): a confirmed transaction paying someone
    else is corroborated, but it is not the agreed funding.
    When expected_inputs is a sequence of (vin, prev_txid,
    prev_vout, scriptpubkey_hex, value_sats), it must name every
    input exactly -- same count, all vins, each outpoint, prevout
    script and value -- so a CET spending an unrelated UTXO, or
    an extra input burned into the fee, is never ready either.
    expected_version / expected_locktime bind the header fields
    exactly, and expected_sequences (one sequence per input, in
    vin order, complete set) binds every input sequence -- so a
    refund confirmed early under locktime 0 / final sequence,
    or a funding/CET signalling RBF, is never ready either.
    Every claimed prevout must also be the named output of the
    previous transaction's raw contents, so the fee cannot
    re-derive from coins an endpoint invented, and every
    claimed spender must spend exactly the outpoint it is
    claimed against (raw contents, plus inclusion when
    confirmed) and conserve value (its inputs cover its
    outputs), so "spent by this txid" is never pure claim,
    and a confirmed transaction (or spender) must be final in
    its claimed block, so a refund "confirmed" before its
    maturity locktime is never ready either, and a confirmed
    coinbase must commit its claimed height in its scriptSig
    (BIP 34), so a coinbase from another height is never ready
    at this one, and every input's scriptSig/witness must be
    the shape its bound prevout script demands (BIP 141/341),
    so a witness-less spend of a witness program -- or one
    breaking the consensus script/element size caps -- is
    never ready either.
    Disagreement or a lone answer reports the conservative
    (fewest-confirmations) view, never ready.
    """
    if not _is_hex64(txid):
        raise ChainViewError(f"not a canonical txid: {txid!r}")
    if require_unspent_vout is not None and not _is_int(
            require_unspent_vout, 0, MAX_TX_IO):
        raise ChainViewError(
            f"bad --require-unspent-vout: {require_unspent_vout!r}")
    if expected_output is not None and expected_outputs is not None:
        raise ChainViewError(
            "expected_output and expected_outputs may not be combined")
    expectations = []
    if expected_output is not None:
        expectations = [expected_output]
    elif expected_outputs is not None:
        if isinstance(expected_outputs, (str, bytes)) \
                or not expected_outputs:
            raise ChainViewError(
                "expected_outputs must be a non-empty sequence of "
                f"(vout, scriptpubkey_hex, value_sats), got "
                f"{expected_outputs!r}")
        try:
            expectations = list(expected_outputs)
        except TypeError as exc:
            raise ChainViewError(
                "expected_outputs must be a non-empty sequence of "
                f"(vout, scriptpubkey_hex, value_sats), got "
                f"{expected_outputs!r}") from exc
    parsed_expectations = []
    for expectation in expectations:
        try:
            exp_vout, exp_script, exp_value = expectation
        except (TypeError, ValueError) as exc:
            raise ChainViewError(
                "expected output must be (vout, scriptpubkey_hex, "
                f"value_sats), got {expectation!r}") from exc
        if not _is_int(exp_vout, 0, MAX_TX_IO) \
                or not isinstance(exp_script, str) \
                or not exp_script or len(exp_script) % 2 \
                or len(exp_script) > 20_000 or any(
                    c not in "0123456789abcdef"
                    for c in exp_script) \
                or not _is_int(exp_value, 0, MAX_MONEY_SATS):
            raise ChainViewError(
                f"bad expected output: {expectation!r}")
        if exp_vout in [e[0] for e in parsed_expectations]:
            raise ChainViewError(
                f"expected outputs name vout {exp_vout} twice")
        parsed_expectations.append((exp_vout, exp_script, exp_value))
    parsed_inputs = []
    if expected_inputs is not None:
        if isinstance(expected_inputs, (str, bytes)) \
                or not expected_inputs:
            raise ChainViewError(
                "expected_inputs must be a non-empty sequence of "
                "(vin, prev_txid, prev_vout, scriptpubkey_hex, "
                f"value_sats), got {expected_inputs!r}")
        try:
            input_expectations = list(expected_inputs)
        except TypeError as exc:
            raise ChainViewError(
                "expected_inputs must be a non-empty sequence of "
                "(vin, prev_txid, prev_vout, scriptpubkey_hex, "
                f"value_sats), got {expected_inputs!r}") from exc
        for expectation in input_expectations:
            try:
                (exp_vin, exp_prev_txid, exp_prev_vout,
                 exp_script, exp_value) = expectation
            except (TypeError, ValueError) as exc:
                raise ChainViewError(
                    "expected input must be (vin, prev_txid, "
                    "prev_vout, scriptpubkey_hex, value_sats), "
                    f"got {expectation!r}") from exc
            if not _is_int(exp_vin, 0, MAX_TX_IO) \
                    or not _is_hex64(exp_prev_txid) \
                    or exp_prev_txid == txid \
                    or not _is_int(exp_prev_vout, 0, 2**32 - 1) \
                    or not isinstance(exp_script, str) \
                    or not exp_script or len(exp_script) % 2 \
                    or len(exp_script) > 20_000 or any(
                        c not in "0123456789abcdef"
                        for c in exp_script) \
                    or not _is_int(exp_value, 0, MAX_MONEY_SATS):
                raise ChainViewError(
                    f"bad expected input: {expectation!r}")
            if exp_vin in [e[0] for e in parsed_inputs]:
                raise ChainViewError(
                    f"expected inputs name vin {exp_vin} twice")
            if (exp_prev_txid, exp_prev_vout) in [
                    (e[1], e[2]) for e in parsed_inputs]:
                raise ChainViewError(
                    "expected inputs name outpoint "
                    f"{exp_prev_txid}:{exp_prev_vout} twice")
            parsed_inputs.append((exp_vin, exp_prev_txid,
                                  exp_prev_vout, exp_script,
                                  exp_value))
    if expected_version is not None and not _is_int(
            expected_version, 1, 3):
        raise ChainViewError(
            f"bad expected version: {expected_version!r}")
    if expected_locktime is not None and not _is_int(
            expected_locktime, 0, 2**32 - 1):
        raise ChainViewError(
            f"bad expected locktime: {expected_locktime!r}")
    parsed_sequences = None
    if expected_sequences is not None:
        if isinstance(expected_sequences, (str, bytes)) \
                or not expected_sequences:
            raise ChainViewError(
                "expected_sequences must be a non-empty sequence "
                f"of input sequences, got {expected_sequences!r}")
        try:
            parsed_sequences = list(expected_sequences)
        except TypeError as exc:
            raise ChainViewError(
                "expected_sequences must be a non-empty sequence "
                f"of input sequences, got {expected_sequences!r}") \
                from exc
        if any(not _is_int(s, 0, 2**32 - 1)
               for s in parsed_sequences):
            raise ChainViewError(
                f"bad expected sequences: {expected_sequences!r}")
    endpoints = _check_endpoints(endpoints)
    if fetch is None:
        def fetch(url):
            if "/block-height/" in url or url.endswith("/header"):
                return _fetch_text(url)
            if url.endswith("/hex"):
                return _fetch_text(
                    url, max_bytes=2 * 4_000_000 + 1024)
            cap = MAX_TX_RESPONSE_BYTES if "/tx/" in url \
                else MAX_RESPONSE_BYTES
            return _fetch_json(url, max_bytes=cap)
    errors, views = [], []
    for label, base in endpoints:
        try:
            view = parse_tx(fetch(f"{base}/tx/{txid}"), txid)
            raw = _bind_raw_tx(view, fetch(f"{base}/tx/{txid}/hex"),
                               txid)
            if view["status"]["confirmed"]:
                _check_coinbase_height(
                    raw["inputs"],
                    view["status"]["block_height"],
                    txid, "transaction")
                _check_final_in_block(
                    view["locktime"],
                    [i["sequence"] for i in view["inputs"]],
                    view["status"], txid, "transaction")
            view["prevouts_bound"] = _bind_prevouts(
                view, raw, fetch, base, txid)
            view["inclusion"] = (
                verify_inclusion(
                    txid, view["status"],
                    fetch(f"{base}/tx/{txid}/merkle-proof"),
                    fetch(f"{base}/block/"
                          f"{view['status']['block_hash']}/header"))
                if view["status"]["confirmed"] else None)
            view["outspends"] = parse_outspends(
                fetch(f"{base}/tx/{txid}/outspends"), txid,
                len(view["outputs"]))
            # The transaction and its spenders share one chain:
            # a spender confirmed at the transaction's height
            # under a different hash is a second block at that
            # height, which no chain produces.
            _check_block_identity(
                [(txid, view["status"])]
                + [(e["spender_txid"], e["status"])
                   for e in view["outspends"] if e["spent"]],
                f"{label} view of {txid} and its spenders")
            tip = fetch(f"{base}/blocks/tip/height")
            if not _is_int(tip, 0, 10_000_000):
                raise ChainViewError(
                    f"{label} tip height is not an integer: "
                    f"{tip!r}")
            view["tip_height"] = tip
            for outspend in view["outspends"]:
                if not outspend["spent"] \
                        or not outspend["status"]["confirmed"]:
                    continue
                spender_height = \
                    outspend["status"]["block_height"]
                if not view["status"]["confirmed"] \
                        or spender_height \
                        < view["status"]["block_height"] \
                        or spender_height > tip:
                    raise ChainViewError(
                        f"{label} spender of {txid} confirmed "
                        f"at {spender_height}, outside the "
                        f"transaction's own block and tip {tip}")
            _verify_block_ancestry(
                fetch, base, label,
                [(st["block_height"], st["block_hash"])
                 for st in [view["status"]]
                 + [e["status"] for e in view["outspends"]
                    if e["spent"]]
                 if st["confirmed"]])
            view["spenders_bound"] = _bind_spenders(
                view, fetch, base, txid)
            if view["status"]["confirmed"]:
                if tip < view["status"]["block_height"]:
                    raise ChainViewError(
                        f"{label} tip {tip} below block height "
                        f"{view['status']['block_height']} for "
                        f"{txid}")
                view["confirmations"] = \
                    tip - view["status"]["block_height"] + 1
            else:
                view["confirmations"] = 0
            view["source"] = label
            views.append(view)
        except Exception as exc:  # network, HTTP, JSON, shape
            errors.append(f"{label}: {exc}")
    if not views:
        raise ChainViewError(
            f"no Signet API answered tx {txid} "
            f"({'; '.join(errors)})")
    canonical = [{k: v for k, v in view.items()
                  if k not in ("source", "tip_height",
                               "confirmations")}
                 for view in views]
    agree = all(c == canonical[0] for c in canonical)
    corroborated = agree \
        and len(views) >= MIN_CORROBORATING_SOURCES
    if not agree:
        errors.append("endpoints disagree on the transaction view")
    conservative = min(views, key=lambda v: v["confirmations"])
    if require_unspent_vout is not None \
            and require_unspent_vout >= len(conservative["outputs"]):
        raise ChainViewError(
            f"vout {require_unspent_vout} does not exist on "
            f"{txid} ({len(conservative['outputs'])} outputs)")
    expected_list = []
    for exp_vout, exp_script, exp_value in parsed_expectations:
        if exp_vout >= len(conservative["outputs"]):
            raise ChainViewError(
                f"vout {exp_vout} does not exist on {txid} "
                f"({len(conservative['outputs'])} outputs)")
        actual = conservative["outputs"][exp_vout]
        expected_list.append({
            "vout": exp_vout, "scriptpubkey": exp_script,
            "value_sats": exp_value,
            "matches": actual["scriptpubkey"] == exp_script
            and actual["value_sats"] == exp_value})
    # The plural form is the complete set: an output the operator
    # did not name is an output nobody agreed to, however exact
    # the named ones are.
    exact_set = expected_outputs is None or (
        len(expected_list) == len(conservative["outputs"])
        and {e["vout"] for e in expected_list}
        == set(range(len(conservative["outputs"]))))
    input_list = []
    for (exp_vin, exp_prev_txid, exp_prev_vout,
         exp_script, exp_value) in parsed_inputs:
        if exp_vin >= len(conservative["inputs"]):
            raise ChainViewError(
                f"vin {exp_vin} does not exist on {txid} "
                f"({len(conservative['inputs'])} inputs)")
        actual = conservative["inputs"][exp_vin]
        input_list.append({
            "vin": exp_vin, "prev_txid": exp_prev_txid,
            "prev_vout": exp_prev_vout,
            "scriptpubkey": exp_script, "value_sats": exp_value,
            # A coinbase input carries no prevout to match.
            "matches": actual.get("txid") == exp_prev_txid
            and actual.get("vout") == exp_prev_vout
            and actual.get("scriptpubkey") == exp_script
            and actual.get("value_sats") == exp_value})
    # Same completeness rule as outputs: an input the operator
    # did not name is coins nobody agreed to spend (and fee
    # nobody agreed to burn).
    exact_inputs = expected_inputs is None or (
        len(input_list) == len(conservative["inputs"])
        and {e["vin"] for e in input_list}
        == set(range(len(conservative["inputs"]))))
    # Header binding: version/locktime exact, sequences the
    # complete per-input set in vin order (a partial list leaves
    # an unnamed input's RBF/locktime signalling unjudged).
    version_match = expected_version is None or \
        conservative["version"] == expected_version
    locktime_match = expected_locktime is None or \
        conservative["locktime"] == expected_locktime
    sequence_list = []
    if parsed_sequences is not None:
        for vin, exp_sequence in enumerate(parsed_sequences):
            if vin >= len(conservative["inputs"]):
                raise ChainViewError(
                    f"vin {vin} does not exist on {txid} "
                    f"({len(conservative['inputs'])} inputs)")
            sequence_list.append({
                "vin": vin, "sequence": exp_sequence,
                "matches": conservative["inputs"][vin]
                ["sequence"] == exp_sequence})
    exact_sequences = parsed_sequences is None or (
        len(sequence_list) == len(conservative["inputs"])
        and all(e["matches"] for e in sequence_list))
    result = dict(conservative)
    result["expected_output"] = (expected_list[0]
                                 if expected_output is not None
                                 else None)
    result["expected_outputs"] = expected_list
    result["expected_outputs_exact"] = exact_set
    result["expected_inputs"] = input_list
    result["expected_inputs_exact"] = exact_inputs
    result["expected_version"] = (
        {"version": expected_version, "matches": version_match}
        if expected_version is not None else None)
    result["expected_locktime"] = (
        {"locktime": expected_locktime, "matches": locktime_match}
        if expected_locktime is not None else None)
    result["expected_sequences"] = sequence_list
    result["expected_sequences_exact"] = exact_sequences
    result["sources"] = {v["source"]: v["confirmations"]
                         for v in views}
    result["tip_heights"] = {v["source"]: v["tip_height"]
                             for v in views}
    result["corroborated"] = corroborated
    result["endpoint_errors"] = errors
    result["ready"] = corroborated \
        and conservative["status"]["confirmed"] \
        and exact_set \
        and all(e["matches"] for e in expected_list) \
        and exact_inputs \
        and all(e["matches"] for e in input_list) \
        and version_match and locktime_match \
        and exact_sequences \
        and (require_unspent_vout is None
             or not conservative["outspends"]
             [require_unspent_vout]["spent"])
    return result
