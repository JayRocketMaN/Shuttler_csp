import hashlib
import hmac
import os
import re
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
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$')
ALLOWED_PAYMENT_ROLES = {'admin', 'passenger', 'user'}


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


def _resolve_verified_user_email(user: User, requested_email=None) -> str:
    role = (getattr(user, 'role', None) or '').strip().lower()
    if role and role not in ALLOWED_PAYMENT_ROLES:
        raise PaymentError(
            'Only admin and passenger accounts can initialize trip payments',
            403,
        )

    registered_email = (getattr(user, 'email', None) or '').strip()
    if not registered_email or not EMAIL_RE.match(registered_email):
        raise PaymentError('Registered user does not have a valid email address', 400)

    # Cross-check that the email exists in the database and belongs to this exact user
    db_user = User.query.filter(
        and_(
            User.id == user.id,
            func.lower(func.trim(User.email)) == registered_email.lower(),
        )
    ).first()
    if db_user is None:
        raise PaymentError('Registered email could not be verified for this user', 400)

    if requested_email is not None:
        cleaned_requested = str(requested_email).strip()
        if not cleaned_requested or not EMAIL_RE.match(cleaned_requested):
            raise PaymentError('Provided email must be a valid standard email address', 400)

        matching_owner = User.query.filter(
            func.lower(func.trim(User.email)) == cleaned_requested.lower()
        ).first()
        if matching_owner is None:
            raise PaymentError('Email does not match any registered user in the system', 400)
        if matching_owner.id != user.id:
            raise PaymentError('Email does not belong to the authenticated booking user', 403)

        return cleaned_requested

    return registered_email


def _normalize_channels(channels):
    if not isinstance(channels, list) or not channels:
        return None
    normalized = []
    for ch in channels:
        if isinstance(ch, str) and ch.strip():
            cleaned = '_'.join(ch.strip().lower().replace('-', '_').split())
            if cleaned not in normalized:
                normalized.append(cleaned)
    return normalized or None


def _extract_paystack_error(resp, default_message):
    try:
        data = resp.json()
        if isinstance(data, dict) and data.get('message'):
            return data['message']
    except ValueError:
        text = (resp.text or '').strip()
        if text:
            return text[:300]
    return default_message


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


def initialize_booking_payment(user_id: int, booking_id: int, channels=None, email=None):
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
    if user is None:
        raise PaymentError('User not found', 404)

    paystack_email = _resolve_verified_user_email(user, requested_email=email)

    amount_decimal = Decimal(str(booking.total_amount))
    amount_kobo = int(round(amount_decimal * Decimal('100')))
    reference = f'SHT-{uuid.uuid4().hex[:12].upper()}'

    payload = {
        'email': paystack_email,
        'amount': amount_kobo,
        'reference': reference,
        'metadata': {
            'booking_id': booking.id,
            'trip_id': trip.id,
            'user_id': user_id,
            'seat_count': booking.seat_count,
        },
    }
    normalized_channels = _normalize_channels(channels)
    if normalized_channels:
        payload['channels'] = normalized_channels

    try:
        resp = requests.post(
            f'{PAYSTACK_BASE_URL}/transaction/initialize',
            json=payload,
            headers=_paystack_headers(),
            timeout=15,
        )
    except requests.RequestException as exc:
        raise PaymentError(f'Failed to reach Paystack: {exc}', 502) from exc

    if not resp.ok:
        detail = _extract_paystack_error(resp, f'HTTP {resp.status_code} from Paystack')
        raise PaymentError(f'Paystack initialization rejected ({resp.status_code}): {detail}', 502)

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
    except requests.RequestException as exc:
        raise PaymentError(f'Failed to reach Paystack: {exc}', 502) from exc

    if not resp.ok:
        detail = _extract_paystack_error(resp, f'HTTP {resp.status_code} from Paystack')
        raise PaymentError(f'Paystack verification failed ({resp.status_code}): {detail}', 502)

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