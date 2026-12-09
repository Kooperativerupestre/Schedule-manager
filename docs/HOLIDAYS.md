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

## Nager.Date annual import policy

Use `POST /units/{unit_id}/holidays/import?year={year}` to import holidays for
the unit's country and the requested calendar year. The endpoint returns the
imported or already-existing exact matches. Provider request/response failures
return `502`; overlapping holidays return `409`.

- Only unit owners may import holidays, consistent with other holiday writes.
- The unit's country and timezone determine the Nager.Date query and conversion.
- Only national holidays are imported. Regional holidays are excluded because
  units do not record a subdivision, so their applicability cannot be
  determined safely.
- Each imported date becomes the unit-local interval from midnight at the
  start of that date to midnight at the start of the following date. Both
  boundaries are stored in UTC; a day may span 23 or 25 hours across a
  daylight-saving transition.
- An exact duplicate for the same unit, name, and interval is skipped, making
  repeated imports idempotent.
- Any other overlap, whether with a pre-existing holiday or another holiday in
  the same import, is a conflict. The entire import is aborted atomically:
  pre-existing holidays stay unchanged and none of the new holidays from that
  import are left behind. Adjacent intervals are allowed.

Unit holidays apply to appointment scheduling at every workstation in the
unit. An overlapping appointment is unavailable unless an open workstation
exception covers the holiday-overlapping portion; closed exceptions continue
to prohibit appointments. See [APPOINTMENTS](APPOINTMENTS.md) for scheduling
and concurrency behavior.
