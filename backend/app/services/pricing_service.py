from decimal import Decimal, ROUND_HALF_UP
from flask import current_app


def _to_decimal(value, default="0.00"):
    if value is None:
        return Decimal(str(default))
    return Decimal(str(value))


def get_fare_rates():
    cfg = current_app.config
    return {
        "base_fare": _to_decimal(cfg.get("FARE_BASE_AMOUNT"), "500.00"),
        "rate_per_km": _to_decimal(cfg.get("FARE_PER_KM"), "150.00"),
        "min_fare": _to_decimal(cfg.get("FARE_MIN_AMOUNT"), "1000.00"),
    }


def calculate_stop_distance_km(pickup_stop_order, dropoff_stop_order, pickup_distance_km=None, dropoff_distance_km=None):
    """
    Returns distance in km between two stops along a route.
    Ensures pickup comes before drop-off when stop_order is provided.
    """
    if pickup_stop_order is not None and dropoff_stop_order is not None:
        if int(dropoff_stop_order) <= int(pickup_stop_order):
            raise ValueError("Drop-off stop must come after pickup stop along the route.")

    if pickup_distance_km is not None and dropoff_distance_km is not None:
        pickup_km = _to_decimal(pickup_distance_km)
        dropoff_km = _to_decimal(dropoff_distance_km)
        distance = dropoff_km - pickup_km
        if distance <= Decimal("0.00"):
            raise ValueError("Drop-off distance must be greater than pickup distance.")
        return distance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    raise ValueError("Both pickup and drop-off distance_from_start_km are required for distance pricing.")


def calculate_segment_fare(
    pickup_stop_order,
    dropoff_stop_order,
    pickup_distance_km=None,
    dropoff_distance_km=None,
    fare_override=None,
):
    """
    Calculates fare between pickup and drop-off stops and returns a breakdown dict
    with Decimal / rounded values ready for JSON serialization or DB persistence.
    """
    distance_km = calculate_stop_distance_km(
        pickup_stop_order=pickup_stop_order,
        dropoff_stop_order=dropoff_stop_order,
        pickup_distance_km=pickup_distance_km,
        dropoff_distance_km=dropoff_distance_km,
    )

    rates = get_fare_rates()

    if fare_override is not None:
        final_fare = _to_decimal(fare_override).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        raw_fare = final_fare
    else:
        raw_fare = rates["base_fare"] + (distance_km * rates["rate_per_km"])
        final_fare = max(rates["min_fare"], raw_fare).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return {
        "distance_km": float(distance_km),
        "base_fare": str(rates["base_fare"]),
        "rate_per_km": str(rates["rate_per_km"]),
        "min_fare": str(rates["min_fare"]),
        "fare_amount": str(final_fare),
        "fare_decimal": final_fare,
    }