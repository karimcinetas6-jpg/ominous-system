#!/usr/bin/env python3
"""
Orchestrateur Cloud Run pour déclencher des scrapes via Pub/Sub.
Reçoit des requêtes HTTP avec des listes d'URLs et publie dans Pub/Sub.
"""

import json
import logging
import os
from typing import List, Dict, Any

from flask import Flask, request, jsonify
from google.cloud import pubsub_v1

# Configuration
PROJECT_ID = os.getenv("PROJECT_ID", "project-91ffa63d-6bed-405c-bc3")
TOPIC = os.getenv("PUBSUB_TOPIC", "scraper-topic")

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Flask app
app = Flask(__name__)

# Pub/Sub publisher
publisher = pubsub_v1.PublisherClient()
topic_path = publisher.topic_path(PROJECT_ID, TOPIC)


@app.route("/", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify({
        "status": "healthy",
        "service": "scraper-orchestrator",
        "project": PROJECT_ID,
        "topic": TOPIC
    })


@app.route("/dispatch", methods=["POST"])
def dispatch():
    """
    Endpoint pour dispatcher des scrapes.
    
    Body attendu:
    {
        "urls": ["https://example.com", "https://example.org"],
        "options": {
            "depth": 1,
            "extract_links": true
        }
    }
    """
    try:
        data = request.get_json()
        
        if not data or "urls" not in data:
            return jsonify({"error": "Missing 'urls' field"}), 400
        
        urls = data["urls"]
        options = data.get("options", {})
        
        if not isinstance(urls, list):
            return jsonify({"error": "'urls' must be a list"}), 400
        
        if not urls:
            return jsonify({"error": "'urls' list is empty"}), 400
        
        # Publish messages to Pub/Sub
        futures = []
        for url in urls:
            message_data = {
                "url": url,
                "options": options
            }
            
            message_bytes = json.dumps(message_data).encode("utf-8")
            future = publisher.publish(topic_path, message_bytes)
            futures.append(future)
        
        # Wait for all publishes to complete
        message_ids = [future.result() for future in futures]
        
        logger.info(f"Published {len(message_ids)} messages to {topic_path}")
        
        return jsonify({
            "status": "success",
            "dispatched": len(message_ids),
            "urls": urls,
            "message_ids": message_ids
        }), 200
        
    except Exception as e:
        logger.error(f"Error in dispatch: {str(e)}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route("/batch", methods=["POST"])
def batch():
    """
    Endpoint pour dispatcher un batch de scrapes avec retry.
    
    Body attendu:
    {
        "batch_id": "batch-001",
        "urls": ["https://example.com"],
        "options": {}
    }
    """
    try:
        data = request.get_json()
        
        batch_id = data.get("batch_id", "unknown")
        urls = data.get("urls", [])
        options = data.get("options", {})
        
        if not urls:
            return jsonify({"error": "No URLs provided"}), 400
        
        # Add batch metadata to options
        options["batch_id"] = batch_id
        
        # Publish with batch info
        message_ids = []
        for idx, url in enumerate(urls):
            message_data = {
                "url": url,
                "options": {**options, "sequence": idx}
            }
            
            message_bytes = json.dumps(message_data).encode("utf-8")
            future = publisher.publish(topic_path, message_bytes)
            message_ids.append(future.result())
        
        logger.info(f"Batch {batch_id}: published {len(message_ids)} messages")
        
        return jsonify({
            "status": "success",
            "batch_id": batch_id,
            "dispatched": len(message_ids),
            "message_ids": message_ids
        }), 200
        
    except Exception as e:
        logger.error(f"Error in batch: {str(e)}", exc_info=True)
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
