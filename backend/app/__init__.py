import os
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask
from flask_jwt_extended import JWTManager

from app.extensions import db, jwt, migrate
from app.routes.auth_routes import auth_bp
from app.routes.booking_routes import booking_bp
from app.routes.bus_stop_routes import bus_stop_bp
from app.routes.driver_routes import driver_bp
from app.routes.notifications import notifications
from app.routes.route_routes import route_bp
from app.routes.trip_routes import trip_bp
from app.routes.vehicle_routes import vehicle_bp

load_dotenv()

from app.routes.user_routes import user_bp

def create_app():
    app = Flask(__name__)
    app.config.from_object('config.Config')
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=24)

    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'ourSecretKey')
    app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY', app.config['SECRET_KEY'])
    app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    if not app.config['SQLALCHEMY_DATABASE_URI']:
        raise ValueError('No DATABASE_URL in .env file')

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    JWTManager(app)

    # Import models so SQLAlchemy & Alembic register all tables/columns
    with app.app_context():
        from app import models  # noqa: F401

    # Blueprint Registration
    app.register_blueprint(auth_bp)
    app.register_blueprint(booking_bp)
    app.register_blueprint(trip_bp)
    app.register_blueprint(vehicle_bp)
    app.register_blueprint(driver_bp)
    app.register_blueprint(bus_stop_bp)
    app.register_blueprint(route_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(notifications, url_prefix='/notifications')

    # Optional payment blueprint if defined in app/routes/payment.py
    try:
        from app.routes.payment import payment_bp
        app.register_blueprint(payment_bp)
    except ImportError:
        pass

    return app