import requests

taskId = ''
url = f"https://apibox.erweima.ai/api/v1/generate/record-info?taskId={taskId}"

payload = {}
headers = {
  'Accept': 'application/json',
  'Authorization': 'Bearer 9a1c90f2e6ba52755299c9e12efa6148'
}

response = requests.request("GET", url, headers=headers, data=payload)

print(response.text)
