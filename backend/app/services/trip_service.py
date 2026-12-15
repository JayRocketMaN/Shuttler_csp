from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.extensions import db
from app.models.booking import BOOKING_STATUS_CANCELLED, Booking
from app.models.bus_stop import BusStop
from app.models.route import Route, RouteStop
from app.models.trip import Trip
from app.models.vehicle import Vehicle
from app.models.vehicle_seat import BookingSeat, Seat


def _resolve_vehicle_and_driver(data, vehicle_id, driver_id):
    """
    Resolves vehicle_number and driver_name from payload first, or falls back to
    Vehicle / Driver models if those models exist in the app.
    Returns (vehicle_number, driver_name, vehicle_obj).
    """
    vehicle_number = (data.get('vehicle_number') or '').strip()
    driver_name = (data.get('driver_name') or '').strip()
    vehicle = None

    if vehicle_id is not None:
        try:
            from app.models.vehicle import Vehicle
            vehicle = Vehicle.query.get(vehicle_id)
            if vehicle and not vehicle_number:
                vehicle_number = (
                    getattr(vehicle, 'vehicle_number', None)
                    or getattr(vehicle, 'plate_number', None)
                    or getattr(vehicle, 'number', None)
                    or ''
                ).strip()
        except ImportError:
            vehicle = None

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

    return vehicle_number, driver_name, vehicle


def _find_vehicle_for_trip(trip):
    """
    Resolves a Vehicle instance from the trip's assigned driver or vehicle_number.
    """
    driver = getattr(trip, 'driver', None)
    if driver is None and getattr(trip, 'driver_id', None) is not None:
        try:
            from app.models.driver import Driver
            driver = Driver.query.get(trip.driver_id)
        except ImportError:
            driver = None

    if driver is not None:
        driver_vehicle = getattr(driver, 'vehicle', None)
        if driver_vehicle is not None:
            return driver_vehicle
        driver_vehicle_id = getattr(driver, 'vehicle_id', None)
        if driver_vehicle_id is not None:
            vehicle = Vehicle.query.get(driver_vehicle_id)
            if vehicle is not None:
                return vehicle

    plate = (getattr(trip, 'vehicle_number', None) or '').strip()
    if plate:
        for attr in ('vehicle_number', 'plate_number', 'number'):
            if hasattr(Vehicle, attr):
                vehicle = Vehicle.query.filter(getattr(Vehicle, attr).ilike(plate)).first()
                if vehicle is not None:
                    return vehicle

    return None


def _vehicle_total_capacity(vehicle):
    """Returns the vehicle's registered capacity (or active seat count if seats exist)."""
    if vehicle is None:
        return None
    seats = getattr(vehicle, 'seats', None)
    if seats:
        active_seats = [s for s in seats if getattr(s, 'is_active', True)]
        if active_seats:
            return len(active_seats)
    return getattr(vehicle, 'capacity', None)


def _count_active_booked_seats(trip_id):
    """Counts seats currently held by non-cancelled bookings on a trip."""
    count = (
        db.session.query(db.func.count(BookingSeat.id))
        .join(Booking, Booking.id == BookingSeat.booking_id)
        .filter(
            BookingSeat.trip_id == trip_id,
            Booking.status != BOOKING_STATUS_CANCELLED,
        )
        .scalar()
    )
    return int(count or 0)


def enrich_trip_availability(trip):
    """
    Builds a trip dict separating total vehicle/trip capacity from live available_seats.
    """
    data = trip.to_dict() if hasattr(trip, 'to_dict') else {
        'id': trip.id,
        'route_id': trip.route_id,
        'vehicle_number': trip.vehicle_number,
        'driver_name': trip.driver_name,
        'driver_id': getattr(trip, 'driver_id', None),
        'departure_time': trip.departure_time.isoformat() if trip.departure_time else None,
        'status': trip.status,
    }

    total_capacity = int(trip.capacity or 0)
    active_seat_bookings = _count_active_booked_seats(trip.id)
    booked_seats = max(active_seat_bookings, int(getattr(trip, 'booked_count', 0) or 0))
    available_seats = max(total_capacity - booked_seats, 0)

    vehicle = _find_vehicle_for_trip(trip)
    if vehicle is not None:
        plate_number = (
            getattr(vehicle, 'plate_number', None)
            or getattr(vehicle, 'vehicle_number', None)
            or getattr(vehicle, 'number', None)
            or getattr(trip, 'vehicle_number', None)
        )
        data['vehicle_id'] = vehicle.id
        data['vehicle'] = {
            'id': vehicle.id,
            'plate_number': plate_number,
            'capacity': getattr(vehicle, 'capacity', total_capacity),
            'rows': getattr(vehicle, 'rows', 1),
            'columns': getattr(vehicle, 'columns', 1),
        }

    data['total_capacity'] = total_capacity
    data['booked_seats'] = booked_seats
    data['available_seats'] = available_seats
    return data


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

    vehicle_number, driver_name, vehicle = _resolve_vehicle_and_driver(data, vehicle_id, driver_id)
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

    # Use the vehicle's registered capacity by default; if provided explicitly, cap at vehicle capacity
    vehicle_cap = _vehicle_total_capacity(vehicle)
    if 'capacity' in data and data.get('capacity') is not None and data.get('capacity') != '':
        try:
            capacity = int(data.get('capacity'))
            if capacity < 1:
                return None, 'capacity must be at least 1'
        except (ValueError, TypeError):
            return None, 'invalid capacity value'
        if vehicle_cap is not None and capacity > vehicle_cap:
            return None, f'capacity ({capacity}) cannot exceed vehicle capacity ({vehicle_cap})'
    else:
        capacity = vehicle_cap if vehicle_cap is not None else 14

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


def get_trip_seat_map(trip_id):
    """
    Returns vehicle layout metadata, total capacity, and live available_seats for a trip.
    """
    trip = Trip.query.get(trip_id)
    if not trip:
        return None, 'trip not found'

    vehicle = _find_vehicle_for_trip(trip)
    if vehicle is None:
        return None, 'vehicle not found for trip'

    taken_seat_ids = {
        row[0]
        for row in (
            db.session.query(BookingSeat.seat_id)
            .join(Booking, Booking.id == BookingSeat.booking_id)
            .filter(
                BookingSeat.trip_id == trip.id,
                Booking.status != BOOKING_STATUS_CANCELLED,
            )
            .all()
        )
    }

    seats = (
        Seat.query.filter_by(vehicle_id=vehicle.id)
        .order_by(Seat.row_number.asc(), Seat.column_number.asc(), Seat.id.asc())
        .all()
    )

    seat_items = []
    available_count = 0
    for seat in seats:
        is_booked = seat.id in taken_seat_ids
        is_available = bool(seat.is_active) and (not is_booked)
        if is_available:
            available_count += 1
        seat_data = seat.to_dict()
        seat_data['is_booked'] = is_booked
        seat_data['is_available'] = is_available
        seat_items.append(seat_data)

    total_capacity = int(trip.capacity or getattr(vehicle, 'capacity', len(seat_items)))
    plate_number = (
        getattr(vehicle, 'plate_number', None)
        or getattr(vehicle, 'vehicle_number', None)
        or getattr(vehicle, 'number', None)
        or getattr(trip, 'vehicle_number', None)
    )

    return {
        'trip_id': trip.id,
        'vehicle_id': vehicle.id,
        'vehicle': {
            'id': vehicle.id,
            'plate_number': plate_number,
            'capacity': getattr(vehicle, 'capacity', total_capacity),
            'rows': getattr(vehicle, 'rows', 1),
            'columns': getattr(vehicle, 'columns', 1),
        },
        'rows': getattr(vehicle, 'rows', 1),
        'columns': getattr(vehicle, 'columns', 1),
        'total_capacity': total_capacity,
        'booked_seats': len(taken_seat_ids),
        'available_seats': available_count,
        'seats': seat_items,
    }, None


def search_trips(pickup_name, dropoff_name):
    pickup_stops = BusStop.query.filter(
        BusStop.name.ilike(f"%{pickup_name}%")
    ).all()

    dropoff_stops = BusStop.query.filter(
        BusStop.name.ilike(f"%{dropoff_name}%")
    ).all()

    if not pickup_stops or not dropoff_stops:
        return []

    pickup_ids = [stop.id for stop in pickup_stops]
    dropoff_ids = [stop.id for stop in dropoff_stops]

    routes_with_pickup = RouteStop.query.filter(
        RouteStop.bus_stop_id.in_(pickup_ids)
    ).all()

    routes_with_dropoff = RouteStop.query.filter(
        RouteStop.bus_stop_id.in_(dropoff_ids)
    ).all()

    matching_route_ids = []
    for p_rs in routes_with_pickup:
        for d_rs in routes_with_dropoff:
            if p_rs.route_id == d_rs.route_id and p_rs.stop_order < d_rs.stop_order:
                if p_rs.route_id not in matching_route_ids:
                    matching_route_ids.append(p_rs.route_id)

    if not matching_route_ids:
        return []

    now = datetime.utcnow()

    available_trips = Trip.query.filter(
        Trip.route_id.in_(matching_route_ids),
        Trip.departure_time >= now,
        Trip.status.ilike('scheduled'),
    ).order_by(Trip.departure_time.asc()).all()

    return [enrich_trip_availability(trip) for trip in available_trips]


def get_all_trips():
    trips = Trip.query.order_by(
        Trip.departure_time.desc()
    ).all()

    return [enrich_trip_availability(trip) for trip in trips]


def get_trip_by_id(trip_id):
    trip = Trip.query.get(trip_id)
    if not trip:
        return None, "trip not found"

    if hasattr(trip, "to_dict"):
        trip_data = trip.to_dict()
    else:
        trip_data = {
            "id": trip.id,
            "route_id": trip.route_id,
            "vehicle_id": getattr(trip, "vehicle_id", None),
            "vehicle_number": trip.vehicle_number,
            "driver_id": trip.driver_id,
            "driver_name": trip.driver_name,
            "departure_time": (
                trip.departure_time.isoformat()
                if getattr(trip, "departure_time", None)
                else None
            ),
            "price": str(trip.price),
            "status": trip.status,
        }

    return trip_data, None


def update_trip_details(trip_id, data):
    data = data or {}
    trip = Trip.query.get(trip_id)

    if not trip:
        return None, 'trip not found'

    if 'status' in data:
        new_status = data['status']

        if isinstance(new_status, dict):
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

    has_driver_id = hasattr(Trip, 'driver_id')
    has_vehicle_id = hasattr(Trip, 'vehicle_id')

    current_driver_id = getattr(trip, 'driver_id', None) if has_driver_id else None
    current_vehicle_id = getattr(trip, 'vehicle_id', None) if has_vehicle_id else None

    new_driver_id = data.get('driver_id', current_driver_id) if has_driver_id else None
    new_vehicle_id = data.get('vehicle_id', current_vehicle_id) if has_vehicle_id else None
    new_time_str = data.get('departure_time')

    if has_vehicle_id and new_vehicle_id != current_vehicle_id:
        active_seat_bookings = (
            db.session.query(BookingSeat.id)
            .join(Booking, Booking.id == BookingSeat.booking_id)
            .filter(
                BookingSeat.trip_id == trip.id,
                Booking.status != BOOKING_STATUS_CANCELLED,
            )
            .first()
        )
        if active_seat_bookings:
            return None, 'cannot change vehicle while active seat bookings exist for this trip'

    target_vehicle = None
    if has_vehicle_id and new_vehicle_id is not None:
        from app.models.vehicle import Vehicle
        target_vehicle = Vehicle.query.get(new_vehicle_id)

    vehicle_cap = _vehicle_total_capacity(target_vehicle)

    if 'capacity' in data and data.get('capacity') is not None:
        try:
            new_capacity = int(data.get('capacity'))
            if new_capacity < 1:
                return None, 'capacity must be at least 1'
        except (ValueError, TypeError):
            return None, 'invalid capacity value'
        if vehicle_cap is not None and new_capacity > vehicle_cap:
            return None, f'capacity ({new_capacity}) cannot exceed vehicle capacity ({vehicle_cap})'
        trip.capacity = new_capacity
    elif has_vehicle_id and new_vehicle_id != current_vehicle_id and vehicle_cap is not None:
        trip.capacity = vehicle_cap

    if 'vehicle_number' in data and data.get('vehicle_number'):
        trip.vehicle_number = str(data.get('vehicle_number')).strip()
    elif has_vehicle_id and new_vehicle_id != current_vehicle_id and target_vehicle is not None:
        resolved_plate = (
            getattr(target_vehicle, 'vehicle_number', None)
            or getattr(target_vehicle, 'plate_number', None)
            or getattr(target_vehicle, 'number', None)
            or ''
        ).strip()
        if resolved_plate:
            trip.vehicle_number = resolved_plate

    if 'driver_name' in data and data.get('driver_name'):
        trip.driver_name = str(data.get('driver_name')).strip()

    if new_time_str:
        try:
            new_time = datetime.fromisoformat(new_time_str)
        except ValueError:
            return None, "invalid date format, please use YYYY-MM-DDTHH:MM:SS"
    else:
        new_time = trip.departure_time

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