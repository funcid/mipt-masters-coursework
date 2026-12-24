from pathlib import Path

import joblib
import mlflow
import pandas as pd
from sklearn.datasets import load_wine
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
ARTIFACTS_DIR = ROOT / "artifacts"
MLRUNS_DIR = ROOT / "mlruns"
EXPERIMENT_NAME = "Wine Models Comparison"
RANDOM_STATE = 42


def evaluate(model, X_test, y_test) -> dict[str, float]:
    pred = model.predict(X_test)
    proba = model.predict_proba(X_test)
    return {
        "accuracy": float(accuracy_score(y_test, pred)),
        "f1_macro": float(f1_score(y_test, pred, average="macro")),
        "roc_auc_ovr": float(roc_auc_score(y_test, proba, multi_class="ovr")),
    }


def main() -> None:
    ARTIFACTS_DIR.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(MLRUNS_DIR.as_uri())
    mlflow.set_experiment(EXPERIMENT_NAME)

    data = load_wine()
    X = pd.DataFrame(data.data, columns=data.feature_names)
    y = data.target
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=RANDOM_STATE
    )

    candidates = {
        "LogisticRegression": LogisticRegression(max_iter=500, random_state=RANDOM_STATE),
        "RandomForestClassifier": RandomForestClassifier(
            n_estimators=100, random_state=RANDOM_STATE
        ),
        "GradientBoostingClassifier": GradientBoostingClassifier(random_state=RANDOM_STATE),
    }

    leaderboard = []
    for model_name, estimator in candidates.items():
        pipeline = Pipeline(
            [
                ("scaler", StandardScaler()),
                ("model", estimator),
            ]
        )
        pipeline.fit(X_train, y_train)
        metrics = evaluate(pipeline, X_test, y_test)

        artifact_path = ARTIFACTS_DIR / f"{model_name}.pkl"
        joblib.dump(pipeline, artifact_path)

        with mlflow.start_run(run_name=model_name):
            mlflow.set_tag("model_name", model_name)
            mlflow.log_params({"model_name": model_name, **estimator.get_params()})
            mlflow.log_metrics(metrics)
            mlflow.log_param("artifact_path", str(artifact_path))
            mlflow.log_artifact(str(artifact_path), artifact_path="model")
            mlflow.sklearn.log_model(pipeline, artifact_path="sklearn_model")

        leaderboard.append({"model_name": model_name, **metrics, "artifact_path": str(artifact_path)})
        print(model_name, metrics)

    leaderboard_df = pd.DataFrame(leaderboard).sort_values(
        ["accuracy", "f1_macro", "roc_auc_ovr"], ascending=False
    )
    print("\nLeaderboard:")
    print(leaderboard_df.to_string(index=False))

    best_name = leaderboard_df.iloc[0]["model_name"]
    best_pipeline = joblib.load(ARTIFACTS_DIR / f"{best_name}.pkl")
    best_path = ROOT / "best_model.pkl"
    joblib.dump(best_pipeline, best_path)
    print(f"\nBest model: {best_name}")
    print(f"Saved: {best_path}")


if __name__ == "__main__":
    main()
