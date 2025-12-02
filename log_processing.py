import base64
import json
import re
import functions_framework
from google.cloud import firestore
import time

db = firestore.Client()

PII_PATTERNS = {
    'phone': re.compile(r'\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b'),
    'email': re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'),
    'ssn': re.compile(r'\b\d{3}[-\s]?\d{2}[-\s]?\d{4}\b'),
    'credit_card': re.compile(r'\b(?:\d[ -]*?){13,19}\b'),
    'generic_id': re.compile(r'(?i)\b(passport|license|id)\s*[:=-]?\s*([A-Z0-9-]{5,20})\b'),
    'user_context': re.compile(r'(?i)(User\s?(?:Name)?[:\s]+)([0-9\-_]+)')
}

def redact_pii(text: str) -> str:
    if not text:
        return ""
        
    result = text
    result = PII_PATTERNS['phone'].sub('[PHONE-REDACTED]', result)
    result = PII_PATTERNS['email'].sub('[EMAIL-REDACTED]', result)
    result = PII_PATTERNS['ssn'].sub('[SSN-REDACTED]', result)
    result = PII_PATTERNS['credit_card'].sub('[CC-REDACTED]', result)
    result = PII_PATTERNS['generic_id'].sub(lambda m: f"{m.group(1)}: [REDACTED-DOC]", result)
    result = PII_PATTERNS['user_context'].sub(r'\1[REDACTED-USER]', result)
    
    return result

@functions_framework.cloud_event
def process_log_entry(cloud_event):
    try:
        pubsub_message = base64.b64decode(cloud_event.data["message"]["data"]).decode('utf-8')
        log_data = json.loads(pubsub_message)
        
        tenant_id = log_data.get('tenant_id')

        if tenant_id == "crash_test_dummy":
            print(f"POISON PILL RECEIVED. Crashing worker for log {log_id}...")
            raise RuntimeError(f"Simulated Crash for {tenant_id}")

        log_id = log_data.get('log_id')
        original_text = log_data.get("original_text") or ""

        if original_text:
            sleep_duration = len(original_text) * 0.05
            print(f"🔄 Simulating heavy work for log {log_id}: {len(original_text)} chars -> Sleeping {sleep_duration:.2f}s")
            time.sleep(sleep_duration)

        print(f"Processing log {log_id} for tenant {tenant_id}")

        clean_text = redact_pii(original_text)

        doc_ref = db.collection("tenants").document(tenant_id).collection("processed_logs").document(log_id)
        
        doc_ref.set({
            "source_type": log_data.get("source_type"),
            "original_text": original_text,
            "modified_data": clean_text,
            "timestamp": log_data.get("timestamp"),
            "processed_at": firestore.SERVER_TIMESTAMP
        })
        
        if clean_text != original_text:
            print(f"Redacted PII in log {log_id}")

    except Exception as e:
        print(f"Error processing message: {e}")
        raise e