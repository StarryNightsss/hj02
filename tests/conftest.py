"""Functional regression tests; shared setup lives in tests.support."""

import pytest
import socket


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """整个单元测试套件禁止建立网络连接，避免误耗 API 额度。"""
    def blocked(*args, **kwargs):
        raise AssertionError("Network connections are forbidden in unit tests")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
