# Unit holidays

Holidays belong to one unit and have a name and a finite, non-empty
timezone-aware period stored as PostgreSQL `TSTZRANGE`. Periods use half-open
bounds (`[begin, end)`), are normalized to UTC, and may cross midnight or a
calendar-year boundary. There is no separate year field. PostgreSQL's GiST
exclusion constraint prevents overlapping holiday periods within the same unit;
different units may have holidays at the same time. Adjacent periods are
allowed.

Any authenticated user can read a unit's holidays, even without being a member
of that unit. Only unit owners can create, update, or delete them.

The API is available at `/units/{unit_id}/holidays`:

- `GET` lists a unit's holidays; `GET /{holiday_id}` retrieves one.
- `POST` creates a holiday; `PUT /{holiday_id}` updates it.
- `DELETE /{holiday_id}` removes it.

## Nager.Date integration policy

The Nager.Date adapter translates only country-wide national holidays.
Regional holidays are excluded because a unit has a country but no subdivision
field, so the system cannot determine whether a regional holiday applies to
that unit. This avoids applying a regional closure to every workstation in the
unit. The adapter does not yet expose a public fetch or import endpoint.

Unit holidays apply to appointment scheduling at every workstation in the
unit. An overlapping appointment is unavailable unless an open workstation
exception covers the holiday-overlapping portion; closed exceptions continue
to prohibit appointments. See [APPOINTMENTS](APPOINTMENTS.md) for scheduling
and concurrency behavior.
