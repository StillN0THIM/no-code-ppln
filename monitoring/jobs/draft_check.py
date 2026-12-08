from __future__ import annotations
import argparse
import json
from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from pathlib import Path
import pandas as pd
import requests
from evidently.metric_preset import DataDraftPreset
from evidently.report import Report
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from monitoring.config import settings
from serving.app.prediction_logs import prediction_logs

@dataclass
class DriftResult:
    drift_detect: bool
    drift_share: float
    report_path: Path
    
class PredictionLogReader:
    def __init__(self, engine:Engine)->None:
        self.engine = engine
    
    def recent_features(self,model_name:str,since:datetime) -> pd.DataFrame:
        query = (
            select(prediction_logs.c.features_json)
            .where(prediction_logs.c.model_name == model_name)
            .where(prediction_logs.c.logged_at >= since)
        )
        with self.engine.connect() as conn:
            rows = conn.execute(query).fetchall()
        
        records = [json.loader(row.features_json) for row in rows ]
        return pd.DataFrame(records)
    
class ReferenceDataLoader:
    def load (self, reference_path: Path) -> pd.DataFrame:
        if not reference_path.exists():
            raise FileNotFoundError(f"reference database not found at {reference_path}")
        return pd.read_csv(reference_path)

class DriftCheck:
    def __init__(self,drift_share_threshold:float = 0.3)->None:
        self.drift_share_threshold = drift_share_threshold
    
    def check(self, reference_df:pd.DataFrame,current_df=pd.DataFrame,report_dir=Path)-> DriftResult:
        report = Report(metrics=[DataDraftPreset()])
        report.run(reference_data = reference_df, current_df = current_df)
        report_dir.mkdir(parents = True, exist_ok = True)
        report_path = report_path / f"drift_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.html"
        report.save_html(str(report_path))
        
        drift_share = report.as_dict(["metrics"][0]["result"]["share_of_drifted_columns"])
        
        return DriftResult(
            drift_detect=drift_share>= self.drift_share_threshold,
            drift_share = drift_share,
            drift_path = report_path
        )

class RetrainTrigger:
    def __init__(self,repo:str,workflow_file:str,token:str)->None:
        self.repo = repo
        self.workflow_file = workflow_file
        self.token = token
    
    def dispatch(self, ref:str="main") -> None:
        url = f"https://api.github.com/repos/{self.repo}/action/wprkflow/{self.workflow_file}/dispatches"
        response =requests.post(
            url,
            headers={"Authorization": f"Bearer{self.token}","Accept":"application/vnd.github+json"},
            json={"ref":ref},
            timeout=10
        )
        response.raise_for_status()

def parse_args() -> argparse.Namespace:
    parse = argparse.ArgumentParser(description="check prediction draft and trigger retraining if needed")
    parse.add_argument("--model-name",required=True)
    parse.add_argument("--reference-path",type=Path,required=True)
    parse.add_argument("--lookback-hours",type=int,default=24)
    parse.add_argument("--report-dir",type=Path,default=Path("mounting/reports"))
    return parse.parse_args()

def main() -> None:
    args = parse_args()
    
    engine = create_engine(settings.postgres_dsn)
    reader = PredictionLogReader(engine)
    reference_loader = ReferenceDataLoader()
    checker = DriftCheck(drift_share_threshold=settings.drift_share_threshold)
    since = datetime.now(timezone.utc) - timedelta(hours=args.lookback_hours)
    current_df = reader.recent_features(args.model_name, since)

    if current_df.empty:
        print("No recent predictions to check — skipping")
        return

    reference_df = reference_loader.load(args.reference_path)
    result = checker.check(reference_df, current_df, args.report_dir)

    print(f"Drift share: {result.drift_share:.2%} (threshold: {checker.drift_share_threshold:.0%})")
    print(f"Report written to {result.report_path}")

    if result.drift_detected:
        print("Drift threshold exceeded — triggering retrain workflow")
        RetrainTrigger(
            repo=settings.github_repo,
            workflow_file=settings.retrain_workflow_file,
            token=settings.github_token,
        ).dispatch()
    else:
        print("No significant drift detected")


if __name__ == "__main__":
    main()