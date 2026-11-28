REGION_US = "US"
REGION_EU = "EU"

_MARKET_TO_REGION = {
    "US": REGION_US,
    "USA": REGION_US,
    "EU": REGION_EU,
    "EUROPE": REGION_EU,
    "UK": REGION_EU,
    "GB": REGION_EU,
    "DE": REGION_EU,
    "FR": REGION_EU,
    "IT": REGION_EU,
    "ES": REGION_EU,
    "PT": REGION_EU,
    "NL": REGION_EU,
    **{
        code: REGION_EU
        for code in (
            "BE", "LU", "AT", "CH", "IE", "DK", "SE", "NO", "FI", "IS", "PL", "CZ", "SK", "HU", "SI", "HR",
            "RO", "BG", "GR", "CY", "MT", "EE", "LV", "LT",
        )
    },
    "GLOBAL": None,
    "INTL": None,
    "INTERNATIONAL": None,
}


def region_for_market(market: str) -> str | None:
    key = market.strip().upper()
    return _MARKET_TO_REGION[key] if key in _MARKET_TO_REGION else key
