# Backend

Django API that stores the shot tracker's data. The app keeps working offline and syncs when it can.

## Run it

```sh
cd backend
uv run manage.py migrate
uv run manage.py createsuperuser        # optional, for /admin/
uv run manage.py runserver 0.0.0.0:8000 # 0.0.0.0 so your phone can reach it over Wi-Fi
uv run manage.py test
```

Emails (verification and claim codes) are printed in the runserver terminal while developing.

## Deploy to Render

[`render.yaml`](../render.yaml) sets up the API and a Postgres database. In Render, choose New > Blueprint and pick this repository. It asks for:

- `RESEND_API_KEY`: your Resend API key. Without it, emails are only printed to the server log.
- `EMAIL_FROM`: a sender on a domain you verified in Resend, e.g. `Shot Tracker <no-reply@yourdomain.com>`.

Render generates `DJANGO_SECRET_KEY` and connects `DATABASE_URL`. Migrations run each time the server starts. To make an admin account, set `DJANGO_SUPERUSER_EMAIL` and `DJANGO_SUPERUSER_PASSWORD` in the service's Environment tab. Each start creates that account as a superuser if it doesn't exist (or promotes it if it does), and never changes an existing password.

Locally nothing changes: with no `DATABASE_URL` it uses SQLite, and with no `RESEND_API_KEY` emails print in the terminal.

## Apps

- `accounts`: `User` (Player, Coach, Youth, or Parent), `Link` (a coach or parent who can see and record for another user), login, email verification, and claiming accounts.
- `tracker`: shots, free throws, rebounds, practice locations, and practice sessions.
- `sync`: the change counter and `POST /api/sync/`.

## API

Send `Authorization: Token <token>` on everything except register, login, and claim.

| Endpoint | Body | |
|---|---|---|
| `POST /api/auth/register/` | `firstName, lastName, type, email and/or phone, password` | Returns `{token, user}` and emails a verification code |
| `POST /api/auth/login/` | `identifier` (email or phone), `password` | Returns `{token, user}` |
| `POST /api/auth/logout/` | | Logs out all devices |
| `GET /api/auth/me/` | | The logged-in user |
| `POST /api/auth/verify-email/start/` | | Emails a new code |
| `POST /api/auth/verify-email/confirm/` | `code` | |
| `POST /api/auth/claim/start/` | `email` | Emails a code to a user a coach or parent added |
| `POST /api/auth/claim/finish/` | `email, code, password` | Sets the password, returns `{token, user}` |
| `POST /api/auth/login-links/` | `userId` | A parent makes a one-time login link for their Youth. Returns `{url, expiresAt}` |
| `POST /api/auth/login-links/use/` | `token` | Logs in with a login link's token. Returns `{token, user}` |
| `POST /api/sync/` | `cursor, changes` | See `sync/views.py` |

## Youth accounts and login links

A parent adds a Youth (first and last name, email, phone) by syncing a `users` record with `type: "youth"` and a `links` record with `role: "parent"`. To get the child onto their own device, the parent makes a login link and shares it by email or iMessage.

The link opens `/login/<token>/`, a page whose button opens the app at `APP_LOGIN_URL?token=<token>`. The app then calls `login-links/use/`. Opening the page doesn't use up the link, because message apps open links to show previews. A link works once, expires after 7 days, and making a new one stops the old one from working.

`APP_LOGIN_URL` defaults to `shottracker://login`, the app's scheme. Expo Go ignores that scheme, so while testing in Expo Go set it to the `exp://` address Expo prints plus `/--/login`.

## How sync works

Every record has an id made on the phone, an `updatedAt` time, and a `deleted` flag. The phone sends what changed since its last sync along with the `cursor` from that sync. The server saves what the user may change (if two phones edited the same record, the newer edit wins), then returns everything the user can see that changed after the cursor, plus a new cursor.

A user can see and record for themselves and for anyone they manage through a `Link`. For now a link can only point at a user you added; linking existing accounts will need an invite flow.
