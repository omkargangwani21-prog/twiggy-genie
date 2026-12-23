import hashlib
import json
import os
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Annotated, get_args
from zipfile import ZipFile

from pydantic import Field

from backend.app.contract import Allergen, City, DishId, RestaurantId, Rupees, Spice, StrictModel, VegType, to_paise
from backend.app.db import dishes, restaurants, transaction, upsert


DATASET_URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
DATASET_SHA256 = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"


class SeedRestaurant(StrictModel):
    id: RestaurantId
    name: str
    city: City
    cuisine: str
    description: str
    lat: Annotated[float, Field(ge=-90, le=90)]
    lng: Annotated[float, Field(ge=-180, le=180)]
    rating: Annotated[float, Field(ge=0, le=5)]
    open_hours: str
    is_open: bool
    price_band: Annotated[int, Field(ge=1, le=4)]


class SeedDish(StrictModel):
    id: DishId
    restaurant_id: RestaurantId
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: Spice
    allergens: list[Allergen]
    price: Rupees
    prep_minutes: Annotated[int, Field(ge=0)]
    rating: Annotated[float, Field(ge=0, le=5)]


def load_dataset(path: Path):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != DATASET_SHA256:
            raise ValueError("Dataset checksum differs from the official Twiggy Genie v1 ZIP.")
        source.seek(0)
        with ZipFile(source) as archive:
            def read(name):
                return json.loads(archive.read(f"twiggy_genie_v1/{name}.json"))

            venues = [SeedRestaurant.model_validate(row, strict=True) for row in read("restaurants")]
            menu = [
                SeedDish.model_validate({**row, "price": Decimal(str(row["price"]))}, strict=True)
                for row in read("dishes")
            ]
            intents = read("intents")

    venue_ids = {row.id for row in venues}
    dish_ids = {row.id for row in menu}
    expected_venues = {f"R{i:03}" for i in range(1, 121)}
    expected_dishes = {f"D{i:04}" for i in range(1, 3001)}
    if len(venues) != 120 or venue_ids != expected_venues or {row.city for row in venues} != set(get_args(City)):
        raise ValueError("Restaurant count, identities or cities differ from the v1 contract.")
    if len(menu) != 3000 or dish_ids != expected_dishes or Counter(row.restaurant_id for row in menu) != dict.fromkeys(venue_ids, 25):
        raise ValueError("Dish count, identities or restaurant references differ from the v1 contract.")
    if sum(row.spice_level == 0 for row in menu) != 430 or sum(not row.is_open for row in venues) != 9:
        raise ValueError("Zero-spice or closed restaurant count differs from the v1 contract.")
    if len(intents) != 40 or len({row["text"] for row in intents}) != 13:
        raise ValueError("Intent counts differ from the v1 contract.")
    return venues, menu, intents


def seed_catalogue(connection, path: Path):
    venues, menu, intents = load_dataset(path)
    venue_rows = [row.model_dump() for row in venues]
    menu_rows = [{**row.model_dump(exclude={"price"}), "price_paise": to_paise(row.price)} for row in menu]

    for table, rows in ((restaurants, venue_rows), (dishes, menu_rows)):
        statement = upsert(connection, table)
        connection.execute(
            statement.on_conflict_do_update(
                index_elements=[table.c.id],
                set_={column.name: statement.excluded[column.name] for column in table.c if column.name != "id"},
            ),
            rows,
        )
    return {"restaurants": len(venues), "dishes": len(menu), "intents": len(intents)}


def seed_database(engine, path=None):
    path = Path(path or os.getenv("TWIGGY_DATASET", "data/twiggy_genie_v1.zip"))
    with transaction(engine, write=True) as connection:
        return seed_catalogue(connection, path)
