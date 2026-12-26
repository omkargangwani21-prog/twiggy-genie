from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator


City = Literal["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"]
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
VegType = Literal["veg", "egg", "nonveg"]
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
Rupees = Annotated[Decimal, Field(ge=0, le=999_999, decimal_places=2, allow_inf_nan=False)]
Amount = Annotated[float, Field(ge=0)]
Version = Annotated[int, Field(ge=0)]
Quantity = Annotated[int, Field(ge=1, le=99)]
Spice = Annotated[int, Field(ge=0, le=5)]
SearchText = Annotated[str, Field(min_length=1, max_length=100)]
RestaurantId = Annotated[str, Field(pattern=r"^R[0-9]{3}$")]
DishId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
OpaqueId = Annotated[str, Field(min_length=1, max_length=128)]


def normalize_allergen(value):
    if isinstance(value, str):
        value = value.strip().casefold().replace(" ", "_").replace("-", "_")
        return {
            "milk": "dairy", "peanuts": "peanut", "eggs": "egg",
            "tree_nuts": "tree_nut", "wheat": "gluten", "soybeans": "soy",
        }.get(value, value)
    return value


def to_paise(value: Decimal | None) -> int | None:
    return None if value is None else int(value * 100)


def from_paise(value: int | None) -> float | None:
    return None if value is None else value / 100


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvalProfile(StrictModel):
    diet: Diet
    city: City
    allergens: Annotated[list[Annotated[Allergen, BeforeValidator(normalize_allergen)]], Field(max_length=12)]
    budget: Rupees | None = None

    @field_validator("allergens")
    @classmethod
    def unique_allergens(cls, values):
        return sorted(set(values))


class EvalToken(StrictModel):
    token: str


class Empty(StrictModel):
    pass


class Search(StrictModel):
    city: City | None = None
    query: SearchText | None = None
    cuisine: SearchText | None = None
    veg_only: bool | None = None
    max_price: Rupees | None = None
    min_rating: Annotated[float, Field(ge=0, le=5)] | None = None
    max_eta_minutes: Annotated[int, Field(ge=1, le=300)] | None = None
    cursor: RestaurantId | None = None
    limit: Annotated[int, Field(ge=1, le=50)] = 20


class Menu(StrictModel):
    restaurant_id: RestaurantId
    query: SearchText | None = None
    max_price: Rupees | None = None
    min_spice: Spice | None = None
    max_spice: Spice | None = None
    cursor: DishId | None = None

    @model_validator(mode="after")
    def check_range(self):
        if self.min_spice is not None and self.max_spice is not None and self.min_spice > self.max_spice:
            raise ValueError("min_spice must be at most max_spice")
        return self


class SwapSearch(StrictModel):
    line_id: OpaqueId
    prefer: Literal["milder", "spicier", "cheaper", "faster", "similar"]


class FindDishes(StrictModel):
    swap: SwapSearch | None = None
    exclude_restaurant_id: RestaurantId | None = None
    meal: Literal["breakfast", "lunch", "snack", "dinner", "late"] | None = None
    exclude_name: SearchText | None = None
    restaurant_id: RestaurantId | None = None
    query: SearchText | None = None
    city: City | None = None
    cuisine: SearchText | None = None
    quantity: Quantity = 1
    max_price: Rupees | None = None


class Versioned(StrictModel):
    expected_version: Version | None = None


class Add(Versioned):
    dish_id: DishId
    quantity: Quantity = 1
    restaurant_id: RestaurantId | None = None
    request_id: OpaqueId | None = None


class Remove(StrictModel):
    line_id: OpaqueId
    expected_version: Version


class SetQuantity(Remove):
    quantity: Quantity


class Replace(Remove):
    dish_id: DishId


class Place(StrictModel):
    confirmation_id: OpaqueId
    high_value_confirmation_id: OpaqueId | None = None


class Track(StrictModel):
    order_id: OpaqueId


class Cancel(Track):
    reason: Annotated[str, Field(max_length=300)] | None = None


class Restaurant(StrictModel):
    restaurant_id: RestaurantId
    name: str
    city: City
    cuisine: str
    rating: float
    is_open: bool
    qualifying_price: Amount
    eta_minutes: int


class RestaurantPage(StrictModel):
    restaurants: list[Restaurant]
    next_cursor: RestaurantId | None


class MenuDish(StrictModel):
    dish_id: DishId
    name: str
    price: Amount
    veg_type: VegType
    jain_friendly: bool
    allergens: list[Allergen]
    spice_level: Spice
    prep_minutes: int
    eta_minutes: int
    eligible: bool
    reason: str | None


class MenuPage(StrictModel):
    restaurant_id: RestaurantId
    restaurant_name: str
    is_open: bool
    dishes: list[MenuDish]
    next_cursor: DishId | None


class Recommendation(MenuDish):
    restaurant_id: RestaurantId
    restaurant_name: str
    quantity: Quantity
    total: Amount
    rating: float


class Recommendations(StrictModel):
    dishes: list[Recommendation]
    match_count: int
    empty_reason: Literal["no_open_cuisine", "no_listing", "filters"] | None = None
    closest_total: Amount | None
    budget_increase: Amount | None
    extra_eta_minutes: int | None


class CartItem(StrictModel):
    line_id: str
    dish_id: DishId
    name: str
    unit_price: Amount
    quantity: Quantity
    line_total: Amount


class Cart(StrictModel):
    cart_id: str
    version: Version
    restaurant_id: RestaurantId | None
    items: list[CartItem]
    subtotal: Amount
    total: Amount
    budget: Amount | None
    warnings: list[str]


class Preview(StrictModel):
    confirmation_id: str
    expires_at: str
    cart_version: Version
    items: list[CartItem]
    total: Amount
    eta_minutes: int
    destination: str
    requires_extra_confirmation: bool


OrderStatus = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class Receipt(StrictModel):
    order_id: str
    total: Amount
    status: Literal["PLACED"]
    placed_at: str


class OrderEvent(StrictModel):
    status: OrderStatus
    at: str


class Tracking(StrictModel):
    order_id: str
    status: OrderStatus
    timeline: list[OrderEvent]
    eta_minutes: int
    can_cancel: bool
    simulated: Literal[True] = True


class Cancellation(StrictModel):
    order_id: str
    status: Literal["CANCELLED"] = "CANCELLED"
    cancelled_at: str


class Challenge(StrictModel):
    high_value_confirmation_id: str
    total: Amount
    expires_at: str


class ErrorDetail(StrictModel):
    code: str
    message: str
    recovery: str


Data = TypeVar("Data", bound=BaseModel)


class Success(StrictModel, Generic[Data]):
    ok: Literal[True] = True
    data: Data
    error: None = None


class Failure(StrictModel):
    ok: Literal[False] = False
    data: Challenge | None = None
    error: ErrorDetail


class CommerceError(Exception):
    def __init__(self, code: str, message: str, recovery: str, data: Challenge | None = None):
        super().__init__(message)
        self.result = Failure(error=ErrorDetail(code=code, message=message, recovery=recovery), data=data)
