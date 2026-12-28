# Phase 7: Local tracking, container and CI

## MLflow
Tracking is disabled by default. With the optional dependency installed and DATAPILOT_MLFLOW=1, model comparison records the task, allowlisted model names and finite aggregate scores in DATAPILOT_HOME/mlruns (default: .datapilot). It does not log datasets, target or feature names, or model artifacts. Aggregate scores can still be sensitive; protect the local store. Tracking failure is nonfatal to comparison.

For Python 3.12, install `python -m pip install -r backend/mlflow.txt`, set DATAPILOT_MLFLOW=1, then start the app as usual. Unset it to disable tracking. No remote tracking server is configured.

## Container
With a running Docker daemon, run `docker compose -f compose.app.yaml up --build` from the project root and open http://127.0.0.1:8000/studio/. The service binds to host loopback, runs one worker as a non-root user, and persists data in a named volume. `docker compose -f compose.app.yaml down` stops it without deleting the volume. Back up the volume before removal.

To include and enable MLflow in the container, set INSTALL_MLFLOW=true and DATAPILOT_MLFLOW=1 in the shell before running Compose with --build. Both default to off. Rebuild when changing the install flag. Do not expose this local-first service or its data volume publicly.

## CI
The GitHub Actions workflow runs the phase and studio tests, installs optional MLflow for a local-store test, builds the frontend and builds and smokes the container. It does not publish an image or deploy. Local verification without MLflow skips the real-store test; a Docker daemon is required to verify the image.

The comparison trains candidate models and evaluates them on a held-out split. Tracking records aggregate scores only; it does not save model artifacts.