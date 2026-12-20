"""Persistent story, royalty review and marketplace workflows."""
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

from chain import configured, verify_access

ROUNDS = 4
VOTES = 3
SESSION_SECONDS = 12 * 3600
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}\Z")
DEFAULT_DB = Path(__file__).resolve().parent / "data" / "storylab.sqlite3"
BASIS = 10_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt TEXT NOT NULL,
  password TEXT NOT NULL, wallet TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users,
  expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS stories (
  id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users,
  title TEXT NOT NULL, prompt TEXT NOT NULL, price TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 1, manifest TEXT UNIQUE, edition TEXT
);
CREATE TABLE IF NOT EXISTS entries (
  id INTEGER PRIMARY KEY, story INTEGER NOT NULL REFERENCES stories,
  round INTEGER NOT NULL, writer INTEGER NOT NULL REFERENCES users,
  sentence TEXT NOT NULL, accepted INTEGER NOT NULL DEFAULT 0,
  UNIQUE(story, round, writer)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_winner ON entries(story, round) WHERE accepted = 1;
CREATE TABLE IF NOT EXISTS votes (
  story INTEGER NOT NULL REFERENCES stories, round INTEGER NOT NULL,
  voter INTEGER NOT NULL REFERENCES users, entry INTEGER NOT NULL REFERENCES entries,
  PRIMARY KEY(story, round, voter)
);
CREATE TABLE IF NOT EXISTS orders (
  story INTEGER NOT NULL REFERENCES stories, buyer INTEGER NOT NULL REFERENCES users,
  buyer_key TEXT UNIQUE NOT NULL, purchased INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(story, buyer)
);
CREATE TABLE IF NOT EXISTS proposals (
  story INTEGER NOT NULL REFERENCES stories, revision INTEGER NOT NULL,
  weights TEXT NOT NULL, PRIMARY KEY(story, revision)
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, story INTEGER NOT NULL, revision INTEGER NOT NULL,
  actor INTEGER REFERENCES users, kind TEXT NOT NULL, reason TEXT, created INTEGER NOT NULL,
  FOREIGN KEY(story, revision) REFERENCES proposals(story, revision)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_response ON events(story,revision,actor)
  WHERE kind IN ('APPROVED','DISPUTED');
"""


def text_value(data, key, lower, upper):
    value = data.get(key)
    if not isinstance(value, str) or not lower <= len(value.strip()) <= upper:
        raise ValueError(f"{key.capitalize()} must be {lower}–{upper} characters.")
    return value.strip()


def password_value(data):
    password = data.get("password")
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise ValueError("Password must be 8–128 characters.")
    return password


def integer(data, key):
    value = data.get(key)
    if type(value) is not int or value <= 0 or value > 2**63 - 1:
        raise ValueError(f"Choose a valid {key}.")
    return value


def now():
    return int(time.time())


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def price_wei(value):
    if not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,18})?", value):
        raise ValueError("Enter a positive price in test ETH, with up to 18 decimal places.")
    whole, _, fractional = value.partition(".")
    amount = int(whole) * 10**18 + int(fractional.ljust(18, "0"))
    if not 0 < amount <= 10**18:
        raise ValueError("Set a test price above zero and no higher than 1 ETH.")
    return str(amount)


class StoryLab:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("STORYLAB_DB") or DEFAULT_DB).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def db(self, write=False):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def call(self, action, data):
        routes = {
            "register": self.register, "login": self.login, "logout": self.logout,
            "overview": self.overview, "wallet": self.wallet, "create": self.create,
            "story": self.detail, "submit": self.submit, "vote": self.vote,
            "approve": self.approve, "dispute": self.dispute, "revise": self.revise,
            "order": self.order, "verify": self.verify, "export": self.export,
        }
        if action not in routes or not isinstance(data, dict):
            raise ValueError("Unknown request.")
        return routes[action](data)

    def identity(self, db, data):
        token = data.get("token", "")
        row = db.execute(
            "SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=? AND expires>=?",
            (token_hash(token) if isinstance(token, str) else "", now()),
        ).fetchone()
        if not row:
            raise ValueError("Sign in to continue.")
        return row

    def session(self, db, user):
        db.execute("DELETE FROM sessions WHERE expires<?", (now(),))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash(token), user, now() + SESSION_SECONDS))
        return {"token": token}

    def register(self, data):
        username = text_value(data, "username", 3, 24).lower()
        if not re.fullmatch(r"[a-z0-9_]+", username):
            raise ValueError("Use letters, numbers, or underscores in your username.")
        password = password_value(data)
        salt = secrets.token_hex(24)
        digest = password_hash(password, salt)
        with self.db(write=True) as db:
            try:
                user = db.execute("INSERT INTO users(username,salt,password) VALUES (?,?,?)", (username, salt, digest)).lastrowid
            except sqlite3.IntegrityError as exc:
                raise ValueError("That username is already registered.") from exc
            return self.session(db, user)

    def login(self, data):
        username = text_value(data, "username", 3, 24).lower()
        password = password_value(data)
        with self.db() as db:
            user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        actual = password_hash(password, user["salt"] if user else "0" * 48)
        if not user or not hmac.compare_digest(actual, user["password"]):
            raise ValueError("Invalid username or password.")
        with self.db(write=True) as db:
            return self.session(db, user["id"])

    def logout(self, data):
        with self.db(write=True) as db:
            self.identity(db, data)
            db.execute("DELETE FROM sessions WHERE token=?", (token_hash(data["token"]),))
        return {}

    def wallet(self, data):
        wallet = text_value(data, "wallet", 42, 42).lower()
        if not ADDRESS.fullmatch(wallet) or int(wallet[2:], 16) == 0:
            raise ValueError("Enter a nonzero Ethereum payout address.")
        with self.db(write=True) as db:
            user = self.identity(db, data)
            if user["wallet"] and user["wallet"] != wallet:
                raise ValueError("This account already has a payout address.")
            try:
                db.execute("UPDATE users SET wallet=? WHERE id=?", (wallet, user["id"]))
            except sqlite3.IntegrityError as exc:
                raise ValueError("This wallet is already assigned to another writer.") from exc
        return self.overview(data)

    def overview(self, data):
        with self.db() as db:
            user = self.identity(db, data)
            stories = db.execute(
                "SELECT stories.id,title,prompt,round,username AS creator,manifest, "
                "CASE WHEN manifest IS NOT NULL THEN 'FINAL' "
                "WHEN EXISTS (SELECT 1 FROM proposals WHERE story=stories.id) THEN 'REVIEW' "
                "ELSE 'WRITING' END AS phase FROM stories "
                "JOIN users ON stories.owner=users.id ORDER BY stories.id DESC"
            ).fetchall()
            return {"username": user["username"], "wallet": user["wallet"],
                    "chain": configured(), "stories": [dict(row) for row in stories]}

    def create(self, data):
        title = text_value(data, "title", 4, 100)
        prompt = text_value(data, "prompt", 10, 500)
        price = price_wei(text_value(data, "price", 1, 24))
        with self.db(write=True) as db:
            user = self.identity(db, data)
            if not user["wallet"]:
                raise ValueError("Set a payout wallet before creating a story.")
            story = db.execute("INSERT INTO stories(owner,title,prompt,price) VALUES (?,?,?,?)",
                               (user["id"], title, prompt, price)).lastrowid
        return self.detail({**data, "story": story})

    @staticmethod
    def lookup(db, story_id):
        story = db.execute("SELECT * FROM stories WHERE id=?", (story_id,)).fetchone()
        if not story:
            raise ValueError("Story was not found.")
        return story

    def detail(self, data):
        with self.db() as db:
            user = self.identity(db, data)
            story = self.lookup(db, integer(data, "story"))
            winners = db.execute(
                "SELECT entries.round,sentence,username,writer,wallet FROM entries JOIN users ON writer=users.id "
                "WHERE story=? AND accepted=1 ORDER BY entries.round", (story["id"],)
            ).fetchall()
            purchase = db.execute("SELECT purchased FROM orders WHERE story=? AND buyer=?", (story["id"], user["id"])).fetchone()
            proposal = self.latest(db, story["id"])
            writing = proposal is None and story["manifest"] is None
            creator = story["owner"] == user["id"]
            participant = creator or any(
                row["writer"] == user["id"] for row in winners
            )
            has_access = writing or participant or bool(purchase and purchase["purchased"])
            candidates = db.execute(
                "SELECT entries.id,sentence,username,writer,COUNT(votes.entry) AS votes FROM entries "
                "JOIN users ON writer=users.id LEFT JOIN votes ON votes.entry=entries.id "
                "WHERE entries.story=? AND entries.round=? GROUP BY entries.id ORDER BY entries.id",
                (story["id"], story["round"]),
            ).fetchall() if writing else []
            voted = db.execute("SELECT 1 FROM votes WHERE story=? AND round=? AND voter=?",
                               (story["id"], story["round"], user["id"])).fetchone()
            credits = {}
            for entry in winners:
                writer = entry["username"]
                credits.setdefault(writer, {"writer": writer, "wallet": entry["wallet"], "weight": 0})
                credits[writer]["weight"] += 1
            review = self.review(db, story, proposal, user, participant) if proposal else None
            if review:
                for name, weight in review["weights"].items():
                    credits[name]["weight"] = weight
            return {
                "creator": creator, "review": review, "writing": writing,
                "id": story["id"], "title": story["title"], "prompt": story["prompt"], "price": story["price"],
                "round": story["round"], "manifest": story["manifest"], "can_read": has_access,
                "marketplace": os.environ.get("STORYLAB_MARKETPLACE") if configured() else None,
                "accepted": [{"round": row["round"], "sentence": row["sentence"] if has_access else None,
                              "username": row["username"]} for row in winners],
                "candidates": [{"id": row["id"], "sentence": row["sentence"], "username": row["username"],
                                "votes": row["votes"], "can_vote": not voted and row["writer"] != user["id"]}
                               for row in candidates],
                "credits": list(credits.values()),
                "can_submit": writing and bool(user["wallet"]) and not any(row["writer"] == user["id"] for row in candidates),
            }

    def submit(self, data):
        sentence = text_value(data, "sentence", 8, 280)
        if "\n" in sentence or "\r" in sentence:
            raise ValueError("Enter one sentence on a single line.")
        with self.db(write=True) as db:
            user = self.identity(db, data)
            story = self.lookup(db, integer(data, "story"))
            if not user["wallet"]:
                raise ValueError("Set a payout wallet before submitting a sentence.")
            if story["manifest"] or self.latest(db, story["id"]):
                raise ValueError("Writing is closed for this edition.")
            if integer(data, "round") != story["round"]:
                raise ValueError("The story advanced. Refresh before writing for the new round.")
            try:
                db.execute("INSERT INTO entries(story,round,writer,sentence) VALUES (?,?,?,?)",
                           (story["id"], story["round"], user["id"], sentence))
            except sqlite3.IntegrityError as exc:
                raise ValueError("You already submitted a sentence this round.") from exc
        return self.detail(data)

    def vote(self, data):
        with self.db(write=True) as db:
            user = self.identity(db, data)
            story = self.lookup(db, integer(data, "story"))
            entry = db.execute("SELECT * FROM entries WHERE id=? AND story=?", (integer(data, "entry"), story["id"])).fetchone()
            if (story["manifest"] or self.latest(db, story["id"])
                    or not entry or entry["round"] != story["round"]):
                raise ValueError("This ballot has closed.")
            if user["id"] == entry["writer"]:
                raise ValueError("Vote for another writer’s sentence.")
            try:
                db.execute("INSERT INTO votes VALUES (?,?,?,?)", (story["id"], story["round"], user["id"], entry["id"]))
            except sqlite3.IntegrityError as exc:
                raise ValueError("You already voted in this round.") from exc
            votes = db.execute("SELECT COUNT(*) FROM votes WHERE entry=?", (entry["id"],)).fetchone()[0]
            if votes >= VOTES:
                db.execute("UPDATE entries SET accepted=1 WHERE id=?", (entry["id"],))
                if story["round"] == ROUNDS:
                    self.propose(db, story)
                else:
                    db.execute("UPDATE stories SET round=round+1 WHERE id=?", (story["id"],))
        return self.detail(data)

    @staticmethod
    def latest(db, story):
        return db.execute(
            "SELECT * FROM proposals WHERE story=? ORDER BY revision DESC LIMIT 1", (story,)
        ).fetchone()

    @staticmethod
    def record(db, story, revision, actor, kind, reason=None):
        db.execute(
            "INSERT INTO events(story,revision,actor,kind,reason,created) VALUES (?,?,?,?,?,?)",
            (story, revision, actor, kind, reason, now()),
        )

    def propose(self, db, story):
        # Preserve first appearance order across all revisions and on chain.
        lines = db.execute(
            "SELECT username FROM entries JOIN users ON writer=users.id "
            "WHERE story=? AND accepted=1 ORDER BY round", (story["id"],)
        ).fetchall()
        weights = {}
        for row in lines:
            name = row["username"]
            weights[name] = weights.get(name, 0) + BASIS // ROUNDS
        db.execute("INSERT INTO proposals VALUES (?,?,?)", (story["id"], 1, json.dumps(weights)))
        self.record(db, story["id"], 1, None, "PROPOSED")

    @staticmethod
    def review(db, story, proposal, user, participant):
        revision = proposal["revision"]
        weights = json.loads(proposal["weights"])
        history = []
        responses = {}
        for event in db.execute(
            "SELECT e.revision,e.kind,e.reason,e.created,u.username AS actor,p.weights "
            "FROM events e JOIN proposals p USING(story,revision) LEFT JOIN users u ON e.actor=u.id "
            "WHERE e.story=? ORDER BY e.id", (story["id"],)
        ):
            item = dict(event)
            if item["kind"] in ("PROPOSED", "REVISED"):
                item["weights"] = json.loads(item["weights"])
            else:
                del item["weights"]
            if item["revision"] == revision and item["kind"] in ("APPROVED", "DISPUTED"):
                responses[item["actor"]] = item["kind"]
            if participant:
                history.append(item)
        status = "DISPUTED" if "DISPUTED" in responses.values() else "PROPOSED"
        name = user["username"]
        return {"revision": revision, "status": "FINAL" if story["manifest"] else status,
                "weights": weights, "responses": responses, "history": history,
                "can_decide": not story["manifest"] and name in weights and name not in responses}

    def current(self, db, data):
        user = self.identity(db, data)
        story = self.lookup(db, integer(data, "story"))
        proposal = self.latest(db, story["id"])
        if story["manifest"] or not proposal:
            raise ValueError("No open split for this edition.")
        if integer(data, "revision") != proposal["revision"]:
            raise ValueError("The proposal changed. Refresh before responding.")
        return user, story, json.loads(proposal["weights"])

    def revise(self, data):
        with self.db(write=True) as db:
            user, story, previous = self.current(db, data)
            if story["owner"] != user["id"]:
                raise ValueError("Only the creator can revise the split.")
            weights = data.get("weights")
            if not isinstance(weights, dict) or weights.keys() != previous.keys():
                raise ValueError("Include every credited writer exactly once.")
            if any(type(w) is not int or w <= 0 for w in weights.values()) or sum(weights.values()) != BASIS:
                raise ValueError("Use positive basis points totaling 10000 (100%).")
            ordered = {name: weights[name] for name in previous}
            revision = data["revision"] + 1
            db.execute("INSERT INTO proposals VALUES (?,?,?)", (story["id"], revision, json.dumps(ordered)))
            self.record(db, story["id"], revision, user["id"], "REVISED")
        return self.detail(data)

    def approve(self, data):
        return self.respond(data, "APPROVED")

    def dispute(self, data):
        return self.respond(data, "DISPUTED", text_value(data, "reason", 1, 500))

    def respond(self, data, kind, reason=None):
        with self.db(write=True) as db:
            user, story, weights = self.current(db, data)
            if user["username"] not in weights:
                raise ValueError("Only contributors can decide on this split.")
            try:
                self.record(db, story["id"], data["revision"], user["id"], kind, reason)
            except sqlite3.IntegrityError as exc:
                raise ValueError("You already responded to this revision.") from exc
            count = db.execute(
                "SELECT COUNT(*) FROM events WHERE story=? AND revision=? AND kind='APPROVED'",
                (story["id"], data["revision"]),
            ).fetchone()[0]
            if count == len(weights):
                self.publish(db, story, weights, data["revision"])
                self.record(db, story["id"], data["revision"], None, "FINALIZED")
        return self.detail(data)

    @staticmethod
    def publish(db, story, weights, revision):
        lines = db.execute(
            "SELECT entries.round, sentence,username,wallet FROM entries JOIN users ON writer=users.id "
            "WHERE story=? AND accepted=1 ORDER BY entries.round", (story["id"],)
        ).fetchall()
        addresses = {line["username"]: line["wallet"] for line in lines}
        edition = {
            "format": "storylab-edition-v2", "revision": revision, "edition_id": secrets.token_hex(16), "title": story["title"],
            "prompt": story["prompt"], "price_wei": story["price"], "lines": [dict(row) for row in lines],
            "authors": [addresses[name] for name in weights], "weights": list(weights.values()),
        }
        raw = json.dumps(edition, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        db.execute("UPDATE stories SET manifest=?,edition=? WHERE id=?", (digest, raw, story["id"]))

    def order(self, data):
        with self.db(write=True) as db:
            user = self.identity(db, data)
            story = self.lookup(db, integer(data, "story"))
            if not story["manifest"]:
                raise ValueError("The edition must be finalized before purchase.")
            if not configured():
                raise ValueError("Sepolia verification is disabled.")
            db.execute("INSERT OR IGNORE INTO orders(story,buyer,buyer_key) VALUES (?,?,?)",
                       (story["id"], user["id"], secrets.token_hex(32)))
            row = db.execute("SELECT buyer_key,purchased FROM orders WHERE story=? AND buyer=?", (story["id"], user["id"])).fetchone()
            return {"buyer_key": "0x" + row["buyer_key"], "manifest": "0x" + story["manifest"],
                    "price": story["price"], "purchased": bool(row["purchased"])}

    def export(self, data):
        view = self.detail(data)
        if not view["manifest"] or not view["can_read"]:
            raise ValueError("Only contributors, the story creator, and buyers can export this edition.")
        with self.db() as db:
            story = self.lookup(db, integer(data, "story"))
            return {"text": story["edition"], "hash": story["manifest"]}

    def verify(self, data):
        order = self.order(data)
        if not order["purchased"]:
            with self.db() as db:
                story = self.lookup(db, integer(data, "story"))
                edition = json.loads(story["edition"])
            verify_access(order["manifest"][2:], order["buyer_key"][2:], edition)
            with self.db(write=True) as db:
                user = self.identity(db, data)
                db.execute("UPDATE orders SET purchased=1 WHERE story=? AND buyer=?",
                           (integer(data, "story"), user["id"]))
        return self.detail(data)
