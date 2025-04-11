import requests
import json

url = "https://apibox.erweima.ai/api/v1/generate"

payload = json.dumps({
  "prompt": "一段平静舒缓的钢琴曲，带有柔和的旋律",
  "style": "古典",
  "title": "宁静钢琴冥想",
  "customMode": True,
  "instrumental": True,
  "model": "V3_5",
  "negativeTags": "重金属, 强节奏鼓点",
  "callBackUrl": "https://api.example.com/callback"
})
headers = {
  'Content-Type': 'application/json',
  'Accept': 'application/json',
  'Authorization': 'Bearer <token>'
}

response = requests.request("POST", url, headers=headers, data=payload)

print(response.text)