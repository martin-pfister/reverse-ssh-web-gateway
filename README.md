# Reverse SSH Web Gateway

Give a web service a public HTTPS URL even when its host has no public IP. The host opens an outbound SSH tunnel to a public gateway, where Caddy forwards web requests through it. Docker Compose runs Caddy, OpenSSH, and a small tunnel status page. Use it for web apps, JupyterLab, or HTTP APIs such as an LLM server.

## Setup

Use an internet-reachable host with Docker, Docker Compose, and Python 3.6+. Point a DNS hostname at it and allow inbound TCP ports 80, 443, and your SSH tunnel port (default `2000`).

```sh
./setup.py
docker compose build --pull --no-cache
docker compose up -d
```

Setup asks for the hostname and port, offers to generate credentials, and saves them in an owner-readable `.env`. Rerun it anytime: Enter keeps existing values, and credential replacement defaults to no. It prints the current credentials but never starts or restarts containers.

**Keep the SSH username secret:** it is the tunnel credential; the account accepts an empty password. Setup output and `.env` contain secrets.

## Publish a service

On the host running your service, open a tunnel to the gateway:

```sh
ssh -NT -o ExitOnForwardFailure=yes \
  -p 2000 -l YOUR_CONFIGURED_SSH_USERNAME \
  -R /t/llm.sock:127.0.0.1:8000 \
  gateway.example.com
```

Replace the hostname, port, and username with your settings. While SSH stays connected, `https://gateway.example.com/llm/` reaches the host's HTTP service on port `8000`. Caddy selects `/t/llm.sock` from the first URL path segment and forwards the **full path**, so the service must handle the `/llm` prefix.

For a service listening on a local Unix socket, use `-R /t/llm.sock:/path/to/service.sock` instead.

Published services need their own authentication if access should be restricted. All apps and the admin page share one browser origin; URL paths do not isolate them from each other's scripts.

## Status page

Visit `https://gateway.example.com/list-tunnels/` and enter the admin password, or run `./list_tunnels` on the gateway. Web sessions last up to 31 days and are invalidated when the admin container restarts. Login submissions are limited to ten per minute globally.

## Maintenance

After changing `.env`, run `docker compose up -d`. If you change the SSH username, update tunnel clients too. To update software, rerun the build and start commands above; recreating containers can interrupt tunnels.

To change proxy routing, edit `caddy/Caddyfile`, then validate and reload without restarting Caddy:

```sh
docker compose exec -w /etc/caddy caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile &&
docker compose exec -w /etc/caddy caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

The whole `caddy/` directory is mounted read-only, so file replacements are visible inside the container. Reloading Caddy does not apply `.env` changes.

## Upstream

Extracted from the [`cloudserver/` directory of One Click HPC Access](https://gitlab.tuwien.ac.at/vsc-public/one-click-hpc-access/-/tree/0552b14254222ff142221f64c4e5be13e17cea2a/cloudserver), developed for VSC and EuroCC Austria training courses. That project also includes cluster-side scripts for launching JupyterLab and its tunnels.
