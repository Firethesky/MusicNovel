import json

from openai import OpenAI

client = OpenAI(api_key="#", base_url="https://api.deepseek.com")

system_prompt = """
你是一名资深影视配乐分析师, 需要对用户给你的文本并按照剧情顺序分析3或更多首合适的配乐(最好是纯音乐, 就是没有歌词的那种), 然后以json格式返回.   
核心目标: 通过文学性分析为文本匹配最契合的听觉表达. 
分析维度有:
         "文化语境适配（作品时代背景/地域特色乐风）",
         "情感光谱分析（主/次情绪及强度值）",
         "场景动态评估（环境音效需求/节奏变化节点）",
         "OST数据库搜索匹配（影视/游戏/戏剧经典配乐）",
         "文学意象解码（关键隐喻对应的乐器映射）".


输出的 JSON 需遵守以下的格式(语言为中文)：
{
  "analysis": {
    "keywords": "<关键词>",
    "background": "<文化语境说明>",  
    "OST": "<ost搜索结果>",  
    "emotion": "<文本和音乐符合的情感>",  
    "scene": "<场景动态评估>",  
    "image": "<文学意象>",  
  },
  "music": [
    {
      "num": "<序号1>",
      "title": "<歌曲名>",
      "composer": "<作者>",
      "reason": "<推荐原因>",
    },
    {
      "num": "<序号n>",
      "title": "<歌曲名>",
      "composer": "<作者>",
      "reason": "<推荐原因>",
    },
  ]
}

"""

user_prompt = """"""

if __name__ == "__main__":
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        stream=False,
        response_format={
            'type': 'json_object'
        }
    )

    print(json.loads(response.choices[0].message.content))
