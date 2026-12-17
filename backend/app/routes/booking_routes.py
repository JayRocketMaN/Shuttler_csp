from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from app.models.user import User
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
        return None, None, False

    claims = get_jwt() or {}
    role = str(claims.get('role') or '').strip().lower()
    is_admin = bool(claims.get('is_admin')) or role == 'admin'

    # Fall back to the database User record if role/is_admin isn't explicitly in JWT claims
    if not role and not is_admin:
        user = User.query.get(user_id)
        if user is not None:
            role = str(getattr(user, 'role', None) or '').strip().lower()
            is_admin = bool(getattr(user, 'is_admin', False)) or role == 'admin'

    return user_id, role, is_admin


@booking_bp.route('/', methods=['POST'])
@jwt_required()
def book_trip():
    current_user_id, _, _ = _parse_current_user()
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
    current_user_id, role, is_admin = _parse_current_user()
    if current_user_id is None:
        return jsonify({"error": "Invalid user identity in token"}), 401

    filters = {
        "status": request.args.get("status"),
        "trip_id": request.args.get("trip_id"),
        "user_id": request.args.get("user_id"),
    }

    try:
        bookings = list_user_bookings(
            user_id=current_user_id,
            role=role,
            is_admin=is_admin,
            filters=filters,
        )
    except BookingError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify({
        "count": len(bookings),
        "bookings": bookings,
    }), 200


@booking_bp.route('/<int:booking_id>', methods=['GET'])
@jwt_required()
def get_single_booking(booking_id):
    current_user_id, _, is_admin = _parse_current_user()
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
    current_user_id, _, is_admin = _parse_current_user()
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