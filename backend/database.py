"""Database configuration and session management.

Uses PostgreSQL when the DATABASE_URL environment variable is set (e.g. Neon on Vercel),
otherwise a local SQLite file (database/health_warning.db) for development.
"""

import os
import tempfile
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_DIR = BASE_DIR / "database"
DATABASE_PATH = DATABASE_DIR / "health_warning.db"


def _build_database_url() -> str:
    global DATABASE_PATH
    url = os.getenv("DATABASE_URL", "").strip().strip('"').strip("'")
    if url:
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]
        return url
    try:
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        probe = DATABASE_DIR / ".write_test"
        probe.write_text("ok")
        probe.unlink()
    except OSError:
        # Read-only host with no DATABASE_URL: fall back to a temporary DB (data is lost on restart).
        DATABASE_PATH = Path(tempfile.gettempdir()) / "health_warning.db"
    return f"sqlite:///{DATABASE_PATH.as_posix()}"


SQLALCHEMY_DATABASE_URL = _build_database_url()
IS_SQLITE = SQLALCHEMY_DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        """Enable foreign key constraints in SQLite."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    engine_kwargs = {"pool_pre_ping": True}
    if os.getenv("VERCEL"):
        # Serverless: every instance opens its own short-lived connections.
        engine_kwargs["poolclass"] = NullPool
    else:
        engine_kwargs["pool_recycle"] = 300
    engine = create_engine(SQLALCHEMY_DATABASE_URL, **engine_kwargs)


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """Yield a SQLAlchemy database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create database tables and seed default reference locations."""
    from backend import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _seed_default_locations()


def _seed_default_locations():
    """Populate initial city presets if the locations table is empty."""
    from backend.models import Location

    default_cities = [
        # Andhra Pradesh (Cities & Vijayawada Areas)
        ("Vijayawada", "Vijayawada, Andhra Pradesh, India", 16.5062, 80.6480, "India", "Andhra Pradesh"),
        ("Benz Circle, Vijayawada", "Benz Circle, Vijayawada, Andhra Pradesh, India", 16.4971, 80.6533, "India", "Andhra Pradesh"),
        ("Patamata, Vijayawada", "Patamata, Vijayawada, Andhra Pradesh, India", 16.4951, 80.6652, "India", "Andhra Pradesh"),
        ("Gunadala, Vijayawada", "Gunadala, Vijayawada, Andhra Pradesh, India", 16.5210, 80.6697, "India", "Andhra Pradesh"),
        ("Bhavanipuram, Vijayawada", "Bhavanipuram, Vijayawada, Andhra Pradesh, India", 16.5262, 80.5944, "India", "Andhra Pradesh"),
        ("Kanuru, Vijayawada", "Kanuru, Vijayawada, Andhra Pradesh, India", 16.4896, 80.6928, "India", "Andhra Pradesh"),
        ("Governorpet, Vijayawada", "Governorpet, Vijayawada, Andhra Pradesh, India", 16.5122, 80.6295, "India", "Andhra Pradesh"),
        ("Gollapudi, Vijayawada", "Gollapudi, Vijayawada, Andhra Pradesh, India", 16.5403, 80.5858, "India", "Andhra Pradesh"),
        ("Auto Nagar, Vijayawada", "Auto Nagar, Vijayawada, Andhra Pradesh, India", 16.4932, 80.6805, "India", "Andhra Pradesh"),
        ("Poranki, Vijayawada", "Poranki, Vijayawada, Andhra Pradesh, India", 16.4765, 80.7082, "India", "Andhra Pradesh"),
        ("Amaravati", "Amaravati, Andhra Pradesh, India", 16.5131, 80.5165, "India", "Andhra Pradesh"),
        ("Guntur", "Guntur, Andhra Pradesh, India", 16.3067, 80.4365, "India", "Andhra Pradesh"),
        ("Mangalagiri", "Mangalagiri, Andhra Pradesh, India", 16.4307, 80.5525, "India", "Andhra Pradesh"),
        ("Tenali", "Tenali, Andhra Pradesh, India", 16.2428, 80.6400, "India", "Andhra Pradesh"),
        ("Machilipatnam", "Machilipatnam, Andhra Pradesh, India", 16.1875, 81.1389, "India", "Andhra Pradesh"),
        ("Eluru", "Eluru, Andhra Pradesh, India", 16.7107, 81.0952, "India", "Andhra Pradesh"),
        ("Visakhapatnam", "Visakhapatnam, Andhra Pradesh, India", 17.6868, 83.2185, "India", "Andhra Pradesh"),
        ("Tirupati", "Tirupati, Andhra Pradesh, India", 13.6288, 79.4192, "India", "Andhra Pradesh"),
        ("Rajahmundry", "Rajahmundry, Andhra Pradesh, India", 17.0005, 81.8040, "India", "Andhra Pradesh"),
        ("Kakinada", "Kakinada, Andhra Pradesh, India", 16.9891, 82.2475, "India", "Andhra Pradesh"),
        ("Nellore", "Nellore, Andhra Pradesh, India", 14.4426, 79.9865, "India", "Andhra Pradesh"),
        ("Kurnool", "Kurnool, Andhra Pradesh, India", 15.8281, 78.0373, "India", "Andhra Pradesh"),
        ("Anantapur", "Anantapur, Andhra Pradesh, India", 14.6819, 77.6006, "India", "Andhra Pradesh"),
        ("Kadapa", "Kadapa, Andhra Pradesh, India", 14.4673, 78.8242, "India", "Andhra Pradesh"),
        # Telangana
        ("Hyderabad", "Hyderabad, Telangana, India", 17.3850, 78.4867, "India", "Telangana"),
        ("Warangal", "Warangal, Telangana, India", 17.9689, 79.5941, "India", "Telangana"),
        ("Nizamabad", "Nizamabad, Telangana, India", 18.6725, 78.0941, "India", "Telangana"),
        ("Karimnagar", "Karimnagar, Telangana, India", 18.4386, 79.1288, "India", "Telangana"),
        ("Khammam", "Khammam, Telangana, India", 17.2473, 80.1514, "India", "Telangana"),
        # Tamil Nadu
        ("Chennai", "Chennai, Tamil Nadu, India", 13.0827, 80.2707, "India", "Tamil Nadu"),
        ("Coimbatore", "Coimbatore, Tamil Nadu, India", 11.0168, 76.9558, "India", "Tamil Nadu"),
        ("Madurai", "Madurai, Tamil Nadu, India", 9.9252, 78.1198, "India", "Tamil Nadu"),
        ("Tiruchirappalli", "Tiruchirappalli, Tamil Nadu, India", 10.7905, 78.7047, "India", "Tamil Nadu"),
        # Karnataka
        ("Bengaluru", "Bengaluru, Karnataka, India", 12.9716, 77.5946, "India", "Karnataka"),
        ("Mysuru", "Mysuru, Karnataka, India", 12.2958, 76.6394, "India", "Karnataka"),
        ("Mangaluru", "Mangaluru, Karnataka, India", 12.9141, 74.8560, "India", "Karnataka"),
        ("Hubballi", "Hubballi, Karnataka, India", 15.3647, 75.1240, "India", "Karnataka"),
        # Kerala
        ("Thiruvananthapuram", "Thiruvananthapuram, Kerala, India", 8.5241, 76.9366, "India", "Kerala"),
        ("Kochi", "Kochi, Kerala, India", 9.9312, 76.2673, "India", "Kerala"),
        ("Kozhikode", "Kozhikode, Kerala, India", 11.2588, 75.7804, "India", "Kerala"),
        # Maharashtra
        ("Mumbai", "Mumbai, Maharashtra, India", 19.0760, 72.8777, "India", "Maharashtra"),
        ("Pune", "Pune, Maharashtra, India", 18.5204, 73.8567, "India", "Maharashtra"),
        ("Nagpur", "Nagpur, Maharashtra, India", 21.1458, 79.0882, "India", "Maharashtra"),
        ("Nashik", "Nashik, Maharashtra, India", 19.9975, 73.7898, "India", "Maharashtra"),
        # Gujarat
        ("Ahmedabad", "Ahmedabad, Gujarat, India", 23.0225, 72.5714, "India", "Gujarat"),
        ("Surat", "Surat, Gujarat, India", 21.1702, 72.8311, "India", "Gujarat"),
        ("Vadodara", "Vadodara, Gujarat, India", 22.3072, 73.1812, "India", "Gujarat"),
        ("Rajkot", "Rajkot, Gujarat, India", 22.3039, 70.8022, "India", "Gujarat"),
        # Rajasthan
        ("Jaipur", "Jaipur, Rajasthan, India", 26.9124, 75.7873, "India", "Rajasthan"),
        ("Jodhpur", "Jodhpur, Rajasthan, India", 26.2389, 73.0243, "India", "Rajasthan"),
        ("Udaipur", "Udaipur, Rajasthan, India", 24.5854, 73.7125, "India", "Rajasthan"),
        # Delhi & North India
        ("New Delhi", "New Delhi, Delhi, India", 28.6139, 77.2090, "India", "Delhi"),
        ("Lucknow", "Lucknow, Uttar Pradesh, India", 26.8467, 80.9462, "India", "Uttar Pradesh"),
        ("Kanpur", "Kanpur, Uttar Pradesh, India", 26.4499, 80.3319, "India", "Uttar Pradesh"),
        ("Varanasi", "Varanasi, Uttar Pradesh, India", 25.3176, 82.9739, "India", "Uttar Pradesh"),
        ("Agra", "Agra, Uttar Pradesh, India", 27.1767, 78.0081, "India", "Uttar Pradesh"),
        ("Bhopal", "Bhopal, Madhya Pradesh, India", 23.2599, 77.4126, "India", "Madhya Pradesh"),
        ("Indore", "Indore, Madhya Pradesh, India", 22.7196, 75.8577, "India", "Madhya Pradesh"),
        ("Chandigarh", "Chandigarh, Punjab, India", 30.7333, 76.7794, "India", "Punjab"),
        ("Amritsar", "Amritsar, Punjab, India", 31.6340, 74.8723, "India", "Punjab"),
        ("Gurugram", "Gurugram, Haryana, India", 28.4595, 77.0266, "India", "Haryana"),
        ("Faridabad", "Faridabad, Haryana, India", 28.4089, 77.3178, "India", "Haryana"),
        ("Dehradun", "Dehradun, Uttarakhand, India", 30.3165, 78.0322, "India", "Uttarakhand"),
        ("Shimla", "Shimla, Himachal Pradesh, India", 31.1048, 77.1734, "India", "Himachal Pradesh"),
        ("Srinagar", "Srinagar, Jammu and Kashmir, India", 34.0837, 74.7973, "India", "Jammu and Kashmir"),
        ("Jammu", "Jammu, Jammu and Kashmir, India", 32.7266, 74.8570, "India", "Jammu and Kashmir"),
        # East & Central India
        ("Kolkata", "Kolkata, West Bengal, India", 22.5726, 88.3639, "India", "West Bengal"),
        ("Siliguri", "Siliguri, West Bengal, India", 26.7271, 88.3953, "India", "West Bengal"),
        ("Bhubaneswar", "Bhubaneswar, Odisha, India", 20.2961, 85.8245, "India", "Odisha"),
        ("Cuttack", "Cuttack, Odisha, India", 20.4625, 85.8830, "India", "Odisha"),
        ("Patna", "Patna, Bihar, India", 25.5941, 85.1376, "India", "Bihar"),
        ("Gaya", "Gaya, Bihar, India", 24.7914, 85.0002, "India", "Bihar"),
        ("Ranchi", "Ranchi, Jharkhand, India", 23.3441, 85.3096, "India", "Jharkhand"),
        ("Jamshedpur", "Jamshedpur, Jharkhand, India", 22.8046, 86.2029, "India", "Jharkhand"),
        ("Raipur", "Raipur, Chhattisgarh, India", 21.2514, 81.6296, "India", "Chhattisgarh"),
        # West & North-East India + UTs
        ("Panaji", "Panaji, Goa, India", 15.4909, 73.8278, "India", "Goa"),
        ("Guwahati", "Guwahati, Assam, India", 26.1445, 91.7362, "India", "Assam"),
        ("Agartala", "Agartala, Tripura, India", 23.8315, 91.2868, "India", "Tripura"),
        ("Shillong", "Shillong, Meghalaya, India", 25.5788, 91.8933, "India", "Meghalaya"),
        ("Imphal", "Imphal, Manipur, India", 24.8170, 93.9368, "India", "Manipur"),
        ("Kohima", "Kohima, Nagaland, India", 25.6751, 94.1086, "India", "Nagaland"),
        ("Aizawl", "Aizawl, Mizoram, India", 23.7271, 92.7176, "India", "Mizoram"),
        ("Itanagar", "Itanagar, Arunachal Pradesh, India", 27.0844, 93.6053, "India", "Arunachal Pradesh"),
        ("Gangtok", "Gangtok, Sikkim, India", 27.3314, 88.6138, "India", "Sikkim"),
        ("Puducherry", "Puducherry, Puducherry, India", 11.9416, 79.8083, "India", "Puducherry"),
        # Global Reference Cities
        ("New York", "New York, NY, United States", 40.7128, -74.0060, "United States", "New York"),
        ("London", "London, United Kingdom", 51.5074, -0.1278, "United Kingdom", "England"),
    ]
    db = SessionLocal()
    try:
        existing_names = {row[0] for row in db.query(Location.name).all()}
        added = False
        for name, display_name, lat, lon, country, state in default_cities:
            if name not in existing_names:
                db.add(
                    Location(
                        name=name,
                        display_name=display_name,
                        latitude=lat,
                        longitude=lon,
                        country=country,
                        state=state,
                        source="preset",
                    )
                )
                added = True
        if added:
            db.commit()
    finally:
        db.close()
