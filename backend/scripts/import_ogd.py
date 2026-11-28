"""Import the OGD National Hospital Directory CSV (data.gov.in) into ogd_hospitals.

    python -m scripts.import_ogd path/to/hospital_directory.csv

Column names vary between releases, so they are matched loosely.
Existing rows are replaced.
"""

import asyncio
import csv
import sys

from sqlalchemy import delete

from app.db import SessionLocal, create_all
from app.models import OgdHospital


def pick(row: dict, *names: str) -> str:
    for key, val in row.items():
        k = (key or "").lower().replace(" ", "_")
        if any(n in k for n in names):
            return (val or "").strip()
    return ""


async def main(path: str) -> None:
    await create_all()
    async with SessionLocal() as db:
        await db.execute(delete(OgdHospital))
        n = 0

        with open(path, encoding="utf-8-sig", errors="replace") as f:  # noqa: ASYNC230
            for row in csv.DictReader(f):
                name = pick(row, "hospital_name", "name")
                if not name:
                    continue
                pin = "".join(c for c in pick(row, "pincode", "pin") if c.isdigit())[:6] or None
                db.add(
                    OgdHospital(
                        name=name[:200],
                        state=pick(row, "state")[:60],
                        district=pick(row, "district")[:80],
                        pincode=pin,
                        address=pick(row, "address")[:300],
                        phone=pick(row, "telephone", "phone", "mobile")[:40] or None,
                    )
                )
                n += 1
        await db.commit()
    print(f"Imported {n} hospitals")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
