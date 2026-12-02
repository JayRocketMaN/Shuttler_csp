from datetime import datetime

from app.extensions import db
from app.models.booking import Booking
from app.models.trip import Trip

# promo code will be added after, this is just a flat rate
FARE_PER_SEAT = 1500 
INSURANCE_FEE = 100


def create_new_booking(user_id, data):
    
    trip_id = data.get('trip_id')
    trip = Trip.query.get(trip_id)
    
    if not trip: # checking if the trip exists
        return None, 'Trip not found'

    
    seats = int(data.get('seat_count', 1))
    pickup = data.get('pickup_location')
    dropoff = data.get('dropoff_location')

    if not pickup or not dropoff:
        return None, 'the pickup and dropoff locations are required'

    
    total_amount = (FARE_PER_SEAT * seats) + INSURANCE_FEE

    
    new_booking = Booking(
        user_id = user_id,
        trip_id = trip_id,
        pickup_location = pickup,
        dropoff_location = dropoff,
        seat_count = seats,
        total_amount = total_amount,
        status = "pending_payment"
    )

    
    try:
        db.session.add(new_booking)
        db.session.commit()

    except Exception as e:

        db.session.rollback()
        print('db error: ', e)
        return None, 'database error while creating booking'

    return new_booking, None


def get_user_bookings(user_id):
    # all user bookins (newest first)
    bookings = Booking.query.filter_by(user_id = user_id).order_by(
        Booking.created_at.desc()
    ).all()
    
    # list of dict to send booking as JSON
    result = []
    for booking in bookings:
        result.append({
            "booking_id": booking.id,
            "trip_id": booking.trip_id,

            "route_name": booking.trip.route.name if booking.trip and booking.trip.route else "Unknown Route",
            "departure_time": booking.trip.departure_time.isoformat() if booking.trip else None,

            "pickup": booking.pickup_location,
            "dropoff": booking.dropoff_location,
            "seats": booking.seat_count,
            "total_amount": str(booking.total_amount),

            "status": booking.status,
            "created_at": booking.created_at.isoformat()
        })
        
    return result


def cancel_booking(user_id, booking_id):
    booking = Booking.query.filter_by(
        id = booking_id, 
        user_id = user_id
    ).first()

    if not booking:
        return None, "booking not found or you do not have permission to cancel it"

    if booking.status == "cancelled":
        return None, "this booking is already cancell"

    # checkx if trip has already departed
    trip = booking.trip
    if trip and trip.departure_time < datetime.utcnow():
        return None, "you can't cancel a booking for a trip that has already departed"

    booking.status = "cancelled"

    try:

        db.session.commit()
    except Exception as e:

        db.session.rollback()
        print("DB Error: ", e)
        return None, "DB error while cancelling booking"

    return booking, None

