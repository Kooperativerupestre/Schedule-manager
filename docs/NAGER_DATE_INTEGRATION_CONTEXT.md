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
- `src/schedule_manager/core/countries.py`
- `src/schedule_manager/unit/holidays/external_source_api/client.py`
- `src/schedule_manager/unit/holidays/external_source_api/results.py`
- `src/schedule_manager/unit/holidays/external_source_api/schemas.py`
- `src/schedule_manager/unit/holidays/external_source_api/schema_translator.py`
- `tests/core/test_countries.py`
- `tests/unit/holidays/external_source_api/test_client.py`
- `src/schedule_manager/unit/service.py`
- `docs/DATABASE_SCHEMA.md`
- `docs/HOLIDAYS.md`

The `external_source_api/` package exists. Its initial transport DTO and JSON
parsers are implemented in `schemas.py` and `schema_translator.py`, with
focused parser tests. The Nager.Date country enum is implemented in
`src/schedule_manager/core/countries.py` and tested in
`tests/core/test_countries.py`. Units now require a country code from this
enum; it is stored as `VARCHAR(2)` rather than a PostgreSQL enum, so extending
the application enum does not require changing the database type. A holiday
already belongs to one unit through `unit_id`, so its country is obtained from
that unit. Keeping a second country column on holidays would duplicate the
same fact and allow it to disagree with the owning unit. The country is
therefore stored only on units and passed explicitly to the provider client.
The same rationale is recorded in migration `0000011`. The two integration
setup steps are complete:
`httpx` is a direct dependency, and `Settings` exposes the Nager.Date v4 base
URL and positive timeout from environment configuration.

`NagerDateClient` is implemented with an async HTTPX client and context-manager
cleanup. `get_health()` probes `/Countries/Available` and returns
`NagerDateHealthStatus`: successful responses map to `OK`, 5xx responses to
`EXTERNAL_SERVER_ERROR`, and request/network errors to `UNAVAILABLE`. Client
4xx responses raise `httpx.HTTPStatusError`. This is a health probe using an
existing API endpoint; Nager.Date does not document a dedicated health
endpoint. No connection/retry method is used.

`supports_country(Country)` calls `/Countries/{countryCode}`, translating via
the application enum. A 404 returns `False`; other non-success HTTP responses
are raised. The client does not yet request holiday lists, and there is no
application-level holiday DTO/translator or internal holiday service.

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

The current v4 contract was checked against the
[Nager.Date API documentation](https://date.nager.at/Api) and its
[Community v4 OpenAPI schema](https://nagerholidays.com/openapi/community-v4.json).
Recheck the contract if the provider changes it; do not use v3 endpoints or
response shapes.

The initial transport DTO mirrors all six documented response fields, keeping
the provider's country code as a string and preserving each field for
field-by-field review. This does not decide which metadata belongs in a later
application-level result contract.

## Gaps requiring user input

The local model cannot represent all documented v4 response data. In
particular, it has no `countryCode`, `nationalHoliday`, `subdivisionCodes`, or
`holidayTypes` fields. Also, the provider's `date` is not a UTC interval and
does not supply the local UUID or `unit_id` required by `HolidayResponse`.

Before changing the local table, persistence model, or existing holiday
response contract, show the user this mismatch and ask what should be
preserved. Do not silently drop provider fields or add fields/migrations on
their behalf.

Resolved decisions:

1. The initial public enum contains Brazil (`BR`), the United States (`US`),
   and Germany (`DE`). The application-owned `Country` enum is implemented in
   `core/countries.py`; each member maps to Nager.Date's ISO 3166-1 alpha-2
   country code.
2. External-source results will use a separate application DTO rather than
   `HolidayResponse`. The DTO is not a persisted holiday and does not require
   a local UUID or `unit_id`.
3. The integration will initially be an internal provider client/service,
   without a new public HTTP endpoint.
4. If an external holiday is persisted later, a provider calendar date should
   become an all-day interval for the unit: local midnight at the start of the
   date through local midnight on the following date, normalized to UTC.
5. The client health probe uses `/Countries/Available`. It returns `OK` for
   2xx, `EXTERNAL_SERVER_ERROR` for 5xx, and `UNAVAILABLE` for request errors.
   It does not retry. Client 4xx errors are raised; for country lookup, 404
   specifically means unsupported country and returns `False`.

Choices still to clarify:

1. Which provider metadata fields should remain in the final application-level
   result contract and how they should be used. The transport DTO currently
   preserves all documented fields so they can be reviewed individually.
2. Whether subdivision filtering or filtering by holiday type is in scope.
3. Whether persistence and import/sync behavior will be added in a later phase,
   and, if so, which operation owns merging and conflict handling.

## Remaining work, from simplest to broader

1. **Choose the application DTO fields.** Decide whether the result retains all
   provider metadata (`country_code`, `national_holiday`, `subdivision_codes`,
   `holiday_types`) or a subset, and whether subdivision/type filters are
   required. The result should remain application-owned and distinct from the
   persisted `Holiday` and `HolidayResponse`.
2. **Add the application DTO and translator.** Convert the existing provider
   `NagerDateHolidayDTO` into the agreed application DTO without silently
   discarding fields. Keep provider JSON types behind
   `external_source_api/`.
3. **Implement holiday retrieval.** Add a client operation for
   `GET /Holidays/{countryCode}/{year}` using the `Country` enum, existing
   timeout/configuration, and the parser. Define how invalid years, HTTP
   errors, request failures, and malformed provider responses surface; today
   the client has no retry or fallback policy.
4. **Add the internal service and focused tests.** Provide the agreed
   application-facing operation without adding a public HTTP endpoint. Test
   request path/country mapping, result translation, and relevant provider
   error responses. Keep `get_health()` as the separately implemented probe.
5. **Update user-facing holiday documentation and validate.** Document the
   internal integration contract where appropriate; run the focused tests,
   Ruff, and Pyright. No scheduling integration is part of this work.

Persistence/import/sync is a separate, optional later phase, not required to
finish the initial read-only integration. If it is approved, first decide which
metadata must be stored, how a calendar date maps to the unit's IANA timezone
and UTC all-day interval (including DST), and how merge/conflict handling
works. Ask before changing the local holiday schema; use a new incremental
migration rather than editing an applied migration.
