from app.extensions import db
from app.models.vehicle import Vehicle
from app.models.vehicle_seat import Seat


def _parse_positive_int(value, field_name):
    if value is None or isinstance(value, bool):
        return None, f"{field_name} must be a positive integer"
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None, f"{field_name} must be a positive integer"
    if parsed <= 0:
        return None, f"{field_name} must be greater than 0"
    return parsed, None


def _build_seats_for_vehicle(vehicle_id, capacity, rows, columns, custom_seats=None):
    """Build Seat instances either from an explicit seats list or a rows x columns grid."""
    seats = []

    if custom_seats is not None:
        if not isinstance(custom_seats, list) or len(custom_seats) == 0:
            return None, "seats must be a non-empty list when provided"

        seen_numbers = set()
        seen_coords = set()

        for item in custom_seats:
            if not isinstance(item, dict):
                return None, "each seat item must be an object"

            seat_number = str(item.get("seat_number", "")).strip()
            if not seat_number:
                return None, "each seat requires a non-empty seat_number"

            row_num, row_err = _parse_positive_int(item.get("row_number"), "row_number")
            if row_err:
                return None, row_err

            col_num, col_err = _parse_positive_int(item.get("column_number"), "column_number")
            if col_err:
                return None, col_err

            if row_num > rows or col_num > columns:
                return (
                    None,
                    f"seat {seat_number} coordinates ({row_num}, {col_num}) exceed grid ({rows}x{columns})",
                )

            if seat_number in seen_numbers:
                return None, f"duplicate seat_number '{seat_number}' in vehicle seats"
            seen_numbers.add(seat_number)

            coord = (row_num, col_num)
            if coord in seen_coords:
                return None, f"duplicate seat position ({row_num}, {col_num}) in vehicle seats"
            seen_coords.add(coord)

            seat_type = str(item.get("seat_type") or "standard").strip()
            is_active = bool(item.get("is_active", True))

            seats.append(
                Seat(
                    vehicle_id=vehicle_id,
                    seat_number=seat_number,
                    row_number=row_num,
                    column_number=col_num,
                    seat_type=seat_type,
                    is_active=is_active,
                )
            )

        if len(seats) != capacity:
            return (
                None,
                f"provided seats count ({len(seats)}) does not match vehicle capacity ({capacity})",
            )

        return seats, None

    total_cells = rows * columns
    if capacity > total_cells:
        return (
            None,
            f"capacity ({capacity}) cannot exceed grid size ({rows} rows x {columns} columns = {total_cells} cells)",
        )
    if capacity < total_cells:
            return (
                None,
                f"capacity ({capacity}) must match stated grid size ({rows} rows x {columns} columns = {total_cells} cells)",
            )
    
    seat_index = 1
    for r in range(1, rows + 1):
        for c in range(1, columns + 1):
            if seat_index > capacity:
                break
            seats.append(
                Seat(
                    vehicle_id=vehicle_id,
                    seat_number=str(seat_index),
                    row_number=r,
                    column_number=c,
                    seat_type="standard",
                    is_active=True,
                )
            )
            seat_index += 1

    return seats, None


def create_new_vehicle(data):
    data = data or {}
    make = data.get("make")
    model = data.get("model")
    plate_number = data.get("plate_number")
    capacity = data.get("capacity")
    rows = data.get("rows", 1)
    columns = data.get("columns", capacity)

    if not make or not model or not plate_number or not capacity:
        return None, "missing required fields data (make, model, plate_number, capacity)"

    cap_val, cap_err = _parse_positive_int(capacity, "capacity")
    if cap_err:
        return None, cap_err

    rows_val, rows_err = _parse_positive_int(rows, "rows")
    if rows_err:
        return None, rows_err

    cols_val, cols_err = _parse_positive_int(columns, "columns")
    if cols_err:
        return None, cols_err

    clean_plate = str(plate_number).strip()
    existing_vehicle = Vehicle.query.filter_by(plate_number=clean_plate).first()
    if existing_vehicle:
        return None, "vehicle with this plate number already exists"

    custom_seats = data.get("seats") if "seats" in data else None

    new_vehicle = Vehicle(
        make=str(make).strip(),
        model=str(model).strip(),
        year=data.get("year"),
        plate_number=clean_plate,
        capacity=cap_val,
        rows=rows_val,
        columns=cols_val,
        status="available",
    )

    try:
        db.session.add(new_vehicle)
        db.session.flush()

        seats, seat_err = _build_seats_for_vehicle(
            vehicle_id=new_vehicle.id,
            capacity=cap_val,
            rows=rows_val,
            columns=cols_val,
            custom_seats=custom_seats,
        )
        if seat_err:
            db.session.rollback()
            return None, seat_err

        db.session.add_all(seats)
        db.session.commit()

    except Exception as e:
        db.session.rollback()
        print("DB Error: ", e)
        return None, "Database error while creating vehicle"

    return new_vehicle, None


def get_all_vehicles():
    vehicles = Vehicle.query.order_by(Vehicle.created_at.desc()).all()

    return [
        {
            "id": v.id,
            "make": v.make,
            "model": v.model,
            "year": v.year,
            "plate_number": v.plate_number,
            "capacity": v.capacity,
            "rows": v.rows,
            "columns": v.columns,
            "status": v.status,
        }
        for v in vehicles
    ]


def update_vehicle(vehicle_id, data):
    data = data or {}
    vehicle = Vehicle.query.get(vehicle_id)

    if not vehicle:
        return None, "vehicle not found"

    if "make" in data and data["make"] is not None:
        vehicle.make = str(data["make"]).strip()

    if "model" in data and data["model"] is not None:
        vehicle.model = str(data["model"]).strip()

    if "year" in data:
        vehicle.year = data["year"]

    if "plate_number" in data and data["plate_number"] is not None:
        new_plate = str(data["plate_number"]).strip()
        conflict = Vehicle.query.filter(
            Vehicle.plate_number == new_plate,
            Vehicle.id != vehicle.id,
        ).first()
        if conflict:
            return None, "vehicle with this plate number already exists"
        vehicle.plate_number = new_plate

    new_cap = vehicle.capacity
    if "capacity" in data:
        cap_val, cap_err = _parse_positive_int(data["capacity"], "capacity")
        if cap_err:
            return None, cap_err
        new_cap = cap_val

    new_rows = vehicle.rows
    if "rows" in data:
        rows_val, rows_err = _parse_positive_int(data["rows"], "rows")
        if rows_err:
            return None, rows_err
        new_rows = rows_val

    new_cols = vehicle.columns
    if "columns" in data:
        cols_val, cols_err = _parse_positive_int(data["columns"], "columns")
        if cols_err:
            return None, cols_err
        new_cols = cols_val

    if new_cap > new_rows * new_cols:
        return (
            None,
            f"capacity ({new_cap}) cannot exceed grid size ({new_rows} rows x {new_cols} columns = {new_rows * new_cols} cells)",
        )

    vehicle.capacity = new_cap
    vehicle.rows = new_rows
    vehicle.columns = new_cols

    if "status" in data:
        allowed_statuses = ["available", "maintenance", "out_of_service"]

        if data["status"] not in allowed_statuses:
            return None, f"invalid status, let it be one of: {', '.join(allowed_statuses)}"

        vehicle.status = data["status"]

    try:
        db.session.commit()

    except Exception as e:
        db.session.rollback()
        print("DB Error: ", e)
        return None, "DB error while updating vehicle"

    return vehicle, None


def delete_vehicle(vehicle_id):
    vehicle = Vehicle.query.get(vehicle_id)

    if not vehicle:
        return False, "vehicle not found"

    try:
        db.session.delete(vehicle)
        db.session.commit()

    except Exception as e:
        db.session.rollback()
        print("DB Error: ", e)
        return False, "DB error while deleting vehicle"

    return True, None