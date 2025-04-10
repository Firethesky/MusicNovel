import requests
import json

url = "https://wcode.net/api/vision/gpt/text-to-image/v3/generate"

payload = json.dumps({
    "prompt": "生成一张“麦琪的礼物”的图片",
    "model": "general_v2.1_L",
    "width": 512,
    "height": 512
})
headers = {
    'Content-Type': 'application/json',
    'Authorization': 'Bearer sk-662.PKYD2DGUh7P5kzTK8iwNAkVG8v8NfexTN1kT9yR8gkeYed3t'
}

response = requests.request("POST", url, headers=headers, data=payload)

print(response.text)
