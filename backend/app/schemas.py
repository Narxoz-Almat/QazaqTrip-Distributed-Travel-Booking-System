from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: int
    full_name: str
    email: str
    created_at: datetime
    model_config = {"from_attributes": True}


class DestinationResponse(BaseModel):
    id: int
    name: str
    region: str
    description: str
    image_url: str | None
    model_config = {"from_attributes": True}


class TourCreate(BaseModel):
    destination_id: int
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=3)
    price: Decimal = Field(gt=0)
    total_seats: int = Field(gt=0)
    start_date: date
    end_date: date


class TourResponse(BaseModel):
    id: int
    destination_id: int
    title: str
    description: str
    price: Decimal
    total_seats: int
    available_seats: int
    start_date: date
    end_date: date
    model_config = {"from_attributes": True}


class BookingCreate(BaseModel):
    tour_id: int
    seats: int = Field(gt=0, le=20)
    idempotency_key: str = Field(min_length=8, max_length=255)


class BookingResponse(BaseModel):
    id: int
    user_id: int
    tour_id: int
    seats: int
    total_price: Decimal
    status: str
    idempotency_key: str
    created_at: datetime
    model_config = {"from_attributes": True}


class PaymentCreate(BaseModel):
    booking_id: int
    idempotency_key: str = Field(min_length=8, max_length=255)
    simulate_success: bool = True


class PaymentResponse(BaseModel):
    id: int
    booking_id: int
    amount: Decimal
    status: str
    transaction_reference: str
    created_at: datetime
    model_config = {"from_attributes": True}


class NotificationResponse(BaseModel):
    id: int
    user_id: int
    event_type: str
    message: str
    is_read: bool
    created_at: datetime
    model_config = {"from_attributes": True}
