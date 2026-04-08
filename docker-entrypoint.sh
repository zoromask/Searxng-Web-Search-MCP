#!/bin/sh
set -e
# SEARXNG_URL must be set inside the container (Kubernetes env, docker run -e, or --env-file).
# A .env file on the host is NOT loaded automatically into the image.
if [ -z "${SEARXNG_URL:-}" ]; then
  echo "ERROR: SEARXNG_URL is not set inside this container." >&2
  echo "" >&2
  echo "  Kubernetes: set env on the Deployment, e.g. SEARXNG_URL=http://searxng:8080" >&2
  echo "    (or FQDN http://searxng.<namespace>.svc.cluster.local:8080)" >&2
  echo "" >&2
  echo "  Local Docker: docker run -p 8005:8005 -e SEARXNG_URL=http://searxng:8080 ..." >&2
  echo "  Or --env-file ./.env with SEARXNG_URL=..." >&2
  exit 1
fi
exec "$@"
