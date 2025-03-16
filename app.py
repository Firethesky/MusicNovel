import atexit
import base64
import json
import os
import threading
import time
from threading import Lock

import ebooklib
from bs4 import BeautifulSoup
from ebooklib import epub
from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory, jsonify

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

# 存储用户阅读内容的变量和互斥锁，防止并发问题
reading_contents = {}
reading_contents_lock = Lock()
save_timer = None
SAVE_INTERVAL = 300  # 5分钟保存一次数据

def load_reading_contents():
    """从文件加载保存的阅读内容"""
    global reading_contents
    data_file = os.path.join(DATA_FOLDER, 'reading_contents.json')
    try:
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
    except Exception as e:
        app.logger.error(f'加载阅读内容数据时出错: {str(e)}')

def save_reading_contents():
    """将阅读内容保存到文件"""
    data_file = os.path.join(DATA_FOLDER, 'reading_contents.json')
    try:
        # 创建一个只包含元数据和有限内容的副本
        metadata_copy = {}
        with reading_contents_lock:
            for book_filename, content in reading_contents.items():
                # 深拷贝，不影响原数据
                book_data = json.loads(json.dumps(content))
                
                # 对于当前章节，保留有限的文本内容（当前位置及后面的1000字）
                if 'current_chapter' in book_data and 'text' in book_data['current_chapter']:
                    full_text = book_data['current_chapter']['text']
                    
                    # 尝试使用更精确的文本位置
                    text_position = book_data.get('text_position', 0)
                    
                    # 如果有精确位置，使用它；否则使用百分比估算
                    if text_position > 0 and full_text:
                        # 确保位置不超出范围
                        current_pos = min(text_position, len(full_text) - 1) if len(full_text) > 0 else 0
                        # 保留当前位置及后面的1000字
                        book_data['current_chapter']['text'] = full_text[current_pos:current_pos+1000]
                    else:
                        # 使用百分比估算位置
                        percentage = book_data.get('percentage', 0)
                        if percentage > 0 and full_text:
                            # 根据百分比计算当前位置
                            current_pos = min(int(len(full_text) * percentage), len(full_text) - 1) if len(full_text) > 0 else 0
                            # 保留当前位置及后面的1000字
                            book_data['current_chapter']['text'] = full_text[current_pos:current_pos+1000]
                        else:
                            # 如果没有位置信息，保留前1000字
                            book_data['current_chapter']['text'] = full_text[:1000] if full_text else ''
                        
                # 对于前一章节，只保留标题
                if 'prev_chapter' in book_data and 'text' in book_data['prev_chapter']:
                    book_data['prev_chapter']['text'] = ''
                    
                # 对于后一章节，只保留标题
                if 'next_chapter' in book_data and 'text' in book_data['next_chapter']:
                    book_data['next_chapter']['text'] = ''
                
                metadata_copy[book_filename] = book_data
        
        # 写入文件
        with open(data_file, 'w', encoding='utf-8') as f:
            json.dump(metadata_copy, f, ensure_ascii=False, indent=2)
        
        app.logger.info(f'已保存 {len(metadata_copy)} 条阅读记录，包含部分文本内容')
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

# 注册应用上下文关闭时的操作
@app.teardown_appcontext
def teardown_db(exception=None):
    """应用上下文结束时执行的操作"""
    save_on_exit()

# 为了向后兼容，也保留atexit注册
atexit.register(save_on_exit)

@app.route('/')
def home():
    return render_template('home.html', title="首页")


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
                
        return render_template('bookshelf.html', books=epub_files)
    except Exception as e:
        app.logger.error(f'Error in bookshelf route: {str(e)}')
        flash('加载书架时发生错误')
        return render_template('bookshelf.html', books=[])


@app.route('/book/<filename>')
def read_book(filename):
    return render_template('book.html', book_filename=filename)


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


@app.route('/recommend', methods=['GET', 'POST'])
def recommend():
    if request.method == 'POST':
        text = request.form.get('text')
        if not text:
            flash('请输入文本内容！')
            return redirect(url_for('recommend'))
        # TODO: 调用 AI 模型处理文本并匹配 BGM
        recommendation = "【模拟推荐】推荐播放《电影原声示例曲》"
        return render_template('recommend_result.html', title='BGM推荐结果', result=recommendation)
    return render_template('recommend.html', title="BGM推荐")


@app.route('/analyze', methods=['GET', 'POST'])
def analyze():
    if request.method == 'POST':
        if 'music_file' not in request.files:
            flash('未找到上传的文件！')
            return redirect(url_for('analyze'))
        file = request.files['music_file']
        if file.filename == '':
            flash('请选择一个音乐文件！')
            return redirect(url_for('analyze'))
        if file:
            filename = file.filename
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            # TODO: 调用 OpenSMILE 或其他工具进行音乐情感分析
            analysis_result = "【模拟分析】该音乐情感偏向温暖与激昂。"
            return render_template('analyze_result.html', title='音乐情感分析结果', result=analysis_result)
    return render_template('analyze.html', title="音乐情感分析")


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
            # 检查是否已有该书的记录
            existing_record = reading_contents.get(book_filename, {})
            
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
                'text_content_size': text_content_size
            }
            
            # 记录日志
            chapter_title = data.get('chapter_title', '')
            app.logger.info(f'已保存用户阅读内容: {book_filename}, 章节: {chapter_title}, 进度: {percentage:.2%}, 文本位置: {text_position}/{text_content_size}')
        
        return jsonify({
            'success': True, 
            'message': '阅读内容已保存',
            'content_size': len(content_data['current'].get('text', ''))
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
            result['current']['text'] = soup.get_text(separator=' ', strip=True)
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
                result['prev']['text'] = soup.get_text(separator=' ', strip=True)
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
                result['next']['text'] = soup.get_text(separator=' ', strip=True)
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


if __name__ == '__main__':
    app.run(debug=True)
