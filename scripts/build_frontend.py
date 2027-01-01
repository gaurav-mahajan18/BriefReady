"""Copy frontend source into the deployable public directory."""

from pathlib import Path
import shutil


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCE = PROJECT_ROOT / "frontend"
DESTINATION = PROJECT_ROOT / "public"


def build() -> None:
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for source_path in SOURCE.rglob("*"):
        if source_path.is_dir():
            continue
        relative_path = source_path.relative_to(SOURCE)
        destination_path = DESTINATION / relative_path
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, destination_path)


if __name__ == "__main__":
    build()
