import argparse
import asyncio
import json

from app.core.database import AsyncSessionLocal, engine
from app.services.valuation import create_valuation_snapshot


async def _run(ruleset: str) -> None:
    try:
        async with AsyncSessionLocal() as session:
            summary = await create_valuation_snapshot(session, ruleset=ruleset)
        print(json.dumps(summary, indent=2))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute PokéDraft valuation snapshot")
    parser.add_argument("--ruleset", default="champions-md", help="Target ruleset")
    args = parser.parse_args()
    asyncio.run(_run(args.ruleset))


if __name__ == "__main__":
    main()
