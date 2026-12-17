from decimal import Decimal
import os
from dotenv import load_dotenv


BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(BACKEND_DIR)
load_dotenv(os.path.join(BACKEND_DIR, ".env"))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "ourSecretKey")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", SECRET_KEY)
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY")
    PAYSTACK_FALLBACK_EMAIL = os.getenv(
        "PAYSTACK_FALLBACK_EMAIL",
        os.getenv("PAYSTACK_TEST_EMAIL", "passenger@example.com"),
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Distance-based shuttle pricing defaults (NGN)
    FARE_BASE_AMOUNT = Decimal(os.getenv("FARE_BASE_AMOUNT", "500.00"))
    FARE_PER_KM = Decimal(os.getenv("FARE_PER_KM", "150.00"))
    FARE_MIN_AMOUNT = Decimal(os.getenv("FARE_MIN_AMOUNT", "1000.00"))