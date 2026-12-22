import os
import json
import tempfile
import traceback
from datetime import datetime
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, send_file
from flask import send_from_directory
from flask_cors import CORS
import requests
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import uuid
import logging
import time
import io
import re
from urllib.parse import quote

# 配置日志
logging.basicConfig(level=logging.DEBUG if os.environ.get('FLASK_DEBUG') == '1' else logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
app.config['MAX_CONTENT_LENGTH'] = 20 * 1024 * 1024  # 20MB，与前端文件大小提示一致
# HTTPS 部署默认开启 Secure Cookie；若临时用 http 调试，可在 .env 设 SESSION_COOKIE_SECURE=0
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('SESSION_COOKIE_SECURE', '1') != '0'
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# 设置文件存储目录
app.config['UPLOAD_FOLDER'] = os.path.join(os.getcwd(), 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

CORS(app)

@app.after_request
def add_security_headers(resp):
    """浏览器侧基础防护头：禁止 MIME 嗅探、限制内嵌框架、收敛 Referer 与设备权限。"""
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    resp.headers.setdefault('Permissions-Policy', 'geolocation=(), microphone=(), camera=()')
    return resp


@app.errorhandler(413)
def request_too_large(error):
    if request.path.startswith('/api/'):
        return jsonify({'success': False, 'message': '文件超过 16MB 上限，请压缩或拆分后再上传'}), 413
    return 'Payload too large', 413



# API配置
# 密钥只从环境变量读取，不再写入代码；本地运行时由 .env 提供
def _clean_env_value(raw):
    """Strip whitespace, quotes and stray backslashes pasted around a value."""
    return raw.strip().strip('"').strip("'").strip('\\').strip()


def _read_env_file_value(path, wanted):
    """Return the LAST definition of *wanted* in a .env file, already cleaned.

    python-dotenv keeps the first value and never overrides an existing
    environment variable, so a stale DEEPSEEK_API_KEY inherited by the
    long-running uWSGI master process used to shadow a freshly edited .env.
    Reading the file ourselves with last-one-wins semantics fixes that.
    """
    value = None
    try:
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, val = line.split('=', 1)
                if key.strip() == wanted:
                    value = _clean_env_value(val)
    except OSError:
        pass
    return value


_ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # 兜底：服务器没装 python-dotenv 时，手动解析与 app.py 同目录的 .env，避免密钥读不到
    if os.path.exists(_ENV_PATH):
        with open(_ENV_PATH, encoding='utf-8') as _f:
            for _line in _f:
                _line = _line.strip()
                if not _line or _line.startswith('#') or '=' not in _line:
                    continue
                _k, _v = _line.split('=', 1)
                _k = _k.strip()
                if _k and _k not in os.environ:
                    os.environ[_k] = _clean_env_value(_v)

# .env 里同名的最后一条定义优先：即使 uWSGI 主进程继承了旧的环境变量，也以文件为准
_file_key = _read_env_file_value(_ENV_PATH, 'DEEPSEEK_API_KEY')
if _file_key:
    os.environ['DEEPSEEK_API_KEY'] = _file_key

# 去掉粘贴时容易混入的首尾空白、引号和反斜杠（DeepSeek key 本体只含字母数字与连字符）
DEEPSEEK_API_KEY = _clean_env_value(os.environ.get('DEEPSEEK_API_KEY', ''))
if DEEPSEEK_API_KEY:
    logger.info(
        "DEEPSEEK_API_KEY loaded: len=%d head=%s tail=%s",
        len(DEEPSEEK_API_KEY), DEEPSEEK_API_KEY[:7], DEEPSEEK_API_KEY[-3:],
    )
else:
    logger.warning("DEEPSEEK_API_KEY 未配置：解读与图表接口将不可用。请在 .env 或服务器环境变量中设置。")

DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
ADOBE_CLIENT_ID = os.environ.get('ADOBE_CLIENT_ID')


def _describe_ai_error(exc):
    """Map an upstream AI request failure to a reader-readable message.

    Raises from ``requests`` carry the HTTP response on ``e.response`` when the
    server answered a status we rejected. We translate the common 401/403/429
    and 5xx cases explicitly so the UI does not just show a generic failure.
    """
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 401:
        return "AI 密钥无效或已过期（401）：请检查服务器 .env / 环境变量中的 DEEPSEEK_API_KEY"
    if status == 403:
        return "AI 密钥无权访问该模型（403）：请检查 API 权限或模型名"
    if status == 429:
        return "AI 调用触发限流（429）：请稍后再试"
    if status and 500 <= int(status) < 600:
        return "AI 上游服务暂时故障（%s）：请稍后重试" % status
    if isinstance(exc, requests.exceptions.SSLError):
        return "AI 服务器 TLS 握手失败：请检查服务器系统时间与证书链"
    if isinstance(exc, requests.exceptions.ProxyError):
        return "代理配置错误，无法访问 AI 服务器：请检查服务器代理/网络设置"
    if isinstance(exc, requests.exceptions.ConnectionError):
        return "无法连接到 AI 服务器（网络/DNS/出站被拦）：请检查服务器到 api.deepseek.com 的连通性"
    if "Read timed out" in str(exc) or "ReadTimeout" in type(exc).__name__:
        return "AI 响应超时，请稍后重试或缩短文本长度"
    if "Connection refused" in str(exc):
        return "无法连接到 AI 服务器，请检查服务器网络连接"
    return "AI 调用失败: %s" % exc

# 导入数据管理器
from data_manager import data_manager

# 自适应阅读引擎（API v2）
# 独立包，只依赖标准库；任何导入/注册失败都只丢功能，不让整站 500。
try:
    from adaptive import adaptive_bp
    app.register_blueprint(adaptive_bp)
except Exception as _adaptive_error:  # pragma: no cover - defensive
    logger.warning(f"adaptive 模块不可用，已跳过注册：{_adaptive_error}")

# 轻量限流（进程内滑动窗口，见 rate_limit.py）
# 该模块是可选的：缺失时退化为不限流，绝不让整站因为一个装饰器 import 失败而 500。
try:
    from rate_limit import limit
except Exception:
    logger.warning("rate_limit 模块缺失，已以不限流模式启动；请把 rate_limit.py 补传到站点根目录。")

    def limit(name, max_calls, window=3600, scope='ip'):
        def decorator(fn):
            return fn
        return decorator

def create_user(email, username, password, questionnaire=None):
    """创建新用户"""
    user_id = str(uuid.uuid4())
    user_data = {
        'id': user_id,
        'email': email,
        'username': username,
        'password_hash': generate_password_hash(password),
        'questionnaire': questionnaire or {},
        'settings': {
                'reading': {
                    'preparation': 'B',
                    'purpose': 'B',
                    'time': 'B',
                    'style': 'C',
                    'depth': 'B',
                    'test_type': ['B'],
                    'chart_types': ['A']
                },
                'visual': {
                    'theme': 'E',
                    'text_color': 'dark_gray',
                    'font_size': '18',
                    'font_family': 'Microsoft YaHei',
                    'custom_background': None
                },
                'language': 'zh'
            },
        'reading_history': [],
        'created_at': datetime.now().isoformat(),
        'last_login': None
    }
    
    return data_manager.create_user(email, user_data)

def _normalize_pdf_text(text):
    """Light cleanup for text extracted from PDFs.

    Joins hyphenated line breaks, expands common ligatures, drops U+FFFD
    replacement characters and collapses runs of whitespace. It does not
    rewrite or summarise content.
    """
    if not text:
        return ""
    ligatures = {
        "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff",
        "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st",
    }
    for _lig, _rep in ligatures.items():
        text = text.replace(_lig, _rep)
    text = text.replace("�", "")
    # "collec-\ntion" -> "collection"
    text = re.sub(r"([A-Za-z])-\n([A-Za-z])", r"\1\2", text)
    # hard line breaks inside a paragraph become one space
    text = re.sub(r"[ \t]*\n[ \t]*", " ", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def extract_text_from_pdf_advanced(file_bytes):
    """
    高级PDF解析：尝试多种方法提取文本
    返回：(success, text_or_error_message)
    """
    try:
        # 方法1：PyMuPDF（对双栏/换行排版还原最好，优先使用）
        try:
            import fitz

            doc = fitz.open(stream=file_bytes, filetype="pdf")
            if doc.is_encrypted:
                try:
                    doc.authenticate("")
                except Exception:
                    return False, "PDF文件已加密，无法读取内容。请上传未加密的PDF文件。"

            text_content = ""
            for page_num in range(len(doc)):
                try:
                    page_text = doc[page_num].get_text()
                    if page_text and page_text.strip():
                        filtered_text = filter_pdf_metadata(page_text)
                        if filtered_text and filtered_text.strip():
                            text_content += f"第{page_num+1}页:\n{filtered_text}\n\n"
                        elif page_text.strip():
                            text_content += f"第{page_num+1}页:\n{page_text}\n\n"
                except Exception:
                    continue
            doc.close()

            if text_content.strip():
                logger.info(f"PyMuPDF成功提取文本，长度: {len(text_content)}")
                return True, _normalize_pdf_text(text_content)
        except ImportError:
            logger.warning("PyMuPDF未安装，跳过")
        except Exception as e:
            logger.warning(f"PyMuPDF解析失败: {e}")

        # 方法2：PyPDF2
        try:
            from PyPDF2 import PdfReader
            
            pdf_file = io.BytesIO(file_bytes)
            pdf_reader = PdfReader(pdf_file)
            
            # 检查PDF是否加密
            if pdf_reader.is_encrypted:
                try:
                    # 尝试用空密码解密
                    pdf_reader.decrypt('')
                except:
                    return False, "PDF文件已加密，无法读取内容。请上传未加密的PDF文件。"
            
            text_content = ""
            total_pages = len(pdf_reader.pages)
            max_pages = total_pages
            
            for page_num in range(max_pages):
                try:
                    page = pdf_reader.pages[page_num]
                    page_text = page.extract_text()
                    
                    if page_text and page_text.strip():
                        # 检查提取的文本是否包含可读字符（非乱码）
                        readable_chars = sum(1 for c in page_text if c.isprintable() or c.isspace())
                        if readable_chars / len(page_text) > 0.3:  # 降低阈值，从0.7改为0.3
                            # 过滤可能的元数据
                            filtered_text = filter_pdf_metadata(page_text)
                            if filtered_text and filtered_text.strip():
                                text_content += f"第{page_num+1}页:\n{filtered_text}\n\n"
                            # 如果过滤后为空，使用原始文本
                            elif page_text.strip():
                                text_content += f"第{page_num+1}页:\n{page_text}\n\n"
                except Exception as page_error:
                    continue
            
            if text_content.strip():
                logger.info(f"PyPDF2成功提取文本，长度: {len(text_content)}")
                return True, _normalize_pdf_text(text_content)
        except Exception as e:
            logger.warning(f"PyPDF2解析失败: {e}")
        
        # 方法3：尝试pdfplumber（如果安装）
        try:
            import pdfplumber
            
            pdf_file = io.BytesIO(file_bytes)
            text_content = ""
            
            with pdfplumber.open(pdf_file) as pdf:
                total_pages = len(pdf.pages)
                max_pages = total_pages
                
                for page_num in range(max_pages):
                    try:
                        page = pdf.pages[page_num]
                        page_text = page.extract_text()
                        
                        if page_text and page_text.strip():
                            # 过滤可能的元数据
                            filtered_text = filter_pdf_metadata(page_text)
                            if filtered_text and filtered_text.strip():
                                text_content += f"第{page_num+1}页:\n{filtered_text}\n\n"
                            # 如果过滤后为空，使用原始文本
                            elif page_text.strip():
                                text_content += f"第{page_num+1}页:\n{page_text}\n\n"
                    except:
                        continue
            
            if text_content.strip():
                logger.info(f"pdfplumber成功提取文本，长度: {len(text_content)}")
                return True, _normalize_pdf_text(text_content)
        except ImportError:
            logger.warning("pdfplumber未安装")
        except Exception as e:
            logger.warning(f"pdfplumber解析失败: {e}")
        
        # 方法4：尝试pdfminer.six（更强大的解析器）
        try:
            from pdfminer.high_level import extract_text as pdfminer_extract_text
            from pdfminer.pdfparser import PDFSyntaxError
            
            pdf_file = io.BytesIO(file_bytes)
            
            try:
                text_content = pdfminer_extract_text(pdf_file)
                # 过滤可能的元数据
                filtered_text = filter_pdf_metadata(text_content)
                if filtered_text and filtered_text.strip():
                    text_content = filtered_text
                # 如果过滤后为空，使用原始文本
            except PDFSyntaxError:
                # 可能不是标准PDF，尝试其他方法
                text_content = ""
            
            if text_content and text_content.strip():
                logger.info(f"pdfminer成功提取文本，长度: {len(text_content)}")
                return True, _normalize_pdf_text(text_content)
        except ImportError:
            logger.warning("pdfminer未安装")
        except Exception as e:
            logger.warning(f"pdfminer解析失败: {e}")
        
        # 所有方法都失败，可能是扫描件
        return False, """
PDF文件解析失败，可能是以下原因：

1. **PDF是扫描件/图片**：文件由图片组成，需要OCR识别才能提取文字
2. **PDF使用特殊字体/编码**：使用了不常见的字体或编码方式
3. **PDF已损坏或加密**：文件可能已损坏或被加密

建议：
1. 上传可复制文字的PDF文件（非扫描件）
2. 或者直接复制PDF中的文字粘贴到文本框中
3. 或者将扫描件转换为可编辑的PDF（使用Adobe Acrobat等工具）

如果您确定PDF包含可复制文字但仍失败，请通过调试接口检查文件：/api/debug/pdf
"""
        
    except Exception as e:
        logger.error(f"PDF解析过程中发生未知错误: {e}")
        return False, f"PDF解析失败: {str(e)}"

def filter_pdf_metadata(text):
    """
    过滤PDF中的元数据和无用信息
    返回：过滤后的纯文本内容
    """
    if not text:
        return ""
    
    # 扩展元数据关键词列表
    metadata_keywords = [
        'Metadata', 'Creator', 'Producer', 'CreationDate', 'ModDate',
        'Author', 'Title', 'Subject', 'Keywords', 'PDF', 'Version',
        'Page', 'Pages', 'Document', 'File', 'Software',
        'Generated by', 'Created by', 'Produced by', 'Written by',
        'File:', 'Title:', 'Subject:', 'Keywords:', 'Author:',
        'Creator:', 'Producer:', 'CreationDate:', 'ModDate:',
        'PDF-', 'xref', 'trailer', 'startxref', 'obj', 'endobj',
        'stream', 'endstream', 'xref', 'catalog', 'pages', 'page',
        'font', 'fonts', 'xref', 'trailer', 'startxref', 'obj', 'endobj',
        'stream', 'endstream', 'xref', 'catalog', 'pages', 'page',
        'font', 'fonts', 'xref', 'trailer', 'startxref', 'obj', 'endobj'
    ]
    
    # 分割文本为行
    lines = text.split('\n')
    filtered_lines = []
    
    for line in lines:
        stripped_line = line.strip()
        
        # 跳过空行
        if not stripped_line:
            continue
        
        # 跳过元数据行
        is_metadata = False
        for keyword in metadata_keywords:
            if keyword.lower() in stripped_line.lower():
                # 对于某些关键词，即使长度超过100也可能是元数据
                if len(stripped_line) < 200 or keyword in ['PDF-', 'xref', 'trailer', 'startxref', 'obj', 'endobj', 'stream', 'endstream']:
                    is_metadata = True
                    break
        
        if is_metadata:
            continue
        
        # 跳过看起来像页码的行
        if stripped_line.isdigit() and len(stripped_line) <= 3:
            continue
        
        # 跳过包含过多特殊字符的行（可能是乱码）
        special_chars = sum(1 for c in stripped_line if not c.isalnum() and not c.isspace() and c not in ',.!?;:()[]{}<>"\'')
        if special_chars / len(stripped_line) > 0.5:
            continue
        
        # 跳过看起来像PDF内部结构的行
        if stripped_line.startswith('%') and len(stripped_line) < 50:
            continue
        
        # 保留有用的文本行
        filtered_lines.append(line)
    
    # 重新组合文本
    filtered_text = '\n'.join(filtered_lines)
    
    # 进一步清理：移除重复的空白行
    while '\n\n\n' in filtered_text:
        filtered_text = filtered_text.replace('\n\n\n', '\n\n')
    
    # 清理首尾空白
    filtered_text = filtered_text.strip()
    
    # 如果过滤后文本太短，可能是过滤过度，返回原始文本
    if len(filtered_text) < 100 and len(text) > 100:
        logger.warning("过滤后文本过短，可能是过滤过度")
        # 尝试更宽松的过滤
        return text.strip()
    
    return filtered_text

def is_pdf_scanned(file_bytes):
    """简单判断PDF是否为扫描件"""
    try:
        # 检查文件头是否是PDF
        if len(file_bytes) < 5 or file_bytes[:5] != b'%PDF-':
            return True, "不是有效的PDF文件"
        
        # 尝试提取文本
        from PyPDF2 import PdfReader
        
        pdf_file = io.BytesIO(file_bytes)
        pdf_reader = PdfReader(pdf_file)
        
        if len(pdf_reader.pages) == 0:
            return True, "PDF没有页面"
        
        # 检查第一页是否有文本
        try:
            first_page = pdf_reader.pages[0]
            text = first_page.extract_text()
            
            if not text or not text.strip():
                return True, "PDF第一页没有提取到文字，可能是扫描件"
            
            # 检查提取的文本质量
            readable_chars = sum(1 for c in text if c.isprintable() or c.isspace())
            if readable_chars / len(text) < 0.3:  # 可读字符少于30%
                return True, "提取的文字大多是乱码，可能是扫描件或特殊编码"
            
            return False, "可能是文本型PDF"
            
        except:
            return True, "无法提取PDF文字"
            
    except Exception as e:
        return True, f"PDF检查失败: {str(e)}"

def call_deepseek_api(user_data, paper_content, user_settings, history, questionnaire=None, chat_history=None, language='zh'):
    """调用DeepSeek API，根据用户画像、历史记录和问卷数据生成个性化解读"""
    if not DEEPSEEK_API_KEY:
        raise ValueError("DeepSeek API Key not configured")
    
    
    # 获取用户问卷数据
    if questionnaire is None and user_data:
        questionnaire = user_data.get('questionnaire', {})
    
    # 分析用户画像
    profile_analysis = analyze_user_profile(user_data) if user_data else {}
    
    # 构建详细提示词
    # 优先使用传入的language参数，如果没有则从user_settings中获取
    if not language:
        language = user_settings.get('language', 'zh') if user_settings else 'zh'
    
    if language == 'en':
        system_prompt = """You are a professional natural science paper interpretation assistant, specially designed to help high school students understand academic papers. Please generate paper interpretations according to the user's personalized needs. If the uploaded content cannot be interpreted (e.g., PDF parsing error), please output 'PDF解析出错，请换一篇论文哦'. IMPORTANT: Do not impose any word limit on your interpretation. Generate a comprehensive and detailed explanation based on the user's reading time preference and depth setting. If the user prefers longer reading time or deeper interpretation, provide a more extensive and thorough analysis."""
    else:
        system_prompt = """你是一个高中生自然科学论文阅读智能体ANSAPRA的内嵌AI模型，请根据用户的个性化需求生成论文解读。如果上传内容无法解读（例如PDF解析错误），请输出'PDF解析出错，请换一篇论文哦'。重要提示：不要对论文的解读返回内容进行字数限制。根据用户的阅读时间偏好和深度设置，生成全面详细的解读。如果用户希望论文的解读长度大一点，请返回比现在更长的解读结果，确保解读内容详尽且深入。"""
    
    # 限制paper_content长度，防止请求体过大
    MAX_PAPER_CONTENT_LENGTH = 50000  # 设置最大长度为50000字符
    if len(paper_content) > MAX_PAPER_CONTENT_LENGTH:
        logger.warning(f"Paper content too long ({len(paper_content)} characters), truncating to {MAX_PAPER_CONTENT_LENGTH} characters")
        paper_content = paper_content[:MAX_PAPER_CONTENT_LENGTH] + "..."
    
    # 获取阅读习惯设置
    reading_settings = user_settings.get('reading', {}) if user_settings else {}
    
    # 构建用户阅读习惯描述
    reading_habits_context = ""
    if reading_settings:
        if language == 'en':
            reading_habits_context = f"""
Reading Habits Settings:
1. Preparation Level: {reading_settings.get('preparation', 'B')}
   - A: Almost no preparation
   - B: Some preparation
   - C: In-depth preparation
   - Effect: Higher preparation level → remove basic term explanations, only explain difficult terms

2. Reading Purpose: {reading_settings.get('purpose', 'B')}
   - A: Goal-oriented: Reading for specific tasks (homework, competitions), pursuing efficiency and directness
     * Focus on article concepts and core knowledge points in interpretation
   - B: Knowledge explorer: Driven by subject interest, wants to broaden knowledge, not急于求成, not pursuing in-depth understanding
     * Connect with related knowledge within the discipline and practical application examples in interpretation
   - C: Deep learner: For in-depth understanding and research in a field, values research methods and applications beyond paper knowledge
     * Focus on the most cutting-edge technology parts of the paper, interpret thoroughly and in detail
   - D: Scientific literacy builder: Hopes to improve personal scientific literacy and overall scientific perception through paper interpretation
     * Focus on cultivating user's scientific literacy and scientific perception ability in interpretation

3. Reading Time Preference: {reading_settings.get('time', 'B')}
   - A: Within 10 minutes
     * Shorter, more concise interpretation
   - B: 10-30 minutes
     * Moderate length and detail
   - C: 30 minutes or more
     * Longer, more detailed interpretation

4. Preferred Interpretation Style: {reading_settings.get('style', 'C')}
   - A: Vivid and figurative, language is colloquial, can connect with the simplest examples and analogies in life to interpret papers
     * Focus on colloquial expression and examples, analogies in interpretation
   - B: Quantitative interpretation, try to interpret papers through data and formulas
     * Connect more with formulas and data in the article in interpretation
   - C: Professional interpretation, interpret papers through more formal language and professional rigorous expression, make slight adjustments to paper content
     * Use rigorous expression in interpretation
   - D: Authentic style, retain the original expression style and expression method of the original text, accept long and difficult sentences, professional terminology interpretation method
     * Use high difficulty, high academic style similar to professional academic papers in interpretation
   - E: Step-by-step derivation, through problem introduction, similar to classroom teaching method to gradually introduce knowledge, emphasize interactivity
     * Use question method in interpretation, guide users like classroom teaching

5. Preferred Interpretation Depth: {reading_settings.get('depth', 'B')}
   - A: Concise summary
   - B: Balanced detailed
   - C: Detailed in-depth

6. Preferred Post-reading Test Content: {reading_settings.get('test_type', ['A'])}
   - A: Related definition fill-in-the-blank questions
   - B: Error-prone multiple-choice questions
   - C: Formula logic dictation questions

7. Preferred Chart Formats: {reading_settings.get('chart_types', ['A'])}
   - A: Mind maps (tree structure)
   - B: Flowcharts and logic diagrams
   - C: Tables
   - D: Statistical charts (line charts, bar charts, etc.)

Please strictly adjust your interpretation according to these settings, especially the specific requirements for each option.
"""
        else:
            reading_habits_context = f"""
阅读习惯设置：
1. 阅读一篇专业自然科学论文之前，您会在论文所在领域知识方面做什么程度的准备？ {reading_settings.get('preparation', 'B')}
   - A：几乎不做准备
   - B：做一些准备
   - C：做较为深入的准备
   - 效果：准备程度越高 → 去除基础术语解释，只解释高难度术语

2. 您阅读自然科学论文的原因是？ {reading_settings.get('purpose', 'B')}
   - A：目标驱动者: 为完成特定任务（如作业、比赛）而阅读，追求高效和直接
     * 在论文解读过程中，专注于文章概念和核心知识点的解释
   - B：知识探索者: 受学科兴趣驱动，希望拓宽知识面，不急于求成，不追求深入理解
     * 在论文解读部分应多联系学科内部相关知识和实际应用举例
   - C：深度学习者: 为了深入理解并研究某一领域知识，论文知识之外，同时重视研究方法和应用
     * 在论文解读部分应当侧重于论文最前沿最尖端的技术部分，对论文解读透彻而详细
   - D：科学了解者：希望通过论文解读提升个人科学素养和整体科学感知能力
     * 在论文解读部分注重用户科学素养和科学感知能力的培养，解读内容侧重该部分

3. 您愿意在多长时间内解读一篇自然科学论文？ {reading_settings.get('time', 'B')}
   - A：10分钟内
     * 解读简短、精炼
   - B：10-30分钟内
     * 长度适中、细节适当
   - C：30分钟及以上
     * 解读详细、内容全面

4. 您喜好的自然科学论文解读风格与方式是？ {reading_settings.get('style', 'C')}
   - A：生动形象，语言偏口语化，能联系生活中最简单的例子和类比解读论文
     * 在论文解读过程中，专注于口语化表达和举例、类比
   - B：量化解读，尽量通过数据和公式解读论文
     * 在论文解读部分应多联系文章中的公式和数据
   - C：专业解读，通过较为正式的语言和专业严谨的表达解读论文，对论文内容稍作调整
     * 采用严谨的表达
   - D：原汁原味，保留原文的表达风格和表述方式，接受长难句、专业术语解读方式
     * 在论文解读部分采用高难度、高学术性，类似于专业学术论文的风格进行解读
   - E：逐步推导，通过问题引入的方式，类似于课堂教学的方式逐步介绍知识，强调互动性
     * 在论文解读部分多采用疑问的方式，通过问题，像课堂一样引导教导用户

5. 您喜好的自然科学论文解读深度是？ {reading_settings.get('depth', 'B')}
   - A：简洁概括
   - B：平衡详细
   - C：详细深入

6. 您希望读后自测部分包含哪些内容？（可多选） {reading_settings.get('test_type', ['A'])}
   - A：相关定义填空题
   - B：易错易混选择题
   - C：公式逻辑默写题

7. 您偏好的图表形式是？（可多选） {reading_settings.get('chart_types', ['A'])}
   - A：思维导图（树状）
   - B：流程图与逻辑图
   - C：表格
   - D：统计图（折线图、柱状图等）

请严格根据以上设置调整您的解读，特别是每个选项的具体要求。确保解读内容与用户的阅读习惯设置完全匹配，以提供个性化的论文解读体验。
"""
    
    # 构建用户画像和历史记录描述
    user_context = ""
    if user_data and questionnaire:
        if language == 'en':
            user_context = f"""
User Profile Analysis:
1. Knowledge Reserve: {profile_analysis.get('知识储备', {})}
2. Learning Style Preferences: {profile_analysis.get('学习方式偏好', {})}
3. Knowledge Framework Form: {profile_analysis.get('知识框架形式', '')}
4. Ability Level: {profile_analysis.get('能力水平', {})}
5. Scientific Discrimination Ability: {profile_analysis.get('科学辨伪能力', '')}
6. Reading Focus: {profile_analysis.get('阅读关注点', '')}
7. Inquiry Tendency: {profile_analysis.get('探究倾向', '')}
"""
        else:
            user_context = f"""
用户画像分析：
1. 知识储备：{profile_analysis.get('知识储备', {})}
2. 学习方式偏好：{profile_analysis.get('学习方式偏好', {})}
3. 知识框架形式：{profile_analysis.get('知识框架形式', '')}
4. 能力水平：{profile_analysis.get('能力水平', {})}
5. 科学辨伪能力：{profile_analysis.get('科学辨伪能力', '')}
6. 阅读关注点：{profile_analysis.get('阅读关注点', '')}
7. 探究倾向：{profile_analysis.get('探究倾向', '')}
"""
    
    # 构建历史记录描述
    history_context = ""
    if history and len(history) > 0:
        if language == 'en':
            history_context = "Previous reading history (especially paper subjects and keywords) can help illustrate the user's reading interests and preferences:\n"
            for i, item in enumerate(history[:3]):  # 取最近3条
                history_context += f"{i+1}. {item.get('paper_content', '')[:100]}...\n"
        else:
            history_context = "过往阅读历史（尤其是论文的科目和关键词）可以帮助说明用户的阅读兴趣和阅读类型偏好：\n"
            for i, item in enumerate(history[:3]):  # 取最近3条
                history_context += f"{i+1}. {item.get('paper_content', '')[:100]}...\n"
    
    # 构建完整的用户提示
    if language == 'en':
        user_prompt = f"""
a) User is a high school student who needs to interpret a natural science academic paper. In the whole output content, do not add any extra words or sentences at the beginning. Start the output content directly.
b) The specific personalized interpretation settings, past reading data and paper search records, personal natural science knowledge framework portrait, and the paper file for this interpretation have been transmitted. Please generate an adaptive interpretation content that meets all personalized needs based on the paper input by the user.
c) For the user's reading habit settings, please refer to the uploaded user reading habit settings option description and adopt the corresponding overall interpretation style and method.
d) When analyzing the user's past reading records and search records, especially through the subjects and keywords of the papers, it can help illustrate the user's reading interests and reading type preferences. Note that when analyzing the user's past records, do not just extract the subjects of historical interpretation papers, but should draw detailed conclusions from them. For example, if the user's past interpretation history has keywords related to "recombinant human type III collagen", it can be used as a keyword for the user's dynamic portrait, rather than using broad terms such as "biology" and "biotechnology" as user portrait keywords.
e) For the user's knowledge framework portrait, the knowledge framework questionnaire can reflect the user's basic learning style preferences and basic knowledge situation.
f) When interpreting, sentences should not be lengthy, requiring short and clear. Try to give clear subheadings for each part of the content in a logical manner, and organize the various parts of the interpretation content in a structured way. Emoji can be considered in front of the subheadings to increase the visualization level. When interpreting the paper content itself, it is necessary to combine a specific and clear user profile, use an analogical knowledge framework interpretation method, and interpret based on the user's own preferences and strengths. For example, if the user likes to study cardiovascular, then when explaining physical circuits, you can try to analogize the vascular system. Interpretation based on the user's knowledge framework can be reflected through methods such as knowledge analogy and association. This adaptive interpretation approach is the core of this explanation and must be emphasized.
g) The final output content should be divided into: Paper-related key words(3 of them, in both Chiense and English), Paper Content Explanation (need to interpret the corresponding paper content through each paragraph of the paper, one paragraph of the paper corresponds to one paragraph of the interpretation part, and the interpretaion style should follow the user's choice in the reading behavior settings), Terminology Interpretation Part (the term itself should be in both English and Chiense, do not be brief, explain more difficult terms, no limit on the number), Self-test Questions (need to be high-quality and in-depth, not just stay on the relevant concept questions, to ensure that users have a thorough understanding of the paper, first give the questions, then give the corresponding answers in the following part, and then provide pieces of the original paper as the evidence to the answer ), Post-reading Thinking Questions (need to be high-quality and relevant), Extended Learning Suggestions (connect with the user's learning style), Related Paper Recommendations (give paper title + corresponding link url format).
h) The generated interpretation content should be in Chinese. (If the user's web language is set to English, the interpretation output is in English)
i) The end of the interpretation must have a reference: 解读内容由DeepSeek AI生成，仅供参考
j) Use lightweight Markdown only: main section headings start with "## ", sub-headings start with "### "; never use "####" or deeper levels, and never leave raw # marks inside body text. Use **bold** for key terms and "- " for bullet points. Do not output HTML tags or code fences.

User Reading Habits:
{reading_habits_context}

User Context:
{user_context}

{history_context}

Paper Content:
{paper_content}

Please generate the interpretation:
"""
    else:
        user_prompt = f"""
a) 用户是一位高中生，需要解读一篇自然科学学术论文。在整体输出内容的一开始不要出现任何话语，直接按照下方的输出内容开始输出。
b) 其具体个性化解读方式设置数据、过往阅读数据与论文搜索记录、个人自然科学知识框架画像、本次解读的论文文件已经传送，请根据用户输入的论文，生成一篇符合所有个性化需求的自适应解读内容。
c) 对于用户的阅读习惯设置，请参考已经上传的用户阅读习惯设置选项说明，采用对应的整体解读风格和方式。
d) 用户的过往阅读记录与搜索记录时，尤其是通过论文的科目和关键词，可以帮助说明用户的阅读兴趣和阅读类型偏好。注意，在分析用户过往记录时，不要只对历史解读论文进行科目的提取，而是应该从中得出详细的结论。例如，用户过往解读历史中有“重组人源III型胶原蛋白”相关关键词，则可以作为用户动态画像关键词，而不是采用“生物学”“生物技术”等宽泛的词语作为用户画像关键词。
e) 对于用户的知识框架画像，知识框架问卷可以体现用户基本的学习方式偏好和基本知识情况。
f) 解读时，句子不能冗长，要求简短、清晰。尽可能逻辑清晰地给出各部分内容的小标题，有条理地分开解读内容的各部分。小标题前面可以考虑融入表情符号增加可视化程度。在对论文内容本身进行解读时，需要结合具体清晰的用户画像，利用类比知识框架的解读方式，结合用户自身喜好和特长解读。例如，如果用户喜欢研究心血管，那么解释物理电路的时候可以尝试类比血管系统。基于用户知识框架的解读可以采用知识类比、关联等方式体现。这样的自适应解读方式是本次解读的核心，务必注重体现。
g) 最终输出的内容要分为论文核心关键词（3个，中文和英文都要有）论文内容解说（需要通过论文的每一段，对对应的论文内容进行解读，论文的一段对应解读部分的一段，解读风格需要参照阅读习惯设置部分）、术语解读部分（术语本身中英文都要有，术语解读不要简短，多解释一些高难度术语，个数没有限制）、自测小问题（需要高质量有深度，不能只停留在相关概念的提问，要尽可能确保用户对论文有透彻的理解，先给出问题，然后在下面的部分给出对应的答案，对应答案部分需要给出原文对应文段证据）、读后思考问题（需要高质量，关联）、拓展学习建议（联系用户的学习方式）、相关论文推荐（给出论文标题+对应链接url形式）。
h) 生成的解读内容需要是中文。（如果用户网页语言设置为英文，解读输出为英文）
i) 解读的末尾必须有参考字样：解读内容由DeepSeek AI生成，仅供参考
j) 排版只使用精简的 Markdown：一级小标题统一写成“## 标题”，其下的二级小标题写成“### 标题”，不要使用四级及以上标题（####），也不要在正文里裸露 # 符号；关键名词用 **加粗**，列表用“- ”，不要输出 HTML 标签或代码块围栏。

用户阅读习惯：
{reading_habits_context}

用户画像：
{user_context}

{history_context}

论文内容：
{paper_content}

请开始生成解读：
"""
    
    # 如果有聊天历史，添加到消息中
    messages = [{"role": "system", "content": system_prompt}]
    
    # 如果是聊天模式，添加历史对话
    if chat_history:
        for chat in chat_history[-6:]:  # 只保留最近6条对话
            messages.append({"role": "user", "content": chat.get("question", "")})
            messages.append({"role": "assistant", "content": chat.get("answer", "")})
    
    messages.append({"role": "user", "content": user_prompt})
    
    headers = {
        'Authorization': f'Bearer {DEEPSEEK_API_KEY}',
        'Content-Type': 'application/json'
    }
    
    payload = {
        'model': 'deepseek-chat',
        'messages': messages,
        'temperature': 0.7,
        'stream': False
    }
    
    try:
        # (连接超时, 读取超时)：读取 170s 略小于前端 180s 中断，避免服务端挂起而前端先放弃
        response = requests.post(DEEPSEEK_API_URL, json=payload, headers=headers, timeout=(10, 170))
        response.raise_for_status()
        result = response.json()

        if 'choices' in result and len(result['choices']) > 0:
            return result['choices'][0]['message']['content']
        else:
            raise ValueError("No response from DeepSeek API")

    except requests.exceptions.Timeout:
        logger.error("DeepSeek API请求超时")
        raise Exception("AI 响应超时：上游长时间未返回，请稍后重试或缩短论文文本")
    except requests.exceptions.RequestException as e:
        logger.error(f"DeepSeek API error: {e}")
        raise Exception(_describe_ai_error(e))
        
def analyze_user_profile(user_data):
    """根据问卷数据分析用户画像"""
    questionnaire = user_data.get('questionnaire', {})
    profile = {
        '知识储备': {},
        '学习方式偏好': {},
        '知识框架形式': '',
        '能力水平': {},
        '科学辨伪能力': '',
        '阅读关注点': '',
        '探究倾向': ''
    }
    
    # 1. 分析知识储备
    profile['知识储备'] = analyze_knowledge_reserve(questionnaire)
    
    # 2. 分析学习方式偏好
    if 'learning_styles' in questionnaire:
        profile['学习方式偏好'] = questionnaire['learning_styles']
    
    # 3. 分析知识框架形式
    if 'knowledge_structure' in questionnaire:
        structure_map = {
            'A': '线性递进式（注重知识深度递进）',
            'B': '网络联系式（注重学科间联系）',
            'C': '独立存储式（注重学科独立性）',
            'D': '零散工具箱式（知识框架尚未建立）'
        }
        profile['知识框架形式'] = structure_map.get(questionnaire['knowledge_structure'], '未知')
    
    # 4. 分析能力水平
    if 'scientific_abilities' in questionnaire:
        abilities = questionnaire['scientific_abilities']
        profile['能力水平'] = {
            '科学思考力': int(abilities.get('thinking', 3)),
            '科学洞察力': int(abilities.get('insight', 3)),
            '科学现象敏感度': int(abilities.get('sensitivity', 3)),
            '跨学科联系能力': int(abilities.get('interdisciplinary', 3))
        }
    
    # 5. 分析科学辨伪能力
    if 'paper_evaluation_score' in questionnaire:
        score = int(questionnaire['paper_evaluation_score'])
        if score >= 4:
            profile['科学辨伪能力'] = '较弱（需要加强批判性思维培养）'
        elif score == 3:
            profile['科学辨伪能力'] = '一般'
        else:
            profile['科学辨伪能力'] = '较强（具有一定辨伪能力）'
    
    # 6. 分析阅读关注点
    if 'evaluation_criteria' in questionnaire:
        criteria = questionnaire.get('evaluation_criteria', [])
        if 'E' in criteria:
            profile['阅读关注点'] = '凭感觉判断（缺乏系统评价标准）'
        elif criteria:
            criteria_map = {
                'A': '学术语言表达',
                'B': '科学技术方法',
                'C': '实验数据',
                'D': '科学理论'
            }
            main_criteria = criteria[0] if criteria else 'E'
            profile['阅读关注点'] = criteria_map.get(main_criteria, '多样化的评价标准')
    
    # 7. 分析探究倾向
    if 'climate_question' in questionnaire:
        climate_map = {
            'A': '关注社会影响与后果',
            'B': '关注现象成因与机制',
            'C': '关注技术解决方案',
            'D': '关注理论推导与学科联系',
            'E': '关注类似现象对比'
        }
        profile['探究倾向'] = climate_map.get(questionnaire['climate_question'], '未知')
    
    return profile

def analyze_knowledge_reserve(questionnaire):
    """分析用户的知识储备水平"""
    knowledge_reserve = {
        '课内知识': {},
        '课外知识': {},
        '本科预备水平': {}
    }
    
    # 1. 课内知识储备（根据教育体系和年级）
    if 'education_system' in questionnaire and 'grade' in questionnaire:
        system = questionnaire['education_system']
        grade = questionnaire['grade']
        
        if system == 'A':  # 国际体系
            knowledge_reserve['课内知识']['体系'] = '国际课程体系'
            # 根据年级推断课程内容
            grade_levels = {'A': '9年级', 'B': '10年级', 'C': '11年级', 'D': '12年级'}
            knowledge_reserve['课内知识']['年级'] = grade_levels.get(grade, '未知')
            knowledge_reserve['课内知识']['说明'] = '参考AP/AL/DSE/IGCSE等国际课程自然科学考纲'
        else:  # 普高体系
            knowledge_reserve['课内知识']['体系'] = '国内普高体系'
            grade_levels = {'A': '高一', 'B': '高二', 'C': '高三', 'D': '高三'}
            knowledge_reserve['课内知识']['年级'] = grade_levels.get(grade, '未知')
            knowledge_reserve['课内知识']['说明'] = '参考人教版教材自然科学课程内容'
    
    # 2. 课外知识储备（根据兴趣程度和学习频率）
    if 'interests' in questionnaire:
        interests = questionnaire['interests']
        learning_freq = questionnaire.get('learning_frequency', 'C')
        
        # 兴趣程度影响课外知识储备
        for subject, score in interests.items():
            if score and int(score) >= 4:  # 4-5分表示高兴趣
                subject_cn = {
                    'physics': '物理学',
                    'biology': '生物学/医学',
                    'chemistry': '化学',
                    'geology': '地理地质学',
                    'astronomy': '天体天文学'
                }.get(subject, subject)
                knowledge_reserve['课外知识'][subject_cn] = '较高（兴趣浓厚）'
        
        # 学习频率影响整体课外知识储备
        freq_map = {
            'A': '较高（经常学习课外知识）',
            'B': '中等（偶尔学习）',
            'C': '基础（较少学习）'
        }
        knowledge_reserve['课外知识']['整体水平'] = freq_map.get(learning_freq, '未知')
    
    # 3. 本科预备水平（根据学科问题正确率）
    correct_answers = {
        'physics_question': 'B',
        'chemistry_question': 'B',
        'biology_question': 'B',
        'astronomy_question': 'B',
        'geology_question': 'C'
    }
    
    for question, correct_answer in correct_answers.items():
        user_answer = questionnaire.get(question)
        subject = question.split('_')[0]
        subject_cn = {
            'physics': '物理学',
            'chemistry': '化学',
            'biology': '生物学',
            'astronomy': '天文学',
            'geology': '地球科学'
        }.get(subject, subject)
        
        if user_answer == correct_answer:
            knowledge_reserve['本科预备水平'][subject_cn] = '达到本科预备水平'
        elif user_answer:
            knowledge_reserve['本科预备水平'][subject_cn] = '未达本科预备水平'
        else:
            knowledge_reserve['本科预备水平'][subject_cn] = '未回答'
    
    return knowledge_reserve


# 路由定义
@app.route('/')
def index():
    if 'user_email' in session:
        return render_template('index.html', adobe_client_id=ADOBE_CLIENT_ID)
    else:
        return redirect(url_for('login_page'))

@app.route('/login', methods=['GET'])
def login_page():
    return render_template('index.html', adobe_client_id=ADOBE_CLIENT_ID)

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    email = data.get('email')
    username = data.get('username')
    password = data.get('password')
    questionnaire = data.get('questionnaire', {})
    
    if not all([email, username, password]):
        return jsonify({'success': False, 'message': '请填写所有必填项'}), 400
    
    success, result = create_user(email, username, password, questionnaire)
    
    if success:
        session['user_email'] = email
        session['user_id'] = result['id']
        return jsonify({'success': True, 'user': {
            'email': email,
            'username': username,
            'settings': result['settings']
        }})
    else:
        return jsonify({'success': False, 'message': result}), 400

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    email = data.get('email')
    password = data.get('password')
    
    if not all([email, password]):
        return jsonify({'success': False, 'message': '请填写邮箱和密码'}), 400
    
    user = data_manager.get_user_by_email(email)
    
    if user and check_password_hash(user['password_hash'], password):
        session['user_email'] = email
        session['user_id'] = user['id']
        
        # 更新最后登录时间
        users = data_manager.load_users()
        if email in users:
            users[email]['last_login'] = datetime.now().isoformat()
            data_manager.save_users(users)
        
        return jsonify({'success': True, 'user': {
            'email': email,
            'username': user['username'],
            'settings': user['settings']
        }})
    else:
        return jsonify({'success': False, 'message': '邮箱或密码错误'}), 401

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'success': True})

@app.route('/api/guest', methods=['POST'])
@limit('guest', 10, window=3600)
def guest_login():
    """游客登录"""
    guest_id = f"guest_{uuid.uuid4().hex[:8]}"
    session['user_email'] = guest_id
    session['user_id'] = guest_id
    session['is_guest'] = True
    
    return jsonify({'success': True, 'user': {
        'email': guest_id,
        'username': '访客用户',
        'is_guest': True
    }})

@app.route('/api/user/settings', methods=['GET'])
def get_settings():
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    user = data_manager.get_user_by_email(session['user_email'])
    if not user:
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    
    return jsonify({'success': True, 'settings': user['settings']})

@app.route('/api/user/settings', methods=['POST'])
def update_settings():
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    data = request.json
    if data_manager.update_user_settings(session['user_email'], data.get('settings', {})):
        return jsonify({'success': True})
    else:
        return jsonify({'success': False, 'message': '更新失败'}), 400

@app.route('/api/change-password', methods=['POST'])
def change_password():
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    data = request.json
    new_password = data.get('new_password')
    
    if not new_password:
        return jsonify({'success': False, 'message': '请输入新密码'}), 400
    
    # 更新用户密码
    if data_manager.update_user_password(session['user_email'], new_password):
        return jsonify({'success': True, 'message': '密码修改成功'})
    else:
        return jsonify({'success': False, 'message': '修改密码失败'}), 400

@app.route('/api/interpret', methods=['POST'])
@limit('interpret', 8, window=3600)
def interpret():
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401

    file = request.files.get('file')
    text = request.form.get('text', '')
    language = request.form.get('language', 'zh')  # 添加语言参数，默认为中文

    if not file and not text.strip():
        return jsonify({'success': False, 'message': '请上传文件或输入文本'}), 400

    user = data_manager.get_user_by_email(session['user_email'])
    if not user:
        return jsonify({'success': False, 'message': '用户不存在'}), 404

    try:
        paper_content = ""
        file_info = {}
        is_scanned_pdf = False
        pdf_warning = ""
        
        if file and file.filename:
            filename = secure_filename(file.filename)
            file_ext = os.path.splitext(filename)[1].lower()
            
            # 重置文件指针
            # 生成唯一文件名
            unique_filename = f"{uuid.uuid4()}_{filename}"
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
            
            # 重置文件指针
            file.seek(0)
            file_bytes = file.read()
            
            # 保存文件到uploads目录
            with open(file_path, 'wb') as f:
                f.write(file_bytes)
            
            file_info = {
                'filename': filename,
                'unique_filename': unique_filename,
                'file_path': file_path,
                'size': len(file_bytes),
                'extension': file_ext
            }
            
            if file_ext == '.pdf':
                # 先检查PDF是否是扫描件
                is_scanned, scan_message = is_pdf_scanned(file_bytes)
                
                if is_scanned:
                    is_scanned_pdf = True
                    pdf_warning = f"检测到可能是扫描件: {scan_message}"
                    logger.warning(f"扫描件警告: {pdf_warning}")
                
                # 使用高级PDF解析
                success, result = extract_text_from_pdf_advanced(file_bytes)
                
                if success:
                    paper_content = result
                    logger.info(f"PDF解析成功，提取文本长度: {len(paper_content)}")
                    # 记录提取的文本内容（前100个字符）
                    logger.info(f"提取的文本内容（前100字符）: {paper_content[:100]}...")
                else:
                    # 解析失败
                    logger.error(f"PDF解析失败: {result}")
                    
                    if is_scanned_pdf:
                        # 如果是扫描件，提供更详细的建议
                        paper_content = f"""
{pdf_warning}

扫描件PDF无法直接提取文字，因为它们是图片格式。

解决方法：
1. **使用OCR软件**：如Adobe Acrobat Pro、ABBYY FineReader等将扫描PDF转换为可编辑PDF
2. **在线OCR工具**：使用在线服务转换
3. **直接输入文本**：复制PDF中的文字（如果可以选中）粘贴到文本框中
4. **重新上传**：上传可复制文字的PDF版本

如果您有可编辑的PDF版本，请重新上传。
"""
                    else:
                        paper_content = result
                    
            elif file_ext == '.docx':
                try:
                    # 使用python-docx读取DOCX文件
                    from io import BytesIO
                    import docx
                    
                    docx_file = BytesIO(file_bytes)
                    doc = docx.Document(docx_file)
                    
                    # 提取所有段落文本，包括空段落（保持文档结构）
                    for paragraph in doc.paragraphs:
                        paper_content += paragraph.text + "\n"
                    
                    # 检查文档是否包含表格，提取表格内容
                    if doc.tables:
                        paper_content += "\n\n[表格内容]\n\n"
                        for table_idx, table in enumerate(doc.tables):
                            paper_content += f"表格 {table_idx+1}:\n"
                            for row in table.rows:
                                row_data = []
                                for cell in row.cells:
                                    cell_text = cell.text.strip()
                                    row_data.append(cell_text)
                                paper_content += "\t|".join(row_data) + "\n"
                            paper_content += "\n"
                    
                    if not paper_content.strip():
                        paper_content = "DOCX文件已上传，但未能提取到文本内容。"
                        
                except Exception as docx_error:
                    logger.error(f"DOCX解析错误: {docx_error}")
                    paper_content = f"DOCX文件处理失败: {str(docx_error)}"
                    
            elif file_ext == '.txt':
                # 尝试多种编码读取文本文件
                encodings = ['utf-8', 'gbk', 'gb2312', 'latin-1', 'iso-8859-1']
                for encoding in encodings:
                    try:
                        paper_content = file_bytes.decode(encoding)
                        logger.info(f"文本文件使用 {encoding} 编码成功解码")
                        break
                    except UnicodeDecodeError:
                        continue
                
                if not paper_content:
                    paper_content = "无法解码文本文件，请确保文件编码为UTF-8或GBK"
                    
            else:
                # 对于其他格式，尝试作为文本读取
                encodings = ['utf-8', 'gbk', 'gb2312', 'latin-1']
                for encoding in encodings:
                    try:
                        paper_content = file_bytes.decode(encoding, errors='ignore')
                        if len(paper_content) > 100:  # 有足够内容才认为成功
                            logger.info(f"文件使用 {encoding} 编码解码成功")
                            break
                    except:
                        continue
                
                if not paper_content or len(paper_content) < 100:
                    paper_content = f"不支持的文件格式: {file_ext}。请上传PDF、DOCX或TXT文件。文件名: {filename}"
        
        else:
            paper_content = text
            logger.info(f"使用文本输入，长度: {len(paper_content)}")
            # 记录输入的文本内容（前100个字符）
            logger.info(f"输入的文本内容（前100字符）: {paper_content[:100]}...")

        # 记录文件信息
        if file_info:
            logger.info(f"文件信息: {file_info}")

        # 检查是否是需要直接返回的错误信息
        if "PDF解析失败" in paper_content or "不支持的文件格式" in paper_content or "无法解码" in paper_content:
            logger.warning(f"文件处理失败: {paper_content[:100]}")
            return jsonify({
                'success': False, 
                'message': 'PDF解析出错，请换一篇论文哦',
                'file_info': file_info,
                'is_scanned': is_scanned_pdf
            }), 400

        # 如果是扫描件提示信息，直接返回给用户
        if "扫描件PDF无法直接提取文字" in paper_content or "检测到可能是扫描件" in paper_content:
            return jsonify({
                'success': False,
                'message': 'PDF解析出错，请换一篇论文哦',
                'file_info': file_info,
                'is_scanned': True,
                'suggestion': '请上传可编辑的PDF或使用OCR工具转换扫描件'
            }), 400


        if not paper_content or paper_content.strip() == "":
            return jsonify({
                'success': False, 
                'message': '文件内容为空或无法读取',
                'file_info': file_info,
                'is_scanned': is_scanned_pdf
            }), 400

        user_settings = user.get('settings', {})
        history = user.get('reading_history', [])

        # 调用DeepSeek API
        try:
            start_time = time.time()
            # 记录传递给API的内容
            logger.info(f"准备调用DeepSeek API，paper_content长度: {len(paper_content)}")
            logger.info(f"paper_content前100字符: {paper_content[:100]}...")
            # 传递问卷数据和用户设置
            interpretation = call_deepseek_api(
                user, 
                paper_content, 
                user_settings, 
                history,
                questionnaire=user.get('questionnaire', {}),
                language=language  # 传递语言参数
            )
            logger.info(f"DeepSeek API调用完成，耗时: {time.time() - start_time:.2f}秒")
            # 记录API返回的解读内容（前100个字符）
            logger.info(f"API返回的解读内容（前100字符）: {interpretation[:100]}...")
        except Exception as api_error:
            logger.error(f"DeepSeek API调用失败: {api_error}")
            return jsonify({'success': False, 'message': f'AI处理失败: {str(api_error)}'}), 500
        
        history_item = {
            'paper_content': paper_content,
            'interpretation': interpretation,
            'file_info': file_info,
            'is_scanned': is_scanned_pdf,
            'timestamp': datetime.now().isoformat()
        }
        
        data_manager.add_to_history(session['user_email'], history_item)

        # 自适应阅读计划：把同一次解读切成单元，给出每段的阅读模式与难度。
        # 失败不影响解读本身返回。
        adaptive_payload = None
        try:
            from adaptive import get_engine
            adaptive_payload = get_engine().prepare(
                session['user_email'],
                paper_content,
                title=str(file_info or '')[:120],
                language=language,
                questionnaire=user.get('questionnaire', {})
            )
        except Exception as adaptive_error:
            logger.warning(f"adaptive prepare failed: {adaptive_error}")

        # 简化推荐搜索
        recommendations = []

        return jsonify({
            'success': True,
            'interpretation': interpretation,
            'original_content': paper_content[:1000] + '...' if len(paper_content) > 1000 else paper_content,
            'file_info': file_info,
            'is_scanned': is_scanned_pdf,
            'pdf_warning': pdf_warning if is_scanned_pdf else None,
            'adaptive': adaptive_payload,
            'timestamp': datetime.now().isoformat()
        })

    except Exception as e:
        logger.error(f"Interpretation error: {e}")
        return jsonify({'success': False, 'message': f'处理失败: {str(e)}'}), 500

@app.route('/api/history', methods=['GET'])
def get_reading_history():
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    history = data_manager.get_history(session['user_email'])
    return jsonify({'success': True, 'history': history})

@app.route('/api/chat', methods=['POST'])
@limit('chat', 40, window=3600)
def chat_with_ai():
    """实时与AI对话"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    data = request.json
    question = data.get('question', '').strip()
    chat_history = data.get('chat_history', [])
    # 客户端传入的上下文做长度上限，避免被用来放大模型调用成本
    original_content = (data.get('original_content') or '')[:20000]
    interpretation = (data.get('interpretation') or '')[:20000]
    
    if not question:
        return jsonify({'success': False, 'message': '问题不能为空'}), 400
    
    user = data_manager.get_user_by_email(session['user_email'])
    if not user:
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    
    try:
        # 获取用户设置
        user_settings = user.get('settings', {})
        language = user_settings.get('language', 'zh')
        
        # 构建系统提示
        if language == 'en':
            system_prompt = "You are a helpful assistant for high school students learning natural sciences. Answer questions clearly and concisely. If the user is asking about a specific paper, use the provided paper content and interpretation to answer accurately."
            if original_content or interpretation:
                user_prompt = f"The user has uploaded a scientific paper and is asking questions about it.\n\n"
                if original_content:
                    user_prompt += f"Original paper content: {original_content}\n\n"
                if interpretation:
                    user_prompt += f"Paper interpretation: {interpretation}\n\n"
                user_prompt += f"Question: {question}\n\nPlease provide a clear and helpful answer based on the paper content:"
            else:
                user_prompt = f"Question: {question}\n\nPlease provide a clear and helpful answer:"
        else:
            system_prompt = "你是帮助高中生学习自然科学的助手。请清晰简洁地回答用户的问题。如果用户是在询问特定论文的问题，请使用提供的论文内容和解读来准确回答。"
            if original_content or interpretation:
                user_prompt = f"用户上传了一篇科学论文，并针对论文提出问题。\n\n"
                if original_content:
                    user_prompt += f"论文原文内容：{original_content}\n\n"
                if interpretation:
                    user_prompt += f"论文解读内容：{interpretation}\n\n"
                user_prompt += f"问题：{question}\n\n请根据论文内容提供清晰有用的回答："
            else:
                user_prompt = f"问题：{question}\n\n请提供清晰有用的回答："
        
        # 构建消息
        messages = [{"role": "system", "content": system_prompt}]
        
        # 如果有聊天历史，添加历史对话
        if chat_history and len(chat_history) > 0:
            for chat in chat_history[-4:]:  # 只保留最近4条对话
                if chat.get('question') and chat.get('answer'):
                    messages.append({"role": "user", "content": chat['question']})
                    messages.append({"role": "assistant", "content": chat['answer']})
        
        messages.append({"role": "user", "content": user_prompt})
        
        headers = {
            'Authorization': f'Bearer {DEEPSEEK_API_KEY}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'model': 'deepseek-chat',
            'messages': messages,
            'temperature': 0.7,
            'stream': False
        }
        
        response = requests.post(DEEPSEEK_API_URL, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        result = response.json()
        
        if 'choices' in result and len(result['choices']) > 0:
            answer = result['choices'][0]['message']['content']
            
            # 记录到聊天历史
            chat_item = {
                'question': question,
                'answer': answer,
                'timestamp': datetime.now().isoformat()
            }
            
            # 如果用户已登录且不是游客，可以保存聊天历史
            if 'user_email' in session and not session.get('is_guest'):
                users = data_manager.load_users()
                email = session['user_email']
                if email in users:
                    if 'chat_history' not in users[email]:
                        users[email]['chat_history'] = []
                    users[email]['chat_history'].append(chat_item)
                    # 保持最近50条聊天记录
                    if len(users[email]['chat_history']) > 50:
                        users[email]['chat_history'] = users[email]['chat_history'][-50:]
                    data_manager.save_users(users)
            
            return jsonify({
                'success': True,
                'answer': answer,
                'chat_item': chat_item
            })
        else:
            raise ValueError("No response from AI")
            
    except requests.exceptions.Timeout:
        logger.error("AI聊天请求超时")
        return jsonify({'success': False, 'message': 'AI响应超时，请稍后重试'}), 500
    except Exception as e:
        logger.error(f"AI聊天错误: {e}")
        return jsonify({'success': False, 'message': f'AI处理失败: {str(e)}'}), 500

@app.route('/api/chat/history', methods=['GET'])
def get_chat_history():
    """获取用户聊天历史"""
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'success': False, 'message': '未登录或游客模式'}), 401
    
    users = data_manager.load_users()
    email = session['user_email']
    
    if email in users:
        chat_history = users[email].get('chat_history', [])
        return jsonify({'success': True, 'chat_history': chat_history})
    
    return jsonify({'success': False, 'message': '用户不存在'}), 404

@app.route('/api/user/questionnaire', methods=['GET', 'PUT'])
def user_questionnaire():
    """获取或更新用户问卷数据"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    email = session['user_email']
    users = data_manager.load_users()
    
    if request.method == 'GET':
        # 获取问卷数据
        if email in users:
            questionnaire = users[email].get('questionnaire', {})
            return jsonify({
                'success': True,
                'questionnaire': questionnaire
            })
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    
    elif request.method == 'PUT':
        # 更新问卷数据
        data = request.json
        questionnaire = data.get('questionnaire', {})
        
        if email in users:
            users[email]['questionnaire'] = questionnaire
            data_manager.save_users(users)
            
            # 重新分析用户画像
            user_data = users[email]
            profile_analysis = analyze_user_profile(user_data)
            
            return jsonify({
                'success': True,
                'message': '问卷更新成功',
                'profile_analysis': profile_analysis
            })
        return jsonify({'success': False, 'message': '用户不存在'}), 404

@app.route('/api/delete-account', methods=['POST'])
def delete_account():
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    email = session['user_email']
    users = data_manager.load_users()
    
    if email in users:
        del users[email]
        data_manager.save_users(users)
        session.clear()
        return jsonify({'success': True})
    
    return jsonify({'success': False, 'message': '用户不存在'}), 404

@app.route('/api/check-auth', methods=['GET'])
def check_auth():
    if 'user_email' in session:
        user = data_manager.get_user_by_email(session['user_email'])
        if user:
            return jsonify({
                'success': True,
                'user': {
                    'email': session['user_email'],
                    'username': user.get('username', ''),
                    'is_guest': session.get('is_guest', False)
                }
            })
    return jsonify({'success': False}), 401

# 健康检查端点
@app.route('/health')
def health():
    return jsonify({'status': 'healthy', 'timestamp': datetime.now().isoformat()})

# 只读自适应冒烟端点：不要求登录、不写入任何学习者状态，用于定时健康检查。
@app.route('/v2-demo')
def v2_demo():
    return jsonify({
        'ok': True,
        'smoke': True,
        'engine': 'adaptive-reading',
        'modes': ['SKIM', 'BUILD', 'DEEP', 'CHECK'],
        'sample_units': [
            {
                'unit_id': 'demo-01',
                'type': 'CLAIM',
                'mode': 'BUILD',
                'b': 0.0,
                'p': 0.62,
                'concepts': ['cell wall'],
                'text': 'Example claim unit: pectin esterification regulates wall extensibility.',
            },
            {
                'unit_id': 'demo-02',
                'type': 'EVIDENCE',
                'mode': 'DEEP',
                'b': 0.4,
                'p': 0.55,
                'concepts': ['homogalacturonan'],
                'text': 'Example evidence unit: labelling increased by 38% (n = 12, p < 0.01).',
            },
        ],
        'note': 'Read-only smoke endpoint; no session or learner-state change.',
    })

@app.route('/api/user/update-questionnaire', methods=['POST'])
def update_questionnaire():
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    data = request.json
    questionnaire = data.get('questionnaire', {})
    users = data_manager.load_users()
    
    if session['user_email'] in users:
        users[session['user_email']]['questionnaire'] = questionnaire
        data_manager.save_users(users)
        # Re-weight the existing adaptive learner state toward the refreshed
        # prior; observed events, Elo, mastery and bandit state are preserved.
        try:
            from adaptive import get_engine
            get_engine().reapply_prior(session['user_email'], questionnaire)
        except Exception as adaptive_error:
            logger.warning(f"adaptive reapply prior failed: {adaptive_error}")
        return jsonify({'success': True})
    
    return jsonify({'success': False, 'message': '用户不存在'}), 404

@app.route('/api/user/profile', methods=['GET'])
def get_user_profile():
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    user = data_manager.get_user_by_email(session['user_email'])
    if not user:
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    
    return jsonify({
        'success': True,
        'user': {
            'email': user['email'],
            'username': user['username']
        },
        'questionnaire': user.get('questionnaire', {}),
        'profile_analysis': analyze_user_profile(user)
    })

@app.route('/static/lang/translations.json')
def get_translations():
    # 确保语言文件存在
    import os
    translations_path = os.path.join(app.static_folder, 'lang', 'translations.json')
    
    if os.path.exists(translations_path):
        return send_file(translations_path)
    else:
        # 返回默认翻译
        return jsonify({
            "zh": {"appName": "ANSAPRA - 高中生自然科学论文自适应阅读智能体"},
            "en": {"appName": "ANSAPRA - Adaptive Natural Science Academic Paper Reading Agent"}
        })

@app.route('/api/generate-charts', methods=['POST'])
@limit('charts', 12, window=3600)
def generate_charts():
    """生成论文相关图表"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401

    data = request.json
    paper_content = data.get('paper_content', '')
    chart_types = data.get('chart_types', ['A'])
    language = data.get('language', 'zh')

    if not paper_content:
        return jsonify({'success': False, 'message': '请提供论文内容'}), 400

    user = data_manager.get_user_by_email(session['user_email'])
    if not user:
        return jsonify({'success': False, 'message': '用户不存在'}), 404

    try:
        # 获取用户设置
        user_settings = user.get('settings', {})
        




        
        # 为每种图表类型生成图表
        charts = {}
        
        for chart_type in chart_types:
            # 构建图表生成提示词
            if language == 'en':
                if chart_type == 'A':
                    chart_prompt = f"""
Based on the following paper content, generate a detailed mind map (tree structure) that organizes the main ideas, key concepts, and relationships in the paper. Do not elaborate too much on the author information of the paper, focus on organizing the logical structure of the paper content itself.

Paper content:
{paper_content}

Please generate markdown syntax code using mermaid syntax renderer for the mind map.
要求生成markdown语法代码并返回。论文相关图表生成部分，请变成mermaid语法渲染器，直接生成返回的markdown代码运行后的图表。注意不要出现语法错误，导致前端显示syntax error。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

Please output only the markdown code with mermaid syntax, no other content.
                    """
                elif chart_type == 'B':
                    chart_prompt = f"""
Based on the following paper content, generate a detailed flowchart and logic diagram that shows the research process, methodology, and logical relationships in the paper. Do not elaborate too much on the author information of the paper, focus on organizing the logical structure of the paper content itself.

Paper content:
{paper_content}

Please generate markdown syntax code using mermaid syntax renderer for the flowchart and logic diagram.
要求生成markdown语法代码并返回。论文相关图表生成部分，请变成mermaid语法渲染器，直接生成返回的markdown代码运行后的图表。注意不要出现语法错误，导致前端显示syntax error。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

Please output only the markdown code with mermaid syntax, no other content.
                    """
                elif chart_type == 'C':
                    chart_prompt = f"""
Based on the following paper content, generate a detailed table that summarizes the key data, results, and findings in the paper. Do not elaborate too much on the author information of the paper, focus on organizing the logical structure of the paper content itself.

Paper content:
{paper_content}

Please generate markdown syntax code for the table.
要求生成markdown语法代码并返回。论文相关图表生成部分，请直接生成返回的markdown代码运行后的表格。注意不要出现语法错误，导致前端显示syntax error。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

Please output only the markdown table code, no other content.
                    """
                elif chart_type == 'D':
                    chart_prompt = f"""
Based on the following paper content, generate a detailed statistical chart data (such as line charts, bar charts, etc.) that visualizes the key data and results in the paper. Do not elaborate too much on the author information of the paper, focus on organizing the logical structure of the paper content itself.

Paper content:
{paper_content}

Please generate markdown syntax code using mermaid syntax renderer for the statistical charts.
要求生成markdown语法代码并返回。论文相关图表生成部分，请变成mermaid语法渲染器，直接生成返回的markdown代码运行后的图表。注意不要出现语法错误，导致前端显示syntax error。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

Please output only the markdown code with mermaid syntax, no other content.
                    """
            else:
                if chart_type == 'A':
                    chart_prompt = f"""
基于以下论文内容，生成一个详细的思维导图（树状结构），组织论文中的主要思想、关键概念和关系。不要对论文的作者信息等进行过多的展开，主要梳理论文内容本身的逻辑结构。

论文内容：
{paper_content}

请生成使用mermaid语法渲染器的markdown语法代码来表示思维导图。
要求生成markdown语法代码并返回。论文相关图表生成部分，请变成mermaid语法渲染器，直接生成返回的markdown代码运行后的图表。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

请仅输出带有mermaid语法的markdown代码，不要输出其他内容。注意不要出现语法错误，导致前端显示syntax error。
                    """
                elif chart_type == 'B':
                    chart_prompt = f"""
基于以下论文内容，生成一个详细的流程图和逻辑图，展示论文中的研究过程、方法论和逻辑关系。不要对论文的作者信息等进行过多的展开，主要梳理论文内容本身的逻辑结构。

论文内容：
{paper_content}

请生成使用mermaid语法渲染器的markdown语法代码来表示流程图和逻辑图。
要求生成markdown语法代码并返回。论文相关图表生成部分，请变成mermaid语法渲染器，直接生成返回的markdown代码运行后的图表。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

请仅输出带有mermaid语法的markdown代码，不要输出其他内容。注意不要出现语法错误，导致前端显示syntax error。
                    """
                elif chart_type == 'C':
                    chart_prompt = f"""
基于以下论文内容，生成一个详细的表格，总结论文中的关键数据、结果和发现。不要对论文的作者信息等进行过多的展开，主要梳理论文内容本身的逻辑结构。

论文内容：
{paper_content}

请生成markdown语法代码来表示表格。
要求生成markdown语法代码并返回。论文相关图表生成部分，请直接生成返回的markdown代码运行后的表格。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

请仅输出markdown表格代码，不要输出其他内容。注意不要出现语法错误，导致前端显示syntax error。
                    """
                elif chart_type == 'D':
                    chart_prompt = f"""
基于以下论文内容，生成详细的统计图表数据（如折线图、柱状图等），可视化论文中的关键数据和结果。不要对论文的作者信息等进行过多的展开，主要梳理论文内容本身的逻辑结构。

论文内容：
{paper_content}

请生成使用mermaid语法渲染器的markdown语法代码来表示统计图表。
要求生成markdown语法代码并返回。论文相关图表生成部分，请变成mermaid语法渲染器，直接生成返回的markdown代码运行后的图表。

一定要注意没有syntax error，只返回代码让查看器后台运行即可

请仅输出带有mermaid语法的markdown代码，不要输出其他内容。注意不要出现语法错误，导致前端显示syntax error。
                    """
            
            # 调用DeepSeek API生成图表数据
            chart_data = call_deepseek_api_for_chart(chart_prompt, language)
            charts[chart_type] = chart_data
        
        return jsonify({
            'success': True,
            'charts': charts
        })

    except Exception as e:
        logger.error(f"图表生成过程中发生错误: {str(e)}")
        logger.error(f"错误堆栈: {traceback.format_exc()}")
        return jsonify({'success': False, 'message': '图表生成过程中发生错误，请稍后重试'}), 500

def call_deepseek_api_for_chart(prompt, language='zh'):
    """调用DeepSeek API生成图表数据"""
    if not DEEPSEEK_API_KEY:
        raise ValueError("DeepSeek API Key not configured")
    
    if language == 'en':
        system_prompt = """You are a professional chart generation assistant. Please generate clear, structured chart data based on the provided paper content."""
    else:
        system_prompt = """你是一位专业的图表生成助手。请根据提供的论文内容生成清晰、结构化的图表数据。"""
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}"
    }
    
    data = {
        "model": "deepseek-chat",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.3,
        "top_p": 0.9
    }
    
    try:
        # 增加超时时间到120秒
        response = requests.post(
            DEEPSEEK_API_URL,
            headers=headers,
            json=data,
            timeout=120
        )
        
        if response.status_code != 200:
            raise Exception(f"API request failed with status code {response.status_code}: {response.text}")
        
        result = response.json()
        if not result.get('choices') or not result['choices'][0].get('message'):
            raise Exception("Invalid API response format")
        
        return result['choices'][0]['message']['content']
    except requests.exceptions.Timeout:
        logger.error("DeepSeek API图表生成请求超时")
        raise Exception("图表生成超时，请稍后重试或减少论文内容长度")
    except requests.exceptions.RequestException as e:
        logger.error(f"DeepSeek API图表生成错误: {e}")
        raise Exception(_describe_ai_error(e))

# 调试端点：详细分析PDF
@app.route('/api/debug/pdf', methods=['POST'])
@limit('debug_pdf', 20, window=3600)
def debug_pdf():
    """详细分析PDF文件（仅登录用户可用，用于排障）"""
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'error': '未登录，该调试接口仅对已注册账户开放'}), 401

    file = request.files.get('file')
    
    if not file:
        return jsonify({'error': '没有文件'}), 400
    
    try:
        # 读取文件
        file.seek(0)
        file_bytes = file.read()
        
        # 检查文件头
        file_header = file_bytes[:100]
        
        # 检查是否是PDF
        is_pdf = file_header[:5] == b'%PDF-'
        
        # 检查PDF版本
        pdf_version = "未知"
        if is_pdf:
            # 提取版本号，如 %PDF-1.4
            version_start = file_bytes.find(b'%PDF-')
            if version_start != -1:
                version_end = file_bytes.find(b'\n', version_start)
                if version_end != -1:
                    pdf_version = file_bytes[version_start:version_end].decode('ascii', errors='ignore')
        
        # 检查文件大小和结构
        file_size = len(file_bytes)
        
        # 尝试解析PDF基本信息
        pdf_info = {
            'is_pdf': is_pdf,
            'pdf_version': pdf_version,
            'file_size': file_size,
            'header_hex': file_header.hex(),
            'header_preview': file_header.decode('ascii', errors='ignore')[:200],
        }
        
        if is_pdf:
            # 使用PyPDF2获取更多信息
            try:
                from PyPDF2 import PdfReader
                
                pdf_file = io.BytesIO(file_bytes)
                pdf_reader = PdfReader(pdf_file)
                
                pdf_info.update({
                    'page_count': len(pdf_reader.pages),
                    'is_encrypted': pdf_reader.is_encrypted,
                    'metadata': pdf_reader.metadata,
                })
                
                # 检查是否是扫描件
                is_scanned, scan_reason = is_pdf_scanned(file_bytes)
                pdf_info['is_scanned'] = is_scanned
                pdf_info['scan_reason'] = scan_reason
                
                # 尝试提取第一页文字
                if len(pdf_reader.pages) > 0:
                    try:
                        first_page = pdf_reader.pages[0]
                        extracted_text = first_page.extract_text()
                        pdf_info['extracted_text'] = extracted_text[:500] + '...' if len(extracted_text) > 500 else extracted_text
                        pdf_info['extracted_text_length'] = len(extracted_text)
                        
                        # 分析提取的文本质量
                        if extracted_text:
                            printable_chars = sum(1 for c in extracted_text if c.isprintable())
                            space_chars = sum(1 for c in extracted_text if c.isspace())
                            total_chars = len(extracted_text)
                            
                            pdf_info['text_quality'] = {
                                'printable_ratio': printable_chars / total_chars if total_chars > 0 else 0,
                                'space_ratio': space_chars / total_chars if total_chars > 0 else 0,
                                'readable_chars': printable_chars,
                                'total_chars': total_chars
                            }
                    except Exception as e:
                        pdf_info['extraction_error'] = str(e)
                
                # 尝试高级解析
                success, advanced_text = extract_text_from_pdf_advanced(file_bytes)
                pdf_info['advanced_extraction_success'] = success
                if success:
                    pdf_info['advanced_text_length'] = len(advanced_text)
                    pdf_info['advanced_text_preview'] = advanced_text[:500] + '...' if len(advanced_text) > 500 else advanced_text
                else:
                    pdf_info['advanced_extraction_error'] = advanced_text
                    
            except Exception as e:
                pdf_info['pdf_analysis_error'] = str(e)
        
        return jsonify({
            'filename': file.filename,
            'success': True,
            'analysis': pdf_info
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/debug/ai', methods=['GET'])
@limit('debug_ai', 20, window=3600)
def debug_ai():
    """只读排障：报告密钥是否配置（不回传明文）以及到上游的连通性，不发起计费调用。"""
    if 'user_email' not in session or session.get('is_guest'):
        return jsonify({'error': '未登录，该调试接口仅对已注册账户开放'}), 401

    key = DEEPSEEK_API_KEY
    masked = ''
    if key:
        masked = (key[:4] + '…' + key[-4:]) if len(key) > 12 else 'configured'

    # 免费校验：GET /v1/models 带 Authorization，能验证密钥有效性且不计费。
    # 注意不能用裸 GET https://api.deepseek.com/ 做探针——该地址对任何未带鉴权的
    # 请求都返回 401，会被误读成"密钥失效"。
    probe = {'reachable': False, 'latency_ms': None, 'status': None, 'error': None, 'models': None}
    t0 = time.time()
    try:
        headers = {'Authorization': 'Bearer ' + key} if key else {}
        r = requests.get('https://api.deepseek.com/v1/models', headers=headers, timeout=(6, 12))
        probe['reachable'] = True
        probe['status'] = r.status_code
        if r.status_code == 401:
            probe['error'] = 'AI 密钥无效或已过期（401）'
        elif r.status_code == 200:
            try:
                probe['models'] = [m.get('id') for m in r.json().get('data', [])][:8]
            except ValueError:
                probe['models'] = []
    except requests.exceptions.RequestException as e:
        probe['error'] = _describe_ai_error(e)
    probe['latency_ms'] = round((time.time() - t0) * 1000)

    return jsonify({
        'key_configured': bool(key),
        'key_masked': masked,
        'key_length': len(key),
        'upstream': probe,
    })


@app.route('/api/files/<unique_filename>', methods=['GET'])
def get_uploaded_file(unique_filename):
    """获取上传的文件：默认内联预览（PDF 可在浏览器中翻页/批注），?download=1 时下载"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401

    # 只接受 uploads 目录下的纯文件名，拒绝路径穿越
    if unique_filename != os.path.basename(unique_filename) or '..' in unique_filename:
        return jsonify({'success': False, 'message': '文件名不合法'}), 400

    file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)

    if not os.path.isfile(file_path):
        return jsonify({'success': False, 'message': '文件不存在'}), 404

    if request.args.get('download') == '1':
        return send_file(file_path, as_attachment=True)
    # conditional=True 支持 Range 请求，PDF 查看器可以分段加载大文件
    return send_file(file_path, as_attachment=False, conditional=True)


def _decorate_interpretation(item):
    """给解读记录补上可在浏览器中打开的原文 PDF 地址（仅当原文件仍存在时）。"""
    if not isinstance(item, dict):
        return item
    out = dict(item)
    name = out.get('pdf_file')
    if name and os.path.basename(name) == name:
        path = os.path.join(app.config['UPLOAD_FOLDER'], name)
        if os.path.isfile(path):
            out['pdf_url'] = '/api/files/' + quote(name) + '?inline=1'
        else:
            out.pop('pdf_file', None)
    return out


@app.route('/api/save-interpretation', methods=['POST'])
def save_interpretation():
    """保存解读内容"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    try:
        data = request.json
        user_email = session['user_email']
        
        # 验证数据
        if not data:
            return jsonify({'success': False, 'message': '缺少数据'}), 400
        
        pdf_file = data.get('pdf_file')
        if pdf_file and os.path.basename(pdf_file) != pdf_file:
            pdf_file = None
        adaptive_paper_id = data.get('adaptive_paper_id')
        adaptive_paper_id = str(adaptive_paper_id).strip()[:32] if adaptive_paper_id else None
        if adaptive_paper_id and not adaptive_paper_id.isalnum():
            adaptive_paper_id = None

        # 构建解读历史项
        interpretation_item = {
            'id': str(uuid.uuid4()),
            'original_content': data.get('original_content'),
            'interpretation': data.get('interpretation'),
            'charts_data': data.get('charts_data'),
            'pdf_name': data.get('pdf_name'),
            'pdf_file': pdf_file,
            'adaptive_paper_id': adaptive_paper_id,
            'timestamp': datetime.now().isoformat(),
            'language': data.get('language', 'zh')
        }
        
        # 保存到数据库
        success = data_manager.add_interpretation_history(user_email, interpretation_item)
        
        if success:
            return jsonify({'success': True, 'message': '解读内容保存成功', 'id': interpretation_item['id']})
        else:
            return jsonify({'success': False, 'message': '保存失败'}), 500
            
    except Exception as e:
        logger.error(f"保存解读内容失败: {str(e)}")
        return jsonify({'success': False, 'message': '保存过程中发生错误'}), 500

@app.route('/api/get-interpretation-history', methods=['GET'])
def get_interpretation_history():
    """获取解读历史"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    try:
        user_email = session['user_email']
        history = data_manager.get_interpretation_history(user_email)
        history = [_decorate_interpretation(item) for item in (history or [])]
        return jsonify({'success': True, 'history': history})
    except Exception as e:
        logger.error(f"获取解读历史失败: {str(e)}")
        return jsonify({'success': False, 'message': '获取过程中发生错误'}), 500

@app.route('/api/get-latest-interpretation', methods=['GET'])
def get_latest_interpretation():
    """获取最新的解读内容"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    
    try:
        user_email = session['user_email']
        latest_interpretation = data_manager.get_latest_interpretation(user_email)
        latest_interpretation = _decorate_interpretation(latest_interpretation)
        return jsonify({'success': True, 'interpretation': latest_interpretation})
    except Exception as e:
        logger.error(f"获取最新解读内容失败: {str(e)}")
        return jsonify({'success': False, 'message': '获取过程中发生错误'}), 500

@app.route('/api/get-interpretation/<item_id>', methods=['GET'])
def get_interpretation_by_id(item_id):
    """按 id 获取单条解读历史，用于从历史记录重新打开"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401

    try:
        user_email = session['user_email']
        item = data_manager.get_interpretation_by_id(user_email, item_id)
        if not item:
            return jsonify({'success': False, 'message': '记录不存在或已被清除'}), 404
        return jsonify({'success': True, 'interpretation': _decorate_interpretation(item)})
    except Exception as e:
        logger.error(f"获取单条解读失败: {str(e)}")
        return jsonify({'success': False, 'message': '获取过程中发生错误'}), 500

@app.route('/api/clear-interpretation-history', methods=['POST'])
def clear_interpretation_history():
    """清空当前用户的解读历史"""
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401

    try:
        data_manager.clear_interpretation_history(session['user_email'])
        return jsonify({'success': True, 'message': '解读历史已清空'})
    except Exception as e:
        logger.error(f"清空解读历史失败: {str(e)}")
        return jsonify({'success': False, 'message': '清空过程中发生错误'}), 500

@app.route('/robots.txt')
def robots_txt():
    """屏蔽接口与上传目录，减少扫描器对 /api 的无意义探测。"""
    body = "User-agent: *\nDisallow: /api/\nDisallow: /uploads/\nAllow: /\n"
    return app.response_class(body, mimetype='text/plain')


@app.route('/favicon.ico')
def favicon():
    favicon_dir = os.environ.get('FAVICON_DIR', os.path.join(app.root_path, 'static'))
    if os.path.isfile(os.path.join(favicon_dir, 'favicon.ico')):
        return send_from_directory(favicon_dir, 'favicon.ico', mimetype='image/vnd.microsoft.icon')
    # 站点现在用的是 PNG 蜜蜂图标，浏览器直接请求 /favicon.ico 时回退到它，避免 404。
    return send_from_directory(favicon_dir, 'favicon.png', mimetype='image/png')


@app.route('/manifest.webmanifest')
def web_manifest():
    """PWA manifest (served at root so install prompts recognise the app)."""
    return send_from_directory(app.static_folder, 'manifest.json', mimetype='application/manifest+json')


@app.route('/offline')
def offline_page():
    """Offline fallback shown by the service worker when the network is down."""
    html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ANSAPRA · 离线</title>
<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#faf9f5;color:#1f2a24;font-family:system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.box{max-width:420px;padding:32px;text-align:center}.box img{width:96px;height:96px}
h1{font-size:20px;margin:16px 0 8px}p{font-size:15px;line-height:1.6;color:#55635a}
button{margin-top:20px;padding:10px 22px;border:0;border-radius:999px;background:#0f4c43;color:#fff;font-size:15px;cursor:pointer}</style>
</head><body><div class="box"><img src="/static/img/pwa/icon-192.png" alt="ANSAPRA">
<h1>暂时离线</h1><p>请检查网络连接后重试。<br>Offline — check your connection and try again.</p>
<button onclick="location.reload()">重试 · Retry</button></div></body></html>"""
    return app.response_class(html, mimetype='text/html')


@app.route('/sw.js')
def service_worker():
    """Service worker at root scope, required for installability."""
    resp = send_from_directory(app.static_folder, 'sw.js', mimetype='application/javascript')
    resp.headers['Service-Worker-Allowed'] = '/'
    resp.headers['Cache-Control'] = 'no-cache'
    return resp


# ---------------------------------------------------------------------------
# Interpretation → PDF export (server-side typeset, returned as a download)
# ---------------------------------------------------------------------------

_EXPORT_PDF_CSS = (
    'body { font-family: "sans-serif", "china-ss"; font-size: 10.5pt; line-height: 1.72; color: #1a1a1a; }'
    '.doc-head { border-bottom: 1px solid #d8d8d8; padding-bottom: 8pt; margin-bottom: 12pt; }'
    '.doc-head h1 { font-size: 17pt; margin: 0 0 4pt; color: #0f4c43; }'
    '.doc-head .meta { font-size: 9pt; color: #777; }'
    'h1, h2 { font-size: 13.5pt; margin: 13pt 0 5pt; color: #0f4c43; }'
    'h3 { font-size: 12pt; margin: 11pt 0 4pt; color: #0f4c43; }'
    'h4, h5, h6 { font-size: 11pt; margin: 9pt 0 3pt; color: #0f4c43; }'
    'p { margin: 4pt 0; }'
    'ul, ol { margin: 3pt 0 5pt 16pt; }'
    'li { margin: 2pt 0; }'
    'blockquote { margin: 5pt 0; padding: 2pt 8pt; border-left: 2pt solid #b9c2bd; color: #444; }'
    'hr { border: none; border-top: 1px solid #ddd; margin: 10pt 0; }'
    'pre { background-color: #f5f6f7; padding: 5pt 7pt; white-space: pre-wrap; font-size: 9pt; }'
    'code { font-family: "monospace"; font-size: 9pt; background-color: #f3f4f6; }'
    'table { border-collapse: collapse; width: 100%; }'
    'th, td { border: 1px solid #ccc; padding: 3pt 5pt; font-size: 10pt; }'
    'a { color: #0b57d0; text-decoration: underline; }'
    '.glossary-section h3 { color: #b3261e; }'
    '.q-card { margin: 0 0 11pt; padding: 0 0 7pt; border-bottom: 1px solid #e2e2e2; }'
    '.q-no { font-size: 8.5pt; color: #0f4c43; letter-spacing: .04em; margin-bottom: 2pt; }'
    '.q-ask { font-weight: bold; margin: 2pt 0 4pt; }'
    '.q-stem { margin: 4pt 0 5pt; padding: 2pt 8pt; border-left: 2pt solid #b9c2bd; color: #444; }'
    '.q-opts { margin: 2pt 0 4pt 0; }'
    '.q-opt { margin: 1pt 0 1pt 10pt; }'
    '.q-intro { margin: 0 0 10pt; color: #444; }'
    '.q-key-title { margin-top: 16pt; }'
    '.q-ans { margin: 0 0 7pt; }'
)


def _sanitize_export_html(body_html):
    """Strip active content from client-supplied interpretation HTML before typesetting."""
    html = re.sub(r'(?is)<(script|style|iframe|object|embed|noscript|template|link|meta)\b[^>]*>.*?</\1\s*>', '', body_html)
    html = re.sub(r'(?is)<(script|style|iframe|object|embed|link|meta)\b[^>]*/?>', '', html)
    html = re.sub(r'(?i)\son[a-z]+\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+)', '', html)
    html = re.sub(r'(?i)javascript\s*:', '', html)
    html = re.sub(r'(?is)<img\b[^>]*>', '', html)
    return html


def _collect_export_hrefs(body_html):
    """Return unique http(s) links referenced in the body HTML."""
    import html as html_lib
    urls = []
    for m in re.finditer(r'href\s*=\s*"([^"]+)"', body_html):
        uri = html_lib.unescape(m.group(1)).strip()
        if uri.startswith(('http://', 'https://')) and uri not in urls:
            urls.append(uri)
    return urls


def _watermark_labels():
    """Site label + reader email (when signed in) stamped on every exported PDF."""
    sub = None
    try:
        email = session.get('user_email')
        if email and not session.get('is_guest'):
            sub = str(email)[:64]
    except Exception:
        sub = None
    return 'ANSAPRA \u00b7 ansapra.com', sub


def _stamp_pdf_watermark(doc):
    """Diagonal, tiled ANSAPRA watermark on every page of an exported PDF."""
    import fitz
    label, sub = _watermark_labels()
    mat = fitz.Matrix(30)  # counter-clockwise: reads bottom-left to top-right
    color = (0.35, 0.42, 0.40)
    for page in doc:
        w, h = page.rect.width, page.rect.height
        row = 0
        y = -h * 0.15
        while y < h * 1.15:
            x = -w * 0.2 + (row % 2) * 110
            while x < w * 1.2:
                try:
                    page.insert_text(
                        fitz.Point(x, y), label, fontsize=20, fontname='helv',
                        color=color, fill_opacity=0.10,
                        morph=(fitz.Point(x, y), mat), overlay=True,
                    )
                    if sub:
                        page.insert_text(
                            fitz.Point(x, y + 14), sub, fontsize=10, fontname='helv',
                            color=color, fill_opacity=0.10,
                            morph=(fitz.Point(x, y + 14), mat), overlay=True,
                        )
                except Exception:
                    pass
                x += 230
            y += 140
            row += 1


def _safe_export_filename(raw, lang='zh', default_stem=None):
    """Keep an export download name simple: no path parts, always ends with .pdf."""
    stem = str(raw or '').strip()
    stem = re.sub(r'[\\/:*?"<>|\r\n\t]+', '_', stem)
    stem = re.sub(r'\.pdf$', '', stem, flags=re.I).strip(' ._')
    if not stem:
        stem = default_stem or (('ANSAPRA_Interpretation_' if lang == 'en' else '\u89e3\u8bfb\u7ed3\u679c_') + time.strftime('%Y-%m-%d'))
    return stem[:120] + '.pdf'


def _build_question_set_html(bank, lang='zh'):
    """HTML body for the downloadable adaptive question set (questions + answer key)."""
    import html as html_lib
    is_en = (lang or 'zh') == 'en'
    esc = lambda v: html_lib.escape(str(v if v is not None else ''))
    items = bank.get('items') or []
    parts = ['<p class="q-intro">' + esc((('Total: %d questions' if is_en else '\u5171 %d \u9898') % len(items)))
             + (' \u00b7 ' + esc(str(bank.get('title') or '')) if bank.get('title') else '') + '</p>']
    for it in items:
        opts = ''.join(
            '<div class="q-opt">%s. %s</div>' % (chr(65 + j), esc(opt))
            for j, opt in enumerate(it.get('options') or [])
        )
        tag = ('Q%d' % it.get('index', 0)) if is_en else ('\u7b2c%d\u9898' % it.get('index', 0))
        parts.append(
            '<div class="q-card">'
            '<div class="q-no">' + tag + ' \u00b7 ' + esc(it.get('type_label') or '') + '</div>'
            '<p class="q-ask">' + esc(it.get('question') or '') + '</p>'
            + ('<blockquote class="q-stem">' + esc(it.get('stem') or '') + '</blockquote>' if it.get('stem') else '')
            + '<div class="q-opts">' + opts + '</div>'
            '</div>'
        )
    parts.append('<h2 class="q-key-title">' + ('Answer key &amp; explanations' if is_en else '\u53c2\u8003\u7b54\u6848\u4e0e\u89e3\u6790') + '</h2>')
    for it in items:
        opts = it.get('options') or []
        ai = int(it.get('answer_index') or 0)
        letter = chr(65 + ai) if 0 <= ai < 26 else '?'
        ans_text = opts[ai] if 0 <= ai < len(opts) else ''
        tag = ('Q%d' % it.get('index', 0)) if is_en else ('\u7b2c%d\u9898' % it.get('index', 0))
        parts.append(
            '<p class="q-ans"><strong>' + tag + '</strong> '
            + ('Answer: ' if is_en else '\u7b54\u6848\uff1a')
            + '<strong>' + esc(letter + '. ' + str(ans_text)) + '</strong><br>'
            + esc(it.get('explain') or '') + '</p>'
        )
    return ''.join(parts)


def _build_interpretation_pdf(body_html, lang='zh', now=None, heading=None, doc_title=None):
    """Typeset interpretation HTML into A4 PDF bytes with PyMuPDF Story.

    Raises RuntimeError('pdf_engine_unavailable') when PyMuPDF lacks Story.
    Every page carries the diagonal ANSAPRA watermark.
    """
    try:
        import fitz
    except Exception:
        raise RuntimeError('pdf_engine_unavailable')
    if not hasattr(fitz, 'Story'):
        raise RuntimeError('pdf_engine_unavailable')

    import html as html_lib
    is_en = (lang or 'zh').lower() == 'en'
    stamp_dt = now or time.localtime()
    heading = (heading or '').strip() or ('Paper Interpretation' if is_en else '论文解读结果')
    meta = ('Generated: ' if is_en else '生成时间：') + time.strftime('%Y-%m-%d %H:%M', stamp_dt)
    doc_title = doc_title or (
        (heading if is_en else heading) + ' ' + time.strftime('%Y-%m-%d', stamp_dt)
    )

    full_html = (
        '<html><body>'
        '<div class="doc-head"><h1>' + html_lib.escape(heading) + '</h1><div class="meta">' + html_lib.escape(meta) + '</div></div>'
        '<div class="doc-body">' + _sanitize_export_html(body_html) + '</div>'
        '</body></html>'
    )

    tmp_writer = tempfile.NamedTemporaryFile(prefix='ansapra_pdf_', suffix='.pdf', delete=False)
    tmp_writer.close()
    tmp_out = tempfile.NamedTemporaryFile(prefix='ansapra_pdf_out_', suffix='.pdf', delete=False)
    tmp_out.close()
    try:
        story = fitz.Story(html=full_html, user_css=_EXPORT_PDF_CSS)
        writer = fitz.DocumentWriter(tmp_writer.name)
        mediabox = fitz.paper_rect('a4')
        where = mediabox + (45, 46, -45, -58)
        more = 1
        pages = 0
        while more:
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
            pages += 1
            if pages >= 200:
                break
        writer.close()

        doc = fitz.open(tmp_writer.name)
        # Footer page numbers: ANSAPRA · n / N
        total = doc.page_count
        for i, page in enumerate(doc):
            label = 'ANSAPRA  ·  %d / %d' % (i + 1, total)
            try:
                tw = fitz.get_text_length(label, fontname='helv', fontsize=8)
            except Exception:
                tw = len(label) * 4.5
            x = (page.rect.width - tw) / 2.0
            page.insert_text((x, page.rect.height - 24), label, fontname='helv', fontsize=8, color=(0.45, 0.45, 0.45))

        # Clickable links for URLs that fit on one line
        hrefs = _collect_export_hrefs(body_html)
        if hrefs:
            for page in doc:
                for uri in hrefs:
                    hits = []
                    try:
                        hits = page.search_for(uri)
                    except Exception:
                        hits = []
                    for r in hits:
                        try:
                            page.insert_link({'kind': fitz.LINK_URI, 'from': r, 'uri': uri})
                        except Exception:
                            pass

        # Diagonal tiled watermark on every exported page (site + reader email)
        _stamp_pdf_watermark(doc)

        try:
            doc.subset_fonts()
        except Exception as subset_err:
            logger.warning('PDF font subsetting skipped: %s', subset_err)
        try:
            doc.set_metadata({'title': doc_title, 'author': 'ANSAPRA', 'creator': 'ANSAPRA', 'producer': 'ANSAPRA'})
        except Exception:
            pass
        doc.save(tmp_out.name, garbage=4, deflate=True)
        doc.close()
        with open(tmp_out.name, 'rb') as fh:
            return fh.read()
    finally:
        for p in (tmp_writer.name, tmp_out.name):
            try:
                os.remove(p)
            except OSError:
                pass


@app.route('/api/export-pdf', methods=['POST'])
def export_interpretation_pdf():
    """Generate a real PDF file for the current interpretation and return it as a download."""
    data = request.get_json(silent=True) or {}
    body_html = data.get('html') or ''
    if not isinstance(body_html, str) or not body_html.strip():
        return jsonify({'success': False, 'message': '缺少解读内容'}), 400
    if len(body_html) > 800000:
        return jsonify({'success': False, 'message': '解读内容过长，无法导出'}), 413
    lang = 'en' if str(data.get('lang', 'zh')).lower() == 'en' else 'zh'
    heading = str(data.get('heading') or '').strip()[:120] or None
    download_name = _safe_export_filename(data.get('filename'), lang=lang)
    try:
        pdf_bytes = _build_interpretation_pdf(body_html, lang=lang, heading=heading, doc_title=download_name[:-4])
    except RuntimeError as e:
        if str(e) == 'pdf_engine_unavailable':
            return jsonify({'success': False, 'code': 'pdf_engine_unavailable', 'message': '服务器未安装 PDF 生成组件'}), 501
        logger.error('PDF export runtime error: %s', traceback.format_exc())
        return jsonify({'success': False, 'message': 'PDF 生成失败'}), 500
    except Exception as e:
        logger.error('PDF export failed: %s\n%s', e, traceback.format_exc())
        return jsonify({'success': False, 'message': 'PDF 生成失败'}), 500

    resp = send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=download_name,
    )
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.route('/api/v2/questions', methods=['POST'])
def adaptive_question_set():
    """Full adaptive check-item set for one paper (HTML body + answer key).

    The client posts the returned HTML to /api/export-pdf, so the downloaded
    question-set PDF goes through the same (watermarked) typesetter.
    """
    if 'user_email' not in session:
        return jsonify({'success': False, 'message': '未登录'}), 401
    data = request.get_json(silent=True) or {}
    paper_id = str(data.get('paper_id') or '').strip()
    if not paper_id:
        return jsonify({'success': False, 'message': '缺少 paper_id'}), 400
    lang = 'en' if str(data.get('lang') or data.get('language') or 'zh').lower().startswith('en') else 'zh'
    order = data.get('order') if isinstance(data.get('order'), list) else None
    try:
        from adaptive import get_engine
        bank = get_engine().quiz_bank(paper_id, order=order, language=lang)
    except ValueError as exc:
        return jsonify({'success': False, 'message': str(exc)}), 404
    except Exception as exc:
        logger.error('adaptive quiz bank failed: %s', traceback.format_exc())
        return jsonify({'success': False, 'message': '生成题目失败: %s' % exc}), 500
    items = bank.get('items') or []
    return jsonify({
        'success': True,
        'paper_id': paper_id,
        'title': bank.get('title') or '',
        'lang': lang,
        'count': len(items),
        'html': _build_question_set_html(bank, lang),
    })


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5002))
    app.run(host='0.0.0.0', port=port, debug=os.environ.get('FLASK_DEBUG') == '1')
