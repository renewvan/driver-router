"""Subscription of the RUT's raw Data to Server topic on the hub bus and
republish of the mapped, retained properties over the same driver's Publisher.

Thin adapter over the Publisher; tests/test_subscriber.py covers the topics,
tests/test_mapping.py the mapping.
"""

from __future__ import annotations

import json
import logging

from driver_router.config import AppConfig
from driver_router.mapping import map_raw
from driver_router.publisher import Publisher

logger = logging.getLogger(__name__)


def raw_topic(router_id: str) -> str:
    return f"renewvan/driver/router/raw/{router_id}"


class Subscriber:
    def __init__(self, config: AppConfig, publisher: Publisher) -> None:
        self._router_id = config.router_id
        self._publisher = publisher
        self._raw_topic = raw_topic(config.router_id)
        publisher.subscribe(self._raw_topic, self._on_raw)

    def _on_raw(self, payload: str) -> None:
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            logger.warning("Malformed Data to Server payload on %s", self._raw_topic)
            return

        for topic, value in map_raw(data, self._router_id):
            self._publisher.publish(topic, value)
