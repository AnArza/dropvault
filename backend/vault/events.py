"""Kafka producer for additional activity tracking (not download access control)."""
import json
import logging
import os
import threading
from datetime import datetime, timezone
from uuid import uuid4

from confluent_kafka import Producer

log = logging.getLogger(__name__)
_producer = None
_producer_lock = threading.Lock()


def get_producer():
    global _producer
    if _producer is None:
        with _producer_lock:
            if _producer is None:
                _producer = Producer({
                    'bootstrap.servers': os.environ['KAFKA_BOOTSTRAP_SERVERS'],
                    'message.timeout.ms': 2500,
                    'socket.timeout.ms': 1500,
                })
    return _producer


def publish_activity(token, kind):
    """Best effort: a Kafka outage must not make file sharing fail.

    Lab-level limitation: events may be lost during an outage; production
    services would generally use a transactional outbox for guaranteed delivery.
    """
    if not os.getenv('KAFKA_BOOTSTRAP_SERVERS'):
        return
    if kind not in ('uploaded', 'downloaded'):
        raise ValueError('Unexpected activity kind')
    payload = {
        'event_id': str(uuid4()),
        'token': str(token),
        'type': kind,
        'occurred_at': datetime.now(timezone.utc).isoformat(),
    }
    try:
        errors = []
        producer = get_producer()
        producer.produce(
            os.getenv('KAFKA_ACTIVITY_TOPIC', 'dropvault.activity'),
            key=str(token).encode('utf-8'),
            value=json.dumps(payload).encode('utf-8'),
            on_delivery=lambda err, msg: errors.append(str(err)) if err else None,
        )
        remaining = producer.flush(3)
        if remaining or errors:
            log.warning('Kafka activity event not confirmed: %s', errors or f'{remaining} pending')
    except Exception:
        log.exception('Could not publish Kafka activity event')
