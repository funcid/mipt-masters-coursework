from pathlib import Path

import joblib
import pandas as pd
from fastapi import FastAPI
from pydantic import BaseModel, Field

MODEL_PATH = Path(__file__).with_name("best_model.pkl")
CLASS_NAMES = ["class_0", "class_1", "class_2"]

app = FastAPI(title="Wine classifier")
model = joblib.load(MODEL_PATH)


class WineSample(BaseModel):
    alcohol: float
    malic_acid: float
    ash: float
    alcalinity_of_ash: float
    magnesium: float
    total_phenols: float
    flavanoids: float
    nonflavanoid_phenols: float
    proanthocyanins: float
    color_intensity: float
    hue: float
    od280_od315_of_diluted_wines: float = Field(alias="od280/od315_of_diluted_wines")
    proline: float

    model_config = {"populate_by_name": True}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/predict")
def predict(sample: WineSample):
    row = sample.model_dump(by_alias=True)
    X = pd.DataFrame([row])
    prediction = int(model.predict(X)[0])
    proba = model.predict_proba(X)[0]
    return {
        "prediction": prediction,
        "class_name": CLASS_NAMES[prediction],
        "probabilities": {
            CLASS_NAMES[i]: round(float(proba[i]), 4) for i in range(len(CLASS_NAMES))
        },
    }
