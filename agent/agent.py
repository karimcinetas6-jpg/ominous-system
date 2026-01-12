#!/usr/bin/env python3
"""
Agent de scraping crawl4ai pour Cloud Run Jobs.
Consomme des messages Pub/Sub, scrappe les URLs avec crawl4ai,
et stocke les résultats dans Cloud Storage + Cloud SQL.
"""

import asyncio
import json
import logging
import os
import sys
from datetime import datetime
from typing import Dict, Any, Optional

from google.cloud import pubsub_v1, storage
from cloud_sql_python_connector import Connector
import pg8000
from crawl4ai import AsyncWebCrawler
from crawl4ai.extraction_strategy import LLMExtractionStrategy

# Configuration
PROJECT_ID = os.getenv("PROJECT_ID", "project-91ffa63d-6bed-405c-bc3")
REGION = os.getenv("REGION", "europe-west1")
SUBSCRIPTION = os.getenv("PUBSUB_SUBSCRIPTION", "scraper-agent-sub")
STORAGE_BUCKET = os.getenv("STORAGE_BUCKET", "scraper-results-project-91ffa63d-6bed-405c-bc3")
SQL_CONNECTION = os.getenv("CLOUD_SQL_CONNECTION_NAME", "project-91ffa63d-6bed-405c-bc3:europe-west1:scraper-db")
SQL_USER = os.getenv("SQL_USER", "scraper_user")
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "")
SQL_DATABASE = os.getenv("SQL_DATABASE", "scraper")

# Logging
logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)


class ScraperAgent:
    """Agent de scraping avec crawl4ai."""
    
    def __init__(self):
        self.subscriber = pubsub_v1.SubscriberClient()
        self.storage_client = storage.Client()
        self.bucket = self.storage_client.bucket(STORAGE_BUCKET)
        self.connector = Connector()
        self.subscription_path = self.subscriber.subscription_path(PROJECT_ID, SUBSCRIPTION)
        
    def get_db_connection(self):
        """Crée une connexion Cloud SQL via le connector."""
        conn = self.connector.connect(
            SQL_CONNECTION,
            "pg8000",
            user=SQL_USER,
            password=SQL_PASSWORD,
            db=SQL_DATABASE
        )
        return conn
    
    async def scrape_url(self, url: str, options: Dict[str, Any]) -> Dict[str, Any]:
        """Scrappe une URL avec crawl4ai."""
        logger.info(f"Starting scrape for URL: {url}")
        
        try:
            async with AsyncWebCrawler(verbose=True) as crawler:
                result = await crawler.arun(
                    url=url,
                    word_count_threshold=10,
                    bypass_cache=True
                )
                
                if result.success:
                    logger.info(f"Successfully scraped {url}")
                    return {
                        "success": True,
                        "url": url,
                        "html": result.html,
                        "markdown": result.markdown,
                        "cleaned_html": result.cleaned_html,
                        "media": result.media,
                        "links": result.links,
                        "metadata": result.metadata,
                        "timestamp": datetime.utcnow().isoformat()
                    }
                else:
                    logger.error(f"Failed to scrape {url}: {result.error_message}")
                    return {
                        "success": False,
                        "url": url,
                        "error": result.error_message,
                        "timestamp": datetime.utcnow().isoformat()
                    }
        except Exception as e:
            logger.error(f"Exception scraping {url}: {str(e)}", exc_info=True)
            return {
                "success": False,
                "url": url,
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat()
            }
    
    def store_result(self, result: Dict[str, Any]):
        """Stocke le résultat dans Cloud Storage et Cloud SQL."""
        url = result["url"]
        timestamp = result["timestamp"]
        success = result["success"]
        
        # Generate storage path
        url_hash = abs(hash(url)) % (10 ** 8)
        blob_path = f"results/{timestamp.split('T')[0]}/{url_hash}.json"
        
        # Store in Cloud Storage
        try:
            blob = self.bucket.blob(blob_path)
            blob.upload_from_string(
                json.dumps(result, ensure_ascii=False, indent=2),
                content_type="application/json"
            )
            logger.info(f"Stored result in GCS: gs://{STORAGE_BUCKET}/{blob_path}")
            storage_path = f"gs://{STORAGE_BUCKET}/{blob_path}"
        except Exception as e:
            logger.error(f"Failed to store in GCS: {str(e)}")
            storage_path = None
        
        # Store metadata in Cloud SQL
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            
            # Create table if not exists
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scrape_results (
                    id SERIAL PRIMARY KEY,
                    url TEXT NOT NULL,
                    success BOOLEAN NOT NULL,
                    storage_path TEXT,
                    error_message TEXT,
                    scraped_at TIMESTAMP NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Insert result
            cursor.execute(
                """
                INSERT INTO scrape_results (url, success, storage_path, error_message, scraped_at)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (url, success, storage_path, result.get("error"), timestamp)
            )
            
            conn.commit()
            cursor.close()
            conn.close()
            logger.info(f"Stored metadata in Cloud SQL for {url}")
        except Exception as e:
            logger.error(f"Failed to store in Cloud SQL: {str(e)}", exc_info=True)
    
    def process_message(self, message: pubsub_v1.subscriber.message.Message):
        """Traite un message Pub/Sub."""
        try:
            data = json.loads(message.data.decode("utf-8"))
            url = data.get("url")
            options = data.get("options", {})
            
            if not url:
                logger.error("Message missing 'url' field")
                message.ack()
                return
            
            logger.info(f"Processing message for URL: {url}")
            
            # Run async scraping
            result = asyncio.run(self.scrape_url(url, options))
            
            # Store result
            self.store_result(result)
            
            # Acknowledge message
            message.ack()
            logger.info(f"Message processed and acknowledged for {url}")
            
        except Exception as e:
            logger.error(f"Error processing message: {str(e)}", exc_info=True)
            message.nack()
    
    def run(self):
        """Lance l'agent et écoute les messages."""
        logger.info(f"Starting agent, listening on subscription: {self.subscription_path}")
        
        streaming_pull_future = self.subscriber.subscribe(
            self.subscription_path,
            callback=self.process_message
        )
        
        logger.info(f"Agent listening for messages on {self.subscription_path}")
        
        try:
            # Block until timeout or exception
            streaming_pull_future.result(timeout=600)  # 10 minutes max
        except Exception as e:
            logger.error(f"Streaming pull error: {str(e)}")
            streaming_pull_future.cancel()
        finally:
            self.connector.close()
            logger.info("Agent shutting down")


if __name__ == "__main__":
    agent = ScraperAgent()
    agent.run()
