import argparse
import asyncio
import json
from pathlib import Path

from app.core.config import ROOT_DIR
from app.core.database import AsyncSessionLocal, engine
from app.services.ingestion import ingest_dataset


async def _run(source_dir: Path) -> None:
    try:
        async with AsyncSessionLocal() as session:
            summary = await ingest_dataset(session, source_dir)
        print(json.dumps(summary, indent=2))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest PokéDraft pokemon-data release")
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT_DIR / "data" / "source" / "pokemon-data",
        help="Path to pokemon-data directory",
    )
    args = parser.parse_args()
    asyncio.run(_run(args.source))


if __name__ == "__main__":
    main()
