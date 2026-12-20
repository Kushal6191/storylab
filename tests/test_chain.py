import hashlib
import json

import pytest

import chain
from selectors_eth import selector


def test_chain_disabled(room):
    _, call = room
    assert not call("ada", "overview")["chain"]
    with pytest.raises(ValueError, match="disabled"):
        call("ada", "verify", story=1)


def test_selector_and_padded_terms():
    assert selector("transfer(address,uint256)") == "a9059cbb"
    edition = {"price_wei": "101", "authors": ["0xa11ce", "0xb0b"], "weights": [6000, 4000]}
    digest = hashlib.sha256(bytes.fromhex(f"{101:064x}")).digest()
    for address, weight in ((0xA11CE, 6000), (0xB0B, 4000)):
        digest = hashlib.sha256(digest + bytes.fromhex(f"{address:064x}{weight:064x}")).digest()
    assert chain.edition_terms(edition) == "0x" + digest.hex()


def test_finalized_access_is_bound_to_account_and_terms(room, monkeypatch):
    _, call = room
    monkeypatch.setenv("STORYLAB_SEPOLIA_RPC", "https://example.invalid")
    monkeypatch.setenv("STORYLAB_MARKETPLACE", "0x" + "11" * 20)
    export = call("mina", "export", story=1)
    order = call("ada", "order", story=1)
    assert order == call("ada", "order", story=1)
    assert order["buyer_key"] != call("finn", "order", story=1)["buyer_key"]
    digest = chain.edition_terms(json.loads(export["text"]))
    state = {"network": 1, "terms": "0x" + "00" * 32, "paid": False}

    def rpc(url, method, params):
        if method == "eth_chainId":
            return hex(state["network"])
        if method == "eth_getBlockByNumber":
            assert params == ["finalized", False]
            return {"number": "0x42"}
        assert method == "eth_call" and params[1] == "0x42"
        data = params[0]["data"]
        if data == "0x" + selector("terms(bytes32)") + export["hash"]:
            return state["terms"]
        assert data == ("0x" + selector("purchased(bytes32,bytes32)") +
                        export["hash"] + order["buyer_key"][2:])
        return "0x" + f"{int(state['paid']):064x}"

    monkeypatch.setattr(chain, "rpc", rpc)
    with pytest.raises(ValueError, match="Sepolia"):
        call("ada", "verify", story=1)
    state["network"] = chain.SEPOLIA
    with pytest.raises(ValueError, match="differs"):
        call("ada", "verify", story=1)
    state["terms"] = digest
    with pytest.raises(ValueError, match="No finalized"):
        call("ada", "verify", story=1)
    assert not call("ada", "story", story=1)["can_read"]
    state["paid"] = True
    assert call("ada", "verify", story=1)["can_read"]
    assert call("ada", "export", story=1) == export
    assert not call("finn", "story", story=1)["can_read"]
