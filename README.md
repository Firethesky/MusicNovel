# 文音共鸣

一个结合文字内容和音乐情感的Web应用，支持电子书阅读、音乐情感分析和BGM推荐功能。

## 项目结构

```
musicWeb/
├── app.py                 # Flask主程序，包含所有路由和核心逻辑
├── ai.py                  # AI音乐推荐模块
├── static/                # 静态文件目录
│   ├── images/           # 图片资源
│   │   └── bg.png       # 背景图片
│   ├── css/             # CSS样式文件
│   └── js/              # JavaScript文件
├── templates/            # HTML模板目录
│   ├── base.html        # 基础模板，包含公共布局
│   ├── home.html        # 首页模板
│   ├── bookshelf.html   # 书架页面模板
│   ├── book.html        # 电子书阅读页面模板
│   ├── music_player.html # 音乐播放器页面模板
│   └── recommend.html   # BGM推荐页面模板
├── uploads/              # 上传文件存储目录
│   └── *.epub           # 上传的电子书文件
├── data/                 # 数据存储目录
│   ├── music/           # 音乐文件存储目录
│   ├── reading_contents.json # 阅读内容数据
│   └── reading_context.json  # 阅读上下文数据
├── .gitignore            # Git忽略文件
├── requirements.txt      # 项目依赖列表
└── README.md             # 项目说明文档
```

## 功能特点

1. 电子书管理与阅读
   - 支持EPUB格式电子书上传
   - 自动提取并显示书籍封面
   - 在线阅读功能

2. 音乐情感分析
   - 支持音乐文件上传
   - 分析音乐的情感属性

3. 文本BGM推荐
   - 根据文本内容推荐合适的背景音乐
   - 智能匹配文本情感

## 技术栈

- 后端：Flask
- 前端：HTML5 + CSS3 + JavaScript
- 数据处理：
  - ebooklib (EPUB处理)
  - BeautifulSoup4 (HTML解析)
  - base64 (图片编码)
- API集成：
  - OpenAI API (通过deepseek接口提供智能推荐)
  - 音乐搜索API

## 开发环境要求

- Python 3.6+
- Flask 2.2.3
- requests 2.28.2
- beautifulsoup4 4.11.2
- ebooklib 0.17.1
- openai 1.3.0

## 安装与运行

1. 安装依赖：
```bash
pip install -r requirements.txt
```

2. 运行应用：
```bash
python app.py
```

3. 访问应用：
打开浏览器访问 `http://localhost:5000`

## 待优化功能

1. 添加用户认证系统
2. 实现音乐情感分析算法
3. 完善BGM推荐功能
4. 优化电子书阅读体验
5. 添加书籍分类和搜索功能 