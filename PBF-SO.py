import requests
import pandas as pd

API_URL = "https://azrpscefappgwweb.scef.iasp.tgscloud.net/api/v1/mrp/list"

payload = {
    "country": "Angola",
    "currentFilters": [],
    "apiName": None,
    "viewName": None,
    "offset": 0,
    "count": 25,
    "sortColumn": None,
    "sortDirection": None
}

headers = {
    "Authorization": "Bearer YOUR_ACCESS_TOKEN",
    "Content-Type": "application/json"
}

response = requests.post(
    API_URL,
    json=payload,
    headers=headers,
    timeout=30
)

response.raise_for_status()

data = response.json()

# Based on the response structure shown in Developer Tools
df = pd.DataFrame(data)

material_prices = df[
    ["materialNumber", "materialPrice"]
].copy()

print(material_prices)
