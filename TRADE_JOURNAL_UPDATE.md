# Trade Journal — 11 November 2026

Installed in the active project at `C:\Users\User\Desktop\capstone`.

## Use

1. Sign in and open Markets.
2. Expand **Add a decision plan** in the order ticket. Enter a reason, expectation,
   risk/loss tolerance and time horizon. All fields are optional as a group.
3. Submit the simulated order. The plan is saved atomically with that order and
   cannot be rewritten on retry. Old orders are not backdated into the journal.
4. Open **Trade Journal**. A filled sell can be reviewed immediately; a buy can be
   reviewed when the entire asset position is closed and a subsequent sale exists.
5. Compare the result with the expectation and record a lesson. The first completed
   review awards the **Reflective trader** badge and 100 XP, once per personal account.

Plans and reviews are private to their owner. Reviews and their outcome snapshots
are immutable. Text-length checks confirm completion, not the quality of learning.
Written risk tolerance does not create an automatic stop-loss order.

The outcome shows this order's fill and the review sale's realized P&L using the
account's average cost basis. It is not a matched-lot return for the original plan;
other purchases and partial sales can affect it. Reopening a position before review
requires closing that position again. Competitions and replay do not support plans.

## Implementation

- `gfms/journal.py`: authenticated journal listing, ownership checks, review locking.
- `gfms/models.py`: `TradeJournal`; migration `e684bc02d714` adds one table.
- `gfms/schemas.py`, `gfms/trading.py`: optional validated plan, atomic order save,
  idempotency conflict protection.
- `gfms/gamification.py`: one-time review badge integrated with existing XP.
- `gfms/static/journal.js`, `journal.css`, `index.html`, `app.js`: journal page,
  pre-trade form, logout clearing, retry protection and responsive styles.
- `tests/test_journal.py`: lifecycle, privacy, validation, immutable reviews,
  retry behaviour, eligibility and one-time reward checks.

## Verification

- Full suite: 76 passed; one existing test exposed changed badge ordering.
- Preserved the existing badge order; all 13 affected extension, learning and
  journal tests then passed. No other full-suite failures occurred.
- JavaScript syntax and existing frontend regression checks passed.
- Browser: isolated synthetic-price account completed plan → buy → sell → review
  → 100 XP; logout removed private journal content. User portfolio not used.
- Production PostgreSQL migrated to `e684bc02d714`; existing account challenges
  readable; `/api/health` returned `ok` with background jobs reporting no error.
- Redis was offline at verification; the existing memory-cache fallback was active.

A PostgreSQL backup was saved before migration at
`C:\Users\User\Desktop\capstone\.backups\gfms-20261111-170208-986290.dump`.
Original changed source files were preserved in the Desktop project's `.tmp`
directory under `journal-before-*`.
