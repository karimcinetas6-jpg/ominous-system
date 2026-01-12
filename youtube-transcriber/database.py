#!/usr/bin/env python3
"""Modèles de base de données SQLAlchemy."""

from datetime import datetime
from typing import Optional
from sqlalchemy import create_engine, Column, String, Integer, Boolean, DateTime, Text, JSON
from sqlalchemy.orm import declarative_base, sessionmaker
from cloud_sql_python_connector import Connector
import sqlalchemy

from config import settings

Base = declarative_base()


class Video(Base):
    """Modèle pour les vidéos YouTube."""
    
    __tablename__ = "videos"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(String(50), unique=True, nullable=False, index=True)
    url = Column(Text, nullable=False)
    title = Column(Text)
    channel = Column(String(255))
    duration = Column(Integer)  # secondes
    uploaded_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class Transcript(Base):
    """Modèle pour les transcriptions."""
    
    __tablename__ = "transcripts"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(String(50), nullable=False, index=True)
    method = Column(String(50))  # 'native', 'faster-whisper', 'together-ai'
    language = Column(String(10))
    text = Column(Text, nullable=False)
    segments = Column(JSON)  # timestamps
    storage_path = Column(Text)  # GCS path
    processing_time = Column(Integer)  # secondes
    created_at = Column(DateTime, default=datetime.utcnow)


class Job(Base):
    """Modèle pour les jobs de transcription."""
    
    __tablename__ = "jobs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(String(100), unique=True, nullable=False, index=True)
    video_id = Column(String(50), nullable=False, index=True)
    status = Column(String(20), default="pending")  # pending, processing, completed, failed
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def get_connection_pool():
    """Crée un pool de connexions Cloud SQL."""
    connector = Connector()
    
    def getconn():
        conn = connector.connect(
            settings.sql_connection_name,
            "pg8000",
            user=settings.sql_user,
            password=settings.sql_password,
            db=settings.sql_database
        )
        return conn
    
    engine = sqlalchemy.create_engine(
        "postgresql+pg8000://",
        creator=getconn,
        pool_size=5,
        max_overflow=2,
        pool_timeout=30,
        pool_recycle=1800,
    )
    
    return engine


def init_db():
    """Initialise la base de données (crée les tables)."""
    engine = get_connection_pool()
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def get_session():
    """Retourne une session de base de données."""
    engine = get_connection_pool()
    Session = sessionmaker(bind=engine)
    return Session()
