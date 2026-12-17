from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.services.payment_service import (
    PaymentError,
    initialize_booking_payment,
    verify_booking_payment,
    verify_webhook_signature,
)

payment_bp = Blueprint('payment', __name__, url_prefix='/api/v1/payments')


def _current_user_id():
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


@payment_bp.route('/initialize', methods=['POST'])
@jwt_required()
def initialize():
    user_id = _current_user_id()
    if user_id is None:
        return jsonify({'error': 'Invalid JWT identity'}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'A JSON object is required'}), 400

    booking_id = data.get('booking_id')
    if isinstance(booking_id, bool) or not isinstance(booking_id, int):
        return jsonify({'error': 'booking_id must be an integer'}), 400

    channels = data.get('channels')
    if channels is not None and not isinstance(channels, list):
        return jsonify({'error': 'channels must be a list when provided'}), 400

    try:
        payment_data, booking_data = initialize_booking_payment(
            user_id=user_id,
            booking_id=booking_id,
            channels=channels,
        )
        return jsonify({
            'message': 'Payment initialized',
            'payment': payment_data,
            'booking': booking_data,
        }), 201
    except PaymentError as exc:
        return jsonify({'error': exc.message}), exc.status_code


@payment_bp.route('/verify/<reference>', methods=['GET'])
@jwt_required()
def verify(reference):
    try:
        payment_data, booking_data = verify_booking_payment(reference)
        return jsonify({
            'message': 'Payment verification processed',
            'payment': payment_data,
            'booking': booking_data,
        }), 200
    except PaymentError as exc:
        return jsonify({'error': exc.message}), exc.status_code


@payment_bp.route('/webhook', methods=['POST'])
def webhook():
    signature = request.headers.get('x-paystack-signature', '')
    raw_body = request.get_data()

    try:
        if not verify_webhook_signature(raw_body, signature):
            return jsonify({'error': 'Invalid Paystack signature'}), 401
    except PaymentError as exc:
        return jsonify({'error': exc.message}), exc.status_code

    event = request.get_json(silent=True)
    if not isinstance(event, dict):
        return jsonify({'error': 'Invalid webhook payload'}), 400

    event_type = event.get('event')
    if event_type in ('charge.success', 'charge.failed', 'charge.refund.processed'):
        reference = (event.get('data') or {}).get('reference')
        if reference:
            try:
                verify_booking_payment(reference)
            except PaymentError as exc:
                return jsonify({'error': exc.message}), exc.status_code

    return jsonify({'status': 'received'}), 200