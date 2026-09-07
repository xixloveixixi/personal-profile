# Local Nginx Same-Origin Design

## Goal

Run Nginx as the only browser-facing service in Docker Compose. Nginx serves
the Next.js frontend at `/` and proxies Go API requests at `/api/` to the
backend. This gives local development the same public boundary intended for
server deployment.

## Scope

This change covers the local Nginx gateway and same-origin API access only.
It does not add a domain, HTTPS, cloud firewall rules, database backup jobs, or
server deployment automation.

## Architecture

```text
Browser
  -> http://localhost/
  -> nginx:80
     -> /      -> frontend:3000
     -> /api/* -> backend:8080
                   -> mysql:3306
```

`nginx` publishes port `80` to the host. `frontend`, `backend`, and `mysql`
remain reachable only on the Compose bridge network. The database keeps its
named volume but has no host port mapping.

## API Address Rules

Browser code must request relative `/api/...` URLs, so page and API share the
same origin. Nginx forwards those requests to `backend:8080`.

Next.js Server Components run inside the `frontend` container, where relative
URLs have no browser origin. Server-side API calls therefore continue to use
an internal-only base URL such as `http://backend:8080`. The API client will
select the internal URL on the server and the relative URL in the browser.

`NEXT_PUBLIC_*` values are build-time browser values and must not carry a
Docker-only hostname. The internal API URL uses a non-public environment
variable.

## Nginx Behavior

The Nginx configuration has two locations:

- `/` proxies to `frontend:3000`.
- `/api/` proxies to `backend:8080` while preserving the `/api/` request path.

It forwards the host, client IP, and original protocol headers required by the
upstream applications. Nginx access and error logs remain available through
`docker compose logs nginx`.

## Error Handling

- A missing or unhealthy upstream results in Nginx's normal `502` response.
- Existing frontend API error handling remains responsible for API-level error
  responses from Go.
- CORS configuration stays explicitly restrictive for direct development
  access, but the Nginx path is same-origin and does not rely on CORS.

## Acceptance

1. `docker compose up -d --build` starts `mysql`, `backend`, `frontend`, and
   `nginx` successfully.
2. `curl http://localhost/` returns a successful frontend response.
3. `curl http://localhost/api/health` returns the Go health payload through
   Nginx.
4. The public pages still load data and admin login works through the browser
   without a CORS error.
5. `docker compose ps` shows no host port mappings for frontend, backend, or
   MySQL, and Nginx is the only published web entry point.

## Deferred Work

After the local gateway is accepted, a separate deployment closure will cover
domain and HTTPS, production secrets, firewall/security group rules, database
backup scheduling and restore verification, and deployment monitoring.
