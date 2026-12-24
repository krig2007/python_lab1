import json
import os
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

ID_PATTERN = r"^[A-Za-z0-9_-]+$"


class BusinessError(Exception):
    def __init__(self, status_code: int, code: str):
        self.status_code = status_code
        self.code = code


class ReservationService:
    def __init__(self, initial: dict[str, Any]):
        self.available: dict[str, int] = dict(initial.get("stock", {}))
        self.active: dict[str, dict[str, Any]] = {}
        self.used_ids: set[str] = set()

    def reserve(self, reservation_id: str, sku: str, quantity: int) -> None:
        # Проверяем данные и наличие товара перед созданием резерва
        if reservation_id in self.used_ids:
            raise BusinessError(409, "duplicate_id")
        if sku not in self.available:
            raise BusinessError(404, "unknown_sku")
        if quantity < 1:
            raise BusinessError(422, "invalid_quantity")
        if self.available[sku] < quantity:
            raise BusinessError(409, "insufficient_stock")

        self.available[sku] -= quantity
        self.active[reservation_id] = {"sku": sku, "quantity": quantity}
        self.used_ids.add(reservation_id)

    def cancel(self, reservation_id: str) -> None:
        if reservation_id not in self.active:
            raise BusinessError(404, "not_active")

        # Возвращаем зарезервированный товар обратно на склад
        item = self.active.pop(reservation_id)
        self.available[item["sku"]] += item["quantity"]

    def state(self) -> dict[str, Any]:
        return {
            "available": dict(self.available),
            "active_ids": sorted(self.active.keys()),
        }


def load_config() -> dict[str, Any]:
    path = os.environ.get("APP_CONFIG", "examples/config.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class ReservationIn(BaseModel):
    id: str = Field(pattern=ID_PATTERN)
    sku: str
    quantity: int


service = ReservationService(load_config())
app = FastAPI()


@app.exception_handler(BusinessError)
async def business_error_handler(_, exc: BusinessError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.code})


@app.post("/reservations", status_code=201)
def create_reservation(payload: ReservationIn):
    service.reserve(payload.id, payload.sku, payload.quantity)
    return {"id": payload.id}


@app.delete("/reservations/{reservation_id}", status_code=204)
def delete_reservation(reservation_id: str):
    service.cancel(reservation_id)
    return None


@app.get("/state")
def get_state():
    return service.state()