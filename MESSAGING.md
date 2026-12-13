# DropVault: Kafka activity history

DropVault publishes an event after successful file uploads and accepted download starts. A separate consumer stores the event in a PostgreSQL `FileActivity` table. The file owner's **My uploads** page renders this activity through the existing authenticated-by-management-key stats endpoint.

## Architecture

```text
Django API (producer) --JSON event--> Kafka topic: dropvault.activity
                                           |
                                           v
                                 activity-consumer process
                                           |
                                           v
                                 PostgreSQL FileActivity
                                           |
                                           v
                          Django Stats endpoint --> My uploads UI
```

Django also updates the original `download_count` synchronously in PostgreSQL. **Kafka never determines whether a download is allowed.** Both the API and the consumer use the backend image; the consumer runs a different command (`python manage.py consume_activity`). Event messages contain a UUID, public file token, event type (`uploaded` or `downloaded`), and UTC timestamp. No file bytes, password, or management key are sent to Kafka.

## Run locally using Docker Compose

From the repository root, with your existing `.env` values unchanged:

```sh
docker compose up -d --build
# Wait for the broker, database, and consumer to start:
docker compose ps -a
docker compose logs --tail=60 kafka activity-consumer backend
```

This starts a **single KRaft Kafka broker** (`apache/kafka:4.1.2`) in addition to the original services. Broker data uses the `kafka_data` Docker volume. Open http://localhost:8091 (or your configured `DROPVAULT_PORT`), upload a small file, download it, and open **My uploads → Kafka activity**. Press **Refresh** after a few seconds to see the consumer-created activity records. Existing files uploaded before this feature will not have historical Kafka events.

The broker creates `dropvault.activity` automatically on first use. You can inspect the consumer with:

```sh
docker compose logs -f activity-consumer
```

To inspect the topic from the Kafka container:

```sh
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server localhost:9092 --list
```

## Publish updated Docker images

The previous `:1.0` images don't contain the Kafka integration. Build and push the `:2.0` tags **before** applying the updated Minikube manifests:

```sh
# .env already needs DOCKERHUB_USERNAME=anarza
docker login
docker compose build backend nginx
docker compose push backend nginx
```

Your repositories will then contain `anarza/dropvault-backend:2.0` and `anarza/dropvault-frontend:2.0`. The activity consumer and cleanup CronJob use the same backend image.

## Run on Minikube

These instructions assume the Lab 4 resources and Secret `dropvault-secrets` already exist. No credential changes or GCS/S3 setup needed. **First push the `:2.0` images above.**

Kafka needs more RAM than the original setup. If your Minikube cluster cannot schedule the Kafka pod due to memory constraints, stop it and restart with more RAM if your Mac supports it (for example `--memory=6144 --cpus=4`). Do not run the full Docker Compose stack and the full Minikube stack simultaneously on a memory-constrained laptop.

```sh
kubectl config current-context  # must be minikube
kubectl apply -f k8s/
kubectl rollout status deployment/dropvault-kafka --timeout=300s
kubectl rollout status deployment/dropvault-backend --timeout=300s
kubectl rollout status deployment/dropvault-activity-consumer --timeout=300s
kubectl rollout status deployment/dropvault-nginx --timeout=300s
kubectl get pods,services,pvc
kubectl logs deployment/dropvault-activity-consumer --tail=60
kubectl port-forward service/nginx 8092:80
```

Open http://localhost:8092, upload and download a file, then open **My uploads** and expand **Kafka activity**. If you use port 8091 and Docker Compose is still using it, stop the Compose Nginx container or use port 8092 as above.

A new Minikube backend pod runs Django migrations automatically, creating the `vault_fileactivity` table. The consumer is a separate Deployment. `KAFKA_BOOTSTRAP_SERVERS=kafka:9092` is supplied by the ConfigMap; Kafka is reachable using its Kubernetes `ClusterIP` Service.

## Test

Backend tests do not need a running Kafka broker; the producer is mocked in event-specific tests:

```sh
# On an environment with the backend dependencies installed:
cd backend
USE_SQLITE=1 DJANGO_DEBUG=1 python manage.py test
```

The consumer stores each event ID only once, even if Kafka redelivers it. It commits its Kafka offset only after database processing. The private statistics API requires `X-Manage-Key` and returns the 30 newest processed activity items.

## Limitations (local demo)

- Events are **best effort**: if Kafka is down at publish time, file sharing still works, but an event may be missing. Guaranteed delivery would require a transactional outbox.
- Kafka activity may appear slightly after upload/download; refresh **My uploads**.
- The Minikube Kafka broker uses `emptyDir` storage to simplify this local lab. **Restarting or replacing the broker pod loses queued Kafka data**; rows already saved in PostgreSQL remain. Docker Compose uses a persistent Kafka volume instead.
- The Kafka listener uses plaintext on the private local container/cluster network. For a production deployment, configure authentication, TLS, durable broker storage, more than one broker, and monitoring.
- This does not backfill events for older files, and download activity counts *starts*, not guaranteed completed transfers.
