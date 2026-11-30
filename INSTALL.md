# Installing ptool

## Installing uv

https://docs.astral.sh/uv/getting-started/installation/

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv --version
uvx --help
echo 'eval "$(uv generate-shell-completion bash)"' >> ~/.bashrc
```

## Copy the project to Debian

For a manual install, copy these items into one directory and preserve their layout.
A Git checkout also works if you use Git to deploy updates.

| Copy | What it provides |
| --- | --- |
| `pyproject.toml` | Package metadata and the `ptool-server` entry point |
| `uv.lock` | Locked dependencies |
| `.python-version` | Python 3.12 pin |
| `README.md` | Package readme used during the build |
| `src/` | Application code |
| `config/` | Table presets |

To collect those files, run `bash ./bin/build.bash` from the source checkout. It reads
the project version and creates `stage/ptool-<version>/`. Copy that directory to
Debian. The script preserves existing version directories. Use a new version for
a new release, or move the old staged directory aside to rebuild the same version.

Leave your development `.venv` and `.env` on your own machine. The install creates
a fresh `.venv` on Debian. If you want API key authentication, set `PTOOL_API_KEY`
in the server's environment and send it in the `X-API-Key` header.

## Install and verify on Debian

From the copied project directory, install the locked runtime dependencies and run
the example shot.

```bash
uv sync --locked --no-dev --python 3.12
uv run --no-sync ptool
```

Start the API on localhost.

```bash
uv run --no-sync ptool-server --host 127.0.0.1 --port 8000
```

From a second shell on the Debian server, check that the API returns the table
families. Include the authentication header if you configured an API key.

```bash
curl --fail http://127.0.0.1:8000/families
```

To keep the API running after logout and start it on reboot, see the
[systemd setup](ISPCONFIG.md#4-install-the-systemd-service). The service works
on its own for localhost access.
