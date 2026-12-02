from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from app.services.booking_service import (
    BookingError,
    cancel_user_booking,
    create_new_booking,
    get_booking_for_user,
    list_user_bookings,
)

booking_bp = Blueprint('booking', __name__, url_prefix='/api/v1/bookings')


def _parse_current_user():
    raw_identity = get_jwt_identity()
    try:
        user_id = int(raw_identity)
    except (TypeError, ValueError):
        return None, False

    claims = get_jwt() or {}
    role = str(claims.get('role') or '').strip().lower()
    is_admin = bool(claims.get('is_admin')) or role == 'admin'
    return user_id, is_admin


@booking_bp.route('/', methods=['POST'])
@jwt_required()
def book_trip():
    current_user_id, _ = _parse_current_user()
    if current_user_id is None:
        return jsonify({"error": "Invalid user identity in token"}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get('trip_id'):
        return jsonify({"error": "The trip ID is required"}), 400

    try:
        booking = create_new_booking(current_user_id, data)
    except BookingError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify({
        "message": "Booking created successfully",
        "booking": booking,
    }), 201


@booking_bp.route('/', methods=['GET'])
@jwt_required()
def get_my_bookings():
    current_user_id, _ = _parse_current_user()
    if current_user_id is None:
        return jsonify({"error": "Invalid user identity in token"}), 401

    my_bookings = list_user_bookings(current_user_id)

    return jsonify({
        "count": len(my_bookings),
        "bookings": my_bookings,
    }), 200


@booking_bp.route('/<int:booking_id>/cancel', methods = ['PATCH'])
@jwt_required()
def cancel_my_booking(booking_id):
    current_user_id = int(get_jwt_identity())
    
    booking, error = cancel_booking(current_user_id, booking_id)

    if error:
        return jsonify({
            "error": error
        }), 400

    return jsonify({
        "message": "booking cancelled successfully",
        "booking_id": booking.id,
        "status": booking.status
    }), 200


@booking_bp.route('/<int:booking_id>', methods=['GET'])
@jwt_required()
def get_single_booking(booking_id):
    current_user_id, is_admin = _parse_current_user()
    if current_user_id is None:
        return jsonify({"error": "Invalid user identity in token"}), 401

    try:
        booking = get_booking_for_user(
            booking_id=booking_id,
            user_id=current_user_id,
            is_admin=is_admin,
        )
    except BookingError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify({"booking": booking}), 200


@booking_bp.route('/<int:booking_id>/cancel', methods=['POST'])
@jwt_required()
def cancel_booking(booking_id):
    current_user_id, is_admin = _parse_current_user()
    if current_user_id is None:
        return jsonify({"error": "Invalid user identity in token"}), 401

    try:
        booking = cancel_user_booking(
            booking_id=booking_id,
            user_id=current_user_id,
            is_admin=is_admin,
        )
    except BookingError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify({
        "message": "Booking cancelled successfully",
        "booking": booking,
    }), 200