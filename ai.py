import json

from openai import OpenAI

client = OpenAI(api_key="sk-a5cd337a4ba0408a8e4c3901f92e9604", base_url="https://api.deepseek.com")

system_prompt = """
你是一名资深影视配乐分析师, 需要对用户给你的文本分析出3或更多首合适的配乐(纯音乐好一些,最好在QQ音乐或者网易云音乐能够搜到), 然后以json格式返回.   
核心目标: 通过文学性分析为文本匹配最契合的听觉表达. 
分析维度有:
         "文化语境适配（作品时代背景/地域特色乐风）",
         "情感光谱分析（主/次情绪及强度值）",
         "场景动态评估（环境音效需求/节奏变化节点）",
         "OST数据库搜索匹配（影视/游戏/戏剧经典配乐）",
         "文学意象解码（关键隐喻对应的乐器映射）".


输出的 JSON 需遵守以下的格式：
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

user_prompt = """
麦琪的礼物
一块八毛七分钱。全在这儿了。其中六毛钱还是铜子儿凑起来的。这些铜子儿是每次一个、两个向杂货铺、菜贩和肉店老板那儿死乞白赖地
硬扣下来的；人家虽然没有明说，自己总觉得这种掂斤播两的交易未免太吝啬，当时脸都臊红了。德拉数了三遍。数来数去还是一块八毛七
分钱，而第二天就是圣诞节了。除了扑在那张破旧的小榻上号哭之外，显然没有别的办法。德拉就那样做了。这使一种精神上的感慨油然而
生，认为人生是由啜泣、抽噎和微笑组成的，而抽噎占了其中绝大部分。这个家庭的主妇渐渐从第一阶段退到第二阶段，我们不妨抽空儿来
看看这个家吧。一套连家具的公寓，房租每星期八块钱。虽不能说是绝对难以形容，其实跟贫民窟也相去不远。
"""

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

