import sys
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

DATA_ROOT = Path("/data").resolve()


def backup(destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    try:
        with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
            for file_path in DATA_ROOT.rglob("*"):
                if file_path.is_file():
                    archive.write(file_path, file_path.relative_to(DATA_ROOT).as_posix())
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def restore(source: Path) -> None:
    with ZipFile(source) as archive:
        for member in archive.infolist():
            relative = PurePosixPath(member.filename)
            target = (DATA_ROOT / Path(*relative.parts)).resolve()
            if relative.is_absolute() or ".." in relative.parts or target != DATA_ROOT and DATA_ROOT not in target.parents:
                raise ValueError("Archive contains an invalid path")
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as reader, target.open("wb") as writer:
                    writer.write(reader.read())


if __name__ == "__main__":
    action, archive_path = sys.argv[1], Path(sys.argv[2])
    if action == "backup":
        backup(archive_path)
    elif action == "restore":
        restore(archive_path)
    else:
        raise SystemExit("usage: data_archive.py backup|restore /backup/archive.zip")
