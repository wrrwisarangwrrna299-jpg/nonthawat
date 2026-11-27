# BLUE BITE

## Run locally

Requires Python 3.10 or later. No third-party packages are needed.

1. Run `py server.py`.
2. Open `http://127.0.0.1:8001` for the storefront or `http://127.0.0.1:8001/admin` for the admin dashboard.

If `.env` is missing or you want to change the admin password, run `py setup_admin.py` and enter a password twice. It is stored as a salted scrypt hash in `.env`, not in browser code.

Products and orders are stored in `data/bluebite.sqlite3`.

## Deployment

The server binds to `127.0.0.1` by default. For public access, run it behind a trusted HTTPS reverse proxy, set `COOKIE_SECURE=1`, and set `PUBLIC_ORIGIN` to the exact HTTPS origin. Do not expose the built-in development server directly to the internet. Use a unique, strong passphrase and keep `.env` private.
