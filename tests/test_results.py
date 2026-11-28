"""Every result starts with a verdict and ends with a next step: plain-mode snapshots."""
import pytest

from dexraflow import cli, ui
from dexraflow.scorecard import present, weekly
from tests.conftest import NOW, ago
from tests.snapshot_util import snapshot


@pytest.fixture(autouse=True)
def plain_output():
    ui.restore()
    yield
    ui.restore()


def test_snapshot_scorecard(world):
    world.rules["actions"]["escalate"] = "suggest"
    world.lead("no.owner@example.com", 45)
    cid = world.lead("answered@example.com", 300, owner="22")
    world.crm.add_reply(cid, "call", ago(280))
    world.lead("no.reply@example.com", 300, owner="11")
    engine = world.engine()
    engine.run(NOW)
    snapshot("scorecard", present(weekly(world.storage, world.rules, NOW, describe=engine.describe)))


def test_snapshot_run(world):
    world.rules["actions"] = {**world.rules["actions"], "escalate": "suggest", "create_contact": "off"}
    world.lead("no.contact@example.com", 300, contact=False)
    world.lead("no.owner@example.com", 45)
    world.lead("no.reply@example.com", 300, owner="11")
    out = []
    engine = world.engine()
    engine.run = lambda dry_run=False: world.run()
    assert cli.cmd_run(engine, False, out.append) == 0
    snapshot("run", "\n".join(out))
