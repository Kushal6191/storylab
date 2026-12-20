"""Sepolia reads used by the marketplace. Signing stays in the user's wallet."""
import hashlib
import json
import os
import re
from urllib.request import Request, urlopen

SEPOLIA = 11155111


def rpc(url, method, params):
    request = Request(url, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
                      {"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            value = json.load(response)
        if not isinstance(value, dict) or "error" in value or "result" not in value:
            raise ValueError("RPC returned an error.")
        return value["result"]
    except (OSError, ValueError) as exc:
        raise ValueError("The Sepolia provider could not verify this transaction.") from exc


def edition_terms(edition):
    def word(value):
        return int(value).to_bytes(32, "big")
    digest = hashlib.sha256(word(edition["price_wei"])).digest()
    for address, weight in zip(edition["authors"], edition["weights"], strict=True):
        digest = hashlib.sha256(digest + word(int(address, 16)) + word(weight)).digest()
    return "0x" + digest.hex()


def configured():
    address = os.environ.get("STORYLAB_MARKETPLACE", "").lower()
    return bool(os.environ.get("STORYLAB_SEPOLIA_RPC")
                and re.fullmatch(r"0x[0-9a-f]{40}", address) and int(address, 16))


def verify_access(manifest, buyer_key, edition):
    from selectors_eth import selector
    url = os.environ.get("STORYLAB_SEPOLIA_RPC")
    marketplace = os.environ.get("STORYLAB_MARKETPLACE", "").lower()
    if not configured():
        raise ValueError("Configure a Sepolia RPC URL and marketplace contract first.")
    chain_id = rpc(url, "eth_chainId", [])
    if not isinstance(chain_id, str) or chain_id.lower() != hex(SEPOLIA):
        raise ValueError("Marketplace RPC must point to Sepolia.")
    finalized = rpc(url, "eth_getBlockByNumber", ["finalized", False])
    if not isinstance(finalized, dict) or not re.fullmatch(r"0x[0-9a-fA-F]+", str(finalized.get("number"))):
        raise ValueError("The Sepolia provider did not return a finalized block.")
    block = finalized["number"]

    def call(signature, arguments):
        return rpc(url, "eth_call", [{"to": marketplace, "data": "0x" + selector(signature) + arguments}, block])

    if call("terms(bytes32)", manifest) != edition_terms(edition):
        raise ValueError("The finalized marketplace listing differs from this story’s authors, split, or price.")
    if call("purchased(bytes32,bytes32)", manifest + buyer_key) != "0x" + "0" * 63 + "1":
        raise ValueError("No finalized Sepolia purchase was found for this account and story.")
