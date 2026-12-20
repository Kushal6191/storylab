import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from seed import PASSWORD, seed
from storylab import token_hash

BOOK = {"title": "The Library", "prompt": "What happens after the doors close?", "price": "0.01"}
SENTENCE = "A book fluttered open in the dark."
SPLIT = {"iris": 3500, "mina": 4000, "theo": 2500}


def test_registration_password_and_token_storage(room):
    app, _ = room
    data = {"username": "New_Writer", "password": PASSWORD}
    session = app.register(data)
    with app.db() as db:
        row = db.execute("SELECT * FROM users WHERE username='new_writer'").fetchone()
        assert row["password"] != PASSWORD and len(row["salt"]) == 48
        saved = db.execute("SELECT token FROM sessions WHERE user_id=?", (row["id"],)).fetchone()
        assert saved[0] == token_hash(session["token"])
    with pytest.raises(ValueError, match="already registered"):
        app.register({**data, "username": "new_writer"})
    with pytest.raises(ValueError, match="Invalid username"):
        app.login({**data, "password": "different"})
    app.logout(session)
    with pytest.raises(ValueError, match="Sign in"):
        app.overview(session)
    assert app.login(data)["token"] != session["token"]


def test_wallet_gate_and_permanence(room):
    app, _ = room
    session = app.register({"username": "newcomer", "password": PASSWORD})
    with pytest.raises(ValueError, match="wallet"):
        app.create({**session, **BOOK})
    assert not app.detail({**session, "story": 3})["can_submit"]
    with pytest.raises(ValueError, match="wallet"):
        app.submit({**session, "story": 3, "round": 2, "sentence": SENTENCE})
    for address in ("00", "01"):
        with pytest.raises(ValueError):
            app.wallet({**session, "wallet": "0x" + address * 20})
    app.wallet({**session, "wallet": "0x" + "ab" * 20})
    with pytest.raises(ValueError, match="already has"):
        app.wallet({**session, "wallet": "0x" + "cd" * 20})
    assert app.create({**session, **BOOK})["can_submit"]


def test_round_rules(room):
    _, call = room
    story = call("mina", "create", **BOOK)["id"]
    data = dict(story=story, round=1, sentence=SENTENCE)
    first = call("theo", "submit", **data)
    entry = first["candidates"][0]["id"]
    with pytest.raises(ValueError, match="already submitted"):
        call("theo", "submit", **data)
    with pytest.raises(ValueError, match="another writer"):
        call("theo", "vote", story=story, entry=entry)
    call("mina", "vote", story=story, entry=entry)
    with pytest.raises(ValueError, match="already voted"):
        call("mina", "vote", story=story, entry=entry)
    assert call("iris", "vote", story=story, entry=entry)["round"] == 1
    result = call("ada", "vote", story=story, entry=entry)
    assert result["round"] == 2 and result["accepted"][0]["sentence"] == SENTENCE
    with pytest.raises(ValueError, match="advanced"):
        call("mina", "submit", **data)
    with pytest.raises(ValueError, match="closed"):
        call("finn", "vote", story=story, entry=entry)


def test_round_four_closes_ballot_without_publishing(room):
    app, call = room
    s = call("mina", "story", story=2)
    assert len(s["accepted"]) == 4 and not s["manifest"] and not s["writing"]
    assert not s["can_submit"] and not s["candidates"]
    assert s["review"]["weights"] == {"mina": 5000, "theo": 2500, "iris": 2500}
    with app.db() as db:
        assert db.execute("SELECT edition FROM stories WHERE id=2").fetchone()[0] is None
        entry = db.execute("SELECT id FROM entries WHERE story=2 AND round=4").fetchone()[0]
    with pytest.raises(ValueError, match="closed"):
        call("mina", "vote", story=2, entry=entry)
    with pytest.raises(ValueError, match="closed"):
        call("ada", "submit", story=2, round=4, sentence=SENTENCE)
    for action in ("order", "export"):
        with pytest.raises(ValueError):
            call("mina", action, story=2)


def test_dispute_revision_and_manifest(room):
    _, call = room
    v1 = {"story": 2, "revision": 1}
    with pytest.raises(ValueError, match="Reason"):
        call("iris", "dispute", reason="   ", **v1)
    call("iris", "dispute", reason="Please credit editing.", **v1)
    view = call("mina", "approve", **v1)
    assert view["review"]["status"] == "DISPUTED" and not view["manifest"]
    with pytest.raises(ValueError, match="already responded"):
        call("iris", "approve", **v1)
    updated = call("mina", "revise", weights=SPLIT, **v1)
    assert updated["review"]["responses"] == {}
    assert updated["review"]["revision"] == 2
    with pytest.raises(ValueError, match="changed"):
        call("theo", "approve", **v1)
    v2 = {"story": 2, "revision": 2}
    for name in ("mina", "iris"):
        assert not call(name, "approve", **v2)["manifest"]
    final = call("theo", "approve", **v2)
    events = final["review"]["history"]
    assert [e["kind"] for e in events] == [
        "PROPOSED", "APPROVED", "DISPUTED", "APPROVED", "REVISED",
        "APPROVED", "APPROVED", "APPROVED", "FINALIZED",
    ]
    assert events[2]["reason"] == "Please credit editing."
    assert events[0]["weights"]["mina"] == 5000 and events[4]["weights"] == SPLIT
    export = call("iris", "export", story=2)
    assert hashlib.sha256(export["text"].encode()).hexdigest() == final["manifest"] == export["hash"]
    edition = json.loads(export["text"])
    assert edition["revision"] == 2 and edition["weights"] == [4000, 2500, 3500]
    assert edition["authors"] == [c["wallet"] for c in final["credits"]]
    with pytest.raises(ValueError, match="No open split"):
        call("mina", "revise", weights=SPLIT, **v2)


@pytest.mark.parametrize("weights", [
    {"mina": 10000}, {**SPLIT, "ada": 1}, {**SPLIT, "iris": 3499},
    {**SPLIT, "iris": 0, "mina": 7500}, {**SPLIT, "iris": -1, "mina": 7501},
    {**SPLIT, "iris": 3500.0}, {**SPLIT, "iris": True, "mina": 7499}, None,
])
def test_reject_invalid_revisions(room, weights):
    _, call = room
    with pytest.raises(ValueError):
        call("mina", "revise", story=2, revision=1, weights=weights)
    assert call("mina", "story", story=2)["review"]["revision"] == 1


def test_access_control_and_redaction(room):
    app, call = room
    with pytest.raises(ValueError, match="Sign in"):
        app.detail({"story": 1, "token": "unknown"})
    with pytest.raises(ValueError, match="creator"):
        call("theo", "revise", story=2, revision=1, weights=SPLIT)
    for action in ("approve", "dispute"):
        with pytest.raises(ValueError, match="contributors"):
            call("ada", action, story=2, revision=1, reason="Change it")
    for story in (1, 2):
        view = call("finn", "story", story=story)
        assert not view["can_read"] and not view["candidates"]
        assert all(line["sentence"] is None for line in view["accepted"])
        assert not view["review"]["history"]
        with pytest.raises(ValueError, match="export"):
            call("finn", "export", story=story)


def test_creator_without_a_line_cannot_approve(room):
    _, call = room
    story = call("mina", "create", **BOOK)["id"]
    for number in range(1, 5):
        view = call("ada", "submit", story=story, round=number, sentence=SENTENCE)
        for voter in ("mina", "theo", "iris"):
            call(voter, "vote", story=story, entry=view["candidates"][0]["id"])
    with pytest.raises(ValueError, match="contributors"):
        call("mina", "approve", story=story, revision=1)
    assert call("ada", "approve", story=story, revision=1)["manifest"]
    assert call("mina", "export", story=story)["hash"]


def test_two_concurrent_approvals_finalize_once(room):
    _, call = room
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda name: call(name, "approve", story=2, revision=1), ("mina", "iris")))
    final = call("mina", "story", story=2)
    assert final["manifest"]
    assert sum(e["kind"] == "FINALIZED" for e in final["review"]["history"]) == 1


def test_seed_is_repeatable(room):
    app, call = room
    assert not seed(app)
    assert [s["phase"] for s in call("mina", "overview")["stories"]] == ["WRITING", "REVIEW", "FINAL"]


def test_competing_sentences_and_cross_story_vote(room):
    _, call = room
    ballot = call("mina", "story", story=3)["candidates"]
    first, second = (entry["id"] for entry in ballot)
    other = call("mina", "create", **BOOK)["id"]
    with pytest.raises(ValueError, match="closed"):
        call("mina", "vote", story=other, entry=first)
    call("mina", "vote", story=3, entry=first)
    with pytest.raises(ValueError, match="already voted"):
        call("mina", "vote", story=3, entry=second)
    call("theo", "vote", story=3, entry=second)
    call("finn", "vote", story=3, entry=second)
    result = call("ada", "vote", story=3, entry=second)
    assert result["round"] == 3
    assert result["accepted"][-1]["sentence"] == ballot[1]["sentence"]
    assert not result["candidates"]
