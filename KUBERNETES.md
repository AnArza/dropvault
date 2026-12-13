# DropVault on Minikube

This is an alternative local deployment of the existing DropVault app. Docker Compose remains supported. No cloud services, S3, or SSH configuration are required.

## Prerequisites

- Docker Desktop running
- Minikube and kubectl installed (`minikube version`, `kubectl version --client`)
- Access to public Docker Hub images `anarza/dropvault-backend:1.0` and `anarza/dropvault-frontend:1.0`

## 1. Start the local cluster

```sh
minikube start --driver=docker --cpus=4 --memory=4096
kubectl config current-context
```

The current context must show `minikube` before you apply any manifests. To make it explicit:

```sh
kubectl config use-context minikube
```

## 2. Create local Kubernetes secrets (do not commit passwords)

These are separate credentials for a *new* PostgreSQL database inside Minikube. You do not need to copy the credentials from Docker Compose. Choose two long random strings and **replace both example placeholders** below:

```sh
kubectl create secret generic dropvault-secrets \
  --from-literal=POSTGRES_PASSWORD='REPLACE_WITH_STRONG_POSTGRES_PASSWORD' \
  --from-literal=DJANGO_SECRET_KEY='REPLACE_WITH_LONG_RANDOM_DJANGO_SECRET'
```

Only `POSTGRES_PASSWORD` and `DJANGO_SECRET_KEY` belong in the Kubernetes Secret. Non-secret settings are in `k8s/01-configmap.yaml`. To avoid putting secrets into terminal history, use an editor to save them in a local untracked file and `kubectl apply -f` that file instead; do not upload it to GitHub.

## 3. Deploy

Run these commands **from the repository root** (the directory that contains `k8s/`):

```sh
kubectl apply -f k8s/
kubectl rollout status statefulset/dropvault-db --timeout=180s
kubectl rollout status deployment/dropvault-backend --timeout=180s
kubectl rollout status deployment/dropvault-nginx --timeout=180s
kubectl get pods,services,pvc,cronjobs
```

The manifests are named `01`–`06` for readability; Kubernetes controllers manage actual startup order. Nginx points to the `backend` Service; Django points to the `db` Service. The Django container runs migrations before Gunicorn starts.

## 4. Open DropVault

```sh
kubectl port-forward service/nginx 8091:80
```

Leave this terminal open and visit http://localhost:8091. If your Compose version is already using host port 8091, **stop just the Compose Nginx container** (`docker compose stop nginx`) or choose another local port (`kubectl port-forward service/nginx 8092:80`, then visit http://localhost:8092). The React frontend uses relative `/api/` requests, so it works at either port.

Test the API:

```sh
curl -i http://localhost:8091/api/health/
```

It should return HTTP 200 and `{"status":"ok"}`. Try uploading a file, copying its link and downloading it. The data in Minikube is **separate** from your Docker Compose data.

## 5. Inspect the cleanup job

Every minute Kubernetes runs the existing Django cleanup command as a one-off Job (rather than a continuously running container):

```sh
kubectl get cronjobs
kubectl get jobs
kubectl get pods
```

To test it immediately, create a one-time Job from the CronJob:

```sh
kubectl create job --from=cronjob/dropvault-cleanup cleanup-manual
kubectl wait --for=condition=complete job/cleanup-manual --timeout=120s
kubectl logs job/cleanup-manual
```

This uses the same file volume as the backend and the same PostgreSQL database. It deletes files after their expiry or download limit while retaining database statistics.

## 6. Troubleshooting

```sh
kubectl get pods -o wide
kubectl describe pod -l app=dropvault-backend
kubectl logs deployment/dropvault-backend
kubectl logs deployment/dropvault-nginx
kubectl logs statefulset/dropvault-db
kubectl get pvc
kubectl get events --sort-by=.lastTimestamp
```

- **Backend stuck starting:** Check `dropvault-secrets` exists, DB is ready, and `kubectl logs deployment/dropvault-backend` for migrations or storage permissions.
- **ImagePullBackOff:** Verify Docker Hub images are public and tagged `1.0`; verify Minikube can pull the host architecture's image.
- **PVC Pending:** Check Minikube's default StorageClass and that enough disk is available (`kubectl get storageclass`).
- **Nginx responds but API fails:** Inspect backend logs and `kubectl get endpoints backend`.
- **Port 8091 busy:** Use port 8092 as above.
- **Cleanup seems absent:** A CronJob is scheduled, not a permanently running Pod. Check `kubectl get jobs` or run the manual Job command.

## Architecture / Kubernetes objects

| Component | Kubernetes object | Image / storage |
|---|---|---|
| Frontend + reverse proxy | Nginx Deployment + ClusterIP Service | `anarza/dropvault-frontend:1.0` |
| Application API | Django Deployment + ClusterIP Service | `anarza/dropvault-backend:1.0`; `uploaded-files` PVC |
| Database | PostgreSQL StatefulSet + ClusterIP Service | `postgres:16-alpine`; `postgres-data` PVC |
| Scheduled file deletion | Cleanup CronJob | Same backend image, same upload PVC |
| Configuration | ConfigMap | Non-secret application values |
| Credentials | Secret, created locally | DB password and Django secret key |
| File/database persistence | Two PVCs | Minikube default dynamic StorageClass |

This deliberately runs **one backend replica on one Minikube node**. The `ReadWriteOnce` upload volume can be shared by the backend and scheduled cleanup pods when they are on that same node. This is appropriate for a local lab; it is not a production multi-node storage design.

The cleanup CronJob uses `concurrencyPolicy: Forbid` so it doesn't overlap with its own previous run.

## Safe cleanup

```sh
# Stop the cluster but keep its data:
minikube stop

# Start it later:
minikube start --driver=docker
```

Do not delete the Minikube profile or PVCs if you want the Kubernetes database and uploaded files to remain. `minikube delete` removes the entire local cluster and its data. `kubectl delete -f k8s/` removes the managed resources, including PVCs; if the underlying StorageClass uses `Delete`, their stored data will also be deleted.

## GitHub update

Commit only `k8s/` and `KUBERNETES.md` in the new `lab4-kubernetes` branch using GitHub's web UI, then open a Pull Request into `main`. No previous files are replaced by this patch.
