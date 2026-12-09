from schedule_manager.core.countries import Country


def test_country_values_match_nager_date_country_codes() -> None:
    assert Country.BRAZIL.value == "BR"
    assert Country.UNITED_STATES.value == "US"
    assert Country.GERMANY.value == "DE"
