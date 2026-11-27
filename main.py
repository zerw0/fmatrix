#!/usr/bin/env python3
"""
FMatrix - Matrix Bot for Last.fm Stats and Leaderboards
"""

import argparse
import asyncio
import logging
import logging.handlers
import signal
import sys
import time
from pathlib import Path

from bot import FMatrixBot

logger = logging.getLogger(__name__)


async def health_check_loop(health_dir: Path):
    """Periodically write health status to file for Docker healthcheck."""
    health_dir.mkdir(parents=True, exist_ok=True)
    health_file = health_dir / 'health'

    while True:
        try:
            health_file.write_text(str(time.time()), encoding="utf-8")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"Health check write failed: {e}")
        await asyncio.sleep(30)


def _parse_args():
    parser = argparse.ArgumentParser(description="FMatrix - Matrix Bot for Last.fm Stats")
    parser.add_argument(
        "--config",
        "-c",
        type=Path,
        default=None,
        metavar="FILE",
        help="Path to .env-format config file (values override environment variables)",
    )
    return parser.parse_args()


async def main(config_path=None):
    """Main entry point for the bot."""
    bot = FMatrixBot(config_path=config_path)
    data_dir = Path(bot.config.db_path).parent
    logging.basicConfig(
        level=bot.config.log_level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.handlers.RotatingFileHandler(
                data_dir / "fmatrix.log", maxBytes=10 * 1024 * 1024, backupCount=3
            ),
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )
    # HTTP debug logging may include authentication URLs and access tokens.
    for name in ("aiohttp", "nio", "spotipy", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logger.info("Starting FMatrix bot...")
    health_task = asyncio.create_task(health_check_loop(data_dir))
    run_started = False
    try:
        await bot.init_db()
        run_started = True
        if await bot.run() is False:
            raise SystemExit(1)
    except Exception:
        logger.exception("Fatal bot error")
        raise SystemExit(1)
    finally:
        health_task.cancel()
        await asyncio.gather(health_task, return_exceptions=True)
        if not run_started:
            await bot.close()


async def _run_with_signals(config_path):
    """Allow Docker and systemd SIGTERM to run async cleanup."""
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    handles_sigterm = sys.platform != "win32"
    if handles_sigterm:
        loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        await main(config_path=config_path)
    except asyncio.CancelledError:
        logger.info("Bot shutdown requested")
    finally:
        if handles_sigterm:
            loop.remove_signal_handler(signal.SIGTERM)


def run():
    """Entry point for the fmatrix console script."""
    args = _parse_args()
    asyncio.run(_run_with_signals(config_path=args.config))


if __name__ == "__main__":
    run()
