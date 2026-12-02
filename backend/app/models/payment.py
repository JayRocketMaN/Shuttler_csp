from datetime import datetime, timezone
from decimal import Decimal

from app.extensions import db

PAYMENT_STATUS_PENDING = 'pending'
PAYMENT_STATUS_PAID = 'paid'
PAYMENT_STATUS_FAILED = 'failed'
PAYMENT_STATUS_REFUNDED = 'refunded'


def _utcnow():
    return datetime.now(timezone.utc)


class Payment(db.Model):
    __tablename__ = 'payments'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(
        db.Integer,
        db.ForeignKey('bookings.id'),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey('users.id'),
        nullable=False,
        index=True,
    )
    reference = db.Column(db.String(100), unique=True, nullable=False, index=True)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    currency = db.Column(db.String(10), nullable=False, default='NGN')
    channel = db.Column(db.String(50), nullable=True)
    status = db.Column(
        db.String(20),
        nullable=False,
        default=PAYMENT_STATUS_PENDING,
    )
    authorization_url = db.Column(db.Text, nullable=True)
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )

    def __repr__(self):
        return f'<Payment {self.id} ({self.reference}): {self.status}>'

    def to_dict(self):
        return {
            'id': self.id,
            'booking_id': self.booking_id,
            'user_id': self.user_id,
            'reference': self.reference,
            'amount': f'{Decimal(str(self.amount)):.2f}' if self.amount is not None else None,
            'currency': self.currency,
            'channel': self.channel,
            'status': self.status,
            'authorization_url': self.authorization_url,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }