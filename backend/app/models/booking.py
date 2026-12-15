from datetime import datetime, timezone
from decimal import Decimal

from app.extensions import db

BOOKING_STATUS_PENDING = 'pending'
BOOKING_STATUS_CONFIRMED = 'confirmed'
BOOKING_STATUS_CANCELLED = 'cancelled'
VALID_BOOKING_STATUSES = (
    BOOKING_STATUS_PENDING,
    BOOKING_STATUS_CONFIRMED,
    BOOKING_STATUS_CANCELLED,
)


def _utcnow():
    return datetime.now(timezone.utc)


class Booking(db.Model):
    __tablename__ = 'bookings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    trip_id = db.Column(db.Integer, db.ForeignKey('trips.id'), nullable=False, index=True)
    pickup_location = db.Column(db.String(255), nullable=False)
    dropoff_location = db.Column(db.String(255), nullable=False)
    seat_count = db.Column(db.Integer, nullable=False, default=1)
    total_amount = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(20), nullable=False, default=BOOKING_STATUS_PENDING)
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )

    def __repr__(self):
        return f'<Booking {self.id}: {self.status}>'

    def to_dict(self):
        amount = (
            f'{Decimal(str(self.total_amount)):.2f}'
            if self.total_amount is not None
            else None
        )
        selected_seats = [
            {
                'seat_id': bs.seat_id,
                'seat_number': bs.seat.seat_number if bs.seat else None,
                'row_number': bs.seat.row_number if bs.seat else None,
                'column_number': bs.seat.column_number if bs.seat else None,
            }
            for bs in (self.booking_seats or [])
        ]
        return {
            'id': self.id,
            'user_id': self.user_id,
            'trip_id': self.trip_id,
            'pickup_location': self.pickup_location,
            'dropoff_location': self.dropoff_location,
            'seat_count': self.seat_count,
            'seats': selected_seats,
            'total_amount': amount,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }