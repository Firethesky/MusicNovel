# sk-9b5eed7c71134acba5d977faa767c9e9
import json
import os
from http import HTTPStatus
from urllib.parse import urlparse, unquote
from pathlib import PurePosixPath
import requests
from dashscope import ImageSynthesis

from openai import OpenAI

# api_key = "sk-9b5eed7c71134acba5d977faa767c9e9"

# 文生文
user_prompt = ''

system_prompt = """
【深度解析模式】
你是一个精通文学意象解码的提示词工程师，请通过书名进行多维度创作推演, 并以json格式输出：

1. 三重解析机制：
①字面解构：
- 拆解关键词（《雪国》→ 雪/国界/极端气候）
- 识别隐喻载体（《围城》→ 城墙/困兽/望远镜）
②类型推测引擎：
- 通过常见命名法判断：
  《三体》→ 科幻 星际尘埃+脱水文明+黑暗森林
  《白夜行》→ 悬疑 血色月光+倒影杀手+楼梯阴影
③意象扩展矩阵：
- 自然元素（《活着》→ 龟裂土地/老黄牛/暴雨云层）
- 人文符号（《百年孤独》→ 炼金仪器/族谱羊皮卷）
- 情感映射（《局外人》→ 烈日强光/法庭百叶窗）

2. 动态权重分配：
- 小说类：60%场景+20%人物+20%物件
- 诗集类：40%抽象氛围+30%隐喻场景+30%动态光影
- 社科类：70%符号化场景+30%概念可视化（如《乌合之众》→ 羊群面具+悬崖边缘+传染性红光）

输出格式示例:
{
  "book_title": "百年孤独",
  "analysis": {
    "literal_parse": ["时间循环", "家族史诗"],
    "genre_prediction": "魔幻现实主义",
    "theme_tags": ["宿命论", "文明兴衰"]
  },
  "visual_prompt": "热带雨林中的殖民风格小镇；皮肤褶皱如树皮的老人仰望天空；生锈的炼金仪器与飞舞的黄色蝴蝶；赭石色与橄榄绿交织的闷热空气；魔幻现实主义油画风格"
}
"""


def extract_content(completion) -> str:
    """安全提取content字段的通用方法"""
    try:
        # 优先尝试属性访问
        if hasattr(completion, 'choices'):
            choice = completion.choices[0]
            if hasattr(choice, 'message'):
                # 清洗Markdown代码块标记
                json_str = choice.message.content.split('```json')[-1].split('```')[0].strip()

                # 解析JSON数据
                data = json.loads(json_str)

                # 安全访问字段
                return data.get('visual_prompt', '未找到视觉提示词')
    except (KeyError, json.JSONDecodeError) as e:
        raise ValueError(f"数据解析失败: {str(e)}")


if __name__ == '__main__':
    client = OpenAI(
        # 若没有配置环境变量，请用百炼API Key将下行替换为：api_key="sk-xxx",
        api_key="sk-9b5eed7c71134acba5d977faa767c9e9",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

    completion = client.chat.completions.create(
        model="qwen-plus",
        # 此处以qwen-plus为例，可按需更换模型名称。模型列表：https://help.aliyun.com/zh/model-studio/getting-started/models
        messages=[
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt}],
    )

    # print(completion.model_dump_json())
    content = extract_content(completion)
    print("提取的提示词:", content)

    # 文生图
    img_prompt = content
    print('----sync call, please wait a moment----')

    rsp = ImageSynthesis.call(api_key="sk-9b5eed7c71134acba5d977faa767c9e9",
                              model="wanx2.1-t2i-turbo",
                              prompt=img_prompt,
                              n=1,
                              size='1024*1024')
    print('response: %s' % rsp)
    if rsp.status_code == HTTPStatus.OK:
        # 在 data/book_covers 目录下保存图片
        save_dir = './data/book-covers'
        os.makedirs(save_dir, exist_ok=True)  # 确保目录存在

        for result in rsp.output.results:
            # 利用url当文件名
            # file_name = PurePosixPath(unquote(urlparse(result.url).path)).parts[-1]

            # 获取图片后缀
            url_path = urlparse(result.url).path
            file_ext = os.path.splitext(url_path)[-1]
            # "书本名' + '.ext '
            file_name = user_prompt + file_ext if file_ext else user_prompt + ".jpg"
            file_path = os.path.join(save_dir, file_name)

            with open(file_path, 'wb+') as f:
                f.write(requests.get(result.url).content)
    else:
        print('sync_call Failed, status_code: %s, code: %s, message: %s' %
              (rsp.status_code, rsp.code, rsp.message))
