import logging, math, os
from pathlib import Path
MODELS = {"Majority baseline", "Logistic regression", "Random forest", "Median baseline", "Ridge regression"}
def track(result, home):
    if os.getenv("DATAPILOT_MLFLOW") != "1": return
    try:
        from mlflow import MlflowClient
        path = Path(home).resolve()
        client = MlflowClient(tracking_uri=(path / "mlruns").as_uri())
        experiment = client.get_experiment_by_name("DataPilot comparisons")
        eid = experiment.experiment_id if experiment else client.create_experiment("DataPilot comparisons", artifact_location=(path / "mlflow_artifacts").as_uri())
        rid = client.create_run(eid).info.run_id
        try:
            client.log_param(rid, "task", result["task"] if result["task"] in ("classification", "regression") else "unknown")
            for i, (name, primary, secondary) in enumerate(result["scores"]):
                if name not in MODELS: continue
                client.log_param(rid, f"model_{i}", name)
                if math.isfinite(primary): client.log_metric(rid, f"model_{i}_primary", primary)
                if math.isfinite(secondary): client.log_metric(rid, f"model_{i}_secondary", secondary)
        except Exception:
            client.set_terminated(rid, "FAILED")
            raise
        else:
            client.set_terminated(rid, "FINISHED")
    except Exception:
        logging.getLogger(__name__).warning("MLflow tracking failed; comparison remains available.")