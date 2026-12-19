"""Shared fixtures. Nothing here needs a key or leaves this machine."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from outlast.testing import procs
from outlast.testing.om_home import make_home
from outlast.testing.stub_model import StubModel


@pytest.fixture(scope="session")
def stub_session():
    with StubModel() as stub:
        yield stub


@pytest.fixture(scope="session")
def om_env(stub_session, tmp_path_factory):
    """One isolated OpenMinion home for the whole test run, pointed at the stub."""
    root = tmp_path_factory.mktemp("om_home")
    env = make_home(Path(root), base_url=stub_session.url)
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    yield env
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture
def stub(stub_session, om_env):
    """The stub model, reset, with OpenMinion already pointed at it."""
    stub_session.reset()
    yield stub_session
    stub_session.reset()


@pytest.fixture(autouse=True)
def _no_stray_children():
    yield
    procs.kill_all()
