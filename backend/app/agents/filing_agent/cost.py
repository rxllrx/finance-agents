"""Estimate what one filing agent run cost from its token counts."""

# US dollars per million tokens, copied on 5 December 2026 from
# https://platform.claude.com/docs/en/about-claude/pricing. Prices change, so
# check that page before relying on an estimate. cache_write is the price of a
# 5-minute cache entry, the only kind this agent writes.
MODEL_PRICES = {
    "claude-opus-5-5": {
        "input": 4.00,
        "cache_write": 5.00,
        "cache_read": 0.20,
        "output": 20.00,
    },
    "claude-sonnet-5-5": {
        "input": 2.00,
        "cache_write": 2.50,
        "cache_read": 0.10,
        "output": 10.00,
    },
    # Copied on 31 December 2026 from
    # https://api-docs.deepseek.com/quick_start/pricing. These are the peak
    # prices; outside peak hours DeepSeek charges half, so the estimate is an
    # upper bound. DeepSeek reports no cache writes and has no price for them.
    "deepseek-flash": {
        "input": 0.30,
        "cache_write": 0.30,
        "cache_read": 0.006,
        "output": 1.20,
    },
    "deepseek-v4-pro": {
        "input": 1.32,
        "cache_write": 1.32,
        "cache_read": 0.044,
        "output": 3.96,
    },
}
TOKENS_PER_PRICE_UNIT = 1_000_000


def estimate_run_cost(
    model_name: str,
    input_token_count: int,
    cache_read_token_count: int,
    cache_write_token_count: int,
    output_token_count: int,
) -> float | None:
    """Return the estimated cost in US dollars, or None for a model without a price.

    input_token_count is the total the provider reports, which already
    includes the tokens read from and written to the cache.
    """
    prices = MODEL_PRICES.get(model_name)
    if prices is None:
        return None
    uncached_input_token_count = (
        input_token_count - cache_read_token_count - cache_write_token_count
    )
    cost = (
        uncached_input_token_count * prices["input"]
        + cache_read_token_count * prices["cache_read"]
        + cache_write_token_count * prices["cache_write"]
        + output_token_count * prices["output"]
    ) / TOKENS_PER_PRICE_UNIT
    return round(cost, 6)
