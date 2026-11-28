import asyncio
import asyncpg

async def main():
    conn = await asyncpg.connect(
        host="127.0.0.1",
        port=5432,
        user="shop",
        password="divya123",
        database="shop_test",
        timeout=10
    )

    print("Connection successful!")
    print("Query result:", await conn.fetchval("SELECT 1"))

    await conn.close()

asyncio.run(main())