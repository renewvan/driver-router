"""Raw feed in at renewvan/driver/router/raw/<id>, router instance out under
renewvan/entity/router/<id>/ (hub ADR 0039)."""

import json

from driver_router.config import AppConfig, MqttConfig
from driver_router.subscriber import Subscriber
from tests.fixtures import rut as fx


class FakePublisher:
    def __init__(self) -> None:
        self.subscriptions: dict = {}
        self.published: dict = {}

    def subscribe(self, topic, callback) -> None:
        self.subscriptions[topic] = callback

    def publish(self, topic, payload) -> None:
        self.published[topic] = payload


def test_a_raw_message_on_the_new_feed_topic_publishes_new_layout_router_topics() -> None:
    pub = FakePublisher()
    Subscriber(AppConfig(mqtt=MqttConfig("localhost", 1883, None, None), router_id="main"), pub)

    assert list(pub.subscriptions) == ["renewvan/driver/router/raw/main"]
    pub.subscriptions["renewvan/driver/router/raw/main"](json.dumps(fx.RAW_CAPTURE))

    assert pub.published["renewvan/entity/router/main/signal_rsrp_dbm"] == -85
    assert all(t.startswith("renewvan/entity/router/main/") for t in pub.published)
