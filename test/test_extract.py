import json
import sys
import re

# 添加详细的异常捕获
try:
    from aiMusicSuno import extract_content
    print("成功导入extract_content函数")
except ImportError as e:
    print(f"导入错误: {e}")
    sys.exit(1)

# 构建一个更简单的样例数据结构
sample_response = {
    "id": "chatcmpl-example",
    "choices": [
        {
            "finish_reason": "stop",
            "index": 0,
            "message": {
                "content": """
{
"prompt": "忧郁而温暖的室内乐，带有零散硬币清脆碰撞声与轻微叹息感",
"style": "古典",
"title": "麦琪的礼物序曲",
"customMode": true,
"instrumental": true,
"model": "V3_5",
"negativeTags": "宏大管弦乐,强烈打击乐",
"callBackUrl": "https://api.example.com/callback"
} 

解析：这段文字主要表达了主人公德拉在为圣诞节准备礼物时的窘迫与无奈，同时又蕴含着对爱人的深情。因此选择了温暖中带有些许忧伤的古典室内乐风格，用钢琴和小提琴的简单组合来表现这种细腻的情感。
"""
            }
        }
    ]
}

print("开始解析响应...")

try:
    # 直接使用构建好的字典
    if 'choices' in sample_response and len(sample_response['choices']) > 0:
        message_content = sample_response['choices'][0]['message']['content']
        print("成功提取message内容")
        
        # 打印消息内容前100个字符查看
        print("\n消息内容前100个字符:")
        print(message_content[:100])
        
        # 从消息内容中提取JSON部分
        # 尝试匹配完整JSON对象
        brace_count = 0
        start_idx = message_content.find('{')
        
        if start_idx != -1:
            end_idx = start_idx
            for i in range(start_idx, len(message_content)):
                if message_content[i] == '{':
                    brace_count += 1
                elif message_content[i] == '}':
                    brace_count -= 1
                    if brace_count == 0:
                        end_idx = i + 1
                        break
            
            if end_idx > start_idx:
                json_str = message_content[start_idx:end_idx]
                print("\n提取的JSON字符串:")
                print(json_str)
                
                # 解析提取的JSON
                music_params = json.loads(json_str)
                print("\n成功解析音乐参数:")
                print(json.dumps(music_params, indent=2, ensure_ascii=False))
                
                # 检查是否成功提取了prompt字段
                if "prompt" in music_params:
                    print("\n成功提取音乐提示词:", music_params["prompt"])
                else:
                    print("\n未能在提取的JSON中找到prompt字段")
            else:
                print("未能找到完整的JSON对象")
    else:
        print("响应中未找到choices字段或为空")
except Exception as e:
    print(f"解析过程中发生错误: {e}")

# 现在根据我们测试的结果，一个更简单的提取函数可能是这样的
def extract_music_params(completion):
    """从API响应中提取音乐生成参数"""
    try:
        # 如果是字符串，尝试解析为JSON
        if isinstance(completion, str):
            try:
                completion_data = json.loads(completion)
            except json.JSONDecodeError:
                return {"error": "无效的JSON响应"}
        else:
            # 已经是对象
            completion_data = completion
        
        # 提取message内容
        if 'choices' in completion_data and len(completion_data['choices']) > 0:
            choice = completion_data['choices'][0]
            if isinstance(choice, dict) and 'message' in choice:
                content = choice['message']['content']
            else:
                return {"error": "无法找到message内容"}
            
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
                        return {"error": "提取的JSON无效"}
            
            return {"error": "未找到有效的JSON对象"}
        
        return {"error": "响应结构不符合预期"}
    except Exception as e:
        return {"error": f"提取过程发生错误: {str(e)}"}

# 测试我们的新函数
print("\n\n测试新的提取函数:")
result = extract_music_params(sample_response)
if "error" not in result:
    print("提取成功:", result["prompt"])
else:
    print("提取失败:", result["error"]) 