import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{BASE_DIR / 'data' / 'msp_s3.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    MSP_ADMIN_USERNAME = os.environ.get("MSP_ADMIN_USERNAME", "admin")
    MSP_ADMIN_PASSWORD = os.environ.get("MSP_ADMIN_PASSWORD", "changeme")

    S3_STORAGE_LENS_REGION = os.environ.get("S3_STORAGE_LENS_REGION", "us-east-1")
    S3_STORAGE_LENS_CONFIG_ID = os.environ.get("S3_STORAGE_LENS_CONFIG_ID")

    APP_NAME = os.environ.get("APP_NAME", "S3 Lifecycle Manager")
    MSP_ORG_NAME = os.environ.get("MSP_ORG_NAME", "Your MSP")
