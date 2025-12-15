import os
import re
import yt_dlp
from flask import Flask, render_template, request, send_file, jsonify, redirect, url_for
import urllib.parse

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max upload size
app.config['DOWNLOAD_FOLDER'] = 'downloads'

# Đảm bảo thư mục download tồn tại
if not os.path.exists(app.config['DOWNLOAD_FOLDER']):
    os.makedirs(app.config['DOWNLOAD_FOLDER'])

def sanitize_filename(filename):
    """Làm sạch tên file để an toàn cho hệ thống"""
    # Loại bỏ các ký tự không hợp lệ
    filename = re.sub(r'[<>:"/\\|?*]', '', filename)
    # Giới hạn độ dài tên file
    if len(filename) > 200:
        filename = filename[:200]
    return filename

def extract_video_info(url):
    """Trích xuất thông tin video từ URL"""
    try:
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': True,
        }
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            
            formats = []
            for f in info.get('formats', []):
                if f.get('ext') and f.get('filesize'):
                    formats.append({
                        'format_id': f.get('format_id'),
                        'ext': f.get('ext'),
                        'resolution': f.get('resolution', 'N/A'),
                        'filesize': f.get('filesize'),
                        'filesize_mb': round(f.get('filesize') / (1024*1024), 2) if f.get('filesize') else 0,
                        'note': f.get('format_note', 'N/A'),
                        'acodec': f.get('acodec', 'none'),
                        'vcodec': f.get('vcodec', 'none'),
                    })
            
            # Sắp xếp theo độ phân giải (nếu có)
            formats.sort(key=lambda x: (
                0 if 'x' in str(x['resolution']) else 1,
                int(x['resolution'].split('x')[0]) if 'x' in str(x['resolution']) else 0
            ), reverse=True)
            
            video_info = {
                'title': info.get('title', 'Unknown Title'),
                'thumbnail': info.get('thumbnail', ''),
                'duration': info.get('duration', 0),
                'duration_str': f"{info.get('duration', 0)//60}:{info.get('duration', 0)%60:02d}",
                'uploader': info.get('uploader', 'Unknown'),
                'view_count': info.get('view_count', 0),
                'like_count': info.get('like_count', 0),
                'formats': formats,
            }
            
            return video_info, None
    except Exception as e:
        return None, str(e)

def download_video(url, format_id, quality):
    """Tải video với định dạng và chất lượng được chọn"""
    try:
        # Tạo tên file an toàn
        safe_title = sanitize_filename(url.split('=')[-1] if '=' in url else url.split('/')[-1])
        
        # Cấu hình tùy chọn cho yt-dlp
        ydl_opts = {
            'outtmpl': os.path.join(app.config['DOWNLOAD_FOLDER'], f'{safe_title}.%(ext)s'),
            'quiet': False,
            'progress_hooks': [],
        }
        
        # Thiết lập chất lượng
        if format_id == 'best':
            ydl_opts['format'] = 'best'
        elif quality == 'audio':
            ydl_opts['format'] = 'bestaudio/best'
            ydl_opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }]
        else:
            ydl_opts['format'] = format_id
        
        # Tải video
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            
            # Xử lý file audio
            if quality == 'audio':
                filename = filename.rsplit('.', 1)[0] + '.mp3'
            
            return filename, None
    except Exception as e:
        return None, str(e)

@app.route('/')
def index():
    """Trang chủ"""
    return render_template('index.html')

@app.route('/extract', methods=['POST'])
def extract():
    """API trích xuất thông tin video"""
    data = request.get_json()
    url = data.get('url', '')
    
    if not url:
        return jsonify({'success': False, 'error': 'URL không được cung cấp'})
    
    # Kiểm tra xem URL có hợp lệ không
    if 'youtube.com' not in url and 'youtu.be' not in url:
        return jsonify({'success': False, 'error': 'URL YouTube không hợp lệ'})
    
    video_info, error = extract_video_info(url)
    
    if error:
        return jsonify({'success': False, 'error': error})
    
    return jsonify({
        'success': True,
        'video_info': video_info
    })

@app.route('/download', methods=['POST'])
def download():
    """API tải video"""
    try:
        data = request.form
        url = data.get('url', '')
        format_id = data.get('format_id', 'best')
        quality = data.get('quality', 'video')
        
        if not url:
            return jsonify({'success': False, 'error': 'URL không được cung cấp'})
        
        # Tải video
        filename, error = download_video(url, format_id, quality)
        
        if error:
            return jsonify({'success': False, 'error': error})
        
        # Lấy tên file để hiển thị
        display_name = os.path.basename(filename)
        
        return jsonify({
            'success': True,
            'filename': display_name,
            'download_url': url_for('download_file', filename=display_name)
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/downloads/<filename>')
def download_file(filename):
    """Tải file đã tải về"""
    try:
        filepath = os.path.join(app.config['DOWNLOAD_FOLDER'], filename)
        
        if not os.path.exists(filepath):
            return "File không tồn tại", 404
        
        return send_file(
            filepath,
            as_attachment=True,
            download_name=filename,
            mimetype='application/octet-stream'
        )
    except Exception as e:
        return str(e), 500

@app.route('/clear_downloads', methods=['POST'])
def clear_downloads():
    """Xóa tất cả file đã tải"""
    try:
        for filename in os.listdir(app.config['DOWNLOAD_FOLDER']):
            filepath = os.path.join(app.config['DOWNLOAD_FOLDER'], filename)
            if os.path.isfile(filepath):
                os.remove(filepath)
        return jsonify({'success': True, 'message': 'Đã xóa tất cả file tải về'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

# Tạo thư mục templates nếu chưa tồn tại
if not os.path.exists('templates'):
    os.makedirs('templates')

# Tạo file index.html trong thư mục templates
with open('templates/index.html', 'w', encoding='utf-8') as f:
    f.write('''<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>YouTube Video Downloader</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/css/bootstrap.min.css" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css">
    <style>
        body {
            background-color: #f8f9fa;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        }
        .header {
            background: linear-gradient(135deg, #FF0000, #CC0000);
            color: white;
            padding: 2rem 0;
            border-radius: 0 0 20px 20px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.1);
        }
        .card {
            border-radius: 15px;
            box-shadow: 0 5px 15px rgba(0,0,0,0.08);
            border: none;
            margin-bottom: 20px;
            transition: transform 0.3s;
        }
        .card:hover {
            transform: translateY(-5px);
        }
        .video-info {
            background-color: white;
            border-radius: 10px;
            padding: 20px;
            display: none;
        }
        .thumbnail {
            max-width: 100%;
            border-radius: 10px;
            margin-bottom: 15px;
        }
        .btn-download {
            background: linear-gradient(135deg, #FF0000, #CC0000);
            color: white;
            border: none;
            padding: 10px 25px;
            border-radius: 50px;
            font-weight: bold;
            transition: all 0.3s;
        }
        .btn-download:hover {
            background: linear-gradient(135deg, #CC0000, #990000);
            color: white;
            transform: scale(1.05);
        }
        .loading {
            display: none;
            text-align: center;
            padding: 20px;
        }
        .format-item {
            border: 1px solid #dee2e6;
            border-radius: 8px;
            padding: 10px;
            margin-bottom: 10px;
            cursor: pointer;
            transition: all 0.3s;
        }
        .format-item:hover {
            background-color: #f8f9fa;
            border-color: #FF0000;
        }
        .format-item.selected {
            background-color: #fff5f5;
            border-color: #FF0000;
            border-width: 2px;
        }
        .quality-btn {
            border-radius: 20px;
            margin: 5px;
        }
        .footer {
            margin-top: 40px;
            padding: 20px;
            text-align: center;
            color: #6c757d;
        }
        .alert {
            border-radius: 10px;
            border: none;
        }
        .progress {
            height: 10px;
            border-radius: 5px;
            margin-top: 10px;
        }
    </style>
</head>
<body>
    <div class="header text-center mb-5">
        <div class="container">
            <h1><i class="fab fa-youtube me-3"></i>YouTube Video Downloader</h1>
            <p class="lead">Tải video từ YouTube miễn phí và dễ dàng</p>
        </div>
    </div>

    <div class="container">
        <!-- Input URL -->
        <div class="card">
            <div class="card-body">
                <h5 class="card-title"><i class="fas fa-link me-2"></i>Nhập URL YouTube</h5>
                <div class="input-group mb-3">
                    <input type="text" class="form-control form-control-lg" id="urlInput" placeholder="https://www.youtube.com/watch?v=...">
                    <button class="btn btn-danger btn-lg" type="button" id="extractBtn">
                        <i class="fas fa-search me-2"></i>Tìm video
                    </button>
                </div>
                <div class="form-text">
                    Ví dụ: https://www.youtube.com/watch?v=dQw4w9WgXcQ
                </div>
            </div>
        </div>

        <!-- Loading indicator -->
        <div class="loading" id="loading">
            <div class="spinner-border text-danger" role="status">
                <span class="visually-hidden">Loading...</span>
            </div>
            <p class="mt-2">Đang tải thông tin video...</p>
        </div>

        <!-- Error message -->
        <div class="alert alert-danger alert-dismissible fade show" role="alert" id="errorAlert" style="display: none;">
            <i class="fas fa-exclamation-triangle me-2"></i><span id="errorText"></span>
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        </div>

        <!-- Video Info -->
        <div class="video-info" id="videoInfo">
            <div class="row">
                <div class="col-md-4">
                    <img id="thumbnail" class="thumbnail" src="" alt="Thumbnail">
                </div>
                <div class="col-md-8">
                    <h3 id="videoTitle"></h3>
                    <p><i class="fas fa-user me-2"></i><span id="videoUploader"></span></p>
                    <p><i class="fas fa-clock me-2"></i>Thời lượng: <span id="videoDuration"></span></p>
                    <p><i class="fas fa-eye me-2"></i>Lượt xem: <span id="videoViews"></span></p>
                    
                    <div class="mb-3">
                        <label class="form-label"><i class="fas fa-music me-2"></i>Chọn chất lượng:</label>
                        <div>
                            <button type="button" class="btn btn-outline-danger quality-btn active" data-quality="video">
                                <i class="fas fa-video me-1"></i> Video + Âm thanh
                            </button>
                            <button type="button" class="btn btn-outline-danger quality-btn" data-quality="audio">
                                <i class="fas fa-file-audio me-1"></i> Chỉ âm thanh (MP3)
                            </button>
                        </div>
                    </div>

                    <div class="mb-3">
                        <label class="form-label"><i class="fas fa-download me-2"></i>Chọn định dạng:</label>
                        <div id="formatList"></div>
                    </div>

                    <div class="d-grid gap-2">
                        <button class="btn btn-download btn-lg" id="downloadBtn">
                            <i class="fas fa-download me-2"></i>Tải xuống
                        </button>
                    </div>
                </div>
            </div>
        </div>

        <!-- Download Status -->
        <div class="alert alert-success" role="alert" id="downloadSuccess" style="display: none;">
            <i class="fas fa-check-circle me-2"></i>
            <span id="successText"></span>
            <a href="#" id="downloadLink" class="alert-link ms-2">Nhấn để tải</a>
        </div>

        <!-- Footer -->
        <div class="footer">
            <p>© 2023 YouTube Video Downloader - Công cụ tải video miễn phí</p>
            <p class="small">Công cụ này chỉ dùng cho mục đích học tập và cá nhân. Vui lòng tôn trọng bản quyền.</p>
            <button class="btn btn-outline-secondary btn-sm" id="clearBtn">
                <i class="fas fa-trash me-1"></i>Xóa tất cả file tải về
            </button>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        let currentUrl = '';
        let selectedFormat = 'best';
        let selectedQuality = 'video';
        let videoFormats = [];

        document.getElementById('extractBtn').addEventListener('click', extractVideoInfo);
        document.getElementById('downloadBtn').addEventListener('click', downloadVideo);
        document.getElementById('clearBtn').addEventListener('click', clearDownloads);
        
        // Xử lý khi nhấn Enter trong input
        document.getElementById('urlInput').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') {
                extractVideoInfo();
            }
        });

        // Xử lý chọn chất lượng
        document.querySelectorAll('.quality-btn').forEach(btn => {
            btn.addEventListener('click', function() {
                document.querySelectorAll('.quality-btn').forEach(b => b.classList.remove('active'));
                this.classList.add('active');
                selectedQuality = this.getAttribute('data-quality');
                updateFormatList();
            });
        });

        async function extractVideoInfo() {
            const url = document.getElementById('urlInput').value.trim();
            if (!url) {
                showError('Vui lòng nhập URL YouTube');
                return;
            }

            currentUrl = url;
            showLoading(true);
            hideError();
            hideVideoInfo();

            try {
                const response = await fetch('/extract', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({ url: url })
                });

                const data = await response.json();

                if (data.success) {
                    displayVideoInfo(data.video_info);
                } else {
                    showError(data.error || 'Không thể lấy thông tin video');
                }
            } catch (error) {
                showError('Lỗi kết nối đến server');
            } finally {
                showLoading(false);
            }
        }

        function displayVideoInfo(info) {
            document.getElementById('thumbnail').src = info.thumbnail;
            document.getElementById('videoTitle').textContent = info.title;
            document.getElementById('videoUploader').textContent = info.uploader;
            document.getElementById('videoDuration').textContent = info.duration_str;
            document.getElementById('videoViews').textContent = info.view_count.toLocaleString();

            videoFormats = info.formats;
            updateFormatList();

            document.getElementById('videoInfo').style.display = 'block';
        }

        function updateFormatList() {
            const formatList = document.getElementById('formatList');
            formatList.innerHTML = '';

            if (selectedQuality === 'audio') {
                // Chỉ hiển thị audio formats
                const audioFormat = {
                    format_id: 'best',
                    ext: 'mp3',
                    resolution: 'Audio',
                    filesize_mb: 'N/A',
                    note: 'Chất lượng tốt nhất',
                    acodec: 'mp3',
                    vcodec: 'none'
                };
                
                const formatItem = createFormatItem(audioFormat);
                formatList.appendChild(formatItem);
                selectedFormat = 'best';
            } else {
                // Hiển thị video formats
                videoFormats.forEach(format => {
                    if (format.vcodec !== 'none' && format.acodec !== 'none') {
                        const formatItem = createFormatItem(format);
                        formatList.appendChild(formatItem);
                    }
                });
            }

            // Chọn format đầu tiên mặc định
            if (formatList.firstChild) {
                formatList.firstChild.click();
            }
        }

        function createFormatItem(format) {
            const div = document.createElement('div');
            div.className = 'format-item';
            
            const sizeText = format.filesize_mb ? `${format.filesize_mb} MB` : 'Không xác định';
            const codecText = selectedQuality === 'audio' 
                ? `Codec: ${format.acodec}` 
                : `Video: ${format.vcodec}, Audio: ${format.acodec}`;
            
            div.innerHTML = `
                <div class="form-check">
                    <input class="form-check-input" type="radio" name="formatRadio" 
                           value="${format.format_id}" id="format${format.format_id}">
                    <label class="form-check-label" for="format${format.format_id}">
                        <strong>${format.resolution}</strong> - ${format.ext.toUpperCase()} 
                        <span class="text-muted">(${sizeText})</span><br>
                        <small class="text-muted">${format.note} • ${codecText}</small>
                    </label>
                </div>
            `;

            div.addEventListener('click', function() {
                document.querySelectorAll('.format-item').forEach(item => {
                    item.classList.remove('selected');
                });
                this.classList.add('selected');
                const radio = this.querySelector('input[type="radio"]');
                radio.checked = true;
                selectedFormat = radio.value;
            });

            return div;
        }

        async function downloadVideo() {
            if (!currentUrl) {
                showError('Vui lòng nhập URL trước');
                return;
            }

            showLoading(true);
            hideDownloadSuccess();

            const formData = new FormData();
            formData.append('url', currentUrl);
            formData.append('format_id', selectedFormat);
            formData.append('quality', selectedQuality);

            try {
                const response = await fetch('/download', {
                    method: 'POST',
                    body: formData
                });

                const data = await response.json();

                if (data.success) {
                    showDownloadSuccess(data.filename, data.download_url);
                } else {
                    showError(data.error || 'Không thể tải video');
                }
            } catch (error) {
                showError('Lỗi kết nối đến server');
            } finally {
                showLoading(false);
            }
        }

        async function clearDownloads() {
            if (!confirm('Bạn có chắc chắn muốn xóa tất cả file đã tải về?')) {
                return;
            }

            try {
                const response = await fetch('/clear_downloads', {
                    method: 'POST'
                });

                const data = await response.json();

                if (data.success) {
                    alert(data.message);
                } else {
                    alert('Lỗi: ' + data.error);
                }
            } catch (error) {
                alert('Lỗi kết nối đến server');
            }
        }

        function showLoading(show) {
            document.getElementById('loading').style.display = show ? 'block' : 'none';
        }

        function showError(message) {
            document.getElementById('errorText').textContent = message;
            document.getElementById('errorAlert').style.display = 'block';
        }

        function hideError() {
            document.getElementById('errorAlert').style.display = 'none';
        }

        function hideVideoInfo() {
            document.getElementById('videoInfo').style.display = 'none';
        }

        function showDownloadSuccess(filename, downloadUrl) {
            document.getElementById('successText').textContent = `Đã tải thành công: ${filename}`;
            document.getElementById('downloadLink').href = downloadUrl;
            document.getElementById('downloadSuccess').style.display = 'block';
            
            // Tự động tải file sau 1 giây
            setTimeout(() => {
                window.location.href = downloadUrl;
            }, 1000);
        }

        function hideDownloadSuccess() {
            document.getElementById('downloadSuccess').style.display = 'none';
        }
    </script>
</body>
</html>''')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)