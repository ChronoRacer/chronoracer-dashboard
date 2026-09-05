import requests

SERVER_URL = "http://yourserver.com/api/car"

def send_data(data):
    try:
        response = requests.post(SERVER_URL, json=data, timeout=3)
        return response.text
    except requests.exceptions.RequestException as e:
        return f"API error: {e}"
