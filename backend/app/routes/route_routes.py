from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from app.services.route_service import (
    create_new_route,
    update_route,
    update_route_stop,
)
from app.utils.decorators import role_required

route_bp = Blueprint("route", __name__, url_prefix="/api/v1/routes")


def _serialize_route_stop(route_stop):
    if hasattr(route_stop, "to_dict") and callable(route_stop.to_dict):
        return route_stop.to_dict()

    return {
        "id": route_stop.id,
        "route_id": route_stop.route_id,
        "bus_stop_id": route_stop.bus_stop_id,
        "stop_order": route_stop.stop_order,
        "distance_from_start_km": (
            str(route_stop.distance_from_start_km)
            if getattr(route_stop, "distance_from_start_km", None) is not None
            else None
        ),
        "pickup_offset_minutes": getattr(route_stop, "pickup_offset_minutes", None),
        "fare_override": (
            str(route_stop.fare_override)
            if getattr(route_stop, "fare_override", None) is not None
            else None
        ),
    }


@route_bp.route("/", methods=["POST"])
@jwt_required()
@role_required("admin")
def add_route():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "request body must be a JSON object"
        }), 400

    new_route, error = create_new_route(data)

    if error:
        return jsonify({
            "error": error
        }), 400

    return jsonify({
        "message": "success creating route",
        "route": new_route.to_dict()
    }), 201


@route_bp.route("/<int:route_id>", methods=["PUT", "PATCH"])
@jwt_required()
@role_required("admin")
def edit_route(route_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "request body must be a JSON object"
        }), 400

    updated_route, error = update_route(route_id, data)

    if error:
        status_code = 404 if "does not exist" in error else 400
        return jsonify({
            "error": error
        }), status_code

    return jsonify({
        "message": "success updating route",
        "route": updated_route.to_dict()
    }), 200


@route_bp.route("/<int:route_id>/stops/<int:stop_id>", methods=["PUT", "PATCH"])
@jwt_required()
@role_required("admin")
def edit_route_stop(route_id, stop_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "request body must be a JSON object"
        }), 400

    updated_stop, error = update_route_stop(route_id, stop_id, data)

    if error:
        status_code = 404 if "not linked" in error else 400
        return jsonify({
            "error": error
        }), status_code

    return jsonify({
        "message": "success updating route stop",
        "route_stop": _serialize_route_stop(updated_stop)
    }), 200