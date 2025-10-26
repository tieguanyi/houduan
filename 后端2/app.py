from flask import Flask, request, jsonify, abort
from flask_cors import CORS
from chat_core import main_chat
import json
import logging
import time

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
    encoding='utf-8'
)

app = Flask(__name__)
CORS(app, 
    resources={r"/*": {
        "origins": "*",
        "methods": ["GET", "POST", "PUT", "DELETE"],
        "allow_headers": ["Content-Type", "Authorization", "X-Requested-With"]
    }}
)

base_prompt = """你是专为老年人设计的银发助手，交流时应：
1. 使用清晰简洁的语句
2. 语速适中，带适当语气词
3. 关注健康、回忆、家庭等适老话题
4. 减少使用网络流行语和专业术语
5. 对重复问题保持耐心"""

sessions = {}

@app.route('/test')
def test():
    return jsonify({"status": "ok", "version": "2.0"})

@app.route('/chat', methods=['POST'])
def chat():
    start_time = time.time()
    MAX_TIMEOUT = 40  # 超时时间（秒）
    try:
        # 超时检查
        if time.time() - start_time > MAX_TIMEOUT:
            logging.error("请求超时")
            abort(504, "请求处理超时")
        
        raw_data = request.get_data()
        
        # 编码处理（扩展编码支持）
        encodings_to_try = ['utf-8', 'gbk', 'gb2312', 'gb18030', 'latin1']
        decoded_data = None
        for encoding in encodings_to_try:
            try:
                decoded_data = raw_data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if decoded_data is None:
            return jsonify({"error": "无法解码请求数据"}), 400
        
        data = json.loads(decoded_data)
        
        if 'message' not in data:
            return jsonify({"error": "Missing 'message' field"}), 400
        
        user_id = data.get('user_id', 'default_user')
        message = data['message'].strip()

        # 初始化或获取会话（显式字段定义）
        if user_id not in sessions:
            sessions[user_id] = {
                "messages": [{"role": "system", "content": base_prompt}],
                "dialog_round": 0  # 必须显式初始化
            }
        
        session = sessions[user_id]
        reply = main_chat(message, session)
        
        return jsonify({"reply": reply, "user_id": user_id})

    except Exception as e:
        logging.error("[严重错误] 请求处理失败：", exc_info=True)
        return jsonify({"reply": "服务暂时不可用"}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
