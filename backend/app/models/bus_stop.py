from datetime import datetime

from app.extensions import db


# Stores a reusable physical bus stop and its location details.
class BusStop(db.Model):
    __tablename__ = 'bus_stops'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    address = db.Column(db.String(255), nullable=False)
    landmark = db.Column(db.String(150), nullable=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Returns a concise description of this bus stop.
    def __repr__(self):
        return f'<BusStop id={self.id}, name=\'{self.name}\'>'

    # Returns this bus stop with JSON-safe values.
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'address': self.address,
            'landmark': self.landmark,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'is_active': self.is_active,
            'route_count': len(self.route_associations) if hasattr(self, 'route_associations') else 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }