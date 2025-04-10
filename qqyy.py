# 导入requests库
import requests

# 设置url
url = 'https://www.52api.cn/api/qqMusic_details?key={apikey}&url={playlist_url}'

if __name__ == "__main__":
    # 发送post请求
    url = ('https://www.52api.cn/api/qqMusic_details?key=UoUnzlrUpu0OTtqUz2E3XKQMpX'
           '&url=https://i.y.qq.com/n2/m/share/details/taoge.html?id=1945743786')
    response = requests.post(url)

    # 获取响应内容
    result = response.json().get('data', {}).get('detailsList', [])

    music_list_text = "\n".join([f"{i + 1}. {m['songName']} - {m['singer'][0]['name']}" for i, m in enumerate(result)])

    # 打印结果
    print(music_list_text)
