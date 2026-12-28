# Reverse SSH Web Gateway

Give a web service a public HTTPS URL even when the machine running it has no public IP. The machine opens an outbound SSH connection to a public gateway, which forwards incoming web requests back through the tunnel. This works for web apps, JupyterLab sessions, and HTTP APIs such as an LLM server.

On the gateway, OpenSSH creates a Unix socket for each reverse tunnel. Caddy terminates HTTPS and uses the first segment of the request path to pick the socket. Docker Compose runs both services and a small tunnel status page.

## Set up the public gateway

Use an internet-reachable host with Docker and Docker Compose. Point a DNS hostname at it and allow inbound TCP traffic on ports 80, 443, and the SSH tunnel port you configure.

Run the interactive setup script with Python 3.6 or newer (no extra Python
packages needed). On a minimal Debian installation, install Python first with
`sudo apt install python3`.

```sh
./setup.py
```

Setup asks for the hostname and SSH port (default `2000`), and offers to
generate a random SSH username and admin password. It writes `.env` atomically
with owner-only permissions (`600`) and prints the resulting configuration,
including credentials, for use by your tunnel clients and admin login.
The output contains secrets, so avoid sharing it or saving it to public logs.

You can run setup again: Enter keeps existing values, and replacing either
credential defaults to **no**. Comments and unrelated settings are preserved.
Unchanged runs also print the current configuration. If you rotate the SSH
username, update your tunnel clients too. Setup never
executes `.env` or starts/restarts containers.

Alternatively, create the configuration manually with
`(umask 077; cp .env.example .env)` and edit these settings:

| Setting | Value |
| --- | --- |
| `CLOUDSERVER_HOSTNAME` | Public DNS name, such as `gateway.example.com` |
| `CLOUDSERVER_SSH_PORT` | Public port for tunnel connections, such as `2000` |
| `CLOUDSERVER_SSH_USERNAME` | A long, randomly generated username |
| `CLOUDSERVER_ADMIN_PASSWORD` | A password for the tunnel status page |

The tunnel account accepts an empty password, so keep its random username secret. Docker Compose reads `.env` automatically. This local file is excluded from Git and Docker build contexts.

For existing deployments using `config.env`, remove the old `.env` symlink
(if it still exists), then move `config.env` to `.env` and run `chmod 600 .env`.
Preserve your existing values rather than copying the example over them.

```sh
docker compose build --pull --no-cache
docker compose up -d
```

These are also the commands setup prints after configuration changes. They
refresh base images and rebuild installation steps to obtain current software.
Recreating containers can interrupt tunnels; restarting the admin app invalidates
its login sessions. For configuration-only changes, `docker compose up -d` is enough.

## Reload Caddy configuration

Edit `caddy/Caddyfile`, then validate and reload it without restarting the container:

```sh
docker compose exec -w /etc/caddy caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile &&
docker compose exec -w /etc/caddy caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

The entire `caddy/` directory is mounted read-only, so edits that replace the
file atomically are visible inside the container. When upgrading from the old
single-file mount, run `docker compose up -d --build` once to recreate the
container with the new mount. Preserve any customizations in `caddy/Caddyfile`.
Changes to `.env` require recreating the affected containers; a Caddy reload
does not update their environment.

## Publish a service

On the host running your web service, start the SSH tunnel. This example forwards requests to an HTTP service listening on `127.0.0.1:8000` on that host:

```sh
ssh -NT -o ExitOnForwardFailure=yes \
  -p 2000 -l YOUR_CONFIGURED_SSH_USERNAME \
  -R /t/llm.sock:127.0.0.1:8000 \
  gateway.example.com
```

Replace the hostname, port, and username with your gateway settings. While SSH stays connected, requests to `https://gateway.example.com/llm/` go through `/t/llm.sock` to the service. Caddy forwards the full path, including `/llm`, so configure the service to handle that prefix. To forward to a local Unix socket instead of a TCP port, use `-R /t/llm.sock:/path/to/service.sock`.

The gateway does not authenticate requests to published services. Configure authentication in the service if access should be restricted.

## Check active tunnels

Visit `https://gateway.example.com/list-tunnels/` and enter the admin password, or run `./list_tunnels` on the gateway.

Choose a unique, long admin password in `.env`; the admin app refuses to start
with a missing, blank, or shipped example password. For example, generate one
with `openssl rand -hex 24`.

The web login requires HTTPS and uses Flask's signed session cookie, with
`Secure`, `HttpOnly`, and `SameSite=Strict`. The password is submitted only at
login, never embedded in the status page or its refresh requests. Login forms
include CSRF protection, and admin responses are marked `Cache-Control: no-store`.

The cookie has no explicit browser expiry, but Flask enforces its default
maximum session age of 31 days. Refreshing the status page does not extend it.
Browsers may preserve session cookies across restarts. Clear the site's cookies
to end your browser session; restarting the admin container invalidates all
sessions because its signing key is generated at startup.

Login submissions are limited to 10 per rolling minute across all clients.
Excess submissions receive HTTP 429 with `Retry-After`; page views and
authenticated refreshes are unaffected. Someone repeatedly submitting login
requests could temporarily prevent new logins. This in-memory limit resets
on restart and assumes the single-process Waitress deployment supplied here.

The admin page still shares a browser origin with the published apps; session
cookies do not isolate it from malicious scripts served by those apps.

## Upstream

This repository was split out from the [`cloudserver/` directory of One Click HPC Access](https://gitlab.tuwien.ac.at/vsc-public/one-click-hpc-access/-/tree/0552b14254222ff142221f64c4e5be13e17cea2a/cloudserver), developed for VSC and EuroCC Austria training courses. The original project also contains the cluster-side scripts used to launch JupyterLab and open tunnels for those courses.
