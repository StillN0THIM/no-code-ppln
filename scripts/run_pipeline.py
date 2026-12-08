from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
from backend.app.main import PipelineRunResult, build_runner
from pipeline_schema.models import PipelineConfig
def load_config(path:Path) -> PipelineConfig:
    raw = json.loads(path.read_text())
    return PipelineConfig(**raw)

def summarize(result: PipelineRunResult) -> str:
    lines = [f"Pipeline:{result.pipeline_id}"]
    
    if result.stopped_at:
        lines.append(f"Stopped at {result.stopped_at}")
        lines.extend(f" -{error}" for error in result.errors)
        return "\n".join(lines)
    
    if result.evaluation:
        lines.append(
            f"Evaluation: {result.evaluation.metric_name}={result.evaluation.metric_value:.4f} "
            f"(threshold={result.evaluation.threshold}, passed={result.evaluation.passed})"
        )
        
    if result.registry:
        if result.registry.registered:
            lines.append(f"Registered: {result.registry.model_name} v{result.registry.version}")
        else:
            lines.append(f"Not registered: {result.registry.skipped_reason}")
    return "\n".join(lines)

def succeeded(result: PipelineRunResult) -> bool:
    if result.stopped_at:
        return False
    if result.evaluation and not result.evaluation.passed:
        return False
    if result.registry and not result.registry.registered:
        return False
    return True

def parse_args() -> argparse.Namespace:
    parse = argparse.ArgumentParser(description="run a pipeline config thorough the orchestrator engine (CI entry point) ")
    parse.add_argument("config_path",type=Path)
    return parse.parse_args()

def main() -> None:
    args = parse_args()
    config = load_config(args.config_path)
    runner = build_runner()
    result = runner.run(config)
    
    print(summarize(result))
    
    if not succeeded(result):
        sys.exit(1)

if __name__ == "__main__":
    main()