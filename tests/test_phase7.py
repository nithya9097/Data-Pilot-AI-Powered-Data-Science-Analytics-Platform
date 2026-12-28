import os, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from backend.tracking import track

class TrackingTests(unittest.TestCase):
    def test_disabled(self):
        client = MagicMock()
        with patch.dict(os.environ, {"DATAPILOT_MLFLOW": "0"}), patch.dict(sys.modules, {"mlflow": types.SimpleNamespace(MlflowClient=client)}):
            track({}, ".")
        client.assert_not_called()
    def test_enabled_allowlist(self):
        client = MagicMock()
        client.get_experiment_by_name.return_value = types.SimpleNamespace(experiment_id="1")
        client.create_run.return_value.info.run_id = "run"
        factory = MagicMock(return_value=client)
        result = {"task": "classification", "target": "SECRET", "features": ["SECRET"], "scores": [("Logistic regression", 0.8, float("nan")), ("SECRET", 0.2, 0.3)]}
        with patch.dict(os.environ, {"DATAPILOT_MLFLOW": "1"}), patch.dict(sys.modules, {"mlflow": types.SimpleNamespace(MlflowClient=factory)}):
            track(result, ".")
        client.log_metric.assert_called_once_with("run", "model_0_primary", 0.8)
        client.set_terminated.assert_called_once_with("run", "FINISHED")
        self.assertNotIn("SECRET", str(client.mock_calls))
        self.assertEqual(factory.call_args.kwargs["tracking_uri"], (Path(".").resolve() / "mlruns").as_uri())
        client.log_param.assert_any_call("run", "model_0", "Logistic regression")
    def test_failure_is_nonfatal(self):
        client = MagicMock()
        client.get_experiment_by_name.return_value = types.SimpleNamespace(experiment_id="1")
        client.create_run.return_value.info.run_id = "run"
        client.log_param.side_effect = RuntimeError("SECRET")
        factory = MagicMock(return_value=client)
        with patch.dict(os.environ, {"DATAPILOT_MLFLOW": "1"}), patch.dict(sys.modules, {"mlflow": types.SimpleNamespace(MlflowClient=factory)}):
            with self.assertLogs("backend.tracking", level="WARNING") as logs:
                track({"task": "classification", "scores": []}, ".")
        client.set_terminated.assert_called_once_with("run", "FAILED")
        self.assertNotIn("SECRET", str(logs.output))
    def test_real_local_store(self):
        import importlib.util
        if importlib.util.find_spec("mlflow") is None:
            self.skipTest("MLflow is optional")
        from mlflow import MlflowClient
        from pathlib import Path
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {"DATAPILOT_MLFLOW": "1"}):
            result = {"task": "classification", "target": "SECRET", "features": ["SECRET"], "scores": [("Logistic regression", 0.8, 0.7)]}
            track(result, home)
            client = MlflowClient(tracking_uri=(Path(home).resolve() / "mlruns").as_uri())
            experiment = client.get_experiment_by_name("DataPilot comparisons")
            self.assertIsNotNone(experiment)
            runs = client.search_runs([experiment.experiment_id])
            self.assertEqual(len(runs), 1)
            run = runs[0]
            self.assertEqual(run.info.status, "FINISHED")
            self.assertEqual(run.data.metrics["model_0_primary"], 0.8)
            self.assertNotIn("SECRET", str(run.data.params))
            self.assertEqual(client.list_artifacts(run.info.run_id), [])
