import os
from contextlib import asynccontextmanager
import mlflow.pyfunc
from fastapi import FastAPI, HTTPException
from feast import FeatureStore
from pydantic import BaseModel

from src.config import (
    CATEGORICAL_FEATURES,
    FEATURE_COLUMNS,
    MLFLOW_TRACKING_URI,
    MODEL_ALIAS,
    NUMERIC_FEATURES,
    REGISTERED_MODEL_NAME,
)
from src.tasks import generate_fraud_explanation

store = None
model = None


def load_production_model():
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    model_uri = f"models:/{REGISTERED_MODEL_NAME}@{MODEL_ALIAS}"
    return mlflow.pyfunc.load_model(model_uri)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global store, model

    feast_repo_path = os.path.join(os.path.dirname(__file__), "features")
    try:
        store = FeatureStore(repo_path=feast_repo_path)
        print("Feast Feature Store initialized successfully.")
    except Exception as e:
        print(f"Feast initialization warning: {e}")

    try:
        model = load_production_model()
        print(f"Model loaded: models:/{REGISTERED_MODEL_NAME}@{MODEL_ALIAS}")
    except Exception as e:
        print(f"Warning: Model not loaded on boot: {e}")

    yield
    print("Shutting down API...")


app = FastAPI(title="Fraud Detection API", version="2.1.0", lifespan=lifespan)


class TransactionRequest(BaseModel):
    transaction_id: str


@app.post("/predict")
def predict(request: TransactionRequest):
    if model is None or store is None:
        raise HTTPException(
            status_code=503, detail="Model or Feature Store not initialized."
        )

    try:
        feast_response = store.get_online_features(
            features=[f"transaction_features:{col}" for col in FEATURE_COLUMNS],
            entity_rows=[{"transaction_id": request.transaction_id}],
        )
        feature_df = feast_response.to_df()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Feast retrieval failed: {e}")

    try:
        model_input_df = feature_df[FEATURE_COLUMNS].copy()
        if model_input_df[NUMERIC_FEATURES].isna().any().any():
            raise HTTPException(
                status_code=404,
                detail=f"No online features found for transaction_id={request.transaction_id}",
            )

        for col in NUMERIC_FEATURES:
            model_input_df[col] = model_input_df[col].astype("float64")
        for col in CATEGORICAL_FEATURES:
            model_input_df[col] = model_input_df[col].astype("string").fillna("unknown")

        # predict_proba returns [[prob_legit, prob_fraud]]
        probabilities = model.predict(model_input_df)
        prob = float(probabilities[0][1])
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Inference failed: {e}")

    xai_queued = False
    if prob > 0.85:
        try:
            generate_fraud_explanation(
                request.transaction_id,
                prob,
                model_input_df.iloc[0].to_dict(),
            )
            xai_queued = True
        except Exception as e:
            # Never fail primary fraud inference if the async XAI queue is unavailable
            print(f"Warning: Failed to enqueue XAI task for {request.transaction_id}: {e}")

    return {
        "transaction_id": request.transaction_id,
        "fraud_probability": prob,
        "xai_queued": xai_queued,
    }