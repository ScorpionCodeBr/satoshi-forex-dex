#!/usr/bin/env python3
"""SFD docs-as-code sync validator (audit 2026-12-17, TASK-15/M9).

Validates, offline and with the standard library only:

1. ``spec/params.json`` (the SSOT index of DECISIONS.md sections 1-20
   plus funding, sections 21-22/34)
   parses, and its key values are present, with the same value, in the
   English and Portuguese whitepapers (and, where stated, in
   ARCHITECTURE.md / ROADMAP.md / prototype/runbook.md).
2. Numbered-section parity between each EN document and its
   ``.pt-BR.md`` pair (WHITEPAPER, PHASE1_PLAN, MANIFESTO).
3. Declared test/check counts against their source: the
   audit_currency_math check count (by running it), Python unittest
   discovery counts, and the Rust ``#[test]`` count in source.
4. The design version string, everywhere it is declared: the
   CHANGELOG.md current-version line is canonical, and the top
   changelog entry (EN and PT-BR), both READMEs, the Rust crate
   (Cargo.toml) and its Cargo.lock entry must all carry exactly
   that version (2026-12-17: five crate bumps had been missed
   before this check existed; a version nobody checks drifts).
5. Known stale phrases from the 2026-12-17 adversarial audit stay gone
   (decided items listed as open, one-key FROST wording in the
   normative sections, duplicated decree reference, stale Signet
   status, the circular SATCAD ranking, the old JPY bank net).

Usage: ``python3 scripts/check_docs_sync.py [--root PATH]``
Exit 0 when every check passes, 1 otherwise. ``--root`` exists so a
mutated temporary copy can be shown to fail without touching the tree.
"""
import argparse
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

FAILS = []
OKS = []


def check(name, condition, detail=""):
    if condition:
        OKS.append(name)
    else:
        FAILS.append(f"{name}: {detail}" if detail else name)


def read(root, rel):
    path = root / rel
    return path.read_text(encoding="utf-8") if path.exists() else ""


def section_numbers(text):
    return re.findall(r"^#{2,3} (\d+(?:\.\d+)?)\.", text, re.M)


def version_checks(root):
    """(name, ok, detail) for every declared design-version string.

    Canonical source: the "Current design version" line of
    CHANGELOG.md. Everything else that declares the version must
    equal it exactly -- not merely contain it somewhere, because
    changelogs legitimately contain every older version too. The
    manifesto's own dated version and archived snapshots are
    deliberately not checked (history is not edited in place).
    Returns a list so a test can mutate a temporary copy and show
    the divergence is caught.
    """
    root = Path(root)
    results = []

    def add(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    changelog = read(root, "CHANGELOG.md")
    match = re.search(r"Current design version: (\d+\.\d+\.\d+)",
                      changelog)
    add("CHANGELOG.md declares a current design version", match)
    if not match:
        return results
    version = match.group(1)

    def top_entry(text):
        m = re.search(r"^## (\d+\.\d+\.\d+) —", text, re.M)
        return m.group(1) if m else None

    changelog_pt = read(root, "CHANGELOG.pt-BR.md")
    pt_current = re.search(r"Versão atual do desenho: (\d+\.\d+\.\d+)",
                           changelog_pt)
    readme = re.search(r"Design version \*\*(\d+\.\d+\.\d+)\*\*",
                       read(root, "README.md"))
    readme_pt = re.search(r"Versão do desenho \*\*(\d+\.\d+\.\d+)\*\*",
                          read(root, "README.pt-BR.md"))
    cargo = re.search(r'(?ms)^\[package\].*?^version = "(\d+\.\d+\.\d+)"',
                      read(root, "prototype/sfd-vault/Cargo.toml"))
    lock = re.search(r'name = "sfd-vault"\nversion = "(\d+\.\d+\.\d+)"',
                     read(root, "prototype/Cargo.lock"))
    surfaces = [
        ("CHANGELOG.md top entry", top_entry(changelog)),
        ("CHANGELOG.pt-BR.md current version",
         pt_current.group(1) if pt_current else None),
        ("CHANGELOG.pt-BR.md top entry", top_entry(changelog_pt)),
        ("README.md design version",
         readme.group(1) if readme else None),
        ("README.pt-BR.md design version",
         readme_pt.group(1) if readme_pt else None),
        ("Rust crate Cargo.toml version",
         cargo.group(1) if cargo else None),
        ("Cargo.lock sfd-vault version",
         lock.group(1) if lock else None),
    ]
    for label, found in surfaces:
        add(f"version {version} in {label}", found == version,
            f"found {found!r}, canonical {version!r}")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = parser.parse_args()
    root = Path(args.root).resolve()

    params_path = root / "spec" / "params.json"
    check("spec/params.json exists", params_path.exists())
    if not params_path.exists():
        return report()
    try:
        params = json.loads(params_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        check("spec/params.json parses", False, str(exc))
        return report()
    check("spec/params.json parses", True)

    def val(*keys):
        node = params
        for key in keys:
            node = node[key]
        return node["value"] if isinstance(node, dict) and "value" in node else node

    wp = read(root, "WHITEPAPER.md")
    wp_pt = read(root, "WHITEPAPER.pt-BR.md")
    arch = read(root, "ARCHITECTURE.md")
    roadmap = read(root, "ROADMAP.md")
    runbook = read(root, "prototype/runbook.md")
    phase1 = read(root, "PHASE1_PLAN.md")
    phase1_pt = read(root, "PHASE1_PLAN.pt-BR.md")

    # --- 1. SSOT key values present and equal in EN and PT-BR ---------
    # (label, params value, EN needle, PT needle); needles are built
    # from the params value so editing params.json without the docs
    # (or vice versa) fails here.
    roll_bps = val("fees", "protocol_roll_fee_bps")
    ceiling = val("fees", "protocol_roll_fee_annual_ceiling_bps") / 100
    amm_a = val("amm", "genesis_stableswap_amplification_A")
    cl_bps = val("amm", "genesis_cl_range_half_width_bps")
    # Funding, reconciled 2026-12-17: the curve is the fee,
    # [100, 800] bp is the legacy governance accrual bound, and
    # the needle is built from params so the checker can never
    # again hold a superseded band in place.
    fund_base = val("fees", "funding_curve_base_bps_per_year") // 100
    fund_kink = val("fees", "funding_curve_kink_utilisation_bps") // 100
    fund_cap = val("fees", "funding_curve_hard_cap_bps_per_year") // 100
    fund_full = val("fees", "funding_curve_full_utilisation_bps") // 100
    gov = [val("fees", f"governance_accrual_{k}_bps_per_year")
           for k in ("min", "max", "default")]
    split = "/".join(str(val("amm", k)) for k in (
        "fee_split_lp_percent", "fee_split_insurance_percent",
        "fee_split_protocol_percent"))
    pairs = [
        ("roll fee bps", f"{roll_bps} bp", f"{roll_bps} pb"),
        ("roll fee percent", "0.01%", "0,01%"),
        ("roll fee ceiling", f"{ceiling:.2f}%", f"{ceiling:.2f}%".replace(".", ",")),
        ("roll fee split EN/PT", "50% insurance", "50% fundo de seguro"),
        ("mint/redeem fee", "0.10% each", "0,10% cada"),
        ("amm swap fee", "0.05%", "0,05%"),
        ("funding curve",
         f"{fund_base}% APY to {fund_kink}% utilisation, "
         f"{fund_cap}% hard cap at {fund_full}%",
         f"{fund_base}% ao ano até {fund_kink}% de utilização, "
         f"teto duro de {fund_cap}% a {fund_full}%"),
        ("governance bound named", f"[{gov[0]}, {gov[1]}] bp",
         f"[{gov[0]}, {gov[1]}] pb"),
        ("insurance target", "5% of that currency's supply",
         "5% da oferta daquela moeda"),
        ("amm A", f"A = {amm_a}", f"A = {amm_a}"),
        ("cl range", f"{cl_bps} bps", f"{cl_bps} pb"),
        ("fee split", split, split),
        ("reserves 50/50", "50% CL / 50% stableswap", "50% CL / 50%"),
        ("breaker move", ">20% in 1 hour", ">20% em 1 hora"),
        ("stress twap", "15 minutes in a stress hour",
         "15 minutos numa hora de estresse"),
        ("bull2 per currency", "one token per currency", "um token por moeda"),
        ("two frost keys", "two distinct FROST group keys",
         "duas chaves de grupo FROST distintas"),
        ("event nonce dkg", "per-vault-event nonce DKG",
         "DKG de nonce novo por evento de cofre"),
        ("jpy bank net recalculated", "¥ 1,592,500", "¥ 1.592.500"),
        ("jpy saving recalculated", "+¥ 13,196.75", "+¥ 13.196,75"),
        ("satnok in section 12", "SATNOK design is also complete",
         "SATNOK também está concluído"),
        ("forwards 2x collateral", "hedger locks 2x", "hedger trava 2x"),
        ("forwards band", "[0.5x, 2.0x]", "[0,5x, 2,0x]"),
        ("weekly co-sign", "co-signature every 7 days",
         "co-assinatura do lado do usuário a cada 7 dias"),
        ("council outcome 21-22", "Council outcome (2026-12-17, DECISIONS.md sections 21-22)",
         "Resultado do conselho (2026-12-17, DECISIONS.md seções 21-22)"),
    ]
    for label, en_needle, pt_needle in pairs:
        check(f"params value in WHITEPAPER.md: {label}", en_needle in wp,
              f"missing {en_needle!r}")
        check(f"params value in WHITEPAPER.pt-BR.md: {label}",
              pt_needle in wp_pt, f"missing {pt_needle!r}")

    # Params self-consistency for the values the docs quote.
    check("params roll fee is 1 bp", roll_bps == 1, f"got {roll_bps}")
    check("params ceiling is 52 bps/year",
          val("fees", "protocol_roll_fee_annual_ceiling_bps") == 52)
    check("params fee split sums to 100",
          sum(val("amm", k) for k in ("fee_split_lp_percent",
              "fee_split_insurance_percent",
              "fee_split_protocol_percent")) == 100)
    check("params funding curve is 300/8000/1200/10000",
          (fund_base, fund_kink, fund_cap, fund_full)
          == (3, 80, 12, 100))
    check("params governance bound is [100, 800] default 300",
          gov == [100, 800, 300], f"got {gov}")
    check("params old stability band only under superseded",
          "stability_min_bps_per_year" not in params["fees"]
          and params["superseded"]["stability_fee_band"]
          ["max_bps_per_year"] == 800)
    for label, text, stale in [
            ("WHITEPAPER.md", wp, "1–8% APY, default 3%"),
            ("WHITEPAPER.pt-BR.md", wp_pt, "1–8% ao ano, padrão 3%"),
            ("RISKS.md", read(root, "RISKS.md"),
             "rises to 8% APY automatically"),
            ("RISKS.pt-BR.md", read(root, "RISKS.pt-BR.md"),
             "sobe a 8% ao ano automaticamente")]:
        check(f"superseded funding band absent in {label}",
              stale not in text)
    check("RISKS R4 names the 12% hard cap",
          "12% APY hard cap" in read(root, "RISKS.md")
          and "teto duro de 12%" in read(root, "RISKS.pt-BR.md"))
    check("params bond recorded undecided, not invented",
          val("bond", "keeper_bond") is None)

    for label, text, needle in [
        ("ARCHITECTURE two frost keys", arch, "two distinct FROST group"),
        ("ARCHITECTURE amm genesis", arch, f"A = {amm_a}"),
        ("ROADMAP signet wp5 done", roadmap, "both CETs confirmed in block 335268"),
        ("ROADMAP wp6 rolls dated", roadmap, "maturity on 2026-12-22"),
        ("runbook wp5 done title", runbook, "WP5 done 2026-12-15"),
        ("runbook decided rollup", runbook,
         "the decided rollup target (DECISIONS.md section 1"),
        ("PHASE1 wp5 block", phase1, "block 335268"),
        ("PHASE1.pt-BR wp5 block", phase1_pt, "bloco Signet 335268"),
    ]:
        check(label, needle in text, f"missing {needle!r}")

    # The decided rollup target is named only in DECISIONS.md
    # section 1 (company names stay out of the other documents by
    # the author's convention, 2026-12-17 sweep). These checks
    # therefore pin the decision reference, not a company name:
    # each document must still say the rollup target was decided
    # and point at DECISIONS section 1.
    for label, text in [("WHITEPAPER.md", wp),
                        ("WHITEPAPER.pt-BR.md", wp_pt),
                        ("ARCHITECTURE.md", arch)]:
        low = text.lower()
        check(f"{label} rollup decision reference",
              "rollup" in low and "decisions" in low
              and ("§1" in text or "section 1" in low
                   or "seção 1" in low or "(§1)" in text),
              "rollup/DECISIONS section 1 reference missing")
    check("params rollup target keeps names out",
          "DECISIONS" in str(val("rollup", "target")),
          f"got {val('rollup', 'target')!r}")

    # --- 2. EN/PT-BR numbered-section parity --------------------------
    # MANUAL and the operator runbook joined in slice C4 (2026-12-17):
    # the runbook was English-only, so a Portuguese reader had no
    # procedure at all; parity here keeps the pair from drifting.
    for base in ("WHITEPAPER", "PHASE1_PLAN", "MANIFESTO", "MANUAL",
                 "prototype/runbook"):
        en = section_numbers(read(root, f"{base}.md"))
        pt = section_numbers(read(root, f"{base}.pt-BR.md"))
        check(f"section parity {base} ({len(en)} sections)", en == pt,
              f"EN {en} != PT {pt}")

    # --- 3. Declared counts vs source ---------------------------------
    audit_script = root / "scripts" / "audit_currency_math.py"
    if audit_script.exists() and (root / "WHITEPAPER.md").exists():
        proc = subprocess.run(
            [sys.executable, str(audit_script)],
            capture_output=True, text=True, timeout=120)
        match = re.search(r"(\d+) checks passed, (\d+) failed", proc.stdout)
        check("audit_currency_math runs exit 0", proc.returncode == 0,
              proc.stdout + proc.stderr)
        if match:
            declared = match.group(1)
            for label, text in [("WHITEPAPER.md", wp),
                                ("WHITEPAPER.pt-BR.md", wp_pt),
                                ("ROADMAP.md", roadmap),
                                ("PHASE1_PLAN.md", phase1)]:
                check(f"declared audit count {declared} in {label}",
                      f"{declared} checks" in text
                      or f"{declared} verificações" in text
                      or f"{declared} checagens" in text)
    for rel, declared_in in [("prototype/tests", phase1),
                             ("prototype/oracle/tests", phase1)]:
        tests_dir = root / rel
        if tests_dir.is_dir():
            suite = unittest.defaultTestLoader.discover(
                str(tests_dir), top_level_dir=str(root))
            count = suite.countTestCases()
            check(f"declared {rel} count {count} in PHASE1_PLAN.md",
                  f"{count} tests" in declared_in
                  or f"{count} testes" in read(root, "PHASE1_PLAN.pt-BR.md"))
            check(f"declared {rel} count {count} in runbook",
                  f"{count} tests counted" in runbook)
            check(f"declared {rel} count {count} in runbook.pt-BR",
                  f"{count} testes contados"
                  in read(root, "prototype/runbook.pt-BR.md"))
    rust_src = root / "prototype" / "sfd-vault" / "src"
    if rust_src.is_dir():
        rust_count = sum(
            path.read_text(encoding="utf-8", errors="ignore").count("#[test]")
            for path in rust_src.rglob("*.rs"))
        check(f"declared Rust count {rust_count} in PHASE1_PLAN.md",
              f"{rust_count} `#[test]`" in phase1)
        check(f"declared Rust count {rust_count} in runbook",
              f"{rust_count} Rust" in runbook)

    # --- 4. Stale audit phrases stay gone -----------------------------
    stale = [
        ("WHITEPAPER.md", wp, "still open.\n3. **BULL2:** tradable token or"),
        ("WHITEPAPER.md", wp, "Undecided; needs modelling"),
        ("WHITEPAPER.md", wp, "after the real and the loonie"),
        ("WHITEPAPER.md", wp, "netting **¥ 1,595,000**"),
        ("WHITEPAPER.pt-BR.md", wp_pt, "depois do real e do loonie"),
        ("WHITEPAPER.pt-BR.md", wp_pt, "líquidos **¥ 1.595.000**"),
        ("ARCHITECTURE.md", arch, "## Open decisions"),
        ("ROADMAP.md", roadmap, "No vault has run on Signet yet.\n\n## Phase 2"),
        ("prototype/runbook.md", runbook, "WP5/WP6, **PENDING**"),
        ("PHASE1_PLAN.md", phase1,
         "What Phase 1 has not done — funding, settlement, roll on"),
    ]
    for label, text, needle in stale:
        check(f"stale phrase absent in {label}: {needle[:40]!r}",
              needle not in text)

    # Duplicated decree reference in Appendix B (EN and PT-BR).
    for label, text, marker in [
            ("WHITEPAPER.md", wp, "## Appendix B"),
            ("WHITEPAPER.pt-BR.md", wp_pt, "## Apêndice B")]:
        appendix = text.split(marker, 1)[1] if marker in text else ""
        entries = appendix.count("12,499/2025") + appendix.count("12.499/2025")
        check(f"single decree entry in {label} Appendix B", entries == 1,
              f"found {entries}")

    # --- 5. Documented commands exist (slice C4) ---------------------
    # Every cli.py/wp5.py subcommand the manual or either runbook tells
    # a reader to run must be a subcommand the code actually defines
    # (quoted in its source), and every repo-relative .py path they
    # name must exist. A manual promising a command that is not there
    # is a defect this catches; flags are verified by --help in review,
    # not here.
    docs = {rel: read(root, rel) for rel in
            ("MANUAL.md", "MANUAL.pt-BR.md", "prototype/runbook.md",
             "prototype/runbook.pt-BR.md")}
    for rel, text in docs.items():
        check(f"{rel} exists and is non-trivial", len(text) > 2000)
    for tool in ("cli", "wp5"):
        source = read(root, f"prototype/{tool}.py")
        documented = set()
        for text in docs.values():
            documented |= set(re.findall(
                tool + r"\.py (?:--ledger \S+ )?([a-z][a-z-]+)", text))
        missing = sorted(c for c in documented
                          if f'"{c}"' not in source and f"'{c}'" not in source)
        check(f"documented {tool}.py subcommands exist "
              f"({len(documented)} documented)", not missing,
              f"not in prototype/{tool}.py: {missing}")
    named = set()
    for text in docs.values():
        named |= set(re.findall(
            r"(?:scripts|prototype|tests)/[\w/.-]+\.py|simulate\.py", text))
    gone = sorted(rel for rel in named if not (root / rel).exists())
    check(f"documented .py paths exist ({len(named)} named)", not gone,
          f"missing: {gone}")
    # The honest label must survive in both manuals.
    for rel, needles in [("MANUAL.md", ("adoption zero", "C6")),
                         ("MANUAL.pt-BR.md", ("adoção zero", "C6"))]:
        for needle in needles:
            check(f"honest label {needle!r} in {rel}",
                  needle in docs[rel])

    # --- 6. From-zero acceptance regressions (slice C6, 2026-12-17) --
    # Executing the manual from a clean tree proved `cargo test
    # --offline` does NOT leave target/debug/wp5_setup in place, so
    # the documented suite failed its own binary gate (1 failure, 24
    # skipped). Every documented suite must carry the explicit build
    # line; the dry-run ledger must keep its runnable recorded-round
    # replay; stale "driver roll open" wording stays gone.
    for rel, text in docs.items():
        check(f"{rel} documents explicit wp5_setup build",
              "(cd prototype && cargo build --offline --bin wp5_setup)"
              in text)
    for rel in ("prototype/runbook.md", "prototype/runbook.pt-BR.md"):
        check(f"{rel} keeps runnable ledger replay",
              "attestation-2026-12-15T054748Z.json" in docs[rel]
              and "--now 1797313668" in docs[rel])
    check("stale driver-roll-open absent in MANUAL.md",
          "driver-level roll open" not in docs["MANUAL.md"])
    check("stale driver-roll-open absent in MANUAL.pt-BR.md",
          "roll no driver aberto" not in docs["MANUAL.pt-BR.md"])

    # --- 7. Design version string everywhere (2026-12-17) --------
    for name, ok, detail in version_checks(root):
        check(name, ok, detail)

    return report()


def report():
    print(f"check_docs_sync: {len(OKS)} checks passed, {len(FAILS)} failed")
    for failure in FAILS:
        print("FAIL:", failure)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
