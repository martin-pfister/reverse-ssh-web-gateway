# Reverse SSH Web Gateway

Give a web service a public HTTPS URL even when the machine running it has no public IP. The machine opens an outbound SSH connection to a public gateway, which forwards incoming web requests back through the tunnel. This works for web apps, JupyterLab sessions, and HTTP APIs such as an LLM server.

On the gateway, OpenSSH creates a Unix socket for each reverse tunnel. Caddy terminates HTTPS and uses the first segment of the request path to pick the socket. Docker Compose runs both services and a small tunnel status page.

## Set up the public gateway

Use an internet-reachable host with Docker and Docker Compose. Point a DNS hostname at it and allow inbound TCP traffic on ports 80, 443, and the SSH tunnel port you configure.

```sh
(umask 077; cp .env.example .env)
```

Edit `.env` before starting the gateway:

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
docker compose up -d --build
```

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

## Upstream

This repository was split out from the [`cloudserver/` directory of One Click HPC Access](https://gitlab.tuwien.ac.at/vsc-public/one-click-hpc-access/-/tree/0552b14254222ff142221f64c4e5be13e17cea2a/cloudserver), developed for VSC and EuroCC Austria training courses. The original project also contains the cluster-side scripts used to launch JupyterLab and open tunnels for those courses.
