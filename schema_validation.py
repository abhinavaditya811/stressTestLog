import requests
import uuid

BASE_URL = "https://ingestion-gateway-944071799628.us-west2.run.app"
ENDPOINT = f"{BASE_URL}/ingest"

def test_happy_path_json():
    payload = {
        "tenant_id": "acme_corp",
        "log_id": f"test_{uuid.uuid4().hex}",
        "text": "Valid log entry"
    }
    resp = requests.post(ENDPOINT, json=payload)
    
    assert resp.status_code == 202
    assert resp.json()["status"] == "accepted"
    print(f"\n Happy path returned 202 Accepted")

def test_missing_field_json():
    payload = {
        "tenant_id": "acme_corp",
        # "log_id" is MISSING
        "text": "This should fail"
    }
    resp = requests.post(ENDPOINT, json=payload)
    
    assert resp.status_code == 400
    assert resp.json()["detail"] == "Invalid request format"
    print(f"\n Correctly rejected missing field with 400")

def test_invalid_type_json():
    payload = {
        "tenant_id": "acme_corp",
        "log_id": "test_id",
        "text": {"nested": "object"}
    }
    resp = requests.post(ENDPOINT, json=payload)
    
    assert resp.status_code == 400
    print(f"\n Correctly rejected invalid types with 400")

def test_custom_tenant_validation():
    payload = {
        "tenant_id": "bad@tenant!",
        "log_id": "test_id",
        "text": "This should fail"
    }
    resp = requests.post(ENDPOINT, json=payload)
    

    assert resp.status_code == 400
    assert resp.json()["detail"] == "Invalid tenant_id"
    print(f"\n Correctly rejected invalid tenant_id")

def test_empty_text_body():
    headers = {"Content-Type": "text/plain", "X-Tenant-ID": "acme_corp"}
    resp = requests.post(ENDPOINT, data="", headers=headers)
    
    assert resp.status_code == 400
    assert resp.json()["detail"] == "Empty payload"
    print(f"\n Correctly rejected empty body")

def test_wrong_content_type():
    headers = {"Content-Type": "application/xml"}
    resp = requests.post(ENDPOINT, data="<log>test</log>", headers=headers)
    
    assert resp.status_code == 415
    print(f"\n Correctly rejected XML content type")

if __name__ == "__main__":
    try:
        test_happy_path_json()
        test_missing_field_json()
        test_invalid_type_json()
        test_custom_tenant_validation()
        test_empty_text_body()
        test_wrong_content_type()
        print("\n🎉 ALL TESTS PASSED!")
    except AssertionError as e:
        print(f"\n❌ TEST FAILED: {e}")