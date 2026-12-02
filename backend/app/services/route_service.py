
from app.extensions import db
from app.models.route import Route, RouteStop
from app.models.bus_stop import BusStop
from decimal import Decimal, InvalidOperation


# ========== This service those the ff 2 things: 
    # - It creates the Route & then loops through the stop_ids which the admin provides and creates the RouteStop records

def create_new_route(data):

    name = data.get('name')
    description = data.get('description')
    stop_ids = data.get('stop_ids')  # list: [1, 2, 3, ....]

    if not name or not stop_ids:
        return None, "missing required fields (name, stop_ids)"

    if not isinstance(stop_ids, list) or len(stop_ids) < 2:
        return None, "a route must have at least 2 bus stops. e.g [1, 2, etc]"

    if Route.query.filter_by(     # checkx if name exist
        name = name
    ).first():
        
        return None, "a route with this name already exist"

    for stop_id in stop_ids:      # verifying if all stops actually exist

        if not BusStop.query.get(stop_id):

            return None, f"bus stop with ID {stop_id} does not exist"

    new_route = Route(
        name = name,
        description = description,
        is_active = True
    )

    try: 
        db.session.add(new_route)
        db.session.flush()         # getting the new route id before commiting

        for index, stop_id in enumerate(stop_ids):   # looping through the stop_ids to link them to the route in order

            route_stop = RouteStop(
                route_id = new_route.id,
                bus_stop_id = stop_id,
                stop_order = index + 1 # order: 1, 2, 3, ......, with 1 being the bus_start location and last number being the final bus_stop location
            )

            db.session.add(route_stop)

        db.session.commit()

    except Exception as e:

        db.session.rollback()
        print("============= DB ERROR ===========")
        print(e) 
        print("================================")

        return None, "database error while creating route"

    return new_route, None


def update_route(route_id, data):
    data = data or {}

    route = Route.query.get(route_id)
    if not route:
        return None, f"route with ID {route_id} does not exist"

    if 'name' in data:
        raw_name = data.get('name')
        name = raw_name.strip() if isinstance(raw_name, str) else raw_name
        if not name:
            return None, "route name cannot be empty"

        existing_route = Route.query.filter(
            Route.name == name,
            Route.id != route_id,
        ).first()
        if existing_route:
            return None, "a route with this name already exist"

        route.name = name

    if 'description' in data:
        raw_desc = data.get('description')
        route.description = raw_desc.strip() if isinstance(raw_desc, str) else raw_desc

    if 'origin' in data and hasattr(Route, 'origin'):
        raw_origin = data.get('origin')
        route.origin = raw_origin.strip() if isinstance(raw_origin, str) and raw_origin.strip() else None

    if 'destination' in data and hasattr(Route, 'destination'):
        raw_dest = data.get('destination')
        route.destination = raw_dest.strip() if isinstance(raw_dest, str) and raw_dest.strip() else None

    if 'is_active' in data and data.get('is_active') is not None:
        route.is_active = bool(data.get('is_active'))

    # Optional: replace/reorder route_stops if stop_ids is provided in update payload
    stop_ids = data.get('stop_ids')
    stops_config = data.get('stops_config') or {}

    if stop_ids is not None:
        if not isinstance(stop_ids, list) or len(stop_ids) < 2:
            return None, "a route must have at least 2 bus stops. e.g [1, 2, etc]"

        for stop_id in stop_ids:
            if not BusStop.query.get(stop_id):
                return None, f"bus stop with ID {stop_id} does not exist"

    try:
        if stop_ids is not None:
            RouteStop.query.filter_by(route_id=route.id).delete()
            db.session.flush()

            for index, stop_id in enumerate(stop_ids):
                cfg = stops_config.get(stop_id) or stops_config.get(str(stop_id)) or {}

                route_stop_kwargs = {
                    'route_id': route.id,
                    'bus_stop_id': stop_id,
                    'stop_order': index + 1,
                }

                if hasattr(RouteStop, 'distance_from_start_km'):
                    raw_km = cfg.get('distance_from_start_km', '0.00')
                    try:
                        route_stop_kwargs['distance_from_start_km'] = Decimal(str(raw_km))
                    except (InvalidOperation, ValueError, TypeError):
                        db.session.rollback()
                        return None, f"invalid distance_from_start_km for bus stop ID {stop_id}"

                if hasattr(RouteStop, 'pickup_offset_minutes') and cfg.get('pickup_offset_minutes') is not None:
                    route_stop_kwargs['pickup_offset_minutes'] = int(cfg['pickup_offset_minutes'])

                if hasattr(RouteStop, 'fare_override') and cfg.get('fare_override') is not None:
                    try:
                        route_stop_kwargs['fare_override'] = Decimal(str(cfg['fare_override']))
                    except (InvalidOperation, ValueError, TypeError):
                        db.session.rollback()
                        return None, f"invalid fare_override for bus stop ID {stop_id}"

                db.session.add(RouteStop(**route_stop_kwargs))

        db.session.commit()

    except Exception as e:
        db.session.rollback()
        print("============= DB ERROR ===========")
        print(e)
        print("================================")
        return None, "database error while updating route"

    return route, None


def update_route_stop(route_id, stop_id, data):
    data = data or {}

    route_stop = RouteStop.query.filter_by(
        route_id=route_id,
        bus_stop_id=stop_id,
    ).first()
    if not route_stop:
        return None, f"bus stop ID {stop_id} is not linked to route ID {route_id}"

    try:
        if 'stop_order' in data and data.get('stop_order') is not None:
            route_stop.stop_order = int(data.get('stop_order'))

        if hasattr(RouteStop, 'distance_from_start_km') and 'distance_from_start_km' in data:
            if data.get('distance_from_start_km') is not None:
                route_stop.distance_from_start_km = Decimal(str(data.get('distance_from_start_km')))

        if hasattr(RouteStop, 'pickup_offset_minutes') and 'pickup_offset_minutes' in data:
            raw_offset = data.get('pickup_offset_minutes')
            route_stop.pickup_offset_minutes = int(raw_offset) if raw_offset is not None else None

        if hasattr(RouteStop, 'fare_override') and 'fare_override' in data:
            raw_override = data.get('fare_override')
            route_stop.fare_override = Decimal(str(raw_override)) if raw_override is not None else None

        db.session.commit()

    except (InvalidOperation, ValueError, TypeError):
        db.session.rollback()
        return None, "invalid numeric value provided for route stop update"
    except Exception as e:
        db.session.rollback()
        print("============= DB ERROR ===========")
        print(e)
        print("================================")
        return None, "database error while updating route stop"

    return route_stop, None
