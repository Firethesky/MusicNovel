import atexit
import base64
import json
import os
import threading
from http import HTTPStatus
from threading import Lock
import requests
from urllib.parse import quote, urlparse

import ebooklib
from bs4 import BeautifulSoup
from ebooklib import epub
from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory, jsonify
from gevent import pywsgi
from openai import OpenAI

app = Flask(__name__)
app.secret_key = 'your_secret_key'
UPLOAD_FOLDER = 'uploads'
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# 数据存储目录
DATA_FOLDER = 'data'
if not os.path.exists(DATA_FOLDER):
    os.makedirs(DATA_FOLDER)

# 音乐文件存储目录
MUSIC_FOLDER = os.path.join(DATA_FOLDER, 'music')
if not os.path.exists(MUSIC_FOLDER):
    os.makedirs(MUSIC_FOLDER)

# 存储用户阅读内容的变量和互斥锁，防止并发问题
reading_contents = {}
reading_contents_lock = Lock()
save_timer = None
SAVE_INTERVAL = 300  # 5分钟保存一次数据


def load_reading_contents():
    """从文件加载保存的阅读内容"""
    global reading_contents
    data_file = os.path.join(DATA_FOLDER, 'reading_contents.json')
    context_file = os.path.join(DATA_FOLDER, 'reading_context.json')

    try:
        # 首先加载主要元数据和章节内容
        if os.path.exists(data_file):
            with open(data_file, 'r', encoding='utf-8') as f:
                # 加载元数据和部分文本内容
                loaded_data = json.load(f)

                # 格式化为应用需要的格式
                with reading_contents_lock:
                    for book_filename, content in loaded_data.items():
                        # 确保基本结构存在
                        if not content.get('current_chapter'):
                            content['current_chapter'] = {'text': '', 'title': ''}
                        if not content.get('prev_chapter'):
                            content['prev_chapter'] = {'text': '', 'title': ''}
                        if not content.get('next_chapter'):
                            content['next_chapter'] = {'text': '', 'title': ''}

                        # 保存到全局变量中
                        reading_contents[book_filename] = content

                app.logger.info(f'已加载 {len(loaded_data)} 条阅读记录，包含部分文本内容')

        # 然后尝试加载精确上下文数据
        loaded_contexts = {}
        if os.path.exists(context_file):
            with open(context_file, 'r', encoding='utf-8') as f:
                loaded_contexts = json.load(f)
                app.logger.info(f'已加载 {len(loaded_contexts)} 条阅读上下文数据')

            # 将上下文数据合并到主数据中
            with reading_contents_lock:
                for book_filename, context in loaded_contexts.items():
                    if book_filename in reading_contents:
                        reading_contents[book_filename]['reading_context'] = context

    except Exception as e:
        app.logger.error(f'加载阅读内容数据时出错: {str(e)}')


def save_reading_contents():
    """将阅读内容保存到文件"""
    data_file = os.path.join(DATA_FOLDER, 'reading_contents.json')
    try:
        # 创建一个副本，包含元数据、部分文本内容和精确位置数据
        metadata_copy = {}
        context_snapshot = {}  # 保存阅读位置前后文本的快照

        with reading_contents_lock:
            for book_filename, content in reading_contents.items():
                # 深拷贝，不影响原数据
                book_data = json.loads(json.dumps(content))

                # 对于当前章节，保存两部分内容：
                # 1. 整个章节的前1000字用于兼容现有功能
                # 2. 当前阅读位置前500字和后500字，作为精确位置的上下文
                if 'current_chapter' in book_data and 'text' in book_data['current_chapter']:
                    full_text = book_data['current_chapter']['text']

                    # 创建一个新的结构保存当前位置上下文
                    reading_context = {
                        'before': '',
                        'after': '',
                        'position': 0,
                        'is_precise': False
                    }

                    # 首先，保留章节开始的1000字（兼容现有功能）
                    if full_text:
                        # 保存章节的前1000字
                        original_sample = full_text[:2000] if len(full_text) > 2000 else full_text

                        # 再尝试获取精确位置的前后文本
                        text_position = book_data.get('text_position', 0)
                        has_precise_position = book_data.get('has_precise_position', False)

                        if has_precise_position and text_position > 0 and len(full_text) > 0:
                            # 确保位置不超出范围
                            text_position = min(text_position, len(full_text) - 1)

                            # 计算前500字的起始位置
                            before_start = max(0, text_position - 500)
                            before_text = full_text[before_start:text_position]

                            # 计算后500字的结束位置
                            after_end = min(len(full_text), text_position + 500)
                            after_text = full_text[text_position:after_end]

                            # 保存上下文
                            reading_context = {
                                'before': before_text,
                                'after': after_text,
                                'position': text_position,
                                'is_precise': True,
                                'visible_text': book_data.get('visible_text', '')
                            }

                            # 保存到上下文快照中
                            context_snapshot[book_filename] = reading_context

                            # 将当前章节内容替换为原始样本（前1000字）
                            book_data['current_chapter']['text'] = original_sample
                        else:
                            # 没有精确位置，尝试使用百分比
                            percentage = book_data.get('percentage', 0)
                            if percentage > 0 and full_text:
                                # 根据百分比计算当前位置
                                position = min(int(len(full_text) * percentage), len(full_text) - 1)

                                # 计算前后500字
                                before_start = max(0, position - 500)
                                before_text = full_text[before_start:position]

                                after_end = min(len(full_text), position + 500)
                                after_text = full_text[position:after_end]

                                # 保存上下文
                                reading_context = {
                                    'before': before_text,
                                    'after': after_text,
                                    'position': position,
                                    'is_precise': False
                                }

                                # 保存到上下文快照中
                                context_snapshot[book_filename] = reading_context

                                # 将当前章节内容替换为原始样本（前1000字）
                                book_data['current_chapter']['text'] = original_sample
                            else:
                                # 没有位置信息，直接使用原始样本
                                book_data['current_chapter']['text'] = original_sample

                                # 保存空上下文
                                context_snapshot[book_filename] = {
                                    'before': '',
                                    'after': original_sample[:500],
                                    'position': 0,
                                    'is_precise': False
                                }
                    else:
                        # 文本为空，保存空上下文
                        context_snapshot[book_filename] = reading_context

                # 对于前一章节和后一章节，只保留标题
                if 'prev_chapter' in book_data and 'text' in book_data['prev_chapter']:
                    book_data['prev_chapter']['text'] = ''

                if 'next_chapter' in book_data and 'text' in book_data['next_chapter']:
                    book_data['next_chapter']['text'] = ''

                metadata_copy[book_filename] = book_data

        # 写入主要元数据文件
        with open(data_file, 'w', encoding='utf-8') as f:
            json.dump(metadata_copy, f, ensure_ascii=False, indent=2)

        # 写入精确位置上下文文件
        context_file = os.path.join(DATA_FOLDER, 'reading_context.json')
        with open(context_file, 'w', encoding='utf-8') as f:
            json.dump(context_snapshot, f, ensure_ascii=False, indent=2)

        app.logger.info(f'已保存 {len(metadata_copy)} 条阅读记录，包含完整内容和精确上下文')
    except Exception as e:
        app.logger.error(f'保存阅读内容数据时出错: {str(e)}')


def schedule_save():
    """定时保存数据的函数"""
    global save_timer
    save_reading_contents()
    save_timer = threading.Timer(SAVE_INTERVAL, schedule_save)
    save_timer.daemon = True  # 设为守护线程，主线程结束时自动结束
    save_timer.start()


# 初始化应用数据
with app.app_context():
    try:
        # 直接初始化
        load_reading_contents()
        schedule_save()
        app.logger.info("应用数据初始化成功")
    except Exception as e:
        app.logger.error(f"初始化数据时出错: {str(e)}")

# 添加一个标志位，表示是否已初始化
_is_initialized = False


@app.before_request
def ensure_initialization():
    """确保在第一个请求前完成初始化"""
    global _is_initialized
    if not _is_initialized:
        try:
            # 在请求上下文中再次尝试初始化
            with app.app_context():
                load_reading_contents()
                schedule_save()
            _is_initialized = True
            app.logger.info("应用数据在首次请求时初始化成功")
        except Exception as e:
            app.logger.error(f"首次请求初始化数据时出错: {str(e)}")


# 应用关闭时保存数据
def save_on_exit():
    """应用退出时保存数据"""
    if save_timer:
        save_timer.cancel()
    save_reading_contents()


# 注册应用上下文结束时的操作
@app.teardown_appcontext
def teardown_db(exception=None):
    """应用上下文结束时执行的操作"""
    save_on_exit()


# 为了向后兼容，也保留atexit注册
atexit.register(save_on_exit)


@app.route('/')
def home():
    return render_template('home.html', title="首页", book_cover=None)


# 添加访问上传文件的路由
@app.route('/uploads/<filename>')
def uploaded_file(filename):
    try:
        file_path = os.path.join(os.path.abspath(app.config['UPLOAD_FOLDER']), filename)
        app.logger.info(f'Requested file path: {file_path}')

        if not os.path.exists(file_path):
            app.logger.error(f'File not found: {file_path}')
            return jsonify({'error': 'File not found'}), 404

        if not os.path.isfile(file_path):
            app.logger.error(f'Not a file: {file_path}')
            return jsonify({'error': 'Not a file'}), 400

        if not os.access(file_path, os.R_OK):
            app.logger.error(f'File not readable: {file_path}')
            return jsonify({'error': 'File not readable'}), 403

        app.logger.info(f'Serving file: {file_path}')
        try:
            response = send_from_directory(os.path.abspath(app.config['UPLOAD_FOLDER']), filename)
            response.headers['Access-Control-Allow-Origin'] = '*'
            response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'
            return response
        except Exception as e:
            app.logger.error(f'Error sending file: {str(e)}')
            return jsonify({'error': 'Error sending file'}), 500
    except Exception as e:
        app.logger.error(f'Error serving file {filename}: {str(e)}')
        return jsonify({'error': str(e)}), 500


@app.route('/bookshelf')
def bookshelf():
    try:
        # 获取uploads文件夹中的所有epub文件
        epub_files = []
        upload_dir = os.path.abspath(app.config['UPLOAD_FOLDER'])
        app.logger.info(f'Scanning directory: {upload_dir}')

        if not os.path.exists(upload_dir):
            app.logger.warning(f'Upload directory does not exist, creating: {upload_dir}')
            os.makedirs(upload_dir)

        for file in os.listdir(upload_dir):
            file_path = os.path.join(upload_dir, file)
            if file.lower().endswith('.epub') and os.path.isfile(file_path) and os.access(file_path, os.R_OK):
                epub_files.append(file)
                app.logger.info(f'Found readable EPUB file: {file}')
            else:
                app.logger.warning(f'Skipping file: {file} (not an EPUB or not readable)')

        return render_template('bookshelf.html', books=epub_files, book_cover=None)
    except Exception as e:
        app.logger.error(f'Error in bookshelf route: {str(e)}')
        flash('加载书架时发生错误')
        return render_template('bookshelf.html', books=[], book_cover=None)


@app.route('/book/<filename>')
def read_book(filename):
    print("阅读书本")

    # 检查data/book-covers目录下是否有匹配的书籍封面
    book_cover = None
    book_covers_dir = os.path.join(DATA_FOLDER, 'book-covers')
    if os.path.exists(book_covers_dir):
        # 获取文件名（不带扩展名）用于匹配封面
        book_name = os.path.splitext(filename)[0]

        # 检查可能的封面文件格式
        possible_extensions = ['.jpg', '.jpeg', '.png', '.gif']
        for ext in possible_extensions:
            cover_path = os.path.join(book_covers_dir, book_name + ext)
            if os.path.exists(cover_path):
                # 找到封面，使用相对路径
                book_cover = '/data/book-covers/' + book_name + ext
                break

        # 如果找不到精确匹配的文件名，尝试部分匹配
        if not book_cover:
            for cover_file in os.listdir(book_covers_dir):
                if book_name.lower() in cover_file.lower() or cover_file.lower() in book_name.lower():
                    # 找到部分匹配的封面
                    book_cover = '/data/book-covers/' + cover_file
                    break
                else:
                    import aiImgAli
                    aiImgAli.client = OpenAI(
                        # 若没有配置环境变量，请用百炼API Key将下行替换为：api_key="sk-xxx",
                        api_key="sk-9b5eed7c71134acba5d977faa767c9e9",
                        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                    )

                    completion = aiImgAli.client.chat.completions.create(
                        model="qwen-plus",
                        # 此处以qwen-plus为例，可按需更换模型名称。模型列表：https://help.aliyun.com/zh/model-studio/getting-started/models
                        messages=[
                            {'role': 'system', 'content': aiImgAli.system_prompt},
                            {'role': 'user', 'content': book_name}],
                    )

                    # print(completion.model_dump_json())
                    content = aiImgAli.extract_content(completion)
                    print("提取的提示词:", content)

                    # 文生图
                    img_prompt = content
                    print('----sync call, please wait a moment----')

                    rsp = aiImgAli.ImageSynthesis.call(api_key="sk-9b5eed7c71134acba5d977faa767c9e9",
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
                            file_name = book_name + file_ext if file_ext else book_name + ".jpg"
                            file_path = os.path.join(save_dir, file_name)

                            with open(file_path, 'wb+') as f:
                                f.write(requests.get(result.url).content)
                    else:
                        print('sync_call Failed, status_code: %s, code: %s, message: %s' %
                              (rsp.status_code, rsp.code, rsp.message))

    # if book_cover is None:
    #     try:
    #         # 获取文本内容
    #         data = request.get_json()
    #         book_filename = data.get('book_filename', '')
    #
    #         if not book_filename:
    #             return jsonify({'error': '请提供书籍文件名'}), 400
    #     except Exception as e:
    #         app.logger.error(f'处理推荐请求时出错: {str(e)}')
    #         return jsonify({'error': str(e)}), 500

    # 传递封面路径到模板中
    return render_template('book.html', book_filename=filename, book_cover=book_cover)


@app.route('/upload_book', methods=['POST'])
def upload_book():
    if 'book' not in request.files:
        app.logger.warning('No file in request')
        flash('没有文件被上传')
        return redirect(url_for('bookshelf'))

    file = request.files['book']
    if file.filename == '':
        app.logger.warning('No selected file')
        flash('没有选择文件')
        return redirect(url_for('bookshelf'))

    if file and file.filename.lower().endswith('.epub'):
        try:
            filename = file.filename
            file_path = os.path.join(os.path.abspath(app.config['UPLOAD_FOLDER']), filename)
            app.logger.info(f'Saving file to: {file_path}')
            file.save(file_path)

            # 验证文件是否成功保存和可读
            if os.path.exists(file_path) and os.path.isfile(file_path) and os.access(file_path, os.R_OK):
                app.logger.info('File successfully saved and readable')
                flash('文件上传成功！')
            else:
                app.logger.error('File saved but not accessible')
                flash('文件已上传但无法访问，请检查文件权限！')
        except Exception as e:
            app.logger.error(f'Error saving file: {str(e)}')
            flash('文件上传过程中发生错误！')
    else:
        app.logger.warning('Invalid file type')
        flash('只允许上传EPUB文件！')

    return redirect(url_for('bookshelf'))


def get_epub_cover(epub_path):
    try:
        book = epub.read_epub(epub_path)

        # 尝试获取封面图片
        for item in book.get_items():
            if item.get_type() == ebooklib.ITEM_COVER or \
                    item.get_type() == ebooklib.ITEM_IMAGE:
                # 检查是否是封面图片
                if 'cover' in item.get_name().lower() or \
                        item.get_name() == book.get_metadata('OPF', 'cover'):
                    image_data = item.get_content()
                    image_base64 = base64.b64encode(image_data).decode('utf-8')
                    # 获取图片类型
                    ext = item.get_name().split('.')[-1].lower()
                    return f"data:image/{ext};base64,{image_base64}"

        # 如果没有找到封面图片，尝试获取第一页内容
        for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
            content = item.get_content().decode('utf-8')
            soup = BeautifulSoup(content, 'html.parser')
            # 查找第一个图片
            img = soup.find('img')
            if img:
                img_item = book.get_item_with_href(img['src'])
                if img_item:
                    image_data = img_item.get_content()
                    image_base64 = base64.b64encode(image_data).decode('utf-8')
                    ext = img_item.get_name().split('.')[-1].lower()
                    return f"data:image/{ext};base64,{image_base64}"
            break

    except Exception as e:
        print(f"Error getting cover for {epub_path}: {str(e)}")
    return None


@app.route('/get_cover/<filename>')
def get_cover(filename):
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    if os.path.exists(file_path):
        cover_data = get_epub_cover(file_path)
        if cover_data:
            return jsonify({'cover': cover_data})
    return jsonify({'cover': None})


@app.route('/get_book_cover/<filename>')
def get_book_cover(filename):
    """获取书籍的自定义封面图片路径（用于背景）"""
    # 检查data/book-covers目录下是否有匹配的书籍封面
    book_cover = None
    book_covers_dir = os.path.join(DATA_FOLDER, 'book-covers')
    if os.path.exists(book_covers_dir):
        # 获取文件名（不带扩展名）用于匹配封面
        book_name = os.path.splitext(filename)[0]

        # 检查可能的封面文件格式
        possible_extensions = ['.jpg', '.jpeg', '.png', '.gif']
        for ext in possible_extensions:
            cover_path = os.path.join(book_covers_dir, book_name + ext)
            if os.path.exists(cover_path):
                # 找到封面，使用相对路径
                book_cover = '/data/book-covers/' + book_name + ext
                break

        # 如果找不到精确匹配的文件名，尝试部分匹配
        if not book_cover:
            for cover_file in os.listdir(book_covers_dir):
                if book_name.lower() in cover_file.lower() or cover_file.lower() in book_name.lower():
                    # 找到部分匹配的封面
                    book_cover = '/data/book-covers/' + cover_file
                    break

    return jsonify({'cover': book_cover})


@app.route('/recommend', methods=['GET', 'POST'])
def recommend():
    if request.method == 'POST':
        try:
            # 获取文本内容
            data = request.get_json()
            book_filename = data.get('book_filename', '')
            recommendation_mode = data.get('recommendation_mode', 'free')  # 默认为自由推荐模式

            if not book_filename:
                return jsonify({'error': '请提供书籍文件名'}), 400

            # 读取reading_contents.json文件
            reading_contents_file = os.path.join(DATA_FOLDER, 'reading_contents.json')
            if not os.path.exists(reading_contents_file):
                return jsonify({'error': '没有找到阅读记录'}), 404

            try:
                with open(reading_contents_file, 'r', encoding='utf-8') as f:
                    reading_data = json.load(f)

                # 获取指定书籍的阅读内容
                book_content = reading_data.get(book_filename, {})
                if not book_content:
                    return jsonify({'error': '未找到该书籍的阅读记录'}), 404

                # 获取当前章节内容
                current_chapter = book_content.get('current_chapter', {})
                chapter_text = current_chapter.get('text', '')

                if not chapter_text:
                    return jsonify({'error': '当前章节没有内容'}), 400

                # 记录实际使用的文本内容
                app.logger.info(f'使用以下文本进行音乐推荐:\n{chapter_text[:200]}...')  # 只打印前200个字符

                if recommendation_mode == 'local':
                    # 本地推荐模式：从本地音乐库中推荐
                    app.logger.info('使用本地推荐模式')
                    
                    # 获取本地音乐列表
                    try:
                        music_files = []
                        for filename in os.listdir(MUSIC_FOLDER):
                            if filename.lower().endswith(('.mp3', '.wav', '.ogg', '.m4a')):
                                # 尝试从文件名解析歌曲信息
                                name_parts = os.path.splitext(filename)[0].split('_')
                                song_name = name_parts[0] if len(name_parts) > 0 else filename
                                artist = name_parts[1] if len(name_parts) > 1 else "未知歌手"
                                
                                music_files.append({
                                    'title': song_name,
                                    'artist': artist,
                                    'filename': filename
                                })
                        
                        if not music_files:
                            return jsonify({'error': '本地没有音乐文件'}), 404
                            
                        # 导入AI模块并重新初始化
                        import ai
                        from openai import OpenAI
                        
                        # 重新创建OpenAI客户端
                        ai.client = OpenAI(api_key="sk-a5cd337a4ba0408a8e4c3901f92e9604", base_url="https://api.deepseek.com")
                        
                        # 构建包含本地音乐列表的提示
                        music_list_text = "\n".join([f"{i+1}. {m['title']} - {m['artist']}" for i, m in enumerate(music_files)])
                        local_system_prompt = ai.system_prompt + f"\n\n仅从以下歌曲中进行推荐：\n{music_list_text}"
                        
                        # 调用AI获取推荐结果
                        ai.response = ai.client.chat.completions.create(
                            model="deepseek-chat",
                            messages=[
                                {"role": "system", "content": local_system_prompt},
                                {"role": "user", "content": chapter_text},
                            ],
                            stream=False,
                            response_format={
                                'type': 'json_object'
                            }
                        )
                        
                        # 获取结果
                        result = ai.response.choices[0].message.content
                        
                        # 解析JSON结果
                        recommendation = json.loads(result)
                        
                        # 确保推荐的音乐在本地存在
                        if 'music' in recommendation:
                            # 创建一个本地音乐标题到文件名的映射
                            music_map = {m['title'].lower(): m['filename'] for m in music_files}
                            
                            # 过滤和转换推荐结果
                            local_music = []
                            for song in recommendation['music']:
                                title = song.get('title', '').lower()
                                
                                # 尝试精确匹配
                                if title in music_map:
                                    filename = music_map[title]
                                    local_music.append({
                                        'title': song.get('title'),
                                        'mood': song.get('mood', ''),
                                        'reason': song.get('reason', ''),
                                        'local_filename': filename
                                    })
                                else:
                                    # 尝试部分匹配
                                    for local_title, local_filename in music_map.items():
                                        if title in local_title or local_title in title:
                                            local_music.append({
                                                'title': song.get('title'),
                                                'mood': song.get('mood', ''),
                                                'reason': song.get('reason', ''),
                                                'local_filename': local_filename
                                            })
                                            break
                            
                            recommendation['music'] = local_music
                        
                        with open("./data/recommendation.json", 'w') as file:
                            json.dump(recommendation, file)
                        
                        return jsonify(recommendation)
                        
                    except Exception as e:
                        app.logger.error(f'本地推荐模式出错: {str(e)}')
                        return jsonify({'error': f'本地推荐失败: {str(e)}'}), 500
                else:
                    # 自由推荐模式：使用原有逻辑
                    app.logger.info('使用自由推荐模式')
                    
                    # 导入AI模块并重新初始化
                    import ai
                    from openai import OpenAI

                    # 重新创建OpenAI客户端
                    ai.client = OpenAI(api_key="sk-a5cd337a4ba0408a8e4c3901f92e9604", base_url="https://api.deepseek.com")

                    # 设置用户提示
                    ai.user_prompt = chapter_text

                    # 重新调用AI获取推荐结果
                    ai.response = ai.client.chat.completions.create(
                        model="deepseek-chat",
                        messages=[
                            {"role": "system", "content": ai.system_prompt},
                            {"role": "user", "content": ai.user_prompt},
                        ],
                        stream=False,
                        response_format={
                            'type': 'json_object'
                        }
                    )

                    # 获取结果
                    result = ai.response.choices[0].message.content

                    # 解析JSON结果
                    recommendation = json.loads(result)
                    with open("./data/recommendation.json", 'w') as file:
                        json.dump(recommendation, file)

                    return jsonify(recommendation)

            except json.JSONDecodeError:
                return jsonify({'error': '阅读记录文件格式错误'}), 500

        except Exception as e:
            app.logger.error(f'处理推荐请求时出错: {str(e)}')
            return jsonify({'error': str(e)}), 500

    return render_template('recommend.html', title='BGM推荐', book_cover=None)


@app.route('/analyze', methods=['GET', 'POST'])
def analyze():
    autoplay = request.args.get('autoplay', 'false').lower() == 'true'
    return render_template('music_player.html', title="音乐播放器", autoplay=autoplay, book_cover=None)


@app.route('/save_reading_content', methods=['POST'])
def save_reading_content():
    """接收并保存用户当前阅读内容及章节信息"""
    try:
        if not request.is_json:
            return jsonify({'error': '请求必须是JSON格式'}), 400

        data = request.get_json()
        book_filename = data.get('book_filename')
        cfi = data.get('cfi')
        chapter_href = data.get('chapter_href')
        chapter_id = data.get('chapter_id')
        percentage = data.get('percentage', 0)
        text_position = data.get('text_position', 0)
        text_content_size = data.get('text_content_size', 0)
        visible_text = data.get('visible_text', '')
        visible_range = data.get('visible_range', {})

        if not book_filename or not cfi or not chapter_href:
            return jsonify({'error': '缺少必要参数'}), 400

        # 获取书籍完整路径
        book_path = os.path.join(app.config['UPLOAD_FOLDER'], book_filename)
        if not os.path.exists(book_path):
            return jsonify({'error': '书籍文件不存在'}), 404

        # 提取当前章节和前后章节内容
        content_data = extract_chapter_contents(book_path, chapter_href, chapter_id)

        # 安全地更新阅读内容存储
        with reading_contents_lock:
            # 更新记录
            reading_contents[book_filename] = {
                'timestamp': os.path.getmtime(book_path),
                'cfi': cfi,
                'current_chapter': content_data['current'],
                'prev_chapter': content_data['prev'],
                'next_chapter': content_data['next'],
                'chapter_title': data.get('chapter_title', ''),
                'percentage': percentage,
                'chapter_href': chapter_href,
                'chapter_id': chapter_id,
                'content_length': len(content_data['current'].get('text', '')),
                'text_position': text_position,
                'text_content_size': text_content_size,
                'visible_text': visible_text,
                'visible_range': visible_range,
                # 添加一个标记，表示这是精确位置
                'has_precise_position': bool(visible_text) and text_position > 0
            }

            # 记录日志
            chapter_title = data.get('chapter_title', '')
            position_info = f"精确位置: {text_position}" if visible_text else f"估算位置: {text_position}"
            app.logger.info(
                f'已保存用户阅读内容: {book_filename}, 章节: {chapter_title}, 进度: {percentage:.2%}, {position_info}')

        return jsonify({
            'success': True,
            'message': '阅读内容已保存',
            'content_size': len(content_data['current'].get('text', '')),
            'precise_position': bool(visible_text) and text_position > 0
        })

    except Exception as e:
        app.logger.error(f'保存阅读内容时出错: {str(e)}')
        return jsonify({'error': f'服务器处理错误: {str(e)}'}), 500


def extract_chapter_contents(book_path, chapter_href, chapter_id):
    """从EPUB中提取当前章节及前后章节的内容"""
    try:
        # 读取EPUB文件
        book = epub.read_epub(book_path)

        # 初始化返回数据
        result = {
            'current': {'text': '', 'title': ''},
            'prev': {'text': '', 'title': ''},
            'next': {'text': '', 'title': ''}
        }

        # 获取spine项目列表（书籍的章节顺序）
        spine_items = list(book.spine)
        current_index = -1

        # 先通过chapter_id查找当前章节索引
        if chapter_id:
            for i, item in enumerate(spine_items):
                if item[0] == chapter_id:  # spine格式为(id, linear)
                    current_index = i
                    break

        # 如果找不到，再通过href查找
        if current_index == -1 and chapter_href:
            for i, item in enumerate(spine_items):
                item_id = item[0]
                item_obj = book.get_item_with_id(item_id)
                if item_obj and item_obj.get_name() == chapter_href or chapter_href.endswith(item_obj.get_name()):
                    current_index = i
                    break

        if current_index == -1:
            # 如果仍然找不到，记录错误
            app.logger.error(f'无法在EPUB中找到章节: {chapter_href}, ID: {chapter_id}')
            return result

        # 获取当前章节内容
        current_item_id = spine_items[current_index][0]
        current_item = book.get_item_with_id(current_item_id)
        if current_item:
            current_content = current_item.get_content().decode('utf-8')
            soup = BeautifulSoup(current_content, 'html.parser')
            result['current']['text'] = soup.get_text(strip=True)
            # 尝试获取章节标题
            title_tag = soup.find(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'title'])
            if title_tag:
                result['current']['title'] = title_tag.get_text(strip=True)

        # 获取前一章内容（如果存在）
        if current_index > 0:
            prev_item_id = spine_items[current_index - 1][0]
            prev_item = book.get_item_with_id(prev_item_id)
            if prev_item:
                prev_content = prev_item.get_content().decode('utf-8')
                soup = BeautifulSoup(prev_content, 'html.parser')
                result['prev']['text'] = soup.get_text(strip=True)
                title_tag = soup.find(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'title'])
                if title_tag:
                    result['prev']['title'] = title_tag.get_text(strip=True)

        # 获取后一章内容（如果存在）
        if current_index < len(spine_items) - 1:
            next_item_id = spine_items[current_index + 1][0]
            next_item = book.get_item_with_id(next_item_id)
            if next_item:
                next_content = next_item.get_content().decode('utf-8')
                soup = BeautifulSoup(next_content, 'html.parser')
                result['next']['text'] = soup.get_text(strip=True)
                title_tag = soup.find(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'title'])
                if title_tag:
                    result['next']['title'] = title_tag.get_text(strip=True)

        return result

    except Exception as e:
        app.logger.error(f'提取章节内容时出错: {str(e)}')
        return {
            'current': {'text': '', 'title': ''},
            'prev': {'text': '', 'title': ''},
            'next': {'text': '', 'title': ''}
        }


# 添加一个API接口用于检索已保存的阅读内容（可用于调试或其他功能）
@app.route('/api/reading_content/<filename>', methods=['GET'])
def get_reading_content(filename):
    """获取指定书籍的已保存阅读内容"""
    with reading_contents_lock:
        if filename in reading_contents:
            # 仅返回必要信息，不包括完整内容（可能很大）
            content = reading_contents[filename]
            return jsonify({
                'book_filename': filename,
                'chapter_title': content.get('chapter_title', ''),
                'percentage': content.get('percentage', 0),
                'has_content': True,
                'timestamp': content.get('timestamp'),
                'current_chapter_length': len(content.get('current', {}).get('text', '')),
                'has_prev_chapter': bool(content.get('prev', {}).get('text')),
                'has_next_chapter': bool(content.get('next', {}).get('text'))
            })
        else:
            return jsonify({'error': '未找到该书籍的阅读内容'}), 404


# 添加API端点用于获取精确阅读上下文
@app.route('/api/reading_context/<filename>', methods=['GET'])
def get_reading_context(filename):
    """获取指定书籍的精确阅读上下文"""
    with reading_contents_lock:
        if filename in reading_contents and 'reading_context' in reading_contents[filename]:
            context = reading_contents[filename]['reading_context']
            chapter_title = reading_contents[filename].get('chapter_title', '')

            # 计算上下文信息
            before_length = len(context.get('before', ''))
            after_length = len(context.get('after', ''))
            position = context.get('position', 0)
            is_precise = context.get('is_precise', False)

            return jsonify({
                'book_filename': filename,
                'chapter_title': chapter_title,
                'before_text_summary': context.get('before', '')[:100] + "..." if before_length > 100 else context.get(
                    'before', ''),
                'after_text_summary': context.get('after', '')[:100] + "..." if after_length > 100 else context.get(
                    'after', ''),
                'before_length': before_length,
                'after_length': after_length,
                'position': position,
                'is_precise': is_precise,
                'visible_text': context.get('visible_text', '')[:100] if context.get('visible_text') else ''
            })
        else:
            # 尝试加载context文件中的数据
            context_file = os.path.join(DATA_FOLDER, 'reading_context.json')
            if os.path.exists(context_file):
                try:
                    with open(context_file, 'r', encoding='utf-8') as f:
                        contexts = json.load(f)
                        if filename in contexts:
                            context = contexts[filename]
                            # 计算上下文信息
                            before_length = len(context.get('before', ''))
                            after_length = len(context.get('after', ''))

                            return jsonify({
                                'book_filename': filename,
                                'before_text_summary': context.get('before', '')[
                                                       :100] + "..." if before_length > 100 else context.get('before',
                                                                                                             ''),
                                'after_text_summary': context.get('after', '')[
                                                      :100] + "..." if after_length > 100 else context.get('after', ''),
                                'before_length': before_length,
                                'after_length': after_length,
                                'position': context.get('position', 0),
                                'is_precise': context.get('is_precise', False),
                                'visible_text': context.get('visible_text', '')[:100] if context.get(
                                    'visible_text') else '',
                                'from_file': True
                            })
                except Exception as e:
                    app.logger.error(f'从文件加载上下文时出错: {str(e)}')

            return jsonify({'error': '未找到该书籍的阅读上下文'}), 404


def download_music(url, filename, cover_url=None):
    """下载音乐文件和封面图片到本地"""
    try:
        # 检查文件是否已存在
        file_path = os.path.join(MUSIC_FOLDER, filename)
        if os.path.exists(file_path):
            app.logger.info(f'音乐文件已存在，直接使用: {file_path}')

            # 即使音乐文件存在，也尝试下载封面（如果没有的话）
            if cover_url:
                cover_filename = os.path.splitext(filename)[0] + '.jpg'  # 使用与音乐相同的文件名，但扩展名为jpg
                cover_path = os.path.join(MUSIC_FOLDER, cover_filename)
                if not os.path.exists(cover_path):
                    download_cover(cover_url, cover_filename)

            return file_path

        # 设置请求头，避免一些服务器的限制
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }

        # 下载音乐文件
        app.logger.info(f'开始下载音乐文件: {url}')
        response = requests.get(url, stream=True, headers=headers, timeout=30)
        response.raise_for_status()

        # 保存音乐文件
        with open(file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)

        app.logger.info(f'音乐文件下载完成: {file_path}')

        # 下载封面图片（如果有URL）
        if cover_url:
            cover_filename = os.path.splitext(filename)[0] + '.jpg'  # 使用与音乐相同的文件名，但扩展名为jpg
            download_cover(cover_url, cover_filename)

        return file_path
    except Exception as e:
        app.logger.error(f'下载音乐文件时出错: {str(e)}')
        return None


def download_cover(url, filename):
    """下载封面图片到本地"""
    try:
        if not url:
            app.logger.warning(f'未提供封面URL，跳过下载')
            return None

        # 检查文件是否已存在
        file_path = os.path.join(MUSIC_FOLDER, filename)
        if os.path.exists(file_path):
            app.logger.info(f'封面图片已存在，直接使用: {file_path}')
            return file_path

        # 设置请求头
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }

        # 下载封面图片
        app.logger.info(f'开始下载封面图片: {url}')
        response = requests.get(url, stream=True, headers=headers, timeout=30)
        response.raise_for_status()

        # 保存封面图片
        with open(file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)

        app.logger.info(f'封面图片下载完成: {file_path}')
        return file_path
    except Exception as e:
        app.logger.error(f'下载封面图片时出错: {str(e)}')
        return None


@app.route('/api/search_music')
def search_music():
    """搜索音乐API"""
    try:
        name = request.args.get('name', '')
        if not name:
            app.logger.error('未提供搜索关键词')
            return jsonify({'error': '请输入歌曲名称'}), 400

        # 记录请求信息
        app.logger.info(f'收到音乐搜索请求: {name}')

        # 调用新的API
        api_url = f'https://wmkxz.cn/api/qqyy?msg={quote(name)}&n=1&apikey=abe6e9be099f3f04ff590ab3a917c111'
        app.logger.info(f'调用音乐搜索API: {api_url}')

        try:
            response = requests.get(api_url, timeout=10)
            response.raise_for_status()  # 确保响应状态码为200
            data = response.json()
            app.logger.info(f'API返回数据: {data}')
        except requests.exceptions.RequestException as e:
            app.logger.error(f'请求外部API失败: {str(e)}')
            return jsonify({'error': '无法连接到音乐服务，请稍后再试'}), 503
        except ValueError as e:
            app.logger.error(f'解析API响应JSON失败: {str(e)}')
            return jsonify({'error': '服务返回的数据格式有误'}), 500

        if data.get('code') == 200 and data.get('url'):
            try:
                # 生成文件名 (使用安全的文件名)
                filename = f"{data.get('name', '未知歌曲')}_{data.get('singer', '未知歌手')}.mp3"
                filename = "".join(c for c in filename if c.isalnum() or c in (' ', '-', '_', '.'))
                filename = filename.replace(' ', '_')  # 空格替换为下划线

                # 获取封面URL
                cover_url = data.get('cover', '')

                # 下载音乐文件和封面
                app.logger.info(f'准备下载音乐文件: {data["url"]}')
                file_path = download_music(data["url"], filename, cover_url)

                if file_path:
                    app.logger.info(f'音乐文件下载成功: {file_path}')

                    # 构建封面文件路径（如果有的话）
                    cover_path = ''
                    if cover_url:
                        cover_filename = os.path.splitext(filename)[0] + '.jpg'
                        cover_path = f'/data/music/{cover_filename}'

                    # 返回本地文件路径
                    result = [{
                        'id': filename,
                        'name': data.get('name', '未知歌曲'),
                        'artist': data.get('singer', '未知歌手'),
                        'album': data.get('quality', ''),
                        'url': f'/data/music/{filename}',
                        'pic': cover_path or data.get('cover', ''),  # 优先使用本地封面路径
                        'type': 'local'
                    }]
                    app.logger.info(f'返回搜索结果: {result}')
                    return jsonify(result)
                else:
                    app.logger.error('音乐文件下载失败')
                    return jsonify({'error': '下载音乐文件失败'}), 500
            except Exception as e:
                app.logger.error(f'处理音乐数据时出错: {str(e)}')
                return jsonify({'error': '处理音乐数据时出错'}), 500
        else:
            # 修复类型检查问题
            if isinstance(data, dict):
                error_msg = data.get('msg', '未找到相关音乐')
            else:
                error_msg = '搜索失败，API返回无效响应'

            app.logger.error(f'API返回错误: {data}')
            return jsonify({'error': error_msg}), 404

    except Exception as e:
        app.logger.error(f'搜索音乐时出错: {str(e)}')
        return jsonify({'error': '服务器内部错误'}), 500


@app.route('/data/music/<filename>')
def serve_music(filename):
    """提供本地音乐文件访问"""
    try:
        return send_from_directory(MUSIC_FOLDER, filename)
    except Exception as e:
        app.logger.error(f'访问音乐文件时出错: {str(e)}')
        return jsonify({'error': '文件不存在'}), 404


@app.route('/data/book-covers/<filename>')
def serve_book_cover(filename):
    """提供书籍封面图片访问"""
    try:
        book_covers_dir = os.path.join(DATA_FOLDER, 'book-covers')
        return send_from_directory(book_covers_dir, filename)
    except Exception as e:
        app.logger.error(f'访问书籍封面图片时出错: {str(e)}')
        return jsonify({'error': '封面图片不存在'}), 404


@app.route('/api/local_music')
def get_local_music():
    """获取音乐文件夹下的所有音乐文件"""
    try:
        music_files = []
        for filename in os.listdir(MUSIC_FOLDER):
            if filename.lower().endswith(('.mp3', '.wav', '.ogg', '.m4a', '.flac')):
                file_path = os.path.join(MUSIC_FOLDER, filename)
                file_stat = os.stat(file_path)

                # 尝试从文件名解析歌曲信息
                name_parts = os.path.splitext(filename)[0].split('_')
                song_name = name_parts[0] if len(name_parts) > 0 else filename
                artist = name_parts[1] if len(name_parts) > 1 else "未知歌手"

                # 检查是否存在同名的封面图片
                cover_filename = os.path.splitext(filename)[0] + '.jpg'
                cover_path = os.path.join(MUSIC_FOLDER, cover_filename)
                pic_url = f'/data/music/{cover_filename}' if os.path.exists(cover_path) else ""

                music_files.append({
                    'id': filename,
                    'name': song_name,
                    'artist': artist,
                    'album': "本地音乐",
                    'url': f'/data/music/{filename}',
                    'pic': pic_url,  # 使用本地封面路径
                    'size': file_stat.st_size,
                    'modified': file_stat.st_mtime,
                    'type': 'local'
                })

        # 按修改时间排序，最新的在前面
        music_files.sort(key=lambda x: x['modified'], reverse=True)

        return jsonify(music_files)
    except Exception as e:
        app.logger.error(f'获取本地音乐列表时出错: {str(e)}')
        return jsonify({'error': '获取本地音乐列表失败'}), 500


@app.route('/api/recommendation_info')
def get_recommendation_info():
    """获取AI推荐的音乐信息"""
    try:
        recommendation_file = os.path.join(DATA_FOLDER, 'recommendation.json')
        if os.path.exists(recommendation_file):
            with open(recommendation_file, 'r', encoding='utf-8') as f:
                recommendation_data = json.load(f)
                return jsonify(recommendation_data)
        return jsonify({'error': '没有找到推荐信息'}), 404
    except Exception as e:
        app.logger.error(f'获取推荐信息时出错: {str(e)}')
        return jsonify({'error': '获取推荐信息失败'}), 500


def parse_qq_music_playlist(playlist_url):
    """解析QQ音乐歌单，返回歌曲列表"""
    try:
        app.logger.info(f'开始解析QQ音乐歌单: {playlist_url}')
        
        # 验证URL格式
        if not ('y.qq.com' in playlist_url or 'i.y.qq.com' in playlist_url):
            app.logger.error('不是有效的QQ音乐歌单链接')
            return []
            
        # 设置API请求
        api_url = f'https://www.52api.cn/api/qqMusic_details?key=UoUnzlrUpu0OTtqUz2E3XKQMpX&url={quote(playlist_url)}'
        app.logger.info(f'调用歌单API: {api_url}')
        
        # 请求歌单数据
        response = requests.get(api_url, timeout=15)
        response.raise_for_status()
        
        # 解析响应数据
        data = response.json()
        app.logger.info(f'歌单API响应: {data.keys() if isinstance(data, dict) else "非字典响应"}')
        
        if isinstance(data, dict) and data.get('code') == 200 and data.get('data'):
            song_list = data['data'].get('detailsList', [])
            app.logger.info(f'成功获取歌单，共 {len(song_list)} 首歌曲')
            return song_list
        else:
            app.logger.error(f'歌单API返回无效数据: {data}')
            return []
            
    except requests.exceptions.RequestException as e:
        app.logger.error(f'请求歌单API失败: {str(e)}')
        return []
    except ValueError as e:
        app.logger.error(f'解析歌单JSON响应失败: {str(e)}')
        return []
    except Exception as e:
        app.logger.error(f'解析QQ音乐歌单时出错: {str(e)}')
        return []


@app.route('/recommend_playlist', methods=['POST'])
def recommend_playlist():
    """处理基于QQ音乐歌单的推荐请求"""
    try:
        # 获取请求数据
        data = request.get_json()
        book_filename = data.get('book_filename', '')
        playlist_url = data.get('playlist_url', '')
        
        app.logger.info(f'收到歌单推荐请求: 书籍={book_filename}, 歌单链接={playlist_url}')
        
        if not book_filename or not playlist_url:
            return jsonify({'error': '缺少必要参数'}), 400
            
        # 获取书籍内容
        reading_contents_file = os.path.join(DATA_FOLDER, 'reading_contents.json')
        if not os.path.exists(reading_contents_file):
            return jsonify({'error': '没有找到阅读记录'}), 404
            
        try:
            with open(reading_contents_file, 'r', encoding='utf-8') as f:
                reading_data = json.load(f)
                
            # 获取指定书籍的阅读内容
            book_content = reading_data.get(book_filename, {})
            if not book_content:
                return jsonify({'error': '未找到该书籍的阅读记录'}), 404
                
            # 获取当前章节内容
            current_chapter = book_content.get('current_chapter', {})
            chapter_text = current_chapter.get('text', '')
            
            if not chapter_text:
                return jsonify({'error': '当前章节没有内容'}), 400
                
            # 解析QQ音乐歌单
            song_list = parse_qq_music_playlist(playlist_url)
            
            if not song_list:
                return jsonify({'error': '无法解析歌单或歌单为空'}), 400
                
            app.logger.info(f'成功解析歌单，共 {len(song_list)} 首歌曲')
            
            # 导入AI模块并重新初始化
            import ai
            from openai import OpenAI
            
            # 重新创建OpenAI客户端
            ai.client = OpenAI(api_key="sk-a5cd337a4ba0408a8e4c3901f92e9604", base_url="https://api.deepseek.com")
            
            # 构建包含歌单音乐列表的提示
            music_list_text = "\n".join([
                f"{i+1}. {song.get('songName', '未知歌曲')} - {song.get('singer', [{}])[0].get('name', '未知歌手') if isinstance(song.get('singer'), list) else '未知歌手'}" 
                for i, song in enumerate(song_list)
            ])
            
            playlist_system_prompt = ai.system_prompt + f"\n\n仅从以下歌曲中进行推荐：\n{music_list_text}"
            
            app.logger.info(f'调用AI进行歌单推荐')
            
            # 调用AI获取推荐结果
            ai.response = ai.client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {"role": "system", "content": playlist_system_prompt},
                    {"role": "user", "content": chapter_text},
                ],
                stream=False,
                response_format={
                    'type': 'json_object'
                }
            )
            
            # 获取结果
            result = ai.response.choices[0].message.content
            
            # 解析JSON结果
            recommendation = json.loads(result)
            app.logger.info(f'AI推荐结果: {recommendation.keys() if isinstance(recommendation, dict) else "非字典响应"}')
            
            # 处理推荐结果 - 将歌曲名称与歌单中的歌曲匹配，并添加下载信息
            if 'music' in recommendation and isinstance(recommendation['music'], list):
                # 创建歌单中歌曲名称到歌曲信息的映射
                song_map = {song.get('songName', '').lower(): song for song in song_list}
                
                # 处理每一首推荐的歌曲
                for i, song in enumerate(recommendation['music']):
                    title = song.get('title', '').lower()
                    app.logger.info(f'处理推荐歌曲: {title}')
                    
                    # 尝试精确匹配歌单中的歌曲
                    matched_song = None
                    if title in song_map:
                        matched_song = song_map[title]
                    else:
                        # 尝试部分匹配
                        for song_name, song_data in song_map.items():
                            if title in song_name or song_name in title:
                                matched_song = song_data
                                break
                    
                    if matched_song:
                        # 找到匹配的歌曲，记录歌曲信息
                        singer_name = matched_song.get('singer', [{}])[0].get('name', '未知歌手') if isinstance(matched_song.get('singer'), list) else '未知歌手'
                        app.logger.info(f'找到匹配歌曲: {matched_song.get("songName")} - {singer_name}')
                        recommendation['music'][i]['matched'] = {
                            'name': matched_song.get('songName', ''),
                            'singer': singer_name,
                            'album': matched_song.get('albumName', ''),
                            'source': 'playlist'
                        }
            
            # 保存推荐结果
            with open(os.path.join(DATA_FOLDER, 'recommendation.json'), 'w', encoding='utf-8') as file:
                json.dump(recommendation, file, ensure_ascii=False, indent=2)
            
            app.logger.info('歌单推荐完成，结果已保存')
            return jsonify(recommendation)
            
        except json.JSONDecodeError as e:
            app.logger.error(f'阅读记录或推荐结果JSON解析错误: {str(e)}')
            return jsonify({'error': 'JSON格式错误'}), 500
            
    except Exception as e:
        app.logger.error(f'处理歌单推荐请求时出错: {str(e)}')
        return jsonify({'error': str(e)}), 500


@app.route('/save_recommendation_status', methods=['POST'])
def save_recommendation_status():
    """保存带有下载状态的增强版推荐数据"""
    try:
        # 获取推荐状态数据
        recommendation_data = request.get_json()
        if not recommendation_data:
            return jsonify({'error': '没有提供推荐数据'}), 400
        
        app.logger.info(f'保存增强版推荐数据，包含 {recommendation_data.get("download_status", {}).get("total", 0)} 首歌曲的下载状态')
        
        # 保存到文件
        recommendation_file = os.path.join(DATA_FOLDER, 'recommendation_enhanced.json')
        with open(recommendation_file, 'w', encoding='utf-8') as f:
            json.dump(recommendation_data, f, ensure_ascii=False, indent=2)
        
        # 同时更新原始recommendation.json文件，保持兼容性
        original_file = os.path.join(DATA_FOLDER, 'recommendation.json')
        with open(original_file, 'w', encoding='utf-8') as f:
            # 移除下载状态信息，只保留原始推荐数据
            original_data = recommendation_data.copy()
            if 'download_status' in original_data:
                del original_data['download_status']
            json.dump(original_data, f, ensure_ascii=False, indent=2)
        
        return jsonify({'success': True, 'message': '推荐状态保存成功'})
    except Exception as e:
        app.logger.error(f'保存推荐状态时出错: {str(e)}')
        return jsonify({'error': f'保存推荐状态失败: {str(e)}'}), 500


@app.route('/api/recommendation_enhanced')
def get_enhanced_recommendation():
    """获取带有下载状态的增强版推荐数据"""
    try:
        recommendation_file = os.path.join(DATA_FOLDER, 'recommendation_enhanced.json')
        if os.path.exists(recommendation_file):
            with open(recommendation_file, 'r', encoding='utf-8') as f:
                recommendation_data = json.load(f)
                return jsonify(recommendation_data)
        else:
            # 如果增强版文件不存在，返回普通版本
            return get_recommendation_info()
    except Exception as e:
        app.logger.error(f'获取增强版推荐信息时出错: {str(e)}')
        return jsonify({'error': '获取推荐信息失败'}), 500


if __name__ == '__main__':
    # server = pywsgi.WSGIServer(('127.0.0.1', 5000), app)
    # server.serve_forever()
    app.run()
