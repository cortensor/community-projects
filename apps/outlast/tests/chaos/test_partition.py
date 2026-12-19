from __future__ import annotations

import httpx
import pytest

from outlast.chaos.partition import Partition
from outlast.testing.stub_model import StubModel


@pytest.fixture
def link():
    with StubModel() as stub:
        partition = Partition("127.0.0.1", stub.port)
        partition.start()
        yield partition, f"http://127.0.0.1:{partition.port}/v1/models"
        partition.stop()


def get(url: str) -> int:
    return httpx.get(url, timeout=0.5).status_code


def test_passes_traffic_when_healthy(link):
    partition, url = link
    assert get(url) == 200


def test_drop_refuses_and_heal_restores(link):
    partition, url = link
    partition.drop()
    with pytest.raises(httpx.HTTPError):
        get(url)
    partition.heal()
    assert get(url) == 200


def test_stall_hangs_until_the_client_gives_up_and_heal_restores(link):
    partition, url = link
    partition.stall()
    with pytest.raises(httpx.TimeoutException):
        get(url)
    partition.heal()
    assert get(url) == 200


def test_mute_delivers_the_request_and_loses_the_reply(link):
    """The worst case for a sender: the request arrived and was acted on, the answer never came."""
    partition, url = link
    partition.mute()
    seen_before = partition.forwarded_upstream
    with pytest.raises(httpx.HTTPError):
        get(url)
    assert partition.forwarded_upstream > seen_before  # the request did reach the other side
    partition.heal()
    assert get(url) == 200
