
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.services.user_service import get_user_profile, update_user_profile

user_bp = Blueprint('user', __name__, url_prefix = '/api/v1/users')

@user_bp.route('/profile', methods = ['GET'])
@jwt_required()
def get_profile():
    current_user_id = int(get_jwt_identity())
    profile, error = get_user_profile(current_user_id)

    if error:
        return jsonify({
            "error": error
        }), 404

    return jsonify({
        "profile": profile
        }), 200

@user_bp.route('/profile', methods = ['PATCH'])
@jwt_required()
def update_profile():
    current_user_id = int(get_jwt_identity())
    data = request.get_json()

    if not data:
        return jsonify({
            "error": "no update data provided"
        }), 400

    user, error = update_user_profile(current_user_id, data)

    if error:
        return jsonify({
            "error": error
        }), 400

    return jsonify({
        "message": "profile updated successfully",
        "profile": {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "phone": user.phone
        }
    }), 200

