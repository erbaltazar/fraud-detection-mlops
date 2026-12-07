import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data" / "raw"

# Support local Base.csv and containerized Base.zip
BASE_DATA_PATH = (
    DATA_DIR / "Base.csv" if (DATA_DIR / "Base.csv").exists() else DATA_DIR / "Base.zip"
)

# Shared Feature Contract (matches src/features/fraud_features.py)
NUMERIC_FEATURES = ["income", "name_email_similarity"]
CATEGORICAL_FEATURES = ["payment_type", "device_os"]
FEATURE_COLUMNS = NUMERIC_FEATURES + CATEGORICAL_FEATURES
TARGET_COLUMN = "fraud_bool"

# MLflow Contract
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow-service:5000")
MLFLOW_EXPERIMENT_NAME = "fraud-detection-v2"
REGISTERED_MODEL_NAME = "fraud_xgboost_model"
MODEL_ALIAS = "production"