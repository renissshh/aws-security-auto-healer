import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))


class FakeAWS:
    """Stands in for DynamoDB and SNS, so the tests never touch a real account."""

    def __init__(self):
        self.clients, self.saved, self.emails = {}, [], []

    def client(self, name):
        return self if name == "sns" else self.clients[name]

    def resource(self, name):
        return self

    def Table(self, name):
        return self

    def put_item(self, Item):
        self.saved.append(dict(Item))

    def publish(self, **email):
        self.emails.append(email)


@pytest.fixture
def aws(monkeypatch):
    import boto3

    fake = FakeAWS()
    monkeypatch.setattr(boto3, "client", fake.client)
    monkeypatch.setattr(boto3, "resource", fake.resource)
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("TABLE_NAME", "test-table")
    monkeypatch.setenv("TOPIC_ARN", "test-topic")
    return fake


@pytest.fixture
def load_event():
    return lambda name: json.loads((ROOT / "events" / name).read_text())
