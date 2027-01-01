from sqlalchemy import create_engine, Column, Integer, String, Text, Boolean, Float, DateTime, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import os

Base = declarative_base()
DB_PATH = os.getenv("DB_PATH", "data/spicy.db")
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine)

class Character(Base):
    __tablename__ = "characters"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    data = Column(JSON)  # full form data including free texts, intimate, seed, refs
    created_at = Column(DateTime, default=datetime.utcnow)

class Location(Base):
    __tablename__ = "locations"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    description_de = Column(Text)
    reference_paths = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.utcnow)
    __tablename__ = "locations"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True)
    description_de = Column(Text)
    description_en = Column(Text)

class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True)
    synopsis = Column(Text)
    chapters = Column(JSON, default=list)  # list of chapter names
    created_at = Column(DateTime, default=datetime.utcnow)

class Jewelry(Base):
    __tablename__ = "jewelry"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    type = Column(String)  # Kette, Ohrringe, Ring, Armreif, Uhr, Kopfschmuck, etc.
    description = Column(Text)
    reference_paths = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.utcnow)

class Clothing(Base):
    __tablename__ = "clothing"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    description = Column(Text)
    reference_paths = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.utcnow)

class Scene(Base):
    __tablename__ = "scenes"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer)
    chapter = Column(String, default="Kapitel 1")
    order = Column(Integer, default=0)
    name = Column(String)
    data = Column(JSON)  # action_de, camera, lighting, style, outfit per char, negative, resolution, duration, aspect, nsfw
    status = Column(String, default="draft")  # draft, keyframe_ready, clip_ready, approved, rejected
    keyframe_path = Column(String)
    clip_path = Column(String)
    versions = Column(JSON, default=list)
    estimated_cost = Column(Float, default=0.0)

def init_db():
    os.makedirs("data", exist_ok=True)
    os.makedirs("outputs", exist_ok=True)
    Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
