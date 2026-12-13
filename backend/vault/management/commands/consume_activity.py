"""Read Kafka activity events and maintain a private, idempotent activity history."""
import json
import logging
import os
from uuid import UUID

from confluent_kafka import Consumer
from django.core.management.base import BaseCommand
from django.db import DatabaseError, transaction
from django.utils.dateparse import parse_datetime

from vault.models import FileActivity, SharedFile

log = logging.getLogger(__name__)


def process_event(payload):
    """Return False only for an event whose referenced file doesn't yet exist."""
    event_id = UUID(payload['event_id'])
    token = str(payload['token'])
    kind = payload['type']
    when = parse_datetime(payload['occurred_at'])
    if kind not in ('uploaded', 'downloaded') or when is None or when.utcoffset() is None:
        raise ValueError('Invalid activity event')
    with transaction.atomic():
        entry = SharedFile.objects.filter(public_token=token).first()
        if entry is None:
            return False
        FileActivity.objects.get_or_create(
            event_id=event_id,
            defaults={'file': entry, 'kind': kind, 'occurred_at': when},
        )
    return True


class Command(BaseCommand):
    help = 'Consume Kafka file activity events into PostgreSQL.'

    def handle(self, *args, **options):
        servers = os.environ.get('KAFKA_BOOTSTRAP_SERVERS')
        if not servers:
            raise RuntimeError('KAFKA_BOOTSTRAP_SERVERS must be set for the activity consumer')
        topic = os.getenv('KAFKA_ACTIVITY_TOPIC', 'dropvault.activity')
        consumer = Consumer({
            'bootstrap.servers': servers,
            'group.id': 'dropvault-activity-worker',
            'auto.offset.reset': 'earliest',
            'enable.auto.commit': False,
            'allow.auto.create.topics': True,
        })
        consumer.subscribe([topic])
        self.stdout.write(f'Activity consumer listening to {topic} via {servers}', self.style.SUCCESS)
        try:
            while True:
                msg = consumer.poll(1.0)
                if msg is None:
                    continue
                if msg.error():
                    log.warning('Kafka consumer: %s', msg.error())
                    continue
                try:
                    payload = json.loads(msg.value().decode('utf-8'))
                    if not process_event(payload):
                        raise RuntimeError(f'File not yet available for event {payload.get("event_id")}; restart consumer and retry')
                except (ValueError, KeyError, TypeError, UnicodeError, json.JSONDecodeError):
                    # A malformed event cannot be fixed by retrying forever.
                    log.exception('Skipping malformed Kafka event')
                except DatabaseError:
                    log.exception('Database unavailable; restart consumer without committing Kafka offset')
                    raise
                consumer.commit(message=msg, asynchronous=False)
        except KeyboardInterrupt:
            self.stdout.write('Stopping activity consumer')
        finally:
            consumer.close()
