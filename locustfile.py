import uuid
import random
import string
from locust import HttpUser, task, between, events
import time

class LogIngestionUser(HttpUser):
    wait_time = between(0.1, 0.5)
    
    TENANTS = ["acme_corp", "beta_inc"]

    def generate_content(self):
        name = ''.join(random.choices(string.ascii_lowercase, k=random.randint(4, 8)))
        domain = random.choice(["company.com", "test.org", "corp.net"])
        email = f"{name}@{domain}"

        phone = f"555-{random.randint(100, 999)}-{random.randint(1000, 9999)}"
        ssn = f"{random.randint(100, 899)}-{random.randint(10, 99)}-{random.randint(1000, 9999)}"

        noise_1 = ''.join(random.choices(string.ascii_letters + " ", k=25))
        noise_2 = ''.join(random.choices(string.ascii_letters + " ", k=30))
        noise_3 = ''.join(random.choices(string.ascii_letters + " ", k=10))
        noise_4 = ''.join(random.choices(string.ascii_letters + " ", k=20))

        finalMessage = (
            f"{noise_1} User: {name}. "
            f"{noise_2} User Email: {email}. "
            f"{noise_3} Contact Number: {phone}. "
            f"{noise_4} SSN: {ssn}."
        )
        return finalMessage

    def get_random_tenant(self):
        return random.choice(self.TENANTS)

    @task(1) 
    def post_json_log(self):
        dynamic_timeout = random.uniform(3.0, 7.0)
        tenant_id = self.get_random_tenant()
        log_id = f"{uuid.uuid4().hex[:8]}"
        
        payload = {
            "tenant_id": tenant_id,
            "log_id": log_id,
            "text": self.generate_content()
        }

        headers = {
            "X-Chaos-Mode": "true",
            "Connection": "close"
        }
        
        with self.client.post("/ingest", json=payload, headers=headers, timeout=dynamic_timeout, catch_response=True) as response:
            
            if response.status_code in [200, 202]:
                response.success()
            
            elif response.status_code == 503:
                response.failure("Chaos: Bulkhead Rejected (Load Shedding)")
            elif response.status_code == 504:
                response.failure("Chaos: Gateway Timeout")
            elif response.status_code == 500:
                response.failure("Chaos: Server Error")
            elif response.status_code == 0:
                response.failure("Chaos: Client Timeout (Success!)")
            else:
                response.failure(f"Failed: {response.status_code} - {response.text}")
                    
        events.request.fire(
            request_type="POST",
            name="/ingest",
            response_time=5000,
            response_length=0,
        )
        time.sleep(random.uniform(0.1, 0.5))

    @task(1)
    def post_plaintext_log(self):
        dynamic_timeout = random.uniform(3.0, 7.0)
        tenant_id = self.get_random_tenant()
        log_content = self.generate_content()
        
        headers = {
            "Content-Type": "text/plain",
            "X-Tenant-ID": tenant_id,
            "X-Chaos-Mode": "true",
            "Connection": "close"
        }

        with self.client.post("/ingest", data=log_content, headers=headers, timeout=dynamic_timeout, catch_response=True) as response:
            if response.status_code in [200, 202]:
                response.success()
            elif response.status_code == 503:
                response.failure("Chaos: Bulkhead Rejected (Load Shedding)")
            elif response.status_code == 504:
                response.failure("Chaos: Gateway Timeout")
            elif response.status_code == 500:
                response.failure("Chaos: Server Error")
            elif response.status_code == 0:
                response.failure("Chaos: Client Timeout (Success!)")
            else:
                response.failure(f"Text Failed: {response.status_code}")
                    
        events.request.fire(
            request_type="POST",
            name="/ingest",
            response_time=5000,
            response_length=0,
        )
        time.sleep(random.uniform(0.1, 0.5))