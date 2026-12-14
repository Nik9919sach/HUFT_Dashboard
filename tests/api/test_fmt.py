"""Numbers in the insight sentences are written exactly as the page writes them (en-IN, Intl)."""
from api import fmt


def test_money_uses_indian_grouping_and_rounds_half_up():
    assert fmt.money(4311630.17) == "₹43,11,630"
    assert fmt.money(999.5) == "₹1,000"
    assert fmt.money(0) == "₹0"
    assert fmt.money(None) == "–"


def test_whole_and_pct():
    assert fmt.whole(1234567) == "12,34,567"
    assert fmt.whole(100) == "100"
    assert fmt.pct(19.914) == "19.9%"
    assert fmt.pct(0.05) == "0.1%"        # the double 0.05 is a hair above 0.05
    assert fmt.pct(10) == "10.0%"
    assert fmt.pct(1234.56) == "1,234.6%"
    assert fmt.pct(None) == "–"
