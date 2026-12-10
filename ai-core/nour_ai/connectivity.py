"""Detects whether the machine is online, and reports offline->online transitions."""
from __future__ import annotations

import socket
from typing import Callable


def is_online(hosts: list[str], timeout: float = 2.0) -> bool:
    for entry in hosts:
        host, _, port = entry.rpartition(":")
        try:
            with socket.create_connection((host, int(port)), timeout=timeout):
                return True
        except OSError:
            continue
    return False


class ConnectivityMonitor:
    """Call poll() periodically; on_online fires once each time the network comes back."""

    def __init__(self, check: Callable[[], bool], on_online: Callable[[], None] | None = None):
        self._check = check
        self._on_online = on_online
        self.online: bool | None = None

    def poll(self) -> bool:
        now = self._check()
        if now and self.online is not True and self._on_online:
            self._on_online()
        self.online = now
        return now
