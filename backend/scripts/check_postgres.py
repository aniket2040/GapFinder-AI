import asyncio

import asyncpg


async def main() -> None:
    connection = await asyncpg.connect(
        user="gapfinder",
        password="gapfinder",
        database="gapfinder",
        host="127.0.0.1",
        port=5433,
    )
    try:
        print(await connection.fetchval("SELECT 1"))
        print(await connection.fetchval("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
    finally:
        await connection.close()


asyncio.run(main())
