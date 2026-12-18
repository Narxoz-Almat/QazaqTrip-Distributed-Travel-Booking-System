from datetime import datetime, timezone
from decimal import Decimal
import json
import logging

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.cache import cache_delete, cache_get, cache_set
from app.database import engine, get_db
from app.events import make_event
from app.messaging import publish_event
from app.models import (
    Base, Booking, BookingStatus, Destination, Notification, Outbox,
    Payment, PaymentStatus, Tour, User,
)
from app.schemas import (
    BookingCreate, BookingResponse, DestinationResponse, LoginRequest,
    NotificationResponse, PaymentCreate, PaymentResponse, RegisterRequest,
    TokenResponse, TourCreate, TourResponse, UserResponse,
)
from app.security import create_access_token, get_current_user, hash_password, verify_password


logging.basicConfig(level=logging.INFO)
app = FastAPI(title="QazaqTrip API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.post("/api/auth/register", response_model=UserResponse, status_code=201)
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == str(data.email).lower())):
        raise HTTPException(409, "Email already registered")
    user = User(full_name=data.full_name, email=str(data.email).lower(), password_hash=hash_password(data.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.post("/api/auth/login", response_model=TokenResponse)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == str(data.email).lower()))
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return TokenResponse(access_token=create_access_token(str(user.id)))


@app.get("/api/auth/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user


@app.get("/api/destinations", response_model=list[DestinationResponse])
def destinations(db: Session = Depends(get_db)):
    return db.scalars(select(Destination).order_by(Destination.name)).all()


@app.get("/api/tours", response_model=list[TourResponse])
def tours(
    q: str | None = None,
    region: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    cache_key = f"tours:{q}:{region}:{min_price}:{max_price}:{start_date}:{end_date}:{page}:{size}"
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    statement = select(Tour).join(Destination)
    if q:
        statement = statement.where(Tour.title.ilike(f"%{q}%"))
    if region:
        statement = statement.where(Destination.region.ilike(f"%{region}%"))
    if min_price is not None:
        statement = statement.where(Tour.price >= min_price)
    if max_price is not None:
        statement = statement.where(Tour.price <= max_price)
    if start_date:
        statement = statement.where(Tour.start_date >= start_date)
    if end_date:
        statement = statement.where(Tour.end_date <= end_date)
    rows = db.scalars(statement.order_by(Tour.start_date).offset((page - 1) * size).limit(size)).all()
    result = [
        {
            "id": r.id, "destination_id": r.destination_id, "title": r.title,
            "description": r.description, "price": str(r.price), "total_seats": r.total_seats,
            "available_seats": r.available_seats, "start_date": r.start_date,
            "end_date": r.end_date,
        }
        for r in rows
    ]
    cache_set(cache_key, result)
    return result


@app.get("/api/tours/{tour_id}", response_model=TourResponse)
def tour_detail(tour_id: int, db: Session = Depends(get_db)):
    key = f"tour:{tour_id}"
    cached = cache_get(key)
    if cached:
        return cached
    tour = db.get(Tour, tour_id)
    if tour is None:
        raise HTTPException(404, "Tour not found")
    data = TourResponse.model_validate(tour).model_dump(mode="json")
    cache_set(key, data)
    return data


@app.post("/api/tours", response_model=TourResponse, status_code=201)
def create_tour(data: TourCreate, db: Session = Depends(get_db)):
    if data.end_date < data.start_date:
        raise HTTPException(422, "end_date must not precede start_date")
    if db.get(Destination, data.destination_id) is None:
        raise HTTPException(404, "Destination not found")
    tour = Tour(
        destination_id=data.destination_id, title=data.title, description=data.description,
        price=data.price, total_seats=data.total_seats, available_seats=data.total_seats,
        start_date=data.start_date, end_date=data.end_date,
    )
    db.add(tour)
    db.commit()
    db.refresh(tour)
    cache_delete("tour:*")
    cache_delete("tours:*")
    return tour


@app.post("/api/bookings", response_model=BookingResponse, status_code=201)
def create_booking(
    data: BookingCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = db.scalar(
        select(Booking).where(Booking.user_id == user.id, Booking.idempotency_key == data.idempotency_key)
    )
    if existing:
        return existing

    try:
        tour = db.execute(select(Tour).where(Tour.id == data.tour_id).with_for_update()).scalar_one_or_none()
        if tour is None:
            raise HTTPException(404, "Tour not found")
        if tour.available_seats < data.seats:
            raise HTTPException(409, "Not enough seats available")
        tour.available_seats -= data.seats
        booking = Booking(
            user_id=user.id, tour_id=tour.id, seats=data.seats,
            total_price=tour.price * data.seats, status=BookingStatus.PENDING.value,
            idempotency_key=data.idempotency_key,
        )
        db.add(booking)
        db.flush()

        event = make_event("booking.created", {
            "booking_id": booking.id, "user_id": user.id, "tour_id": tour.id, "seats": data.seats,
        })
        outbox = Outbox(
            event_id=event["event_id"], event_type=event["event_type"],
            routing_key="booking.created", payload=json.dumps(event),
        )
        db.add(outbox)
        db.commit()
        db.refresh(booking)
        cache_delete(f"tour:{tour.id}")
        cache_delete("tours:*")

        # Publish after commit; worker also republishes unpublished rows.
        try:
            publish_event(event)
            outbox.published_at = datetime.now(timezone.utc)
            db.commit()
        except RuntimeError:
            pass
        return booking
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


@app.get("/api/bookings", response_model=list[BookingResponse])
def list_bookings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Booking).where(Booking.user_id == user.id).order_by(Booking.created_at.desc())).all()


@app.get("/api/bookings/{booking_id}", response_model=BookingResponse)
def get_booking(booking_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if booking is None or booking.user_id != user.id:
        raise HTTPException(404, "Booking not found")
    return booking


@app.post("/api/bookings/{booking_id}/cancel", response_model=BookingResponse)
def cancel_booking(booking_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if booking is None or booking.user_id != user.id:
        raise HTTPException(404, "Booking not found")
    if booking.status == BookingStatus.CANCELLED.value:
        return booking
    try:
        tour = db.execute(select(Tour).where(Tour.id == booking.tour_id).with_for_update()).scalar_one()
        tour.available_seats += booking.seats
        booking.status = BookingStatus.CANCELLED.value
        event = make_event("booking.cancelled", {
            "booking_id": booking.id, "user_id": user.id, "tour_id": tour.id, "seats": booking.seats,
        })
        db.add(Outbox(event_id=event["event_id"], event_type=event["event_type"],
                      routing_key="booking.cancelled", payload=json.dumps(event)))
        db.commit()
        db.refresh(booking)
        cache_delete(f"tour:{tour.id}")
        cache_delete("tours:*")
        try:
            publish_event(event)
        except RuntimeError:
            pass
        return booking
    except Exception:
        db.rollback()
        raise


@app.post("/api/payments", response_model=PaymentResponse)
def create_payment(
    data: PaymentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = db.scalar(
        select(Payment).where(Payment.transaction_reference == data.idempotency_key)
    )
    if existing:
        return existing

    booking = db.get(Booking, data.booking_id)
    if booking is None or booking.user_id != user.id:
        raise HTTPException(404, "Booking not found")
    if booking.status == BookingStatus.CANCELLED.value:
        raise HTTPException(409, "Cancelled booking cannot be paid")

    status_value = PaymentStatus.COMPLETED.value if data.simulate_success else PaymentStatus.FAILED.value
    payment = Payment(
        booking_id=booking.id, booking_created_at=booking.created_at,
        amount=booking.total_price, status=status_value,
        transaction_reference=data.idempotency_key,
    )
    db.add(payment)
    if status_value == PaymentStatus.COMPLETED.value:
        booking.status = BookingStatus.CONFIRMED.value
        event_type = "payment.completed"
    else:
        event_type = "payment.failed"
    event = make_event(event_type, {
        "payment_id": "pending", "booking_id": booking.id, "user_id": user.id,
        "amount": str(booking.total_price), "status": status_value,
    })
    db.flush()
    event["payload"]["payment_id"] = payment.id
    db.add(Outbox(event_id=event["event_id"], event_type=event_type,
                  routing_key=event_type, payload=json.dumps(event)))
    db.commit()
    db.refresh(payment)
    try:
        publish_event(event)
    except RuntimeError:
        pass
    return payment


@app.get("/api/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(payment_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    payment = db.get(Payment, payment_id)
    if payment is None or payment.booking.user_id != user.id:
        raise HTTPException(404, "Payment not found")
    return payment


@app.get("/api/notifications", response_model=list[NotificationResponse])
def notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc())).all()


@app.patch("/api/notifications/{notification_id}/read", response_model=NotificationResponse)
def read_notification(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    notification = db.get(Notification, notification_id)
    if notification is None or notification.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    notification.is_read = True
    db.commit()
    db.refresh(notification)
    return notification
