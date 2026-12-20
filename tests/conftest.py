"""Build one real five-account database, then isolate each test with a copy."""
from shutil import copyfile

import pytest

from seed import PASSWORD, WRITERS, seed
from storylab import StoryLab


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    app = StoryLab(tmp_path_factory.mktemp("fixture") / "template.db")
    seed(app)
    sessions = {name: app.login({"username": name, "password": PASSWORD}) for name in WRITERS}
    return app.path, sessions


@pytest.fixture
def room(template, tmp_path, monkeypatch):
    monkeypatch.delenv("STORYLAB_SEPOLIA_RPC", raising=False)
    monkeypatch.delenv("STORYLAB_MARKETPLACE", raising=False)
    path, sessions = template
    app = StoryLab(copyfile(path, tmp_path / "test.db"))

    def call(name, action, **data):
        return app.call(action, {**sessions[name], **data})

    return app, call
