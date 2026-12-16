# Database schema snapshot recorded at migration `0000012`

This document records the PostgreSQL schema as it stood immediately after
applying migrations `0000001` through `0000012`. It is a versioned snapshot,
not a description of future revisions; a later schema change should add a new
snapshot or explicitly update this one to the new revision.

UUID primary keys default to `gen_random_uuid()` unless noted otherwise.
Timestamp columns are `TIMESTAMPTZ`; absolute-time ranges are `TSTZRANGE`.
Weekly workstation availability uses `TSRANGE` to store timezone-neutral
weekday and clock values.

## Database types and extensions

- `appointment_status`: `pending`, `cancelled`, `successful`.
- `workstation_exception_status`: `open`, `closed`.
- `btree_gist`: supports GiST exclusion constraints that combine UUID equality
  with range overlap.

## Tables

### `users`

- `id UUID NOT NULL PRIMARY KEY`
- `name TEXT NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`

### `businesses`

- `id UUID NOT NULL PRIMARY KEY`
- `name TEXT NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`

### `business_owners`

- `business_id UUID NOT NULL` — FK to `businesses.id`, `ON DELETE CASCADE`.
- `owner_id UUID NOT NULL` — FK to `users.id`, `ON DELETE CASCADE`.
- `begin_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- Primary key: `(business_id, owner_id)`.

### `business_members`

- `user_id UUID NOT NULL` — FK to `users.id`, `ON DELETE CASCADE`.
- `business_id UUID NOT NULL` — FK to `businesses.id`, `ON DELETE CASCADE`.
- `begin_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- Primary key: `(user_id, business_id)`.

### `units`

- `id UUID NOT NULL PRIMARY KEY`
- `name TEXT NOT NULL`
- `country_code VARCHAR(2) NOT NULL` — ISO 3166-1 alpha-2 country code,
  validated against the application's `Country` enum.
- `timezone TEXT NOT NULL` — the application validates this as an IANA timezone
  identifier, such as `America/Sao_Paulo`; check constraint
  `valid_unit_timezone` rejects blank values.
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `business_id UUID NOT NULL` — FK to `businesses.id`, `ON DELETE CASCADE`.

Migration `0000010` fills any pre-existing null timezone with `UTC` before
enforcing `NOT NULL`. Migration `0000011` adds the required country code as
`VARCHAR(2)`, not a PostgreSQL enum, so adding countries does not require
changing the database type. Since the units table was empty, migration
`0000011` does not backfill a country code; existing rows must be assigned a
country before applying it. New units must provide both timezone and country
code; the application does not apply defaults.

### `unit_members`

- `user_id UUID NOT NULL` — FK to `users.id`, `ON DELETE CASCADE`.
- `unit_id UUID NOT NULL` — FK to `units.id`, `ON DELETE CASCADE`.
- `begin_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- Primary key: `(user_id, unit_id)`.

### `unit_owners`

- `user_id UUID NOT NULL`
- `unit_id UUID NOT NULL` — FK to `units.id`, `ON DELETE CASCADE`.
- `begin_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- Primary key: `(user_id, unit_id)`.
- Composite FK `(user_id, unit_id)` to `unit_members(user_id, unit_id)`,
  `ON DELETE CASCADE`.

### `workstations`

- `id UUID NOT NULL PRIMARY KEY`
- `name TEXT NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `unit_id UUID NOT NULL` — FK to `units.id`, `ON DELETE CASCADE`.

### `workers`

- `id UUID NOT NULL PRIMARY KEY`
- `user_id UUID NOT NULL` — FK to `users.id`, `ON DELETE CASCADE`.
- `workstation_id UUID NOT NULL` — FK to `workstations.id`,
  `ON DELETE CASCADE`.
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- Unique constraints: `(user_id, workstation_id)` and `(id, workstation_id)`.

### `authentications`

- `id UUID NOT NULL PRIMARY KEY`
- `user_id UUID NOT NULL UNIQUE` — FK to `users.id`.
- `email TEXT NOT NULL UNIQUE`
- `password_hash TEXT NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`

### `session`

- `id UUID NOT NULL PRIMARY KEY`
- `user_id UUID NOT NULL` — FK to `users.id`.
- `token_hash TEXT NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `expires_at TIMESTAMPTZ NOT NULL`

### `appointments`

- `id UUID NOT NULL PRIMARY KEY`
- `made_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `maker_id UUID NOT NULL` — FK to `users.id`.
- `workstation_id UUID NOT NULL` — FK to `workstations.id`,
  `ON DELETE CASCADE`.
- `worker_id UUID NULL` — added in migration `0000006`.
- `period TSTZRANGE NOT NULL`
- `status appointment_status NOT NULL DEFAULT 'pending'`
- Check `valid_period`: finite, non-empty, lower-inclusive, upper-exclusive.
- Composite FK `(worker_id, workstation_id)` to
  `workers(id, workstation_id)`, `ON DELETE SET NULL (worker_id)`.
- Partial exclusion constraint `no_overlapping_appointments` rejects
  overlapping periods per workstation except for cancelled appointments.

### `workstation_availabilities`

- `id UUID NOT NULL PRIMARY KEY`
- `workstation_id UUID NOT NULL` — FK to `workstations.id`,
  `ON DELETE CASCADE`.
- `period TSRANGE NOT NULL`
- Check `valid_workstation_availability_period`: finite, non-empty,
  lower-inclusive, upper-exclusive.
- Exclusion constraint `no_overlapping_workstation_availability` prevents
  overlapping periods per workstation.

### `workstation_exceptions`

- `id UUID NOT NULL PRIMARY KEY`
- `workstation_id UUID NOT NULL` — FK to `workstations.id`,
  `ON DELETE CASCADE`.
- `period TSTZRANGE NOT NULL`
- `status workstation_exception_status NOT NULL`
- Check `valid_workstation_exception_period`: finite, non-empty,
  lower-inclusive, upper-exclusive.
- Exclusion constraint `no_overlapping_workstation_exceptions` prevents
  overlapping periods per workstation.

### `holidays`

- `id UUID NOT NULL PRIMARY KEY`
- `unit_id UUID NOT NULL` — FK to `units.id`, `ON DELETE CASCADE`.
- `name TEXT NOT NULL`
- `period TSTZRANGE NOT NULL`
- Check `valid_holiday_name` rejects blank names.
- Check `valid_holiday_period`: finite, non-empty, lower-inclusive,
  upper-exclusive.
- Exclusion constraint `no_overlapping_unit_holidays` prevents overlapping
  periods per unit.

The database schema is defined by the scripts in
[`migrations/versions/`](../migrations/versions/).
