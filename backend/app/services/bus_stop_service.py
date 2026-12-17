from app.extensions import db
from app.models.bus_stop import BusStop


def create_new_bus_stop(data):
    data = data or {}

    name = (data.get('name') or '').strip()
    address = (data.get('address') or '').strip()
    landmark = (data.get('landmark') or '').strip() or None
    latitude = data.get('latitude')
    longitude = data.get('longitude')

    if not name or not address or latitude is None or longitude is None or latitude == '' or longitude == '':
        return None, "missing required fields (name, address, latitude, longitude)"

    try:
        lat_val = float(latitude)
        lng_val = float(longitude)
    except (ValueError, TypeError):
        return None, "invalid latitude or longitude"

    existing_stop = BusStop.query.filter_by(name=name).first()
    if existing_stop:
        return None, "bus stop with this name already exist"

    stop_kwargs = {
        'name': name,
        'address': address,
        'latitude': lat_val,
        'longitude': lng_val,
        'is_active': bool(data.get('is_active', True)),
    }
    if landmark is not None and hasattr(BusStop, 'landmark'):
        stop_kwargs['landmark'] = landmark

    new_stop = BusStop(**stop_kwargs)

    try:
        db.session.add(new_stop)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print("DB Error: ", e)
        return None, "database error while creating bus stop"

    return new_stop, None