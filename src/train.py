import mlflow
import mlflow.sklearn
from mlflow import MlflowClient
from mlflow.models import infer_signature
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.metrics import average_precision_score, classification_report, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier

from src.config import (
    CATEGORICAL_FEATURES,
    FEATURE_COLUMNS,
    MLFLOW_EXPERIMENT_NAME,
    MLFLOW_TRACKING_URI,
    MODEL_ALIAS,
    NUMERIC_FEATURES,
    REGISTERED_MODEL_NAME,
)


def build_pipeline(scale_pos_weight: float) -> Pipeline:
    """Bundles text encoding + XGBoost into one self-contained model."""
    preprocessor = ColumnTransformer(
        transformers=[
            ("num", "passthrough", NUMERIC_FEATURES),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ],
        remainder="drop",
    )

    classifier = XGBClassifier(
        n_estimators=100,
        max_depth=6,
        learning_rate=0.1,
        scale_pos_weight=scale_pos_weight,
        tree_method="hist",
        random_state=42,
        eval_metric="aucpr",
    )

    return Pipeline(steps=[("preprocessor", preprocessor), ("classifier", classifier)])


def train_and_register(
    X_train: pd.DataFrame,
    X_test: pd.DataFrame,
    y_train: pd.Series,
    y_test: pd.Series,
    promote_to_production: bool = True,
) -> str:
    # Keep only the 4 shared features and enforce clean data types
    X_train = X_train[FEATURE_COLUMNS].copy()
    X_test = X_test[FEATURE_COLUMNS].copy()
    for col in NUMERIC_FEATURES:
        X_train[col] = X_train[col].astype("float64")
        X_test[col] = X_test[col].astype("float64")
    for col in CATEGORICAL_FEATURES:
        X_train[col] = X_train[col].astype("string").fillna("unknown")
        X_test[col] = X_test[col].astype("string").fillna("unknown")

    neg_count = int((y_train == 0).sum())
    pos_count = int((y_train == 1).sum())
    scale_weight = neg_count / pos_count

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    mlflow.set_experiment(MLFLOW_EXPERIMENT_NAME)

    with mlflow.start_run():
        pipeline = build_pipeline(scale_weight)
        pipeline.fit(X_train, y_train)

        y_pred = pipeline.predict(X_test)
        y_prob = pipeline.predict_proba(X_test)[:, 1]

        roc_auc = float(roc_auc_score(y_test, y_prob))
        pr_auc = float(average_precision_score(y_test, y_prob))

        mlflow.log_params(
            {
                "features": ",".join(FEATURE_COLUMNS),
                "n_estimators": 100,
                "max_depth": 6,
                "learning_rate": 0.1,
                "scale_pos_weight": round(scale_weight, 4),
            }
        )
        mlflow.log_metrics({"roc_auc": roc_auc, "pr_auc": pr_auc})

        print(f"ROC-AUC: {roc_auc:.4f} | PR-AUC: {pr_auc:.4f}")
        print(classification_report(y_test, y_pred, digits=4))

        # Tell MLflow this model returns fraud probabilities, not just 0 or 1
        input_example = X_test.head(5)
        signature = infer_signature(input_example, pipeline.predict_proba(input_example))

        model_info = mlflow.sklearn.log_model(
            sk_model=pipeline,
            name="fraud_model",
            input_example=input_example,
            signature=signature,
            pyfunc_predict_fn="predict_proba",
            serialization_format="cloudpickle",
            registered_model_name=REGISTERED_MODEL_NAME,
        )

        # Tag this uploaded model version as @production so the API knows which one to load
        if promote_to_production:
            client = MlflowClient()
            versions = client.search_model_versions(f"name='{REGISTERED_MODEL_NAME}'")
            latest_version = max(int(v.version) for v in versions)
            client.set_registered_model_alias(
                name=REGISTERED_MODEL_NAME,
                alias=MODEL_ALIAS,
                version=str(latest_version),
            )
            print(f"Assigned alias '@{MODEL_ALIAS}' to {REGISTERED_MODEL_NAME} v{latest_version}")

        return model_info.model_uri