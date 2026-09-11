"""
The chain reader.

**No test in this file opens a socket.** Every RPC call is replaced, because a
test suite that needs the internet is a test suite that fails on a train, and
because the thing worth testing here is not whether an endpoint is up — it is
the two guards:

  - yoink refuses to settle against an endpoint reporting the wrong chain id
  - yoink cannot spend anything, because the capability is absent from the file

The second is tested by reading the source. That sounds like a party trick; it
is the only way to assert the absence of a feature.
"""

from __future__ import annotations

import inspect
import unittest
from unittest import mock

from yoink import chain
from yoink.chain import METRICS, NETWORKS, ChainError, read_metric, reachable


def fake_rpc(answers: dict[str, object]):
    def call(url, method, params=None):
        if method not in answers:
            raise AssertionError(f"unexpected rpc call {method}")
        value = answers[method]
        if isinstance(value, Exception):
            raise value
        return value
    return call


class Networks(unittest.TestCase):
    def test_robinhood_chain_ids_are_the_documented_ones(self):
        self.assertEqual(NETWORKS["robinhood"].chain_id, 4663)
        self.assertEqual(NETWORKS["robinhood-testnet"].chain_id, 46630)

    def test_every_network_has_an_https_endpoint(self):
        for net in NETWORKS.values():
            self.assertTrue(net.rpc.startswith("https://"), net.key)

    def test_an_unknown_network_names_the_ones_that_exist(self):
        with self.assertRaises(ChainError) as caught:
            read_metric("solana/blocknumber")
        self.assertIn("robinhood", str(caught.exception))

    def test_an_unknown_metric_names_the_ones_that_exist(self):
        with self.assertRaises(ChainError) as caught:
            read_metric("robinhood/price")
        self.assertIn("blocknumber", str(caught.exception))

    def test_a_source_missing_its_metric_is_refused(self):
        with self.assertRaises(ChainError):
            read_metric("robinhood")


class Reading(unittest.TestCase):
    def test_a_block_height_comes_back_as_a_number_and_names_where(self):
        with mock.patch.object(chain, "rpc", fake_rpc({
            "eth_chainId": hex(46630), "eth_blockNumber": hex(9_412_998),
        })):
            reading, where = read_metric("robinhood-testnet/blocknumber")
        self.assertEqual(reading, 9_412_998.0)
        self.assertIn("robinhood-testnet", where)
        self.assertIn("9412998", where)

    def test_gas_is_converted_to_gwei(self):
        with mock.patch.object(chain, "rpc", fake_rpc({
            "eth_chainId": hex(4663), "eth_blockNumber": hex(100),
            "eth_gasPrice": hex(3_400_000_000),
        })):
            reading, where = read_metric("robinhood/gasprice")
        self.assertAlmostEqual(reading, 3.4)
        self.assertIn("gwei", where)

    def test_a_balance_is_converted_to_ether(self):
        with mock.patch.object(chain, "rpc", fake_rpc({
            "eth_chainId": hex(4663), "eth_blockNumber": hex(100),
            "eth_getBalance": hex(2 * 10**18),
        })):
            reading, _ = read_metric("robinhood/balance/0xabc")
        self.assertAlmostEqual(reading, 2.0)

    def test_a_balance_without_an_address_is_refused(self):
        with mock.patch.object(chain, "rpc", fake_rpc({
            "eth_chainId": hex(4663), "eth_blockNumber": hex(100),
        })):
            with self.assertRaises(ChainError):
                read_metric("robinhood/balance")


class TheGuards(unittest.TestCase):
    def test_an_endpoint_reporting_the_wrong_chain_never_settles_anything(self):
        """The one that matters: a mainnet answer must not settle a testnet bet."""
        with mock.patch.object(chain, "rpc", fake_rpc({"eth_chainId": hex(4663)})):
            with self.assertRaises(ChainError) as caught:
                read_metric("robinhood-testnet/blocknumber")
        message = str(caught.exception)
        self.assertIn("4663", message)
        self.assertIn("46630", message)
        self.assertIn("Refusing", message)

    def test_the_file_contains_no_way_to_send_a_transaction(self):
        import ast

        # The docstring is allowed to name what is absent; the code is not.
        tree = ast.parse(inspect.getsource(chain))
        tree.body = [
            node for node in tree.body
            if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str))
        ]
        code = ast.unparse(tree)
        for forbidden in ("eth_sendRawTransaction", "eth_sendTransaction",
                          "eth_sign", "personal_", "private_key", "privateKey"):
            self.assertNotIn(forbidden, code, f"{forbidden} must not exist in chain.py")

    def test_every_metric_is_a_number_a_stranger_could_fetch(self):
        self.assertEqual(set(METRICS),
                         {"blocknumber", "gasprice", "balance", "txcount", "chainid"})

    def test_an_unreachable_chain_is_reported_not_raised(self):
        with mock.patch.object(chain, "rpc", side_effect=ChainError("unreachable")):
            ok, why = reachable("robinhood")
        self.assertFalse(ok)
        self.assertIn("unreachable", why)

    def test_reachable_checks_the_chain_id_too(self):
        with mock.patch.object(chain, "rpc", fake_rpc({"eth_chainId": hex(1)})):
            ok, why = reachable("robinhood")
        self.assertFalse(ok)
        self.assertIn("4663", why)


class TheRestWorksWithoutIt(unittest.TestCase):
    def test_nothing_outside_chain_py_imports_a_network_library(self):
        """`yoink` offline is still `yoink`. Only capture and chain may open sockets."""
        import pathlib

        src = pathlib.Path(chain.__file__).parent
        allowed = {"chain.py", "capture.py"}
        for path in src.rglob("*.py"):
            if path.name in allowed:
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("urllib.request", text, f"{path.name} should not fetch")
            self.assertNotIn("import socket", text, f"{path.name} should not fetch")


if __name__ == "__main__":
    unittest.main()
