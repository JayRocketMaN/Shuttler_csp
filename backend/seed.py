from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.models.bus_stop import BusStop
from app.models.route import Route, RouteStop
from app.models.trip import Trip

app = create_app()

STOPS_DATA = [
    {
        "name": "Omole Bus Stop",
        "address": "Omole Phase 1 Road, Ikeja, Lagos",
        "landmark": "Omole Junction",
        "latitude": 6.6318,
        "longitude": 3.3636,
        "stop_order": 1,
        "distance_from_start_km": Decimal("0.00"),
        "pickup_offset_minutes": 0,
    },
    {
        "name": "Ojodu Berger Bus Stop",
        "address": "Lagos-Ibadan Expressway, Berger, Lagos",
        "landmark": "Berger Pedestrian Bridge",
        "latitude": 6.6424,
        "longitude": 3.3765,
        "stop_order": 2,
        "distance_from_start_km": Decimal("4.50"),
        "pickup_offset_minutes": 10,
    },
    {
        "name": "Toll Gate (7Up)",
        "address": "Lagos-Ibadan Expressway, Ketu/Alausa Axis, Lagos",
        "landmark": "7Up Bottling Plant",
        "latitude": 6.6122,
        "longitude": 3.3854,
        "stop_order": 3,
        "distance_from_start_km": Decimal("8.00"),
        "pickup_offset_minutes": 20,
    },
    {
        "name": "Gerrard Bus stop",
        "address": "Gerrard Road, Ikoyi, Lagos",
        "landmark": "Gerrard Junction",
        "latitude": 6.4531,
        "longitude": 3.4246,
        "stop_order": 4,
        "distance_from_start_km": Decimal("18.50"),
        "pickup_offset_minutes": 45,
    },
]

ROUTE_DATA = {
    "name": "OGB99 - Ogba to Ikoyi",
    "origin": "Omole Bus Stop",
    "destination": "Gerrard Bus stop",
    "description": "Morning and evening shuttle corridor with cumulative distance pricing",
}


def seed():
    with app.app_context():
        # 1. Seed physical BusStops idempotently
        stops_by_name = {}
        for item in STOPS_DATA:
            stop = BusStop.query.filter_by(name=item["name"]).first()
            if not stop:
                stop_kwargs = {
                    "name": item["name"],
                    "address": item["address"],
                    "latitude": item["latitude"],
                    "longitude": item["longitude"],
                    "is_active": True,
                }
                if hasattr(BusStop, "landmark"):
                    stop_kwargs["landmark"] = item.get("landmark")
                stop = BusStop(**stop_kwargs)
                db.session.add(stop)
                db.session.flush()
            stops_by_name[item["name"]] = stop

        # 2. Seed Route idempotently
        route = Route.query.filter_by(name=ROUTE_DATA["name"]).first()
        if not route:
            route_kwargs = {
                "name": ROUTE_DATA["name"],
                "description": ROUTE_DATA["description"],
                "is_active": True,
            }
            if hasattr(Route, "origin"):
                route_kwargs["origin"] = ROUTE_DATA["origin"]
            if hasattr(Route, "destination"):
                route_kwargs["destination"] = ROUTE_DATA["destination"]
            route = Route(**route_kwargs)
            db.session.add(route)
            db.session.flush()

        # 3. Seed RouteStop links idempotently
        for item in STOPS_DATA:
            bus_stop = stops_by_name[item["name"]]
            route_stop = RouteStop.query.filter_by(
                route_id=route.id,
                bus_stop_id=bus_stop.id,
            ).first()
            if not route_stop:
                rs_kwargs = {
                    "route_id": route.id,
                    "bus_stop_id": bus_stop.id,
                    "stop_order": item["stop_order"],
                }
                if hasattr(RouteStop, "distance_from_start_km"):
                    rs_kwargs["distance_from_start_km"] = item["distance_from_start_km"]
                if hasattr(RouteStop, "pickup_offset_minutes"):
                    rs_kwargs["pickup_offset_minutes"] = item["pickup_offset_minutes"]
                db.session.add(RouteStop(**rs_kwargs))

        # 4. Seed a sample scheduled Trip idempotently (if none exists yet for this route)
        departure = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3)
        existing_trip = Trip.query.filter_by(
            route_id=route.id,
            vehicle_number="LAG-402-XY",
            status="SCHEDULED",
        ).first()
        if not existing_trip:
            trip_kwargs = {
                "route_id": route.id,
                "vehicle_number": "LAG-402-XY",
                "driver_name": "Emeka Okafor",
                "departure_time": departure,
                "status": "SCHEDULED",
                "capacity": 14,
                "booked_count": 0,
            }
            if hasattr(Trip, "price"):
                trip_kwargs["price"] = Decimal("2000.00")
            db.session.add(Trip(**trip_kwargs))

        db.session.commit()
        print(f"Seed complete. Route ID={route.id} ('{route.name}') ready.")


if __name__ == "__main__":
    seed()