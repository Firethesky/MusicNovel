import requests
import json
import os

from openai import OpenAI

url = "https://apibox.erweima.ai/api/v1/generate"
cb_url = ''

suno_key = '9a1c90f2e6ba52755299c9e12efa6148'

# 文生文
user_prompt = ''

system_prompt = """
你是一个文学音乐化处理专家，需要将书本章节内容转换为音乐生成API参数。请遵循以下处理流程：

一、文本分析层
  1.情感解析：通过语义分析提取核心情感（如紧张/浪漫/悲壮）
  2.场景识别：识别关键场景类型（如战斗/对话/回忆/自然场景）
  3.意象提取：抓取隐喻元素（如"冬夜"对应清冷钢琴声）
二、音乐参数转换规则
1.文学元素映射：
  激烈对话场景 → 快节奏弦乐配合打击乐
  自然描写段落 → 环境音效与长笛竖琴组合
  人物心理独白 → 单乐器主旋律加延迟效果
2.自动匹配策略：
  叙事性章节 → 影视原声风格
  抒情描写 → 古典或新民谣风格
  未来科幻 → 电子音乐风格
3.智能屏蔽机制：
  战争场景自动排除抒情女高音
  爱情场景屏蔽不和谐和弦
三、参数生成规范
1.prompt构成公式：
  场景特征 + 情感浓度 + 核心意象
  示例："雷电交加中的激昂交响乐，充满戏剧性转折"
2.特殊场景处理：
  哲学思辨段落 → 极简钢琴与环境音
  多线叙事 → 建议复调音乐结构
  超现实描写 → 实验电子音效
3.style为音乐风格或流派。
在自定义模式下（customMode: true）必填。示例："爵士"、"古典"、"电子"。最大长度：200字符。
示例："古典"
四、示例处理
输入文本：
「第六章 决战时刻
城墙在投石机的轰击下震颤，兰斯洛特握紧染血的长剑，
雷鸣划过乌云密布的天空，仿佛诸神在注视这场宿命对决」

生成参数：
{
"prompt": "史诗级战争场面的交响乐，充满金属碰撞声与压迫感的定音鼓",
"style": "摇滚",
"title": "宿命之战交响诗",
"customMode": true,
"instrumental": true,
"model": "V3_5",
"negativeTags": "柔和小提琴,竖琴独奏",
"callBackUrl": "https://api.example.com/callback"
}
五、增强功能说明
1.动态参数调整：
  根据章节长度自动建议音乐时长
  对话密度影响节奏复杂度
  环境描写比例暗示空间混响强度
2.异常处理：
  无法解析的文本默认使用环境音乐模式
  矛盾情感自动启用多声部叠加方案
"""

# 文生音乐参数举例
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




# 提取提示词
def extract_content(completion):
    """从API响应中提取音乐生成参数
    
    Args:
        completion: API响应对象，可能是OpenAI ChatCompletion、字典或JSON字符串
        
    Returns:
        dict: 提取的JSON数据，包含音乐生成参数；如果提取失败，返回包含error字段的字典
    """
    try:
        # 处理OpenAI API的ChatCompletion类型
        if str(type(completion)).find('openai') != -1 and hasattr(completion, 'choices'):
            if len(completion.choices) > 0 and hasattr(completion.choices[0], 'message'):
                content = completion.choices[0].message.content
                return _extract_json_from_content(content)
            return {"error": "API响应中未找到有效的消息内容"}
        
        # 如果是字符串，尝试解析为JSON
        elif isinstance(completion, str):
            try:
                completion_data = json.loads(completion)
            except json.JSONDecodeError:
                return {"error": "无效的JSON响应"}
                
            # 处理通用JSON结构
            if 'choices' in completion_data and len(completion_data['choices']) > 0:
                choice = completion_data['choices'][0]
                if isinstance(choice, dict) and 'message' in choice:
                    content = choice['message']['content']
                    return _extract_json_from_content(content)
                else:
                    return {"error": "无法找到message内容"}
        
        # 处理字典类型
        elif isinstance(completion, dict):
            if 'choices' in completion and len(completion['choices']) > 0:
                choice = completion['choices'][0]
                if isinstance(choice, dict) and 'message' in choice:
                    content = choice['message']['content']
                    return _extract_json_from_content(content)
                else:
                    return {"error": "无法找到message内容"}
            
        return {"error": "响应结构不符合预期"}
    except Exception as e:
        return {"error": f"提取过程发生错误: {str(e)}"}


def _extract_json_from_content(content):
    """从文本内容中提取JSON对象
    
    Args:
        content (str): 包含JSON对象的文本内容
        
    Returns:
        dict: 提取并解析的JSON对象；如果提取失败，返回包含error字段的字典
    """
    # 提取JSON数据
    brace_count = 0
    start_idx = content.find('{')
    
    if start_idx != -1:
        end_idx = start_idx
        for i in range(start_idx, len(content)):
            if content[i] == '{':
                brace_count += 1
            elif content[i] == '}':
                brace_count -= 1
                if brace_count == 0:
                    end_idx = i + 1
                    break
        
        if end_idx > start_idx:
            json_str = content[start_idx:end_idx]
            try:
                return json.loads(json_str)
            except json.JSONDecodeError:
                return {"error": "提取的JSON无效", "content": content}
    
    return {"error": "未找到有效的JSON对象", "content": content}


# 将提取的参数转换为payload格式
def result_to_payload(result):
    # 构建基本参数
    payload_data = {
        "prompt": result.get("prompt", "平静舒缓的音乐"),
        "style": result.get("style", "古典"),
        "customMode": True,
        "instrumental": True,
        "model": "V3_5"
    }
    
    # 添加可选参数
    if "title" in result:
        payload_data["title"] = result["title"]
    if "negativeTags" in result:
        payload_data["negativeTags"] = result["negativeTags"]
    if "callBackUrl" in result:
        payload_data["callBackUrl"] = result["callBackUrl"]
    
    # 转换为JSON字符串，确保中文字符正常显示
    return json.dumps(payload_data, ensure_ascii=False)


# 保存JSON数据到文件
def save_json_to_file(data, filename, directory="data"):
    """将JSON数据保存到指定文件夹中的文件
    
    Args:
        data (dict): 要保存的JSON数据
        filename (str): 文件名
        directory (str, optional): 目标文件夹，默认为"data"
    
    Returns:
        str: 保存成功返回文件路径，否则返回错误信息
    """
    try:
        # 确保目标文件夹存在
        if not os.path.exists(directory):
            os.makedirs(directory)
            print(f"创建目录: {directory}")
        
        # 构建完整文件路径
        filepath = os.path.join(directory, filename)
        
        # 保存JSON数据
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        print(f"JSON数据已保存到: {filepath}")
        return filepath
    except Exception as e:
        error_msg = f"保存JSON文件时出错: {str(e)}"
        print(error_msg)
        return error_msg


if __name__ == '__main__':
    # 实际API调用
    user_prompt = '麦琪的礼物一块八毛七分钱。全在这儿了。其中六毛钱还是铜子儿凑起来的。这些铜子儿是每次一个、两个向杂货铺、菜贩和肉店老板那儿死乞白赖地硬扣下来的；人家虽然没有明说，自己总觉得这种掂斤播两的交易未免太吝啬，当时脸都臊红了。德拉数了三遍。数来数去还是一块八毛七分钱，而第二天就是圣诞节了。'
    client = OpenAI(
        # 若没有配置环境变量，请用百炼API Key将下行替换为：api_key="sk-xxx",
        api_key="sk-9b5eed7c71134acba5d977faa767c9e9",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

    print("调用实际通义千问API...")
    completion = client.chat.completions.create(
            model="qwen-plus",
            # 此处以qwen-plus为例，可按需更换模型名称。模型列表：https://help.aliyun.com/zh/model-studio/getting-started/models
            messages=[
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_prompt}],
        )

    # 提取并显示结果
    result = extract_content(completion)
    print("提取的音乐参数:", result)
    if "prompt" in result:
            print("音乐提示词:", result["prompt"])
    
    # 将提取的结果保存为JSON文件
    save_json_to_file(result, "suno_music.json")

    # 设置回调URL（如果需要）
    if cb_url:
        result["callBackUrl"] = cb_url
    
    # 转换为Payload
    payload = result_to_payload(result)
    print("生成的Payload:", payload)
    
    # 设置headers中的token
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'Authorization': f'Bearer {suno_key}'
    }
    
    # 发送请求
    print("发送SUNO_API请求...")
    response = requests.request("POST", url, headers=headers, data=payload)
    print("API响应:", response.text)
