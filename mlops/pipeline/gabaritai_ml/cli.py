"""Command-line interface shared by Colab and the local GPU runtime."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .config import load_config
from .dataset import validate_dataset
from .storage import export_run, import_run, sha256_file
from .training import _bind_dataset, _check_run, _ensure_run, _record_run_environment, evaluate, prepare, train, validate_environment


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gabaritai-ml", description="Pipeline compartilhada de MLOps")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "prepare", "train", "resume", "evaluate", "export", "import"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--dataset", type=Path, help="Sobrescreve apenas o caminho do dataset")
        command.add_argument("--output", type=Path, help="Sobrescreve apenas a raiz de resultados")
        command.add_argument("--device", choices=("auto", "cpu", "0"), help="Sobrescreve apenas o dispositivo")
        command.add_argument("--checkpoint-store", type=Path, help="Diretório persistente de checkpoints, como Google Drive")
        if name in {"train", "resume", "evaluate", "export", "import"}:
            command.add_argument("--stage", choices=("all", "stage1", "stage2", "five_class"), required=name in {"resume", "evaluate", "export", "import"}, default="all")
        if name == "evaluate":
            command.add_argument("--split", choices=("val", "test"), required=True)
            command.add_argument("--checkpoint", type=Path)
            command.add_argument("--cpu-smoke", action="store_true")
        if name in {"export", "import"}:
            command.add_argument("--bundle", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = _config(args)
    run_dir = Path(config["output"]) / config["run_id"]
    if args.command == "resume" and args.stage == "all":
        raise ValueError("Retome uma etapa explicitamente: --stage stage1, stage2 ou five_class")
    if args.command in {"evaluate", "export", "import"} and args.stage == "all":
        raise ValueError("Selecione uma etapa explicitamente")
    if config["workflow"] == "two_stage" and args.command in {"evaluate", "export", "import"} and args.stage == "five_class":
        raise ValueError("workflow=two_stage não possui estágio five_class")
    if config["workflow"] == "five_class" and args.command in {"evaluate", "export", "import"} and args.stage != "five_class":
        raise ValueError("workflow=five_class aceita apenas --stage five_class")
    if args.command == "validate":
        dataset = validate_dataset(Path(config["dataset"]))
        environment = validate_environment(config)
        _print({"dataset": dataset, "environment": environment})
    elif args.command == "prepare":
        _print(prepare(config))
    elif args.command == "train":
        train(config, stage=args.stage)
    elif args.command == "resume":
        train(config, stage=args.stage, resume=True)
    elif args.command == "evaluate":
        _print(evaluate(config, args.stage, args.split, args.checkpoint, args.cpu_smoke))
    elif args.command == "export":
        _check_run(config, run_dir)
        _bind_dataset(config, run_dir)
        _record_run_environment(run_dir, validate_environment(config))
        dataset_hash = validate_dataset(Path(config["dataset"]))["dataset_sha256"]
        output = export_run(run_dir / args.stage, args.bundle, config, dataset_hash, args.stage)
        _print({"bundle": str(output), "sha256": sha256_file(output)})
    elif args.command == "import":
        _ensure_run(config, run_dir)
        if not (run_dir / "dataset-manifest.json").is_file():
            prepare(config)
        _bind_dataset(config, run_dir)
        dataset_hash = validate_dataset(Path(config["dataset"]))["dataset_sha256"]
        environment = validate_environment(config)
        _record_run_environment(run_dir, environment)
        import_run(
            args.bundle,
            run_dir / args.stage,
            config,
            dataset_hash,
            args.stage,
            current_environment=environment,
        )
        _print({"imported_stage": args.stage, "resume_checkpoint": str(run_dir / args.stage / "weights" / "last.pt")})
    return 0


def _config(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config(args.config)
    for option, field in (("dataset", "dataset"), ("output", "output")):
        value = getattr(args, option, None)
        if value is not None:
            config[field] = str(value.expanduser().resolve())
    device = getattr(args, "device", None)
    if device is not None:
        config["runtime"]["device"] = device
    store = getattr(args, "checkpoint_store", None)
    if store is not None:
        config["runtime"]["checkpoint_store"] = str(store.expanduser().resolve())
    return config


def _print(value: dict[str, Any]) -> None:
    print(json.dumps(value, indent=2, sort_keys=True, default=str))
