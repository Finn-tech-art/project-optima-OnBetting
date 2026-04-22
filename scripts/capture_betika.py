import asyncio
import json
from scraper.betika import scrape_betika_highlights, browser_manager

async def main():
    await browser_manager.start()
    try:
        data = await scrape_betika_highlights()
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    finally:
        await browser_manager.stop()

if __name__ == "__main__":
    asyncio.run(main())
