# Hosting the ptool JSON API with ISPConfig and Apache

Run the Python application as a systemd service. Use the ISPConfig website's
Apache virtual host as an HTTPS reverse proxy:

```text
Client → https://physics.example.com → Apache → http://127.0.0.1:8000
                                                ptool-server (FastAPI/Uvicorn)
```

ISPConfig manages the domain, certificate, and Apache configuration. systemd
starts the Python process at boot and restarts it after a failure. The existing
`ptool-server` command serves the JSON API; no application changes are required.

These instructions assume a Debian/Ubuntu server with systemd, an ISPConfig
administrator account, and SSH access with sudo. Replace `physics.example.com`
with your domain. Commands below run **on the server**, unless stated otherwise.
This is a native Python deployment; Docker is not required.

## 1. Create the ISPConfig website

Confirm that the selected ISPConfig web server uses **Apache**. ISPConfig supports
both Apache and nginx, so its name alone does not identify the installed web
server. Check the server's Web settings under **System → Server Config**, and
confirm via SSH:

```sh
sudo apache2ctl -S
```

In ISPConfig, create a dedicated **Website** under **Sites**:

1. Select the Apache web server and set the domain to `physics.example.com`.
2. Disable auto-subdomain/`www` unless you also intend to configure that hostname.
3. Set PHP to **Disabled**. Leave CGI, SSI, Ruby, and the Python checkbox disabled:
   this deployment runs Python through systemd and Uvicorn.
4. Point the domain's DNS A record to the web server. If there is an AAAA record,
   it must also reach this server over IPv6.
5. Enable SSL and Let's Encrypt, save, and wait for ISPConfig to apply the change
   and issue the certificate. Allow public inbound TCP ports 80 and 443.
6. Enable the site's HTTP-to-HTTPS redirect after the certificate is working.

Use this hostname for the API itself, with paths such as `/simulate` rather than
an `/api` prefix. Keep the source code outside the website's public `web/`
directory; Apache will forward requests to the running application.

## 2. Install the application and Python environment

Create a dedicated service user and application directory:

```sh
sudo apt-get update
sudo apt-get install -y git curl ca-certificates
sudo useradd --system --create-home --home-dir /opt/ptool --shell /usr/sbin/nologin ptool
sudo install -d -o ptool -g ptool /opt/ptool/app
```

If the user already exists, reuse it instead of repeating `useradd`.
Open a shell as that user:

```sh
sudo -u ptool -H /bin/bash
```

Run the following inside that shell:

```sh
curl -LsSf https://astral.sh/uv/install.sh -o /opt/ptool/uv-install.sh
# Review the downloaded installer before executing it.
sh /opt/ptool/uv-install.sh
export PATH="/opt/ptool/.local/bin:$PATH"
git clone https://github.com/Biljart-Phyz/ptool.git /opt/ptool/app
cd /opt/ptool/app
uv python install 3.12
uv sync --locked --no-dev --python 3.12
uv run --no-sync ptool
git rev-parse HEAD
exit
```

For a private repository, arrange read-only Git access for the service user, or
upload a checkout containing `pyproject.toml`, `uv.lock`, `.python-version`,
`README.md`, `config/`, and `src/`. Make uploaded files readable by `ptool`. Keep Git
token into this document or a clone URL saved in shell history.

Record the commit ID as the initial deployed version. `--locked` requires the
committed lockfile to match the project, and `--no-dev` omits test/lint packages.
The package's Panda3D archive index is already configured in `pyproject.toml`.
Python 3.12 is the project's tested version. The smoke test runs a simulation
without opening a viewer; do not use `--watch` on the server.

## 3. Configure the API key

Create a configuration file outside the checkout:

```sh
sudo install -m 600 -o root -g root /dev/null /etc/ptool.env
sudoedit /etc/ptool.env
```

Enter these settings, replacing the key with a long, randomly generated secret:

```dotenv
PTOOL_API_KEY=REPLACE_WITH_A_RANDOM_SECRET
PTOOL_LOG_REQUESTS=false
PYTHONUNBUFFERED=1
```

systemd reads this file and passes the values to the process. The key is required
in the `X-API-Key` request header for the application routes. Keep it on trusted
clients or in a calling backend rather than embedding it in public browser code.

`PTOOL_LOG_REQUESTS=false` disables the application's request-body logging;
Uvicorn and Apache still provide access/error logs. Set it to `true` temporarily
when request bodies are needed for diagnosis. Existing process environment values
take precedence over a checkout's `.env`; avoid deploying your development `.env`.

## 4. Install the systemd service

Create `/etc/systemd/system/ptool.service` with `sudoedit`:

```ini
[Unit]
Description=ptool billiards JSON API
After=network.target

[Service]
Type=simple
User=ptool
Group=ptool
WorkingDirectory=/opt/ptool/app
EnvironmentFile=/etc/ptool.env
ExecStart=/opt/ptool/.local/bin/uv run --no-sync ptool-server --host 127.0.0.1 --port 8000
Restart=on-failure
RestartSec=5
TimeoutStopSec=60
NoNewPrivileges=true
PrivateTmp=true
UMask=0077

[Install]
WantedBy=multi-user.target
```

Discover table IDs under `/families` and send one as `?table_id=...` with each
simulation request.
`--no-sync` uses the environment installed above without downloading or changing
dependencies at service startup.

Start the service and check it:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now ptool
sudo systemctl status ptool --no-pager
sudo journalctl -u ptool -n 50 --no-pager
sudo ss -ltnp 'sport = :8000'
curl -i http://127.0.0.1:8000/families
```

The listener should be `127.0.0.1:8000`, and the unauthenticated request should
return **401**. Keep port 8000 bound to loopback; it does not need a public firewall
rule. If that port is already used, choose another and change both the service
and the Apache proxy target below.

## 5. Add the Apache reverse proxy in ISPConfig

Enable the required Apache modules on the server:

```sh
sudo a2enmod proxy proxy_http
sudo apache2ctl configtest
sudo systemctl reload apache2
```

As an ISPConfig administrator, open **Sites → Website → physics.example.com →
Options → Apache Directives**. Paste this configuration into that field:

```apache
ProxyRequests Off
ProxyPreserveHost On

# Keep certificate validation under ISPConfig/Apache's control.
# Exclusions must precede the catch-all proxy rule.
ProxyPass "/.well-known/acme-challenge/" "!"

ProxyPass "/" "http://127.0.0.1:8000/" connectiontimeout=5 timeout=300
ProxyPassReverse "/" "http://127.0.0.1:8000/"
```

Save and wait for ISPConfig's pending configuration jobs to finish. Paste only
the directives, without a surrounding `<VirtualHost>` block. Use the panel field
so ISPConfig retains the settings when it regenerates the website configuration.
Do not edit its generated vhost file directly. If the field is unavailable, the
ISPConfig administrator must enable access or enter the directives.

The proxy preserves paths, query parameters, POST bodies, and the `X-API-Key`
header. `ProxyPassReverse` handles backend redirect headers. The 300-second
backend timeout is a starting point for simulation batches; adjust it and your
client timeout to the measured workload. Apache's proxy directives are documented
in [mod_proxy](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html).

Verify Apache's configuration and the site's virtual host:

```sh
sudo apache2ctl configtest
sudo apache2ctl -S
```

The existing app has no CORS configuration. Server-to-server clients can call it
directly; a browser frontend on a different origin needs a same-origin backend
proxy or an explicit CORS implementation. WebSocket `/events` is not implemented
yet, so no WebSocket proxy configuration is needed for this JSON API.

## 6. Verify the public API

On your own computer, read the configured key without saving it in shell history
(these examples use Bash):

```bash
read -r -s -p 'API key: ' PTOOL_TEST_KEY
printf '\n'
curl --fail-with-body -i \
  -H "X-API-Key: $PTOOL_TEST_KEY" \
  https://physics.example.com/families
curl --fail-with-body -i \
  -H "X-API-Key: $PTOOL_TEST_KEY" \
  https://physics.example.com/families/carom/tables/standard-carom
curl --fail-with-body -i \
  -H "X-API-Key: $PTOOL_TEST_KEY" \
  -H 'Content-Type: application/json' \
  --data '{"state":{"cue_ball_id":"cue","balls":{"cue":{"id":"cue","pos":[0,0]}}},"strike":{"aim":[0,1],"speed":1}}' \
  'https://physics.example.com/simulate?table_id=seven-foot-showood'
curl --fail-with-body -i \
  -H "X-API-Key: $PTOOL_TEST_KEY" \
  -H 'Content-Type: application/json' \
  --data '{"state":{"cue_ball_id":"cue","balls":{"cue":{"id":"cue","pos":[0,0]}}},"strikes":[{"aim":[0,1],"speed":1}]}' \
  'https://physics.example.com/simulate_batch?table_id=seven-foot-showood'
unset PTOOL_TEST_KEY
curl -i https://physics.example.com/families
```

Expect **200** and JSON for all four authenticated requests; the batch response
is a list containing one outcome. The last request must return **401**. A **422**
response indicates invalid input, rather than a hosting failure. Check the
certificate using normal HTTPS validation; do not bypass it with `curl -k`.

## 7. Updates and rollback

Test the intended commit in your development checkout before deployment:

```sh
uv run pytest
```

For a simple update with brief downtime, stop the service first so code and
dependencies cannot change during a simulation:

```sh
sudo systemctl stop ptool
sudo -u ptool -H /bin/bash
cd /opt/ptool/app
export PATH="/opt/ptool/.local/bin:$PATH"
git rev-parse HEAD
git fetch origin
git checkout --detach REPLACE_WITH_TESTED_COMMIT
uv sync --locked --no-dev --python 3.12
uv run --no-sync ptool
exit
```

Record the old commit before checking out the tested one. Once installation and
the smoke test succeed:

```sh
sudo systemctl start ptool
sudo systemctl status ptool --no-pager
```

Repeat the public API checks. If the deployment fails, keep/stop the service,
check out the recorded previous commit as `ptool`, repeat the same `uv sync` and
smoke-test commands, and start the service. Restart `ptool` after changing
`/etc/ptool.env`; run `systemctl daemon-reload` as well if the service file changed.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| 502/503 from Apache | `systemctl status ptool`, `journalctl -u ptool`, and whether the service/proxy ports match. |
| ISPConfig welcome page instead of JSON | Correct DNS, selected server/site, saved Apache Directives, and completion of ISPConfig's configuration jobs. |
| Apache rejects the configuration | `apache2ctl configtest`; ensure `proxy` and `proxy_http` are enabled. Check ISPConfig's job/error log if the change was rolled back. |
| Certificate issuance/renewal fails | DNS A/AAAA records, inbound port 80, and the ACME path exclusion before the catch-all proxy. |
| 401 with a key | Exact key value, `X-API-Key` header, and service restart after environment changes. |
| Batch request times out | Application logs, batch size, client timeout, and Apache's proxy timeout. Batches currently run simulations serially. |
| Python dependency/import failure | Python 3.12, successful locked sync, archive index access, and any missing shared library named in the traceback. Install the corresponding distribution runtime package and retry the smoke test. |

Application logs are available with `sudo journalctl -u ptool -f`. Apache's site
logs are normally under `/var/log/ispconfig/httpd/physics.example.com/`; consult
the generated vhost's `ErrorLog`/`CustomLog` paths if your installation differs.
The service user needs writable home/cache directories for uv and physics-library
caches. No display server is required for the API.

References: [ISPConfig supported services and website features](https://www.ispconfig.org/ispconfig/features/),
[uv installation](https://docs.astral.sh/uv/getting-started/installation/),
[uv Python installation](https://docs.astral.sh/uv/guides/install-python/), and
[uv locked sync and execution](https://docs.astral.sh/uv/concepts/projects/sync/).
