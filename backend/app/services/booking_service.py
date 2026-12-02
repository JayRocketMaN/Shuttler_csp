from decimal import Decimal, InvalidOperation
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.booking import (
    BOOKING_STATUS_CANCELLED,
    BOOKING_STATUS_CONFIRMED,
    BOOKING_STATUS_PENDING,
    Booking,
)
from app.models.bus_stop import BusStop
from app.models.route_stop import RouteStop
from app.models.trip import Trip
from app.models.user import User
from app.services.payment_service import process_booking_refund
from app.services.pricing_service import calculate_segment_fare


DEFAULT_INSURANCE_FEE = Decimal('100.00')


class BookingError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def calculate_total_amount(unit_price, seat_count, insurance_fee=DEFAULT_INSURANCE_FEE):
    try:
        price = Decimal(str(unit_price))
        fee = Decimal(str(insurance_fee))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise BookingError('Trip price is invalid', 409) from exc

    if price < 0 or fee < 0:
        raise BookingError('Fare amount is invalid', 409)

    return ((price * Decimal(seat_count)) + fee).quantize(Decimal('0.01'))


def _resolve_route_stops(route_id, data):
    """
    Resolves pickup and drop-off RouteStop rows along route_id from either
    pickup_stop_id / dropoff_stop_id or pickup_location / dropoff_location names.
    Returns (pickup_rs, dropoff_rs, pickup_label, dropoff_label).
    """
    pickup_stop_id = data.get('pickup_stop_id')
    dropoff_stop_id = data.get('dropoff_stop_id')
    pickup_location = data.get('pickup_location')
    dropoff_location = data.get('dropoff_location')

    route_stops = (
        RouteStop.query.filter_by(route_id=route_id)
        .order_by(RouteStop.stop_order.asc())
        .all()
    )

    if pickup_stop_id is not None or dropoff_stop_id is not None:
        if (
            isinstance(pickup_stop_id, bool)
            or not isinstance(pickup_stop_id, int)
            or isinstance(dropoff_stop_id, bool)
            or not isinstance(dropoff_stop_id, int)
        ):
            raise BookingError('pickup_stop_id and dropoff_stop_id must be integers', 400)

        by_bus_stop_id = {rs.bus_stop_id: rs for rs in route_stops}
        by_route_stop_id = {rs.id: rs for rs in route_stops}

        pickup_rs = by_bus_stop_id.get(pickup_stop_id) or by_route_stop_id.get(pickup_stop_id)
        dropoff_rs = by_bus_stop_id.get(dropoff_stop_id) or by_route_stop_id.get(dropoff_stop_id)

        if not pickup_rs or not dropoff_rs:
            raise BookingError('Selected pickup or drop-off stop is not on this trip route', 400)

        pickup_label = (
            pickup_location.strip()
            if isinstance(pickup_location, str) and pickup_location.strip()
            else (pickup_rs.bus_stop.name if pickup_rs.bus_stop else f'Stop #{pickup_rs.stop_order}')
        )
        dropoff_label = (
            dropoff_location.strip()
            if isinstance(dropoff_location, str) and dropoff_location.strip()
            else (dropoff_rs.bus_stop.name if dropoff_rs.bus_stop else f'Stop #{dropoff_rs.stop_order}')
        )
        return pickup_rs, dropoff_rs, pickup_label, dropoff_label

    if not isinstance(pickup_location, str) or not pickup_location.strip():
        raise BookingError('pickup_location or pickup_stop_id is required', 400)
    if not isinstance(dropoff_location, str) or not dropoff_location.strip():
        raise BookingError('dropoff_location or dropoff_stop_id is required', 400)

    clean_pickup = pickup_location.strip()
    clean_dropoff = dropoff_location.strip()

    pickup_rs = None
    dropoff_rs = None
    for rs in route_stops:
        stop_name = (rs.bus_stop.name if rs.bus_stop else '').strip().lower()
        if stop_name and stop_name == clean_pickup.lower():
            pickup_rs = rs
        if stop_name and stop_name == clean_dropoff.lower():
            dropoff_rs = rs

    return pickup_rs, dropoff_rs, clean_pickup, clean_dropoff


def create_new_booking(user_id, data):
    if not isinstance(data, dict):
        raise BookingError('A JSON object is required', 400)

    trip_id = data.get('trip_id')
    seat_count = data.get('seat_count', 1)

    if isinstance(trip_id, bool) or not isinstance(trip_id, int):
        raise BookingError('trip_id must be an integer', 400)
    if isinstance(seat_count, bool) or not isinstance(seat_count, int) or seat_count < 1:
        raise BookingError('seat_count must be an integer greater than or equal to 1', 400)

    user = db.session.get(User, user_id)
    if user is None:
        raise BookingError('User not found', 404)

    trip = db.session.get(Trip, trip_id)
    if trip is None:
        raise BookingError('Trip not found', 404)

    trip_status = (getattr(trip, 'status', None) or '').strip().lower()
    if trip_status != 'scheduled':
        raise BookingError('Trip is not scheduled', 409)

    existing_booking = (
        Booking.query.filter(
            Booking.user_id == user_id,
            Booking.trip_id == trip.id,
            Booking.status != BOOKING_STATUS_CANCELLED,
        )
        .first()
    )
    if existing_booking is not None:
        raise BookingError('You already have an active booking for this trip', 409)

    capacity = trip.capacity
    booked_count = trip.booked_count or 0
    if capacity is None or capacity - booked_count < seat_count:
        raise BookingError('Not enough seats', 409)

    pickup_rs, dropoff_rs, pickup_label, dropoff_label = _resolve_route_stops(trip.route_id, data)

    # Calculate stop-to-stop distance fare when both route stops exist; otherwise fall back to trip.price
    if pickup_rs is not None and dropoff_rs is not None:
        try:
            quote = calculate_segment_fare(
                pickup_stop_order=pickup_rs.stop_order,
                dropoff_stop_order=dropoff_rs.stop_order,
                pickup_distance_km=getattr(pickup_rs, 'distance_from_start_km', None),
                dropoff_distance_km=getattr(dropoff_rs, 'distance_from_start_km', None),
                fare_override=getattr(dropoff_rs, 'fare_override', None),
            )
        except ValueError as exc:
            raise BookingError(str(exc), 400) from exc
        unit_price = quote['fare_decimal']
    else:
        if trip.price is None:
            raise BookingError('Route stops or trip price are required to calculate fare', 409)
        unit_price = trip.price

    total_amount = calculate_total_amount(unit_price, seat_count)

    booking_kwargs = {
        'user_id': user_id,
        'trip_id': trip.id,
        'pickup_location': pickup_label,
        'dropoff_location': dropoff_label,
        'seat_count': seat_count,
        'total_amount': total_amount,
        'status': BOOKING_STATUS_PENDING,
    }

    if hasattr(Booking, 'pickup_stop_id') and pickup_rs is not None:
        booking_kwargs['pickup_stop_id'] = pickup_rs.bus_stop_id
    if hasattr(Booking, 'dropoff_stop_id') and dropoff_rs is not None:
        booking_kwargs['dropoff_stop_id'] = dropoff_rs.bus_stop_id

    booking = Booking(**booking_kwargs)

    try:
        db.session.add(booking)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise BookingError('Database error while creating booking', 500) from exc

    return booking.to_dict()


def list_user_bookings(user_id):
    bookings = (
        Booking.query.filter_by(user_id=user_id)
        .order_by(Booking.created_at.desc())
        .all()
    )
    return [booking.to_dict() for booking in bookings]


def get_booking_for_user(booking_id, user_id, is_admin=False):
    booking = db.session.get(Booking, booking_id)
    if booking is None:
        raise BookingError('Booking not found', 404)
    if booking.user_id != user_id and not is_admin:
        raise BookingError('Forbidden', 403)
    return booking.to_dict()


def cancel_user_booking(booking_id, user_id, is_admin=False):
    booking = db.session.get(Booking, booking_id)
    if booking is None:
        raise BookingError('Booking not found', 404)
    if booking.user_id != user_id and not is_admin:
        raise BookingError('Forbidden', 403)
    if booking.status not in (BOOKING_STATUS_PENDING, BOOKING_STATUS_CONFIRMED):
        raise BookingError('Booking cannot be cancelled', 409)

    was_confirmed = booking.status == BOOKING_STATUS_CONFIRMED

    try:
        if was_confirmed:
            trip = db.session.get(Trip, booking.trip_id)
            if trip is None:
                raise BookingError('Trip not found', 404)

            current_booked = func.coalesce(Trip.booked_count, 0)
            updated_rows = (
                Trip.query.filter(Trip.id == booking.trip_id)
                .update(
                    {
                        Trip.booked_count: func.greatest(
                            current_booked - booking.seat_count, 0
                        )
                    },
                    synchronize_session=False,
                )
            )
            if updated_rows == 0:
                raise BookingError('Unable to release trip seats', 409)

            process_booking_refund(booking.id, trigger_paystack_refund=False)

        booking.status = BOOKING_STATUS_CANCELLED
        db.session.commit()
    except BookingError:
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise BookingError('Database error while cancelling booking', 500) from exc

    return booking.to_dict()