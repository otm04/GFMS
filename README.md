# GFMS — Gamified Financial Market Simulator

![Python](https://img.shields.io/badge/Python-3.12+-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1)
![JavaScript](https://img.shields.io/badge/JavaScript-Frontend-F7DF1E)
![Redis](https://img.shields.io/badge/Redis-Cache-DC382D)
![Docker](https://img.shields.io/badge/Docker-Containerization-2496ED)

## Overview

GFMS is a full-stack financial market simulation platform developed as a Computer Science capstone project at Al Akhawayn University.

The platform provides an interactive environment where users can practice trading, manage virtual portfolios, explore financial risk, and develop investment knowledge without risking real money.

Each registered user receives $100,000 in virtual capital.

## Key Features

### Trading Engine
- Simulated stock trading
- Market and limit orders
- Sell stop-loss orders
- Virtual cash and portfolio management
- Transaction history and cash ledger
- Duplicate order prevention
- Market-data integration through Finnhub

### Portfolio and Risk Analytics
- Portfolio valuation and asset allocation
- Realized and unrealized profit and loss
- Historical portfolio snapshots
- Drawdown analysis
- Sharpe ratio calculation
- Stale-price detection

### Options Research Lab
- Black-Scholes-Merton pricing
- European call and put options
- Delta and Gamma calculations
- Configurable financial parameters

The Options Lab is a research calculator, not an executable options trading system.

### Gamification and Learning
- Experience points (XP)
- Achievement badges
- Trading challenges
- Level progression
- Opt-in practice leaderboard
- Instructor controls
- Competition workspaces
- Historical market replay

### Market Discovery
- Searchable financial instruments
- Finnhub market-data integration
- TradingView candlestick charts
- Market quote caching
- Authenticated WebSocket updates

### Security and Reliability
- Argon2id password hashing
- Random, expiring bearer sessions
- SHA-256 session-token hashing
- Account isolation and ownership verification
- Transactional order execution
- Database concurrency controls
- Idempotent order processing
- Server-controlled execution prices

## Application Showcase

GFMS provides an integrated trading environment combining financial market simulation, portfolio management, quantitative analytics, and gamified financial education.

### 1. Portfolio Dashboard

An overview of virtual capital, buying power, realized and unrealized profit and loss, portfolio performance, and recent trading activity.

![Portfolio Dashboard](screenshots/dashboard.png)

### 2. Market Research & Paper Trading

An interactive trading interface featuring TradingView charts, asset search, market data, and simulated buy and sell orders.

![Trading Interface](screenshots/trading.png)

### 3. Portfolio Management

Monitor portfolio holdings, open positions, asset valuations, and investment performance.

![Portfolio Management](screenshots/portfolio.png)

### 4. Risk & Financial Analytics

Explore portfolio performance and risk metrics to support informed trading decisions.

![Risk and Analytics](screenshots/analytics.png)

### 5. Options Pricing Lab

Explore theoretical options pricing using quantitative financial models.

![Options Lab](screenshots/options.png)

### 6. Historical Market Replay

Practice trading strategies in a simulated environment using historical market data.

![Historical Market Replay](screenshots/replay.png)

### 7. Gamification & Challenges

An interactive learning experience designed to encourage financial education through challenges and achievements.

![Challenges](screenshots/challenges.png)

### 8. Leaderboard

A competitive environment where participants can compare their performance and rankings.

![Leaderboard](screenshots/leaderboard.png)

### 9. Automated Trading Bot

A rule-based trading system that allows users to explore automated trading strategies using virtual capital.

![Trading Bot](screenshots/trading-bot.png)

> All trading activities and portfolio balances shown are part of a simulation. No real funds are involved.

## Technology Stack

| Category | Technologies |
|---|---|
| Backend | Python, FastAPI |
| Frontend | HTML, CSS, JavaScript |
| Database | PostgreSQL, SQLite |
| ORM | SQLAlchemy |
| Database migrations | Alembic |
| Caching | Redis, in-memory cache |
| Market data | Finnhub API |
| Visualization | TradingView |
| Communication | REST API, WebSockets |
| Security | Argon2id, SHA-256 |
| Testing | Pytest |
| Code quality | Ruff |
| Containerization | Docker, Docker Compose |

## System Architecture

The application follows a modular API-first architecture.

- Presentation layer: interactive trading dashboard
- API layer: FastAPI endpoints and authentication
- Business layer: trading, portfolio and financial analytics
- Data layer: SQLAlchemy, PostgreSQL and SQLite
- Integration layer: Finnhub, TradingView and Redis

The frontend is served directly by FastAPI and does not require a separate Node.js server.

## Project Structure

```text
gfms/
    static/          # Frontend application
    main.py          # API endpoints
    models.py        # Database models
    database.py      # Database connections
    trading.py       # Trading engine
    market.py        # Market-data providers
    portfolio.py     # Portfolio valuation
    security.py      # Authentication security
    config.py        # Application configuration
migrations/          # Database migrations
scripts/             # Administration utilities
tests/               # Automated tests
examples/            # Usage examples
Dockerfile
compose.yaml
pyproject.toml
requirements.lock
.env.example
README.md
```

## Getting Started

### Prerequisites

- Python 3.12 or newer
- Git
- PostgreSQL (optional for demo mode)
- Redis (optional)
- Docker (optional)

### 1. Create a virtual environment

```powershell
python -m venv .venv
```

### 2. Install dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 3. Configure environment variables

```powershell
Copy-Item .env.example .env
```

If `.env` already exists, preserve your existing configuration.

The default configuration uses SQLite and synthetic demo prices. No external API key is required.

### 4. Apply database migrations

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### 5. Start the application

```powershell
.\.venv\Scripts\python.exe -m uvicorn gfms.main:create_app --factory --reload
```

### 6. Access the application

- Trading dashboard: http://127.0.0.1:8000/
- Swagger API documentation: http://127.0.0.1:8000/docs

## PostgreSQL Configuration

PostgreSQL is the intended deployment database, while SQLite is supported for local demonstrations and testing.

To start a local PostgreSQL container:

```powershell
docker compose up -d db
```

Configure the database URL in `.env` using the local development settings from `.env.example`, then apply the database migrations again.

Never publish actual database credentials or the `.env` file.

## Market Data Configuration

GFMS supports two market-data modes:

- Demo mode: synthetic prices for offline development and testing.
- Finnhub mode: external reference quotes, subject to API availability and data entitlements.

To enable Finnhub, configure `.env`:

```dotenv
MARKET_PROVIDER=finnhub
FINNHUB_API_KEY=your-key
```

External quotes are subject to freshness checks. Delayed or unavailable prices may prevent simulated order execution.

TradingView chart data is independent of the execution-price provider.

## Optional Redis Cache

```powershell
docker compose up -d redis
```

Configure the Redis connection in `.env`:

```dotenv
REDIS_URL=redis://127.0.0.1:6379/0
```

The application supports an in-memory fallback when Redis is unavailable.

## API Documentation

Interactive API documentation is available through Swagger UI.

Selected endpoints:

| Method | Endpoint | Description |
|---|---|---|
| POST | /api/auth/register | Create an account |
| POST | /api/auth/login | Authenticate a user |
| GET | /api/assets | List available assets |
| GET | /api/quotes/AAPL | Retrieve a reference quote |
| POST | /api/orders | Submit a simulated order |
| GET | /api/portfolio | Retrieve portfolio details |
| GET | /api/trades | Retrieve trade history |
| GET | /api/account/ledger | Retrieve cash ledger |
| GET | /api/health | Application health status |

## Testing and Validation

Run automated tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Run code-quality and database schema checks:

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m alembic check
```

Run PostgreSQL-specific tests:

```powershell
.\.venv\Scripts\python.exe -m scripts.test_postgres
```

The recorded architecture validation reported 61 passing tests against isolated PostgreSQL schemas.

Test coverage includes:

- Trading execution
- Account isolation
- Authentication and session management
- Concurrent transactions
- Duplicate order prevention
- Transaction rollback
- Financial calculation accuracy
- Database migrations
- Historical replay isolation
- Conditional orders
- Redis fallback
- Authenticated WebSockets

## Financial Modeling and Simulation

GFMS uses fixed-scale monetary arithmetic to ensure consistent financial calculations across supported databases.

Portfolio analytics are based on saved account valuations rather than fabricated historical returns.

The Sharpe ratio requires 31 consecutive calendar-day observations and uses 30 daily returns, sample standard deviation, a zero risk-free rate and annualization based on 365 days.

The options research calculator implements the Black-Scholes-Merton model under standard simplifying assumptions.

## Limitations and Future Work

- Production deployment and HTTPS configuration
- Live market-data provider verification
- Authentication rate limiting
- Account verification and password recovery
- Exchange-hours enforcement
- Executable options trading
- Portfolio-level options exposure
- Further validation of financial models
- Full container and live Redis verification

## Academic Context

- Institution: Al Akhawayn University
- Program: Computer Science
- Project type: Capstone Project
- Year: 2026
- Domain: FinTech, Financial Simulation and Software Engineering

## Disclaimer

GFMS is an academic and educational simulation platform.

All transactions are simulated using virtual capital. The platform does not execute real financial transactions and is not intended to provide investment advice.
