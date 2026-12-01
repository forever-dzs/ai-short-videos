"""Maintenance 独立进程入口。"""

import asyncio

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.tasks.maintenance import MaintenanceRunner


async def main() -> None:
    configure_logging()
    await MaintenanceRunner(get_settings()).run_forever()


if __name__ == "__main__":
    asyncio.run(main())
