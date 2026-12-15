from datetime import datetime, timezone

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


class Seat(db.Model):
    __tablename__ = 'seats'
    __table_args__ = (
        db.UniqueConstraint('vehicle_id', 'seat_number', name='uq_vehicle_seat_number'),
    )

    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(
        db.Integer,
        db.ForeignKey('vehicles.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    # Visible label/number on the seat map (e.g., "1", "2", "1A", "1B")
    seat_number = db.Column(db.String(20), nullable=False)
    # Layout coordinates/metadata so different bus sizes render accurately on the frontend
    row_number = db.Column(db.Integer, nullable=False, default=1)
    column_number = db.Column(db.Integer, nullable=False, default=1)
    seat_type = db.Column(db.String(30), nullable=False, default='standard')
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )

    booking_seats = db.relationship(
        'BookingSeat',
        back_populates='seat',
        cascade='all, delete-orphan',
    )

    def __repr__(self):
        return f'<Seat {self.id}: vehicle={self.vehicle_id} #{self.seat_number}>'

    def to_dict(self):
        return {
            'id': self.id,
            'vehicle_id': self.vehicle_id,
            'seat_number': self.seat_number,
            'row_number': self.row_number,
            'column_number': self.column_number,
            'seat_type': self.seat_type,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class BookingSeat(db.Model):
    __tablename__ = 'booking_seats'
    __table_args__ = (
        db.UniqueConstraint('booking_id', 'seat_id', name='uq_booking_seat'),
    )

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(
        db.Integer,
        db.ForeignKey('bookings.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    seat_id = db.Column(
        db.Integer,
        db.ForeignKey('seats.id', ondelete='RESTRICT'),
        nullable=False,
        index=True,
    )
    trip_id = db.Column(
        db.Integer,
        db.ForeignKey('trips.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)

    booking = db.relationship('Booking', backref=db.backref('booking_seats', cascade='all, delete-orphan'))
    seat = db.relationship('Seat', back_populates='booking_seats')

    def __repr__(self):
        return f'<BookingSeat booking={self.booking_id} seat={self.seat_id} trip={self.trip_id}>'

    def to_dict(self):
        return {
            'id': self.id,
            'booking_id': self.booking_id,
            'seat_id': self.seat_id,
            'trip_id': self.trip_id,
            'seat_number': self.seat.seat_number if self.seat else None,
            'row_number': self.seat.row_number if self.seat else None,
            'column_number': self.seat.column_number if self.seat else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }