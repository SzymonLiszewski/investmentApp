# Deployment and monitoring

## GitHub Actions

| Trigger | Workflow |
| --- | --- |
| Pull request to `main` | [Checks](../.github/workflows/tests.yml) run Ruff, Django tests against PostgreSQL and frontend tests. The duplicate-code report is informational. |
| Push to `main` | [Pipeline](../.github/workflows/pipeline.yml) runs checks, publishes backend and frontend images to GHCR, then deploys the `stocksense` Swarm stack over SSH. |
| Push or pull request targeting `main` or `master` | [Playwright](../.github/workflows/playwright.yml) runs independently and uploads its report. Deployment does not wait for it. |
| Manual | [Dependency updates](../.github/workflows/update-dependencies.yml) refresh lockfiles on a separate branch. |

## Hosted demo

- Point the domain at the Swarm host. [Caddy](../caddy/Caddyfile.prod) handles HTTPS on ports 80/443. The [stack](../docker/docker-stack.prod.yaml) uses simulated data and the demo frontend image.
- Set the GitHub variable `PROD_DOMAIN` and secrets `PROD_SSH_HOST`, `PROD_SSH_USER` and `PROD_SSH_PRIVATE_KEY`. Create the external secrets listed in the stack on the host before deployment.
- Keep the backend and worker on the same node when using the local model volume. A multi-node deployment needs shared storage or placement constraints.

## Operational checks

Run `docker stack services stocksense` on the manager. Query Django directly on port 8000 inside the backend container:

- `GET /health/` checks liveness. Swarm uses this to avoid restarting healthy processes during database outages.
- `GET /health/ready/` checks SQL and the configured Redis cache. Compose waits for readiness. HTTP 503 indicates a dependency failure. Check backend logs for details.

[Prometheus](../docker/prometheus/prometheus.yml) collects Django, host and container metrics. The stack publishes Grafana (3000) and PostgreSQL (5432) on the host. Restrict both ports at the firewall. To view Grafana, run `ssh -L 3000:localhost:3000 user@host` and open [localhost:3000](http://localhost:3000).
