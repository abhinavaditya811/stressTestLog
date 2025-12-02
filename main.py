import os
import orjson
import logging
from datetime import datetime
import uuid

from fastapi import FastAPI, Request, HTTPException, Depends, status, Response
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ValidationError
from google.cloud import pubsub_v1
import asyncio
import random

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

PROJECT_ID = os.getenv("PROJECT_ID")
TOPIC_NAME = os.getenv("TOPIC_ID", "log-processing")

app = FastAPI(title="Unified Ingestion Gateway")
security = HTTPBearer(auto_error=False)

MAX_CHAOS_CONCURRENCY = 10
chaos_semaphore = asyncio.Semaphore(MAX_CHAOS_CONCURRENCY)

batch_settings = pubsub_v1.types.BatchSettings(
    max_messages=100,       
    max_bytes=1024 * 1024,  
    max_latency=0.01,
)

publisher = pubsub_v1.PublisherClient(batch_settings=batch_settings)
topic_path = publisher.topic_path(PROJECT_ID, TOPIC_NAME)

class JSONLogPayload(BaseModel):
    tenant_id: str
    log_id: str
    text: str

class InternalMessage(BaseModel):
    tenant_id: str
    log_id: str
    original_text: str
    source_type: str
    timestamp: str
    text_length: int

@app.middleware("http")
async def chaos_monkey_middleware(request: Request, call_next):
    if request.headers.get("X-Chaos-Mode") == "true":
        logger.warning("IN CHAOS MODE")
        if random.random() < 0.2: 
            
            if chaos_semaphore.locked():
                logger.warning("🛡️ Bulkhead Active: Shedding excess chaos load!")
                return Response("Service Busy (Chaos Load Shedding)", status_code=503)
            
            async with chaos_semaphore:
                logger.info(f"⏳ Chaos Monkey: Sleeping... ({MAX_CHAOS_CONCURRENCY - chaos_semaphore._value}/{MAX_CHAOS_CONCURRENCY} slots active)")
                await asyncio.sleep(20)
                return Response("Chaos: Timeout", status_code=504)
            
    response = await call_next(request)
    return response

def validate_tenant(tenant_id: str) -> bool:
    return tenant_id and len(tenant_id) <= 50 and all(c.isalnum() or c in '-_' for c in tenant_id)

def create_message(tenant_id: str, log_id: str, text: str, source_type: str) -> InternalMessage:
    if len(text) > 10_000_000:
        raise ValidationError("Request payload too large")
    
    message = InternalMessage(
        tenant_id=tenant_id,
        log_id=log_id,
        original_text=text,
        source_type=source_type,
        timestamp=datetime.utcnow().isoformat() + "Z",
        text_length=len(text)
    )
    
    validate_schema(message)
    return message

def validate_schema(message: InternalMessage):
    data = message.model_dump()
    
    required_fields = ['tenant_id', 'log_id', 'original_text', 'source_type', 'timestamp']
    for field in required_fields:
        if not data.get(field) or not isinstance(data[field], str):
            logger.error(f"Schema validation failed: invalid {field} for {message.tenant_id}/{message.log_id}")
            raise ValidationError("Invalid message format")
    
    if message.source_type not in ["json", "text"]:
        logger.error(f"Schema validation failed: invalid source_type for {message.tenant_id}/{message.log_id}")
        raise ValidationError("Invalid message format")
    
    if message.text_length != len(message.original_text):
        logger.error(f"Schema validation failed: text_length mismatch for {message.tenant_id}/{message.log_id}")
        raise ValidationError("Invalid message format")
    
    try:
        datetime.fromisoformat(message.timestamp.replace('Z', '+00:00'))
    except ValueError:
        logger.error(f"Schema validation failed: invalid timestamp for {message.tenant_id}/{message.log_id}")
        raise ValidationError("Invalid message format")

def publish_message(message: InternalMessage) -> bool:
    try:
        data = message.model_dump()
        required_fields = ['tenant_id', 'log_id', 'original_text', 'source_type', 'timestamp']
        for field in required_fields:
            if field not in data or data[field] is None:
                logger.error(f"Missing field '{field}' for {message.tenant_id}")
                return False
        
        json_data = orjson.dumps(data)
        if len(json_data) > 10_000_000:
            logger.error(f"Message too large: {len(json_data)} bytes")
            return False
            
        attributes = {
            'tenant_id': message.tenant_id,
            'source_type': message.source_type
        }
        publisher.publish(topic_path, json_data, **attributes)
        logger.info(f"Queued for publishing message: {message.tenant_id}/{message.log_id}")
        return True
    except Exception as e:
        logger.error(f"Publish failed: {e}")
        return False

@app.get("/health")
async def health():
    return {"status": "healthy"}

@app.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
async def ingest(request: Request):
    try:
        raw_ct = request.headers.get("content-type", "").lower()
        content_type = raw_ct.split(";", 1)[0].strip()
        
        if content_type == "application/json":
            body = await request.json()
            payload = JSONLogPayload(**body)
            
            if not validate_tenant(payload.tenant_id):
                raise HTTPException(400, "Invalid tenant_id")
            
            message = create_message(
                payload.tenant_id, payload.log_id, payload.text, "json"
            )
        
        elif content_type == "text/plain":
            tenant_id = request.headers.get("X-Tenant-ID") or request.headers.get("x-tenant-id")
            
            if not tenant_id or not validate_tenant(tenant_id):
                raise HTTPException(400, "Invalid or missing X-Tenant-ID header")
            
            text = (await request.body()).decode('utf-8')
            if not text:
                raise HTTPException(400, "Empty payload")
            
            message = create_message(
                tenant_id, f"{uuid.uuid4().hex[:12]}", text, "text"
            )
        
        else:
            raise HTTPException(415, "Content-Type must be application/json or text/plain")
        
        if not publish_message(message):
            raise HTTPException(500, "Failed to queue message")
        
        return {
            "status": "accepted",
            "tenant_id": message.tenant_id,
            "log_id": message.log_id,
            "message": "Log queued for processing",
            "timestamp": message.timestamp
        }
        
    except HTTPException:
        raise
    except ValidationError:
        raise HTTPException(400, "Invalid request format")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        raise HTTPException(500, "Internal server error")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)