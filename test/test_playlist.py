import requests
import json
from urllib.parse import quote

def test_playlist(playlist_url):
    """测试解析QQ音乐歌单"""
    print(f'开始解析QQ音乐歌单: {playlist_url}')
    
    # 验证URL格式
    if not ('y.qq.com' in playlist_url or 'i.y.qq.com' in playlist_url):
        print('不是有效的QQ音乐歌单链接')
        return []
        
    # 设置API请求 - 测试另一个接口
    api_url = f'https://www.52api.cn/api/qqMusic_details?key=UoUnzlrUpu0OTtqUz2E3XKQMpX&url={quote(playlist_url)}'
    print(f'调用歌单API: {api_url}')
    
    try:
        # 请求歌单数据
        response = requests.get(api_url, timeout=15)
        response.raise_for_status()
        
        # 解析响应数据
        data = response.json()
        print(f'歌单API响应状态码: {response.status_code}')
        print(f'歌单API响应内容类型: {type(data)}')
        
        if isinstance(data, dict):
            print(f'响应键: {data.keys()}')
            
            if data.get('code') == 200 and data.get('data'):
                song_list = data['data'].get('detailsList', [])
                print(f'成功获取歌单，共 {len(song_list)} 首歌曲')
                
                # 打印前5首歌曲信息
                for i, song in enumerate(song_list[:5]):
                    singer_name = song.get('singer', [{}])[0].get('name', '未知') if isinstance(song.get('singer'), list) else '未知'
                    print(f"歌曲 {i+1}: {song.get('songName', '未知')} - {singer_name}")
                
                return song_list
            else:
                print(f'歌单API返回无效数据: {data}')
                return []
        else:
            print(f'响应不是字典类型: {data}')
            return []
            
    except requests.exceptions.RequestException as e:
        print(f'请求歌单API失败: {str(e)}')
        return []
    except ValueError as e:
        print(f'解析歌单JSON响应失败: {str(e)}')
        return []
    except Exception as e:
        print(f'解析QQ音乐歌单时出错: {str(e)}')
        return []

if __name__ == "__main__":
    # 测试一个QQ音乐歌单链接
    playlist_url = "https://y.qq.com/n/ryqq/playlist/8684750020"  # 可以替换为任何有效的QQ音乐歌单链接
    songs = test_playlist(playlist_url)
    
    if songs:
        print(f"\n测试成功! 获取到 {len(songs)} 首歌曲。")
        
        # 将结果保存到文件
        with open('playlist_test_result.json', 'w', encoding='utf-8') as f:
            json.dump(songs, f, ensure_ascii=False, indent=2)
        print("测试结果已保存到 playlist_test_result.json")
    else:
        print("\n测试失败! 未能获取歌单数据。") 