## 1. curl examples:

curl -X POST https://ingestion-gateway-944071799628.us-west2.run.app/ingest \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme_corp","log_id":"test123","text":"Call me at 555-123-4567 or email john@company.com"}'

curl -X POST https://ingestion-gateway-944071799628.us-west2.run.app/ingest \
  -H 'Content-Type: text/plain' \
  -H 'X-Tenant-ID: beta_inc' \
  -d 'User 550-3421 login failed: john@company.com. Contact support at 555-123-4567 or use SSN 123-45-6789 for verification.'

## 2. Architecture Overview (Decoupled & Serverless)

My system is split into two asynchronous components connected by Google Cloud Pub/Sub, ensuring that processing failures do not impact ingestion latency.

**Component Roles:**

* **Ingestion Gateway (Component A):** I built this using Cloud Run (FastAPI/Python). Its role is to handle input validation, normalization, and immediate queuing (returning 202 Accepted) to maintain fast client response times.

* **Message Broker (Pub/Sub):** This serves as the buffer, absorbing load spikes and providing automatic message retry/delivery guarantees between my services.

* **Async Log Worker (Component B):** I implemented this as a Cloud Function (Python) to perform the heavy processing (PII redaction, simulated work) and persist the cleaned data to Firestore.

![alt text](artifacts/Architecture.png)

### Data Normalization Flow

The Ingestion Gateway acts as a funnel, unifying multiple client formats (JSON body, plaintext body + header) into a single, structured `InternalMessage` for the worker. 

![alt text](<artifacts/Request merge flow.png>)

### Multi-Tenant Architecture Choice

I chose a **Pooled (Shared-Everything)** Multi-Tenant model with **Logical Isolation**.

* **Benefit:** I achieved zero-touch client onboarding and maximum cost efficiency (utilization) by sharing serverless instances (Cloud Run/Functions).

* **Data Structure:** Data is segregated in Firestore using the path `/tenants/{tenant_id}/logs/{log_id}`, ensuring data privacy and fast per-tenant querying.

* **Mitigation:** The primary challenge (Noisy Neighbor Effect) is mitigated by the **Bulkhead Pattern** (see below).

## 3. Crash Simulation Analysis (Chaos Engineering)

I tested system resilience by simulating a major backend failure using a **Chaos Middleware** and verified recovery using Locust.

### How the "Crash Simulation" was Handled

I handled failures at **three distinct layers** to ensure stability:

1. **Code Level (Non-Blocking):** I used **FastAPI's Async Event Loop** (`await asyncio.sleep`) to ensure slow requests do not block the thread pool, keeping the rest of the API responsive. 

2. **Architecture Level (The Bulkhead Pattern):** The **`MAX_CHAOS_CONCURRENCY = 10` Semaphore** prevents resource exhaustion. When the limit is hit, the system rejects excess chaotic traffic with a **503 Service Unavailable** response, saving the remaining connection slots for healthy users. This pattern ensures graceful load shedding. 

![alt text](artifacts/Flowchart.png)


3. **Client Level (Resilience):** The Locust client enforced **Jittered Timeouts** (random 3s to 7s) and **Exponential Backoff** on failure. This prevents the "Thundering Herd" problem, stabilizing the system's RPS during and after the attack.

### Verification of Heavy Processing

I slowed down the Worker (`time.sleep(0.05s * text_length)`) to simulate heavy PII/ML processing.

* **Result:** This caused the Pub/Sub queue to grow rapidly, proving that I successfully created a **Slow Consumer** state in the system. 

* **Validation:** By setting Worker Concurrency high (e.g., 20), I successfully demonstrated that the container could run multiple slow jobs in parallel. I proved the maximum stable processing rate of the worker cluster was **52 RPS** (jobs per second).

* **The Backlog Proof:** During the sustained load test, the Pub/Sub **Unacked Messages Count increased steeply** . This increase confirms that my API ingress rate (**~150 RPS**) was significantly higher than the Worker's maximum capacity (52 RPS). This is the expected behavior for a **Slow Consumer**, where the message broker successfully absorbs and buffers the excess traffic, preventing the API from experiencing backpressure. The system degrades gracefully by queuing work, not by crashing.

![alt text](image.png)

## 4. Source Code Files

* `main.py`: Unified Ingestion Gateway (Component A)

* `log_processing.py`: Async Log Worker (Component B)

* `locustfile.py`: Load testing