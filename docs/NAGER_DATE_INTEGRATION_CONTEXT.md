# Nager.Date v4 integration context

This document is a handoff for implementing the Nager.Date integration. It
records the current project contracts, the user's requirements, and unresolved
decisions. Do not treat unresolved items as permission to change the database
model or API contract.

## User requirements

- Integrate with **Nager.Date API v4**, not v3.
- Put the integration under
  `src/schedule_manager/unit/holidays/external_source_api/`.
- Hide Nager.Date's interface behind our own country enum and translate those
  values to the provider's country codes.
- Return application-owned holiday models, not provider response objects.
- Do not integrate the external source with appointment scheduling or other
  scheduling behavior.
- If the provider returns data that the local holiday table/model cannot
  represent, ask the user before adapting the local model or schema.

The project's existing appointment rules already use **locally stored**
holidays. The new external-source integration must not change those rules.

## Existing holiday behavior and model

Holidays are implemented under `unit/holidays/` and are scoped to a unit:

- The SQLAlchemy `Holiday` model stores `id`, `unit_id`, `name`, and `period`.
- `period` is a finite, non-empty, half-open PostgreSQL `TSTZRANGE`, normalized
  to UTC. The GiST exclusion constraint `no_overlapping_unit_holidays`
  prevents overlapping holidays within the same unit.
- The database snapshot is documented at migration `0000010` in
  `docs/DATABASE_SCHEMA.md`. Do not edit an applied migration; any approved
  schema change must use a new incremental migration.
- The existing `HolidayInput` and `HolidayResponse` schemas represent a named
  time interval. `HolidayResponse` also requires a local UUID and `unit_id`.
- The existing CRUD router is `/units/{unit_id}/holidays`. Reads require
  authentication; writes require unit ownership.
- Holiday CRUD and appointment interactions are described in
  `docs/HOLIDAYS.md` and `docs/APPOINTMENTS.md`.

Relevant files:

- `src/schedule_manager/unit/holidays/model.py`
- `src/schedule_manager/unit/holidays/schemas.py`
- `src/schedule_manager/unit/holidays/schema_translator.py`
- `src/schedule_manager/unit/holidays/service.py`
- `src/schedule_manager/unit/holidays/router.py`
- `src/schedule_manager/main.py`
- `src/schedule_manager/core/timezones.py`
- `src/schedule_manager/unit/service.py`
- `docs/DATABASE_SCHEMA.md`
- `docs/HOLIDAYS.md`

There is currently **no** `external_source_api/` package or direct HTTP-client
dependency in `pyproject.toml`.

## Nager.Date v4 contract observed

The v4 documentation currently describes this endpoint:

```text
GET /api/v4/Holidays/{CountryCode}/{Year}
```

The documented response fields are:

- `date` — calendar date, with no time or timezone.
- `name` — common English name.
- `countryCode` — ISO 3166-1 alpha-2 code.
- `nationalHoliday` — boolean.
- `subdivisionCodes` — nullable list of subdivision codes.
- `holidayTypes` — list; documented values include `Public`, `Bank`, `School`,
  `Authorities`, `Optional`, and `Observance`.

Reference: [Nager.Date API documentation](https://date.nager.at/Api). Verify the
current v4 contract and supported countries before implementation; do not use
v3 endpoints or response shapes.

## Gaps requiring user input

The local model cannot represent all documented v4 response data. In
particular, it has no `countryCode`, `nationalHoliday`, `subdivisionCodes`, or
`holidayTypes` fields. Also, the provider's `date` is not a UTC interval and
does not supply the local UUID or `unit_id` required by `HolidayResponse`.

Before changing the local table, persistence model, or existing holiday
response contract, show the user this mismatch and ask what should be
preserved. Do not silently drop provider fields or add fields/migrations on
their behalf.

Other choices to clarify rather than assume:

1. Which countries should be present in our enum, and what public enum values
   should callers use? The provider uses ISO alpha-2 codes, but an internal
   enum-to-provider mapping is required.
2. Should an external-source result be a separate application DTO, or should
   it be adapted into the existing persisted `HolidayResponse`? The latter
   requires a unit, local identity, and interval that the provider does not
   return.
3. Should the integration be only an internal provider client/service, or
   should it expose a new endpoint in this application's API? The existing
   CRUD endpoint is database-backed; do not repurpose it without confirmation.
4. How should a provider calendar date map to a unit-local all-day interval?
   A likely mapping is local midnight at the start of the date through local
   midnight at the next date, then converted to UTC with `[)` bounds. This
   requires the unit's IANA timezone and careful DST handling; confirm the
   intended behavior before implementing it.
5. If subdivisions or holiday types are retained, clarify whether filtering or
   selection by those values is in scope.

## Suggested implementation sequence after clarification

1. Reconfirm the current v4 endpoint, JSON schema, country catalog, and error
   behavior from the provider's documentation.
2. Agree on the public country enum and its explicit alpha-2 translation.
3. Agree on the external result DTO and whether it is distinct from the
   persisted `Holiday`/`HolidayResponse`.
4. Resolve the provider-field mismatch with the user before any local schema
   change. If approved, add a new migration rather than editing revisions up
   to `0000010`.
5. Implement the provider adapter inside
   `unit/holidays/external_source_api/`, following existing project layering.
   Keep provider JSON types behind that boundary and surface failures
   explicitly.
6. If date-to-interval conversion is approved, use the unit's required IANA
   timezone; keep persisted instants in UTC and test DST boundaries.
7. Add focused tests for country-code mapping, v4 response parsing, provider
   errors, date/timezone conversion if in scope, and the agreed output shape.
   Do not add scheduling integration.
8. Update the holiday documentation and run the relevant tests, Ruff, and
   Pyright.
