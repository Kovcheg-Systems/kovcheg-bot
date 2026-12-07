import asyncio
import logging

from .config import Config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


async def main() -> None:
    cfg = Config.from_env()
    tasks = []
    if cfg.token:
        from .telegram_app import run as run_telegram
        tasks.append(run_telegram(cfg))
    if cfg.max_token:
        from .max_app import run as run_max
        tasks.append(run_max(cfg))
    await asyncio.gather(*tasks)


asyncio.run(main())
