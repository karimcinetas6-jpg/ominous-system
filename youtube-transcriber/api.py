#!/usr/bin/env python3
"""
API FastAPI pour soumettre des transcriptions YouTube.
"""

import json
import uuid
from typing import List, Optional
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, HttpUrl
from google.cloud import pubsub_v1
from loguru import logger

from config import settings
from database import get_session, Video, Transcript, Job, init_db

# Initialiser DB
init_db()

app = FastAPI(
    title="YouTube Transcription API",
    description="API pour transcrire des vidéos YouTube",
    version="1.0.0"
)

# Pub/Sub publisher
publisher = pubsub_v1.PublisherClient()
topic_path = publisher.topic_path(settings.project_id, settings.pubsub_topic)


class TranscribeRequest(BaseModel):
    """Requête de transcription."""
    urls: List[HttpUrl]


class TranscribeResponse(BaseModel):
    """Réponse de transcription."""
    status: str
    job_ids: List[str]
    message: str


class TranscriptResponse(BaseModel):
    """Réponse transcript."""
    id: int
    video_id: str
    method: str
    language: str
    text: str
    created_at: datetime


class JobStatusResponse(BaseModel):
    """Réponse statut job."""
    job_id: str
    video_id: str
    status: str
    error_message: Optional[str]
    created_at: datetime
    updated_at: datetime


@app.get("/")
def root():
    """Health check."""
    return {
        "service": "YouTube Transcription API",
        "version": "1.0.0",
        "status": "healthy"
    }


@app.post("/transcribe", response_model=TranscribeResponse)
def transcribe_videos(request: TranscribeRequest):
    """
    Soumet des URLs YouTube pour transcription.
    
    Publie les URLs dans Pub/Sub pour traitement asynchrone.
    """
    try:
        job_ids = []
        
        for url in request.urls:
            # Générer un job_id unique
            job_id = str(uuid.uuid4())
            
            # Publier dans Pub/Sub
            message_data = {
                "url": str(url),
                "job_id": job_id,
                "submitted_at": datetime.utcnow().isoformat()
            }
            
            message_bytes = json.dumps(message_data).encode("utf-8")
            future = publisher.publish(topic_path, message_bytes)
            message_id = future.result()
            
            job_ids.append(job_id)
            logger.info(f"Published job {job_id} for URL {url} (message: {message_id})")
        
        return TranscribeResponse(
            status="success",
            job_ids=job_ids,
            message=f"{len(job_ids)} video(s) submitted for transcription"
        )
        
    except Exception as e:
        logger.error(f"Error submitting transcription: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/transcripts", response_model=List[TranscriptResponse])
def list_transcripts(
    video_id: Optional[str] = Query(None, description="Filter by video ID"),
    limit: int = Query(100, ge=1, le=1000, description="Number of results")
):
    """Liste les transcripts disponibles."""
    session = get_session()
    
    try:
        query = session.query(Transcript)
        
        if video_id:
            query = query.filter_by(video_id=video_id)
        
        transcripts = query.order_by(Transcript.created_at.desc()).limit(limit).all()
        
        return [
            TranscriptResponse(
                id=t.id,
                video_id=t.video_id,
                method=t.method or "",
                language=t.language or "",
                text=t.text[:500] + "..." if len(t.text) > 500 else t.text,
                created_at=t.created_at
            )
            for t in transcripts
        ]
        
    finally:
        session.close()


@app.get("/transcript/{video_id}", response_model=TranscriptResponse)
def get_transcript(video_id: str):
    """Récupère le transcript complet d'une vidéo."""
    session = get_session()
    
    try:
        transcript = session.query(Transcript).filter_by(video_id=video_id).order_by(
            Transcript.created_at.desc()
        ).first()
        
        if not transcript:
            raise HTTPException(status_code=404, detail=f"No transcript found for video {video_id}")
        
        return TranscriptResponse(
            id=transcript.id,
            video_id=transcript.video_id,
            method=transcript.method or "",
            language=transcript.language or "",
            text=transcript.text,
            created_at=transcript.created_at
        )
        
    finally:
        session.close()


@app.get("/status/{job_id}", response_model=JobStatusResponse)
def get_job_status(job_id: str):
    """Récupère le statut d'un job de transcription."""
    session = get_session()
    
    try:
        job = session.query(Job).filter_by(job_id=job_id).first()
        
        if not job:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
        
        return JobStatusResponse(
            job_id=job.job_id,
            video_id=job.video_id,
            status=job.status,
            error_message=job.error_message,
            created_at=job.created_at,
            updated_at=job.updated_at
        )
        
    finally:
        session.close()


@app.get("/videos")
def list_videos(limit: int = Query(100, ge=1, le=1000)):
    """Liste les vidéos traitées."""
    session = get_session()
    
    try:
        videos = session.query(Video).order_by(Video.created_at.desc()).limit(limit).all()
        
        return [
            {
                "video_id": v.video_id,
                "url": v.url,
                "title": v.title,
                "channel": v.channel,
                "duration": v.duration,
                "created_at": v.created_at
            }
            for v in videos
        ]
        
    finally:
        session.close()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.api_host, port=settings.api_port)
