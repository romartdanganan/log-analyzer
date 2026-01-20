"""
Test Script for Log Analyzer API
Sends a request to analyze the sample log file
"""

import requests
import json

def test_analyze():
    """Test the /analyze endpoint"""
    
    url = 'http://localhost:5000/analyze'
    payload = {'log_file': 'sample.log'}
    
    print("📤 Sending request to API...")
    print(f"URL: {url}")
    print(f"Payload: {payload}\n")
    
    try:
        response = requests.post(url, json=payload)
        
        print(f"📥 Response Status: {response.status_code}")
        print(f"📄 Response Body:")
        print(json.dumps(response.json(), indent=2))
        
    except requests.exceptions.ConnectionError:
        print("❌ Could not connect to API. Is it running on port 5000?")
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == '__main__':
    test_analyze()
