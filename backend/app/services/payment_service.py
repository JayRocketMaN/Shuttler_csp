import hashlib
import hmac
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import requests
from flask import current_app
from sqlalchemy import and_, func
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.booking import (
    BOOKING_STATUS_CONFIRMED,
    BOOKING_STATUS_PENDING,
    Booking,
)
from app.models.payment import (
    PAYMENT_STATUS_FAILED,
    PAYMENT_STATUS_PAID,
    PAYMENT_STATUS_PENDING,
    PAYMENT_STATUS_REFUNDED,
    Payment,
)
from app.models.trip import Trip
from app.models.user import User

PAYSTACK_BASE_URL = 'https://api.paystack.co'


class PaymentError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_paystack_secret_key():
    key = current_app.config.get('PAYSTACK_SECRET_KEY') or os.getenv('PAYSTACK_SECRET_KEY', '')
    key = key.strip()
    if not key:
        raise PaymentError('PAYSTACK_SECRET_KEY is not configured', 500)
    return key


def _paystack_headers():
    return {
        'Authorization': f'Bearer {_get_paystack_secret_key()}',
        'Content-Type': 'application/json',
    }


def verify_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    secret = _get_paystack_secret_key().encode('utf-8')
    if not signature_header:
        return False
    computed = hmac.new(secret, raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(computed, signature_header.strip())


def _reserve_seats_for_booking(trip_id: int, seat_count: int) -> bool:
    current_booked = func.coalesce(Trip.booked_count, 0)
    updated_rows = (
        Trip.query.filter(
            and_(
                Trip.id == trip_id,
                func.lower(func.trim(Trip.status)) == 'scheduled',
                Trip.capacity.isnot(None),
                (Trip.capacity - current_booked) >= seat_count,
            )
        )
        .update(
            {Trip.booked_count: current_booked + seat_count},
            synchronize_session=False,
        )
    )
    return updated_rows == 1


def initialize_booking_payment(user_id: int, booking_id: int, channels=None):
    booking = db.session.get(Booking, booking_id)
    if booking is None:
        raise PaymentError('Booking not found', 404)
    if booking.user_id != user_id:
        raise PaymentError('Forbidden', 403)
    if booking.status != BOOKING_STATUS_PENDING:
        raise PaymentError(f'Cannot initialize payment for booking with status {booking.status}', 409)

    trip = db.session.get(Trip, booking.trip_id)
    if trip is None:
        raise PaymentError('Trip not found', 404)
    trip_status = (getattr(trip, 'status', None) or '').strip().lower()
    if trip_status != 'scheduled':
        raise PaymentError('Trip is not scheduled', 409)

    capacity = trip.capacity
    booked_count = trip.booked_count or 0
    if capacity is None or (capacity - booked_count) < booking.seat_count:
        raise PaymentError('Not enough seats available on this trip', 409)

    user = db.session.get(User, user_id)
    if user is None or not getattr(user, 'email', None):
        raise PaymentError('User email is required to initialize payment', 400)

    amount_decimal = Decimal(str(booking.total_amount))
    amount_kobo = int(round(amount_decimal * Decimal('100')))
    reference = f'SHT-{uuid.uuid4().hex[:12].upper()}'

    payload = {
        'email': user.email,
        'amount': amount_kobo,
        'reference': reference,
        'metadata': {
            'booking_id': booking.id,
            'trip_id': trip.id,
            'user_id': user_id,
            'seat_count': booking.seat_count,
        },
    }
    if isinstance(channels, list) and channels:
        payload['channels'] = channels

    try:
        resp = requests.post(
            f'{PAYSTACK_BASE_URL}/transaction/initialize',
            json=payload,
            headers=_paystack_headers(),
            timeout=15,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise PaymentError(f'Failed to initialize payment with Paystack: {exc}', 502) from exc

    body = resp.json()
    if not body.get('status'):
        raise PaymentError(body.get('message') or 'Paystack initialization failed', 502)

    tx_data = body.get('data') or {}
    payment = Payment(
        booking_id=booking.id,
        user_id=user_id,
        reference=tx_data.get('reference', reference),
        amount=amount_decimal,
        currency='NGN',
        status=PAYMENT_STATUS_PENDING,
        authorization_url=tx_data.get('authorization_url'),
    )

    try:
        db.session.add(payment)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise PaymentError('Database error while saving payment', 500) from exc

    return payment.to_dict(), booking.to_dict()


def verify_booking_payment(reference: str):
    if not isinstance(reference, str) or not reference.strip():
        raise PaymentError('Payment reference is required', 400)

    clean_ref = reference.strip()
    payment = Payment.query.filter_by(reference=clean_ref).first()
    if payment is None:
        raise PaymentError('Payment reference not found', 404)

    booking = db.session.get(Booking, payment.booking_id)
    if booking is None:
        raise PaymentError('Associated booking not found', 404)

    # Idempotent return if already paid
    if payment.status == PAYMENT_STATUS_PAID:
        return payment.to_dict(), booking.to_dict()

    try:
        resp = requests.get(
            f'{PAYSTACK_BASE_URL}/transaction/verify/{clean_ref}',
            headers=_paystack_headers(),
            timeout=15,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise PaymentError(f'Failed to verify payment with Paystack: {exc}', 502) from exc

    body = resp.json()
    if not body.get('status'):
        raise PaymentError(body.get('message') or 'Paystack verification failed', 502)

    tx_data = body.get('data') or {}
    gateway_status = tx_data.get('status')
    expected_kobo = int(round(Decimal(str(payment.amount)) * Decimal('100')))

    try:
        if gateway_status == 'success':
            if tx_data.get('amount') != expected_kobo:
                raise PaymentError('Paid amount does not match booking payment amount', 409)

            if booking.status == BOOKING_STATUS_PENDING:
                reserved = _reserve_seats_for_booking(
                    trip_id=booking.trip_id,
                    seat_count=booking.seat_count,
                )
                if not reserved:
                    raise PaymentError(
                        'Payment succeeded, but no seats remain on this trip',
                        409,
                    )
                booking.status = BOOKING_STATUS_CONFIRMED

            payment.status = PAYMENT_STATUS_PAID
            payment.channel = tx_data.get('channel')
            payment.paid_at = datetime.now(timezone.utc)

        elif gateway_status in ('failed', 'abandoned', 'reversed'):
            payment.status = PAYMENT_STATUS_FAILED
            payment.channel = tx_data.get('channel')

        db.session.commit()
    except PaymentError:
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise PaymentError('Database error while confirming payment', 500) from exc

    return payment.to_dict(), booking.to_dict()


def process_booking_refund(booking_id: int, trigger_paystack_refund: bool = False):
    """
    Marks paid payment(s) for a cancelled booking as refunded/reversed.
    Optionally calls Paystack /refund when trigger_paystack_refund=True.
    """
    refunded_status = PAYMENT_STATUS_REFUNDED or 'refunded'

    paid_payments = (
        Payment.query.filter_by(booking_id=booking_id, status=PAYMENT_STATUS_PAID)
        .all()
    )

    refunded = []
    for payment in paid_payments:
        if trigger_paystack_refund and payment.reference:
            try:
                requests.post(
                    f'{PAYSTACK_BASE_URL}/refund',
                    json={'transaction': payment.reference},
                    headers=_paystack_headers(),
                    timeout=15,
                )
            except requests.RequestException:
                pass

        payment.status = refunded_status
        refunded.append(payment.to_dict())

    return refunded