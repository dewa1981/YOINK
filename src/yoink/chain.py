"""
Reading a public chain.

The only code in this repository that touches a network, and it is read-only by
construction: four JSON-RPC methods, all of which fetch. There is no
`eth_sendRawTransaction` here, no key handling, no signing and no wallet.
**yoink cannot spend anything, because the ability is absent from the source.**

It exists so a claim can be settled by something nobody in this repository
controls:

    source: chain:robinhood-testnet/blocknumber
    test:   gte 9000000

Everything else in yoink works with this file deleted. Offline sources —
`file:`, `csv:`, `manual:` — cover every claim that is not about a chain, and
the demo vault uses those, so the test suite never opens a socket.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

TIMEOUT = float(os.environ.get("YOINK_RPC_TIMEOUT", "15"))


@dataclass(frozen=True)
class Network:
    key: str
    name: str
    chain_id: int
    rpc: str
    explorer: str


NETWORKS: dict[str, Network] = {
    "robinhood": Network(
        "robinhood", "Robinhood Chain", 4663,
        "https://rpc.mainnet.chain.robinhood.com",
        "https://robinhoodchain.blockscout.com/",
    ),
    "robinhood-testnet": Network(
        "robinhood-testnet", "Robinhood Chain testnet", 46630,
        "https://rpc.testnet.chain.robinhood.com",
        "https://explorer.testnet.chain.robinhood.com/",
    ),
    "ethereum": Network(
        "ethereum", "Ethereum", 1,
        "https://cloudflare-eth.com",
        "https://etherscan.io/",
    ),
}

#: What a claim may ask a chain for. Small on purpose: every one of these is a
#: number a stranger can fetch and check.
METRICS = {
    "blocknumber": "the latest block height",
    "gasprice": "the current gas price, in gwei",
    "balance": "the balance of an address, in ether — chain:<net>/balance/<0x…>",
    "txcount": "the transaction count of an address — chain:<net>/txcount/<0x…>",
    "chainid": "the chain id the endpoint reports",
}


class ChainError(Exception):
    """The chain could not be read, and the message says why."""


def rpc(url: str, method: str, params: list | None = None) -> object:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []})
    req = urllib.request.Request(
        url, data=body.encode(), headers={"content-type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            payload = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise ChainError(f"{url} answered HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise ChainError(f"{url} unreachable: {e.reason}") from None
    except (TimeoutError, OSError) as e:
        raise ChainError(f"{url} unreachable: {e}") from None

    if "error" in payload:
        raise ChainError(f"{method}: {payload['error'].get('message', 'rpc error')}")
    if "result" not in payload:
        raise ChainError(f"{method}: no result")
    return payload["result"]


def _hex(v: object) -> int:
    return int(str(v), 16)


def read_metric(spec: str) -> tuple[float, str]:
    """
    `<network>/<metric>[/<argument>]` → (reading, where it came from).

    The "where" is written into the note, so the settlement names the endpoint
    and the block it was read at rather than just a number.
    """
    parts = [p for p in spec.strip().split("/") if p]
    if len(parts) < 2:
        raise ChainError(f"{spec!r} is not a chain source. Use chain:<network>/<metric>")

    key, metric, *rest = parts
    net = NETWORKS.get(key)
    if net is None:
        raise ChainError(f"unknown network {key!r}. Known: {', '.join(NETWORKS)}")
    metric = metric.lower()
    if metric not in METRICS:
        raise ChainError(f"unknown metric {metric!r}. Known: {', '.join(METRICS)}")

    live = _hex(rpc(net.rpc, "eth_chainId"))
    if live != net.chain_id:
        raise ChainError(
            f"{net.rpc} reports chain {live}, but {net.key} is chain {net.chain_id}. "
            "Refusing to settle against the wrong chain"
        )

    block = _hex(rpc(net.rpc, "eth_blockNumber"))
    where = f"{net.key} @ block {block}"

    if metric == "chainid":
        return float(live), where
    if metric == "blocknumber":
        return float(block), where
    if metric == "gasprice":
        return _hex(rpc(net.rpc, "eth_gasPrice")) / 1e9, where + " (gwei)"

    if not rest:
        raise ChainError(f"chain:{key}/{metric} needs an address")
    address = rest[0]
    if metric == "balance":
        return _hex(rpc(net.rpc, "eth_getBalance", [address, "latest"])) / 1e18, where + f" ({address})"
    return float(_hex(rpc(net.rpc, "eth_getTransactionCount", [address, "latest"]))), where + f" ({address})"


def reachable(key: str) -> tuple[bool, str]:
    """Used by `yoink doctor`. Never raises — a chain being down is not a crash."""
    net = NETWORKS.get(key)
    if net is None:
        return False, f"unknown network {key!r}"
    try:
        live = _hex(rpc(net.rpc, "eth_chainId"))
    except ChainError as e:
        return False, str(e)
    if live != net.chain_id:
        return False, f"reports chain {live}, expected {net.chain_id}"
    return True, f"chain {live}"
