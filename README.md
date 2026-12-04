# Ranked Paper Trading

[![tests](https://github.com/SakshamAryal/RankedPaperTrading/actions/workflows/tests.yml/badge.svg)](https://github.com/SakshamAryal/RankedPaperTrading/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.13-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)

A multi-user paper-trading REST API. Each user starts with $10,000 of virtual cash, splits it across portfolios, and buys and sells real stocks and ETFs at live market prices. No real money involved.

**Live API:** https://rankedpapertrading.onrender.com · interactive docs at [/docs](https://rankedpapertrading.onrender.com/docs)

> **Prices don't work on the live API.** Yahoo Finance blocks requests from Render's servers, so price lookups and trades there return `503`. Sign-up, login and portfolio management still work. For live prices, [run the API locally](#running-locally), where yfinance works normally.

## Highlights

- **Fair returns with a unit-price model.** Each portfolio works like a small fund: deposits buy units and withdrawals redeem them at the current unit price. Return % comes from the unit price, so moving cash in or out never shows up as gain or loss.
- **Exact money math.** All money is `Decimal`, never float. Cash rounds half-up to cents, and share quantities from a dollar-amount buy round down to 6 decimal places, so a trade can never spend more than you have.
- **Market-hours aware.** Trades only go through while the symbol's exchange is in its regular session. Outside it the API returns `409`, and if Yahoo Finance can't be reached it returns `503` instead of guessing.
- **Efficient pricing.** Prices are cached in Postgres for 60 seconds, and valuing a portfolio fetches every stale symbol in one batched request.
- **Secure auth.** Short-lived JWT access tokens plus 7-day refresh tokens that are stored server-side, rotated on every use and revoked on logout. Passwords are hashed with Argon2.
- **Ownership checks.** Users can only see and change their own portfolios. Anyone else's returns `404`, so IDs don't leak.
- **Tested and CI-checked.** A pytest suite covers the money rules, auth and ownership, with Yahoo mocked out, and runs against a real Postgres on every push and pull request.

## Tech stack

| Area | Tools |
|---|---|
| API | FastAPI, Pydantic |
| Database | PostgreSQL, SQLAlchemy 2.0, Alembic |
| Market data | yfinance (pinned to 1.7.0) |
| Auth | python-jose (JWT), pwdlib (Argon2) |
| Testing | pytest, pytest-cov |
| CI / hosting | GitHub Actions, Render |

## Project structure

```
app/
├── api/routes/     # auth, users, portfolios, trades, stocks
├── services/       # trade execution and portfolio valuation
├── utils/          # Yahoo Finance access, price cache, JWT, passwords
├── models/         # SQLAlchemy models
├── schemas/        # Pydantic request and response models
└── dependencies/   # DB session, current user, portfolio ownership
alembic/            # database migrations
tests/
├── unit/           # pure logic: money math, valuation, JWT, market data
└── api/            # every route, end to end against a test database
```

## Running locally

Requires Python 3.13+ and a running PostgreSQL server.

1. Clone the repo and install dependencies:

   ```bash
   git clone https://github.com/SakshamAryal/RankedPaperTrading.git
   cd RankedPaperTrading
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Create a database, then copy the example settings and fill them in:

   ```bash
   cp .env.example .env
   ```

   | Variable | Example |
   |---|---|
   | `DATABASE_URL` | `postgresql+psycopg://user:password@localhost:5432/paper_trading` |
   | `SECRET_KEY` | any long random string, e.g. from `openssl rand -hex 32` |
   | `ALGORITHM` | `HS256` |
   | `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` |
   | `REFRESH_TOKEN_EXPIRE_DAYS` | `7` |
   | `TEST_DATABASE_URL` | only for tests, see below |

3. Create the tables and start the server:

   ```bash
   alembic upgrade head
   uvicorn app.main:app --reload
   ```

Interactive API docs are at http://127.0.0.1:8000/docs.

## Running the tests

The tests need their own empty Postgres database. The suite creates and drops its tables, and refuses to run if `TEST_DATABASE_URL` is the same as `DATABASE_URL`.

```bash
createdb stocksim_test
# in .env:
# TEST_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/stocksim_test

pip install -r requirements-dev.txt
pytest --cov=app --cov-report=term-missing
```

Each test runs inside a transaction that is rolled back afterwards, so tests never see each other's data. Yahoo Finance is mocked, so the suite runs offline and at any time of day.

## Continuous integration

[`.github/workflows/tests.yml`](.github/workflows/tests.yml) runs the full suite with coverage on every push to `main` and on every pull request. It starts a Postgres 16 service container, installs the dev requirements on Python 3.13, and runs `pytest --cov=app`.

## API overview

| Method | Path | Description |
|---|---|---|
| `POST` | `/users` | Sign up |
| `GET` | `/users/me` | Current user |
| `POST` | `/auth/token` | Log in (form data), returns access and refresh tokens |
| `POST` | `/auth/refresh` | Swap a refresh token for a new pair |
| `POST` | `/auth/logout` | Revoke a refresh token |
| `GET` | `/portfolios` | List your portfolios with live value and return % |
| `POST` | `/portfolios` | Create a portfolio, funded from your cash |
| `GET` | `/portfolios/{id}` | Portfolio with holdings, live value and return % |
| `PATCH` | `/portfolios/{id}` | Rename |
| `POST` | `/portfolios/{id}/deposit` | Move cash into the portfolio |
| `POST` | `/portfolios/{id}/withdraw` | Move cash back out |
| `DELETE` | `/portfolios/{id}` | Delete an empty portfolio |
| `GET` | `/portfolios/{id}/trades` | Trade history |
| `POST` | `/portfolios/{id}/trades` | Buy or sell, by share count or dollar amount |
| `GET` | `/stocks/{symbol}` | Current price |

## Example requests

These run against a local server. The live API (`https://rankedpapertrading.onrender.com`) accepts the same requests, but its price lookups and trades return `503` (see above).

```bash
BASE_URL=http://127.0.0.1:8000
```

Sign up and log in:

```bash
curl -X POST $BASE_URL/users \
  -H "Content-Type: application/json" \
  -d '{"username": "alice", "email": "alice@example.com", "password": "password123"}'

curl -X POST $BASE_URL/auth/token \
  -d "username=alice&password=password123"

TOKEN=<access_token from the response>
```

Create a portfolio with $2,000:

```bash
curl -X POST $BASE_URL/portfolios \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name": "Tech", "cash_balance": "2000"}'
```

Buy $500 of Apple, then sell 1 share (use the `id` from the create response). Trades only go through while the market is open:

```bash
curl -X POST $BASE_URL/portfolios/1/trades \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"symbol": "AAPL", "type": "buy", "amount": "500"}'

curl -X POST $BASE_URL/portfolios/1/trades \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"symbol": "AAPL", "type": "sell", "quantity": "1"}'
```

Look up a price:

```bash
curl $BASE_URL/stocks/MSFT
```

## Roadmap

Planned for v1:

- **Daily snapshots** of each portfolio's unit price, to support returns over a time window.
- **Leaderboards** ranking users by net worth, all-time return and weekly return.
- **Row locking** so simultaneous trades on the same portfolio can't overspend.
- **Account deletion** that anonymizes the user while keeping leaderboard history consistent.

Later ideas include Docker Compose for one-command setup and Redis for the price cache and leaderboards. Progress is tracked in [GitHub issues](https://github.com/SakshamAryal/RankedPaperTrading/issues).
