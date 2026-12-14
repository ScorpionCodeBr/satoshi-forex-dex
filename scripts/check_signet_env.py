#!/usr/bin/env python3
"""SFD Signet environment check (PHASE1_PLAN.md WP1).

Reports which prerequisites are present on this machine. It exits 0
always: the report is the result, not a pass/fail gate — a missing tool
is a finding ("WP1 cannot execute here yet"), not a crash. Standard
library only; no keys, no funds. The only network calls are read-only
tip-height probes of public Signet APIs.

The Signet environment is shared with the SATD and Satoshi Mirror
prototypes: the install record lives in
~/workspace/satoshi-dollar/prototype/SIGNET_ENV_SETUP.md. This script
only checks the state; it installs nothing.

Tool lookup checks PATH first, then the durable home locations
(~/.local/bin, ~/.cargo/bin): the /usr/local/bin symlinks the install
used are ephemeral and may not survive a VM restart, and non-login
shells do not source ~/.profile, so a PATH-only check can report tools
as missing when they are in fact installed.

Run:  python3 scripts/check_signet_env.py
      python3 scripts/check_signet_env.py --self-test   (unit checks)
"""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

REQUIRED_TOOLS = ("bitcoind", "bitcoin-cli", "cargo", "rustc")
EXTRA_DIRS = (os.path.expanduser("~/.local/bin"),
              os.path.expanduser("~/.cargo/bin"))
PUBLIC_APIS = (
    ("blockstream.info",
     "https://blockstream.info/signet/api/blocks/tip/height"),
    ("mempool.space",
     "https://mempool.space/signet/api/blocks/tip/height"),
)
WALLETS = ("sfd-user", "sfd-hp")


def find_tool(name):
    """(path or None, where) — PATH first, then the durable home dirs."""
    found = shutil.which(name)
    if found:
        return found, "PATH"
    for d in EXTRA_DIRS:
        cand = os.path.join(d, name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand, d
    return None, None


# A tip height is a few digits (6 bytes live, 2026-12-14). The
# probe used to follow redirects and read unbounded, so another
# host could answer as the named API and an endless body buffered
# whole; now redirects refuse, the final URL must be the URL
# asked, and the body is chunk-read under a 64-byte cap and a
# total deadline. Any failure is still just None.
MAX_TIP_BYTES = 64


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def probe_url(url, timeout=10):
    """Tip height as int, or None when the endpoint does not answer."""
    try:
        deadline = time.monotonic() + timeout
        with _OPENER.open(url, timeout=timeout) as resp:
            if resp.geturl() != url:
                return None
            chunks, total = [], 0
            while True:
                if time.monotonic() > deadline:
                    return None
                chunk = resp.read1(1024) if hasattr(resp, "read1") \
                    else resp.read(1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_TIP_BYTES:
                    return None
                chunks.append(chunk)
        return int(b"".join(chunks).decode().strip())
    except Exception:
        return None


def _cli_json(*args, timeout=15):
    """Parsed JSON from a bitcoin-cli call, or None on any failure."""
    cli = find_tool("bitcoin-cli")[0]
    if cli is None:
        return None
    try:
        out = subprocess.run([cli, "-signet", *args],
                             capture_output=True, text=True, timeout=timeout)
        return json.loads(out.stdout)
    except Exception:
        return None


def node_status():
    """(blocks, headers, peers) from the local node, or None if unreachable."""
    info = _cli_json("getblockchaininfo")
    if not isinstance(info, dict):
        return None
    peers = _cli_json("getpeerinfo")
    return (info.get("blocks"), info.get("headers"),
            len(peers) if isinstance(peers, list) else None)


def list_wallets():
    """Loaded wallet names, or None when the node cannot be asked."""
    wallets = _cli_json("listwallets")
    return wallets if isinstance(wallets, list) else None


def environment_report():
    """Presence of every WP1 prerequisite, plus node and public-API state."""
    tools = {name: find_tool(name) for name in REQUIRED_TOOLS}
    return {
        "python_version": sys.version.split()[0],
        "tools": {name: (path is not None) for name, (path, _) in tools.items()},
        "tool_locations": {name: where for name, (_, where) in tools.items()},
        "missing": [n for n in REQUIRED_TOOLS if tools[n][0] is None],
        "node": node_status(),
        "apis": {label: probe_url(url) for label, url in PUBLIC_APIS},
        "wallets": list_wallets(),
    }


def main():
    report = environment_report()
    print("SFD Signet environment (PHASE1_PLAN.md WP1)")
    print(f"  python3: {report['python_version']} (present)")
    for name in REQUIRED_TOOLS:
        path, where = find_tool(name)
        print(f"  {name}: "
              f"{'present (' + where + ')' if path else 'MISSING — install before WP1'}")
    if report["missing"]:
        print(f"  WP1 cannot execute here yet: missing "
              f"{', '.join(report['missing'])}.")
        print("  See prototype/WP1_ENVIRONMENT.md for install steps.")
    else:
        print("  All WP1 tools present.")
    node = report["node"]
    if node is None:
        print("  Local node: not running or RPC unreachable "
              "(start it with `bitcoind -daemon`).")
    else:
        blocks, headers, peers = node
        print(f"  Local node: signet, blocks={blocks}, headers={headers}, "
              f"peers={peers}")
        if blocks == 0:
            print("  (Block 0: P2P egress is blocked on this VM — see "
                  "prototype/WP1_ENVIRONMENT.md §5. The node still works "
                  "as a wallet and offline signer.)")
    for label, height in report["apis"].items():
        print(f"  Public API {label}: "
              f"{'tip ' + str(height) if height is not None else 'unreachable right now'}")
    wallets = report["wallets"]
    if wallets is None:
        print("  Wallets: unknown (node unreachable).")
    else:
        for name in WALLETS:
            print(f"  Wallet {name}: "
                  f"{'loaded' if name in wallets else 'not loaded'}")
    return 0


def self_test():
    """Unit checks for the lookup/probe helpers. No network, no node."""
    # A tool that is on PATH is found there.
    path, where = find_tool("python3")
    assert path is not None and where == "PATH", (path, where)
    # A tool that exists nowhere reports (None, None).
    assert find_tool("definitely-not-a-tool-xyz") == (None, None)
    # A tool in an extra dir is found there (PATH lookup must not mask it).
    global EXTRA_DIRS
    old_dirs = EXTRA_DIRS
    with tempfile.TemporaryDirectory() as tmp:
        fake = os.path.join(tmp, "fake-tool-xyz")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(fake, 0o755)
        EXTRA_DIRS = (tmp,)
        try:
            path, where = find_tool("fake-tool-xyz")
            assert path == fake and where == tmp, (path, where)
        finally:
            EXTRA_DIRS = old_dirs
    # A local HTTP server answers a tip height; a dead port returns None.
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", "/height")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            if self.path == "/big":
                self.wfile.write(b"9" * 100000)
            else:
                self.wfile.write(b"334559\n")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        assert probe_url(f"http://127.0.0.1:{port}/height") == 334559
        # A redirect to the same height is another answerer: None.
        assert probe_url(f"http://127.0.0.1:{port}/redir") is None
        # An oversized body is not a tip height: None, not buffered.
        assert probe_url(f"http://127.0.0.1:{port}/big") is None
    finally:
        server.shutdown()
    assert probe_url("http://127.0.0.1:1/height", timeout=2) is None
    # The report has every expected key.
    report = environment_report()
    for key in ("python_version", "tools", "tool_locations", "missing",
                "node", "apis", "wallets"):
        assert key in report, key
    print("self-test: all checks passed.")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    raise SystemExit(main())
