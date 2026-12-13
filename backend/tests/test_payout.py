def line(description, amount, kind, **sizes):
    return {
        "description": description,
        "amount": amount,
        "kind": kind,
        "quantity": 1,
        "nights": 0,
        "hours": 0,
        **sizes,
    }


BAGGAGE = [
    line("Laptop", 1400, "electronics"),
    line("Two shirts", 700, "item", quantity=2),
    line("Cash", 150, "cash"),
]


def payout(client, policy_id, benefit, lines, paid_by_others=0):
    body = {"benefit": benefit, "lines": lines, "paid_by_others": paid_by_others}
    return client.post(f"/api/policies/{policy_id}/payout", json=body)


def test_a_trip_delay_applies_the_hotel_and_meal_limits_and_what_others_paid(client):
    lines = [
        line("Hotel", 400, "hotel", nights=1),
        line("Meals", 100, "meals_without_receipts", hours=30),
        line("Taxi", 40, "expense"),
    ]
    response = payout(client, "POL-2001", "trip_delay", lines, paid_by_others=60)
    assert response.status_code == 200
    result = response.json()
    assert [s["amount"] for s in result["calculation"]] == [350, 70, 40, -60]
    assert result["payout"] == 400
    assert result["needs_sign_off"] is False


def test_baggage_takes_the_deductible_and_the_per_item_limits(client):
    result = payout(client, "POL-2001", "baggage", BAGGAGE).json()
    assert [s["amount"] for s in result["calculation"]] == [300, 600, 100, -50]
    assert result["payout"] == 950
    assert result["needs_sign_off"] is False


def test_electronics_plus_raises_the_limit_and_a_payout_over_1000_needs_sign_off(
    client,
):
    result = payout(client, "POL-2009", "baggage", BAGGAGE).json()
    steps = [s["step"] for s in result["calculation"]]
    assert steps[0] == "Laptop, limited to $1,200.00"
    assert steps[-1] == "Less the amount over the maximum of $1,500"
    assert result["payout"] == 1500
    assert result["needs_sign_off"] is True


def test_trip_cancellation_is_capped_at_the_trip_cost(client):
    lines = [line("Prepaid tour", 5000, "expense")]
    result = payout(client, "POL-2010", "trip_cancellation", lines).json()
    assert result["payout"] == 1900


def test_nothing_is_paid_when_others_paid_it_all(client):
    lines = [line("Taxi", 40, "expense")]
    result = payout(client, "POL-2001", "trip_delay", lines, paid_by_others=60).json()
    assert result["payout"] == 0
    assert result["calculation"][-1]["step"] == "Nothing is left to pay"


def test_an_unknown_policy_is_not_found(client):
    assert payout(client, "POL-9999", "baggage", BAGGAGE).status_code == 404
