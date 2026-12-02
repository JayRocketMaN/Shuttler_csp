from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.extensions import db
from app.models.bus_stop import BusStop
from app.models.route import Route, RouteStop
from app.models.trip import Trip


def _resolve_vehicle_and_driver(data, vehicle_id, driver_id):
    """
    Resolves vehicle_number and driver_name from payload first, or falls back to
    Vehicle / Driver models if those models exist in the app.
    """
    vehicle_number = (data.get('vehicle_number') or '').strip()
    driver_name = (data.get('driver_name') or '').strip()

    if not vehicle_number and vehicle_id is not None:
        try:
            from app.models.vehicle import Vehicle
            vehicle = Vehicle.query.get(vehicle_id)
            if vehicle:
                vehicle_number = (
                    getattr(vehicle, 'vehicle_number', None)
                    or getattr(vehicle, 'plate_number', None)
                    or getattr(vehicle, 'number', None)
                    or ''
                ).strip()
        except ImportError:
            pass

    if not driver_name and driver_id is not None:
        try:
            from app.models.driver import Driver
            driver = Driver.query.get(driver_id)
            if driver:
                driver_name = (
                    getattr(driver, 'full_name', None)
                    or getattr(driver, 'name', None)
                    or ''
                ).strip()
        except ImportError:
            pass

    return vehicle_number, driver_name


def create_new_trip(data):
    data = data or {}
    route_id = data.get('route_id')
    driver_id = data.get('driver_id')
    vehicle_id = data.get('vehicle_id')
    departure_time_str = data.get('departure_time')

    if not route_id or not departure_time_str:
        return None, 'missing required data'
    if driver_id is None and not (data.get('driver_name') or '').strip():
        return None, 'missing required data'
    if vehicle_id is None and not (data.get('vehicle_number') or '').strip():
        return None, 'missing required data'

    route = Route.query.get(route_id)
    if not route:
        return None, 'No route found'

    try:
        departure_time = datetime.fromisoformat(departure_time_str)
    except ValueError:
        return None, 'invalid date format'

    vehicle_number, driver_name = _resolve_vehicle_and_driver(data, vehicle_id, driver_id)
    if not vehicle_number:
        return None, 'vehicle_number is required'
    if not driver_name:
        return None, 'driver_name is required'

    # Optional fallback price on the trip (used only when a route has no stops)
    raw_price = data.get('price')
    trip_price = None
    if raw_price is not None and raw_price != '':
        try:
            trip_price = Decimal(str(raw_price))
            if trip_price < 0:
                return None, 'invalid price value'
        except (InvalidOperation, ValueError, TypeError):
            return None, 'invalid price format'

    # Optional capacity (defaults to 14 if omitted)
    raw_capacity = data.get('capacity', 14)
    try:
        capacity = int(raw_capacity)
        if capacity < 1:
            return None, 'capacity must be at least 1'
    except (ValueError, TypeError):
        return None, 'invalid capacity value'

    # Checking if there is a trip for this vehicle or driver within 1 hour of the new time
    time_window_start = departure_time - timedelta(hours=1)
    time_window_end = departure_time + timedelta(hours=1)

    if hasattr(Trip, 'vehicle_id') and vehicle_id is not None:
        vehicle_conflict = Trip.query.filter(
            Trip.vehicle_id == vehicle_id,
            Trip.departure_time >= time_window_start,
            Trip.departure_time <= time_window_end,
        ).first()
        if vehicle_conflict:
            return None, 'this vehicle is already schedul for another trip around this time'

    if hasattr(Trip, 'driver_id') and driver_id is not None:
        driver_conflict = Trip.query.filter(
            Trip.driver_id == driver_id,
            Trip.departure_time >= time_window_start,
            Trip.departure_time <= time_window_end,
        ).first()
        if driver_conflict:
            return None, "this driver is already schedul for another trip around this time"

    trip_kwargs = {
        'route_id': route_id,
        'vehicle_number': vehicle_number,
        'driver_name': driver_name,
        'departure_time': departure_time,
        'status': 'SCHEDULED',
        'capacity': capacity,
        'booked_count': 0,
    }
    if hasattr(Trip, 'driver_id') and driver_id is not None:
        trip_kwargs['driver_id'] = driver_id
    if hasattr(Trip, 'vehicle_id') and vehicle_id is not None:
        trip_kwargs['vehicle_id'] = vehicle_id
    if hasattr(Trip, 'price') and trip_price is not None:
        trip_kwargs['price'] = trip_price

    new_trip = Trip(**trip_kwargs)

    try:
        db.session.add(new_trip)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print('DB Error: ', e)
        return None, 'database error while creating trip'

    return new_trip, None


def search_trips(pickup_name, dropoff_name):
    # Finding the ids of bus stops that match name
    pickup_stops = BusStop.query.filter(
        BusStop.name.ilike(f"%{pickup_name}%")
    ).all()

    dropoff_stops = BusStop.query.filter(
        BusStop.name.ilike(f"%{dropoff_name}%")
    ).all()

    if not pickup_stops or not dropoff_stops:
        return []  # No stops found for those names

    pickup_ids = [stop.id for stop in pickup_stops]
    dropoff_ids = [stop.id for stop in dropoff_stops]

    routes_with_pickup = RouteStop.query.filter(
        RouteStop.bus_stop_id.in_(pickup_ids)
    ).all()

    routes_with_dropoff = RouteStop.query.filter(
        RouteStop.bus_stop_id.in_(dropoff_ids)
    ).all()

    # Ensure matching routes have pickup before dropoff along stop_order
    matching_route_ids = []
    for p_rs in routes_with_pickup:
        for d_rs in routes_with_dropoff:
            if p_rs.route_id == d_rs.route_id and p_rs.stop_order < d_rs.stop_order:
                if p_rs.route_id not in matching_route_ids:
                    matching_route_ids.append(p_rs.route_id)

    if not matching_route_ids:
        return []  # No route connecting pickup and dropoff in travel order

    now = datetime.utcnow()  # Future trips on the routes which the user searched

    available_trips = Trip.query.filter(
        Trip.route_id.in_(matching_route_ids),
        Trip.departure_time >= now,
        Trip.status.ilike('scheduled'),
    ).order_by(Trip.departure_time.asc()).all()

    return [trip.to_dict() for trip in available_trips]


def get_all_trips():
    trips = Trip.query.order_by(
        Trip.departure_time.desc()
    ).all()

    return [trip.to_dict() for trip in trips]


def update_trip_details(trip_id, data):
    data = data or {}
    trip = Trip.query.get(trip_id)

    if not trip:
        return None, 'trip not found'

    if 'status' in data:
        new_status = data['status']

        if isinstance(new_status, dict):  # Extracting status string from dict
            new_status = new_status.get('status')

        allowed_statuses = ['SCHEDULED', 'CANCELLED', 'COMPLETED', 'IN_PROGRESS']

        if new_status not in allowed_statuses:
            return None, f"invalid status, let it be one of: {', '.join(allowed_statuses)}"

        trip.status = new_status

    if 'price' in data and hasattr(Trip, 'price'):
        raw_price = data.get('price')
        if raw_price is None or raw_price == '':
            trip.price = None
        else:
            try:
                parsed_price = Decimal(str(raw_price))
                if parsed_price < 0:
                    return None, 'invalid price value'
                trip.price = parsed_price
            except (InvalidOperation, ValueError, TypeError):
                return None, 'invalid price format'

    if 'capacity' in data and data.get('capacity') is not None:
        try:
            new_capacity = int(data.get('capacity'))
            if new_capacity < 1:
                return None, 'capacity must be at least 1'
            trip.capacity = new_capacity
        except (ValueError, TypeError):
            return None, 'invalid capacity value'

    if 'vehicle_number' in data and data.get('vehicle_number'):
        trip.vehicle_number = str(data.get('vehicle_number')).strip()

    if 'driver_name' in data and data.get('driver_name'):
        trip.driver_name = str(data.get('driver_name')).strip()

    has_driver_id = hasattr(Trip, 'driver_id')
    has_vehicle_id = hasattr(Trip, 'vehicle_id')

    current_driver_id = getattr(trip, 'driver_id', None) if has_driver_id else None
    current_vehicle_id = getattr(trip, 'vehicle_id', None) if has_vehicle_id else None

    new_driver_id = data.get('driver_id', current_driver_id) if has_driver_id else None
    new_vehicle_id = data.get('vehicle_id', current_vehicle_id) if has_vehicle_id else None
    new_time_str = data.get('departure_time')

    if new_time_str:  # Fixing time conflict in case there is one
        try:
            new_time = datetime.fromisoformat(new_time_str)
        except ValueError:
            return None, "invalid date format, please use YYYY-MM-DDTHH:MM:SS"
    else:
        new_time = trip.departure_time

    # Checking conflict if driver, vehicle, or time is changing
    if new_driver_id != current_driver_id or new_vehicle_id != current_vehicle_id or new_time != trip.departure_time:
        time_window_start = new_time - timedelta(hours=1)
        time_window_end = new_time + timedelta(hours=1)

        if has_vehicle_id and new_vehicle_id is not None:
            vehicle_conflict = Trip.query.filter(
                Trip.vehicle_id == new_vehicle_id,
                Trip.id != trip.id,
                Trip.departure_time >= time_window_start,
                Trip.departure_time <= time_window_end,
            ).first()
            if vehicle_conflict:
                return None, "this vehicle has already been schedule for another trip around this time"

        if has_driver_id and new_driver_id is not None:
            driver_conflict = Trip.query.filter(
                Trip.driver_id == new_driver_id,
                Trip.id != trip.id,
                Trip.departure_time >= time_window_start,
                Trip.departure_time <= time_window_end,
            ).first()
            if driver_conflict:
                return None, "this driver has already been schedule for another trip around this time"

        if has_driver_id:
            trip.driver_id = new_driver_id
        if has_vehicle_id:
            trip.vehicle_id = new_vehicle_id
        trip.departure_time = new_time

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print('DB Error: ', e)
        return None, "DB error while updating trip"

    return trip, None


def delete_trip(trip_id):
    trip = Trip.query.get(trip_id)

    if not trip:
        return False, "trip not found"

    try:
        db.session.delete(trip)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return False, "DB error while deleting trip"

    return True, None