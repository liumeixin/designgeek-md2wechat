#!/usr/bin/env python3
"""
DesignGeek Editor — Flask Web 应用
==================================
支持一键换肤 + 单元素混搭

用法: python app.py
访问: http://localhost:18888

端口可用环境变量 PORT 覆盖（容器里 docker-compose 传 PORT=8080）。
"""

import os
import re
import json
import uuid
import tempfile
import shutil
import urllib.request
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_from_directory, send_file

# --- Paths ---
BACKEND_DIR = Path(__file__).parent
FRONTEND_DIR = BACKEND_DIR / '..' / 'frontend'
THEMES_DIR = BACKEND_DIR / "static" / "css" / "themes"
CUSTOM_THEMES_FILE = Path(os.environ.get("DATA_DIR", str(BACKEND_DIR))) / "custom_themes.json"

# --- UGREEN community (club.ugnas.com) BBCode image upload ---
# Credentials live ONLY in DATA_DIR/ugreen.env. In the NAS deployment this is
# /app/data, bind-mounted from the compose project's wenyan-data/ folder, so the
# file is outside the git repo and is never baked into the image.
UGREEN_ENV_FILE = Path(os.environ.get('DATA_DIR', str(BACKEND_DIR))) / 'ugreen.env'
UGREEN_BASE = 'https://club.ugnas.com'
UGREEN_DEFAULT_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                     '(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36 Edg/158.0.0.0')

# Playwright 截图脚本路径（桌面端 / 容器共用同一份 app.py）：
#   桌面端 —— 仓库内的 scripts/html2png.mjs 存在，直接用；
#   容器   —— scripts/ 既不打进镜像也不挂载，自动回落到容器内置路径。
_LOCAL_PW_SCRIPT = BACKEND_DIR / '..' / 'scripts' / 'html2png.mjs'
PW_SCRIPT = str(_LOCAL_PW_SCRIPT) if _LOCAL_PW_SCRIPT.exists() \
    else '/opt/data/scripts_node/pw_runtime/html2png.mjs'

app = Flask(__name__, template_folder=str(FRONTEND_DIR))


def _load_custom_themes():
    """读取自定义主题"""
    if CUSTOM_THEMES_FILE.exists():
        with open(CUSTOM_THEMES_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def _save_custom_themes(themes):
    """保存自定义主题"""
    with open(CUSTOM_THEMES_FILE, 'w', encoding='utf-8') as f:
        json.dump(themes, f, ensure_ascii=False, indent=2)


# 解除图片加载限制 + 禁止 JSON 缓存（避免 304 导致前端拿到旧数据）
@app.after_request
def after_request(response):
    response.headers['Content-Security-Policy'] = "img-src * data: blob:;"
    if request.path.endswith('.json'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response


@app.route('/')
def index():
    """主页"""
    return send_file(FRONTEND_DIR / 'index.html')


@app.route('/convert', methods=['POST'])
def convert():
    """转换 Markdown 为 HTML"""
    try:
        data = request.get_json()
        markdown = data.get('markdown', '')

        if not markdown:
            return jsonify({'success': False, 'error': '输入为空'})

        from markdown_parser import parse_markdown
        html = parse_markdown(markdown)

        return jsonify({'success': True, 'html': html})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/convert-inline', methods=['POST'])
def convert_inline():
    """转换为微信公众号内联样式 HTML"""
    try:
        data = request.get_json()
        markdown = data.get('markdown', '')

        if not markdown:
            return jsonify({'success': False, 'error': '输入为空'})

        from markdown_parser import parse_markdown_for_wechat
        html = parse_markdown_for_wechat(markdown)

        return jsonify({'success': True, 'html': html})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/themes')
def api_themes():
    """返回主题列表"""
    themes_path = FRONTEND_DIR / "themes.json"
    with open(themes_path, 'r', encoding='utf-8') as f:
        themes = json.load(f)
        theme_index = [{"id": name, "name": name} for name in sorted(themes.keys())]
        return jsonify(theme_index)


@app.route('/api/dimensions')
def api_dimensions():
    """返回维度配置（用于混搭面板）"""
    config_path = FRONTEND_DIR / "dimensions.json"
    with open(config_path, 'r', encoding='utf-8') as f:
        return jsonify(json.load(f))


@app.route('/api/theme-css/<theme_id>')
def api_theme_css(theme_id):
    """返回指定主题的 CSS"""
    css_path = THEMES_DIR / f"{theme_id}.css"
    if css_path.exists():
        return send_from_directory(THEMES_DIR, f"{theme_id}.css", mimetype='text/css')
    return "Not found", 404


@app.route('/api/custom-themes', methods=['GET'])
def api_get_custom_themes():
    """获取所有自定义主题"""
    return jsonify(_load_custom_themes())


@app.route('/api/custom-themes', methods=['POST'])
def api_save_custom_theme():
    """保存自定义主题"""
    data = request.get_json()
    theme_id = data.get('id')
    theme_data = data.get('theme')
    if not theme_id or not theme_data:
        return jsonify({'success': False, 'error': '缺少 id 或 theme 数据'}), 400

    themes = _load_custom_themes()
    themes[theme_id] = theme_data
    _save_custom_themes(themes)
    return jsonify({'success': True})


@app.route('/api/custom-themes/<theme_id>', methods=['DELETE'])
def api_delete_custom_theme(theme_id):
    """删除自定义主题"""
    themes = _load_custom_themes()
    if theme_id in themes:
        del themes[theme_id]
        _save_custom_themes(themes)
    return jsonify({'success': True})


@app.route('/api/proxy-image')
def proxy_image():
    """图片代理 - 解决 OSS CORS 问题"""
    url = request.args.get('url')
    if not url:
        return jsonify({'success': False, 'error': '缺少 url 参数'}), 400
    
    # 验证 URL 是图片
    if not any(url.lower().endswith(ext) for ext in ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp']):
        return jsonify({'success': False, 'error': '无效的图片 URL'}), 400
    
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as response:
            data = response.read()
            content_type = response.headers.get('Content-Type', 'image/png')
        
        # 保存到临时文件
        suffix = Path(url).suffix or '.png'
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        
        return send_file(tmp_path, mimetype=content_type, as_attachment=False)
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


# ========== 绿联社区 BBCode 图片预传（2026-12-01）==========
# 论坛开了 downremoteimg：外链 [img] 会被抓成论坛附件，但标签没被换成
# [attachimg]aid[/attachimg]，附件挂在「未使用」列表 → 正文丢图。
# 这里先把图传到论坛拿到 aid，前端只在 BBCode 导出层做标签替换。
# 上传端点 / 表单字段放在 ugreen.env 里（不是代码里）：绿联用 WebUploader，
# 字段与通用 swfupload 教程不同。2026-12-01 已按真实抓包确定口径：
#   POST misc.php?mod=swfupload&action=swfupload&operation=upload&fid=9
#   uid / hash / type / posttime / filetype(MIME) / size / Filedata
# 动态字段每次上传前 GET 发帖页重新解析，论坛改版时只改 env 不动代码。

def _load_ugreen_env():
    cfg = {}
    if not UGREEN_ENV_FILE.exists():
        return cfg
    with open(UGREEN_ENV_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)   # Cookie 值里含 '='，只能切一次
            cfg[k.strip()] = v.strip()
    return cfg


class UgreenSession:
    """带 Cookie 自维护的论坛会话。

    绿联前面挂了 SLB，SERVERID 粘性 Cookie 每次响应都会刷新。把 Cookie 当
    静态字符串塞 header，上传中途就可能掉登录 —— 每收到 Set-Cookie 就按名
    合并进当前 Cookie 串。
    """
    def __init__(self, cfg):
        self.cookie = cfg.get('UGREEN_COOKIE', '')
        self.ua = cfg.get('UGREEN_UA') or UGREEN_DEFAULT_UA
        self.opener = urllib.request.build_opener()

    def _merge(self, resp):
        for raw in resp.headers.get_all('Set-Cookie') or []:
            pair = raw.split(';', 1)[0].strip()
            if '=' not in pair:
                continue
            name = pair.split('=', 1)[0].strip()
            parts = [p.strip() for p in self.cookie.split(';') if p.strip()]
            parts = [p for p in parts if not p.startswith(name + '=')]
            parts.append(pair)
            self.cookie = '; '.join(parts)

    def open(self, url, data=None, headers=None, timeout=15):
        h = {
            'User-Agent': self.ua,
            'Cookie': self.cookie,
            'Referer': UGREEN_BASE + '/forum.php',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }
        if headers:
            h.update(headers)
        req = urllib.request.Request(url, data=data, headers=h)
        with self.opener.open(req, timeout=timeout) as resp:
            self._merge(resp)
            return resp.read(), resp.headers


def _ugreen_hidden(session, fid):
    """GET 发帖页，抓 formhash / uid / hash / posttime（值绝不回显给前端）。

    2026-12-01 真实发帖页实测：formhash 与 posttime 是 hidden input，uid 在
    JS 变量 `discuz_uid = '533'`，hash 同时出现在 hidden input 和 WebUploader
    的 imageUpload 配置里。两种形态都要兜底，只认一种会静默拿到空值。
    """
    url = UGREEN_BASE + '/forum.php?mod=post&action=newthread&fid=' + str(fid)
    body, _ = session.open(url, timeout=12)
    html = body.decode('utf-8', 'replace')
    patterns = {
        'formhash': [
            r'name=["\']formhash["\'][^>]{0,160}?value=["\']([0-9a-f]{8})["\']',
            r'["\']?formhash["\']?\s*[:=]\s*["\']([0-9a-f]{8})["\']',
        ],
        'uid': [
            r'name=["\']uid["\'][^>]{0,160}?value=["\'](\d{1,12})["\']',
            r'discuz_uid\s*=\s*["\'](\d{1,12})["\']',
            r'["\']uid["\']\s*:\s*["\'](\d{1,12})["\']',
        ],
        'hash': [
            r'name=["\']hash["\'][^>]{0,160}?value=["\']([0-9a-f]{32})["\']',
            r'["\']hash["\']\s*[:=]\s*["\']([0-9a-f]{32})["\']',
        ],
        'posttime': [
            r'name=["\']posttime["\'][^>]{0,160}?value=["\'](\d{9,12})["\']',
            r'["\']posttime["\']\s*[:=]\s*["\']?(\d{9,12})',
        ],
    }
    out = {}
    for key, pats in patterns.items():
        for pat in pats:
            m = re.search(pat, html, re.I)
            if m:
                out[key] = m.group(1)
                break
    return out


@app.route('/api/ugreen/status')
def ugreen_status():
    """前端启动时探测：凭据有没有、登录态有没有、上传端点配了没。"""
    cfg = _load_ugreen_env()
    result = {
        'configured': bool(cfg.get('UGREEN_COOKIE')),
        'fid': cfg.get('UGREEN_FID', ''),
        'upload_ready': bool(cfg.get('UGREEN_UPLOAD_URL') and cfg.get('UGREEN_UPLOAD_FIELDS')),
        'logged_in': False,
        'message': '',
    }
    if not result['configured']:
        result['message'] = '未配置 UGREEN_COOKIE（请填 ugreen.env）'
        return jsonify(result)
    try:
        hidden = _ugreen_hidden(UgreenSession(cfg), result['fid'] or '9')
        result['logged_in'] = bool(hidden.get('formhash'))
        result['message'] = '登录态有效' if result['logged_in'] else 'Cookie 可能已失效，或发帖页结构与预期不同'
    except Exception as e:
        # 不回显异常正文：可能夹带 URL / Cookie
        result['message'] = '无法访问发帖页（' + type(e).__name__ + '）'
    return jsonify(result)


def _ugreen_multipart(fields, file_name, file_bytes, content_type):
    """构造 multipart；值等于 '@file' 的字段写成文件 part，其余写成普通字段。"""
    boundary = '----DesignGeekBoundary' + uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        chunks.append(('--' + boundary + '\r\n').encode())
        if value == '@file':
            cd = ('Content-Disposition: form-data; name="' + name +
                  '"; filename="' + file_name + '"\r\n').encode('utf-8')
            chunks.append(cd)
            chunks.append(('Content-Type: ' + content_type + '\r\n\r\n').encode())
            chunks.append(file_bytes)
            chunks.append(b'\r\n')
        else:
            cd = ('Content-Disposition: form-data; name="' + name + '"\r\n\r\n').encode('utf-8')
            chunks.append(cd)
            chunks.append((str(value) + '\r\n').encode('utf-8'))
    chunks.append(('--' + boundary + '--\r\n').encode())
    return b''.join(chunks), 'multipart/form-data; boundary=' + boundary


@app.route('/api/ugreen/upload', methods=['POST'])
def ugreen_upload():
    """把一张外链图传到论坛附件，返回 aid 和 [attachimg] 标签。"""
    cfg = _load_ugreen_env()
    if not cfg.get('UGREEN_COOKIE'):
        return jsonify({'success': False, 'error': '未配置 UGREEN_COOKIE'}), 400
    tmpl = cfg.get('UGREEN_UPLOAD_URL', '')
    if not tmpl or not cfg.get('UGREEN_UPLOAD_FIELDS'):
        return jsonify({'success': False,
                        'error': '上传端点未配置：请在 ugreen.env 填 UGREEN_UPLOAD_URL 与 '
                                 'UGREEN_UPLOAD_FIELDS（需一次发帖页上传抓包）'}), 501
    try:
        field_tpl = json.loads(cfg.get('UGREEN_UPLOAD_FIELDS') or '{}')
    except ValueError:
        return jsonify({'success': False, 'error': 'UGREEN_UPLOAD_FIELDS 不是合法 JSON'}), 400

    img_url = (request.get_json(silent=True) or {}).get('url', '')
    if not img_url.startswith(('http://', 'https://')):
        return jsonify({'success': False, 'error': '无效的图片 URL'}), 400

    try:
        # 图床 URL 常带 query / 无扩展名，这里按 Content-Type 判断，
        # 不复用 /api/proxy-image 的后缀白名单。
        req = urllib.request.Request(
            img_url, headers={'User-Agent': cfg.get('UGREEN_UA') or UGREEN_DEFAULT_UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            img_bytes = r.read()
            content_type = r.headers.get('Content-Type', 'image/png').split(';')[0].strip()
    except Exception as e:
        return jsonify({'success': False, 'error': '下载原图失败（' + type(e).__name__ + '）'}), 502

    ext_map = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/gif': '.gif',
               'image/webp': '.webp', 'image/bmp': '.bmp'}
    suffix = ext_map.get(content_type, '.png')
    file_name = 'designgeek_' + uuid.uuid4().hex[:8] + suffix

    session = UgreenSession(cfg)
    fid = cfg.get('UGREEN_FID') or '9'
    try:
        hidden = _ugreen_hidden(session, fid)
    except Exception as e:
        return jsonify({'success': False, 'error': '打开发帖页失败（' + type(e).__name__ + '）'}), 502
    if not hidden.get('formhash'):
        return jsonify({'success': False,
                        'error': 'Cookie 已失效，请重新登录论坛并更新 ugreen.env'}), 401

    # 字段口径来自 2026-12-01 真实上传抓包（fid=9）：
    #   uid / hash / posttime / formhash 由发帖页动态给出，不能硬编码；
    #   type=image 固定；filetype 是 MIME（image/png），不是扩展名；
    #   size 是文件字节数；Filedata 是文件 part（填 @file）。
    tokens = {'@formhash': hidden.get('formhash', ''),
              '@uid': hidden.get('uid', ''),
              '@hash': hidden.get('hash', ''),
              '@posttime': hidden.get('posttime', ''),
              '@filename': file_name,
              '@filetype': content_type,
              '@mime': content_type,
              '@ext': suffix.lstrip('.'),
              '@size': len(img_bytes),
              '@fid': fid}
    referenced = {v for v in field_tpl.values() if isinstance(v, str) and v.startswith('@')}
    missing = sorted(t for t in ('@uid', '@hash', '@posttime')
                     if t in referenced and not tokens.get(t))
    if missing:
        return jsonify({'success': False,
                        'error': '发帖页未解析到动态字段：' + ', '.join(missing)}), 502
    fields = {k: (tokens.get(v, v) if isinstance(v, str) else v)
              for k, v in field_tpl.items()}
    body, ctype = _ugreen_multipart(fields, file_name, img_bytes, content_type)
    url = tmpl.replace('{fid}', str(fid))

    try:
        raw, _ = session.open(url, data=body, timeout=30, headers={
            'Content-Type': ctype,
            'Origin': UGREEN_BASE,
            'Referer': UGREEN_BASE + '/forum.php?mod=post&action=newthread&fid=' + str(fid),
            'X-Requested-With': 'XMLHttpRequest',
            'Accept': '*/*',
        })
    except Exception as e:
        return jsonify({'success': False, 'error': '上传请求失败（' + type(e).__name__ + '）'}), 502

    text = raw.decode('utf-8', 'replace').strip()
    aid = text if re.fullmatch(r'\d+', text) else ''
    if not aid:
        try:
            j = json.loads(text)
            aid = str(j.get('aid') or j.get('attachid') or '')
        except ValueError:
            m = re.search(r'\b(\d{4,})\b', text)
            aid = m.group(1) if m else ''
    if not aid:
        # 不回显响应正文：可能夹带会话信息
        return jsonify({'success': False,
                        'error': '上传请求已发出但未解析到 aid，请把这条响应格式发我核对'}), 502
    return jsonify({'success': True, 'aid': aid,
                    'tag': '[attachimg]' + aid + '[/attachimg]'})


@app.route('/<path:filename>')
def serve_frontend(filename):
    """Serves frontend static files (themes.json, dimensions.json, etc.)"""
    file_path = FRONTEND_DIR / filename
    if file_path.exists() and file_path.is_file():
        return send_file(file_path)
    return "Not found", 404


# === 截图 API (Playwright) ===
import subprocess
import asyncio

@app.route('/api/screenshot', methods=['POST'])
def screenshot_api():
    """截图 API - 接收 HTML 内容，返回 PNG"""
    data = request.json
    html_content = data.get('html', '')
    width = data.get('width', 1080)
    height = data.get('height', 1440)
    
    print(f"[screenshot] Received HTML: {len(html_content)} chars, size: {width}x{height}")
    
    if not html_content:
        return jsonify({'success': False, 'error': 'Empty HTML'})
    
    # 创建临时 HTML 文件
    tmp_dir = tempfile.mkdtemp()
    html_path = os.path.join(tmp_dir, 'page.html')
    output_path = os.path.join(tmp_dir, 'page.png')
    
    try:
        # 写入临时 HTML 文件
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        # 调用 playwright 截图
        print(f"[screenshot] Running playwright: {PW_SCRIPT}")
        result = subprocess.run(
            ['node', PW_SCRIPT,
             html_path, output_path, str(width), str(height)],
            capture_output=True,
            text=True,
            timeout=30
        )
        print(f"[screenshot] Playwright output: {result.stdout}")
        if result.stderr:
            print(f"[screenshot] Playwright error: {result.stderr}")
        
        if result.returncode != 0:
            return jsonify({'success': False, 'error': result.stderr})
        
        if not os.path.exists(output_path):
            return jsonify({'success': False, 'error': 'Screenshot failed'})
        
        # 返回 PNG
        return send_file(output_path, mimetype='image/png')
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})
    finally:
        # 清理临时文件
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    port = int(os.environ.get('PORT', 18888))
    host = os.environ.get('HOST', '0.0.0.0')

    print(f"""
╔══════════════════════════════════════════════════╗
║  DesignGeek Editor                               ║
║  访问地址: http://localhost:{port:<20} ║
╚══════════════════════════════════════════════════╝
""")

    app.run(host=host, port=port, debug=False)


if __name__ == '__main__':
    main()