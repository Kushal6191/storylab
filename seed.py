"""Populate a separate demo database through the same API as the web app."""
import os
from pathlib import Path

from storylab import StoryLab

DEMO_DB = Path(__file__).resolve().parent / "data" / "demo.sqlite3"
WRITERS = ("mina", "theo", "iris", "finn", "ada")
PASSWORD = "paperboats"


def seed(app):
    with app.db() as db:
        if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return False

    sessions = []
    for index, name in enumerate(WRITERS, 1):
        session = app.register({"username": name, "password": PASSWORD})
        app.wallet({**session, "wallet": "0x" + f"{index:02x}" * 20})
        sessions.append(session)

    def act(index, action, **data):
        return app.call(action, {**sessions[index], **data})

    def write(title, prompt, sentences):
        story = act(0, "create", title=title, prompt=prompt, price="0.01")["id"]
        for number, sentence in enumerate(sentences, 1):
            author = (0, 1, 0, 2)[number - 1]
            view = act(author, "submit", story=story, round=number, sentence=sentence)
            for offset in (1, 2, 3):
                act((author + offset) % 5, "vote", story=story, entry=view["candidates"][0]["id"])
        return story

    story = write("The Lighthouse Keeper", "A signal crosses the harbor after the last boat leaves.", [
        "At midnight the lighthouse blinked my name in Morse code.",
        "I took the steps two at a time, carrying the key my mother had left me.",
        "There was no lamp at the top, only a small window facing yesterday.",
        "Through it I saw her on the pier, waving me home.",
    ])
    act(0, "approve", story=story, revision=1)
    act(1, "dispute", story=story, revision=1, reason="Could we credit the work on the ending, too?")
    act(0, "revise", story=story, revision=1, weights={"mina": 4000, "theo": 2500, "iris": 3500})
    for author in range(3):
        act(author, "approve", story=story, revision=2)

    review = write("A Map of Rain", "An atlas changes with the weather.", [
        "The first drop drew a street through the middle of our kitchen.",
        "By noon a whole city shimmered on the tiles.",
        "My brother traced a route to a house we had lost years ago.",
        "This time, when we knocked, someone answered.",
    ])
    act(1, "approve", story=review, revision=1)
    draft = write("The Night Train", "The next station has been missing for fifty years.", [
        "Our tickets were punched with tomorrow’s date.",
    ])
    act(1, "submit", story=draft, round=2, sentence="The conductor asked us to set our watches back a lifetime.")
    act(2, "submit", story=draft, round=2, sentence="Every passenger but me knew the name of the next stop.")
    for session in sessions:
        app.logout(session)
    return True


def demo_app():
    os.environ.pop("STORYLAB_SEPOLIA_RPC", None)
    os.environ.pop("STORYLAB_MARKETPLACE", None)
    app = StoryLab(DEMO_DB)
    seed(app)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    print(demo_app().path)
