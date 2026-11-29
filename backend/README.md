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
| `POST /api/sync/` | `cursor, changes` | See `sync/views.py` |

## How sync works

Every record has an id made on the phone, an `updatedAt` time, and a `deleted` flag. The phone sends what changed since its last sync along with the `cursor` from that sync. The server saves what the user may change (if two phones edited the same record, the newer edit wins), then returns everything the user can see that changed after the cursor, plus a new cursor.

A user can see and record for themselves and for anyone they manage through a `Link`. For now a link can only point at a user you added; linking existing accounts will need an invite flow.
