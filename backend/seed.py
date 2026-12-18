from sqlalchemy import select
from app.database import SessionLocal
from app.models import Destination, Tour
from datetime import date


destinations = [
    ("Almaty", "Almaty Region", "Mountain landscapes, city life and easy access to Shymbulak.", "https://images.unsplash.com/photo-1596254577075-1e5b25f6f6a5"),
    ("Charyn Canyon", "Almaty Region", "A dramatic red-rock canyon often compared with the Grand Canyon.", "https://images.unsplash.com/photo-1500530855697-b586d89ba3ee"),
    ("Kolsai Lakes", "Almaty Region", "A chain of alpine lakes in the northern Tien Shan.", "https://images.unsplash.com/photo-1501785888041-af3ef285b470"),
    ("Turkistan", "Turkistan Region", "Historic Silk Road architecture and sacred cultural heritage.", "https://images.unsplash.com/photo-1548013146-72479768bada"),
    ("Burabay", "Akmola Region", "Pine forests, granite cliffs and serene lakes in the Kazakh north.", "https://images.unsplash.com/photo-1464822759023-fed622ff2c3b"),
]


def seed():
    db = SessionLocal()
    try:
        for name, region, description, image_url in destinations:
            destination = db.scalar(select(Destination).where(Destination.name == name))
            if destination is None:
                destination = Destination(name=name, region=region, description=description, image_url=image_url)
                db.add(destination)
                db.flush()
                if name == "Almaty":
                    tours = [
                        ("Almaty City and Mountains", "City tour with Medeu and Shymbulak.", 149900, 20, date(2026, 7, 10), date(2026, 7, 13)),
                    ]
                elif name == "Charyn Canyon":
                    tours = [("Charyn Canyon Expedition", "One-day canyon landscapes and Valley of Castles.", 79900, 15, date(2026, 7, 12), date(2026, 7, 13))]
                elif name == "Kolsai Lakes":
                    tours = [("Kolsai and Kaindy Lakes", "Mountain lakes trek with overnight camp.", 189900, 12, date(2026, 8, 1), date(2026, 8, 5))]
                elif name == "Turkistan":
                    tours = [("Turkistan Heritage Weekend", "Guided history and architecture tour.", 119900, 18, date(2026, 7, 20), date(2026, 7, 23))]
                else:
                    tours = [("Burabay Nature Retreat", "Nature weekend with hiking and lake views.", 139900, 16, date(2026, 7, 25), date(2026, 7, 28))]
                for title, description, price, seats, start, end in tours:
                    db.add(Tour(destination_id=destination.id, title=title, description=description,
                                price=price, total_seats=seats, available_seats=seats,
                                start_date=start, end_date=end))
        db.commit()
        print("Seed data inserted.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
