import requests
import re
import traceback
import logging
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from docx import Document
import os
from fuzzywuzzy import fuzz
import threading
import time

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
    encoding='utf-8'
)

# 全局配置项
identity_patterns = {
    r"你(是谁|叫什么|是哪个)": "我是您的银发助手小悦啊，专门陪您聊天的",
    r"(做什么的|有什么用)": "我可以陪您回忆往事、提醒用药、聊聊家常呢",
    r"年龄多大了": "我今年3月份刚升级过系统，现在更懂您啦"
}

ollama_url = "http://127.0.0.1:11435/v1/chat/completions"
model_params = {
    "temperature": 0.9,
    "top_p": 0.95,
    "max_tokens": 150,  # 减少生成长度以加速响应
    "repeat_penalty": 1.5
}

# 创建带重试机制的 Session 对象
session = requests.Session()
retries = Retry(
    total=3,  # 最大重试次数
    backoff_factor=1,  # 重试间隔：1, 2, 4 秒
    status_forcelist=[500, 502, 503, 504]
)
session.mount('http://', HTTPAdapter(max_retries=retries))

# 语料库数据结构
corpus_data = {}
corpus_index = {}

# 加载语料包
def load_corpus():
    global corpus_data, corpus_index
    corpus_data = {}
    corpus_index = {}
    
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        doc_path = os.path.join(current_dir, "语料包.docx")
        
        if not os.path.exists(doc_path):
            logging.error(f"语料包文件不存在: {doc_path}")
            return
        
        doc = Document(doc_path)
        current_category = ""
        
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            
            # 检测分类标题
            if text.endswith("相关（20条）") or text.endswith("支持拓展对话（200条）"):
                current_category = text.split("（")[0].strip()
                corpus_data[current_category] = []
                continue
            
            # 检测问答对
            if "老人问：" in text and "AI助手答：" in text:
                parts = text.split("AI助手答：")
                if len(parts) == 2:
                    question = parts[0].replace("老人问：", "").strip()
                    answer = parts[1].strip()
                    
                    if current_category and question and answer:
                        corpus_data[current_category].append((question, answer))
                        
                        # 创建关键词索引
                        keywords = re.findall(r'[\w]+', question)[:3]  # 取前3个关键词
                        for kw in keywords:
                            if len(kw) > 1:  # 忽略单字词
                                if kw not in corpus_index:
                                    corpus_index[kw] = []
                                corpus_index[kw].append((question, answer))
        
        logging.info(f"成功加载语料包: {len(corpus_data)}个分类, 总计{sum(len(v) for v in corpus_data.values())}个问答对")
    
    except Exception as e:
        logging.error(f"加载语料包失败: {str(e)}")
        traceback.print_exc()

# 初始化时加载语料
load_corpus()

# 语料热重载线程
def corpus_reloader():
    while True:
        time.sleep(3600)  # 每小时检查一次
        logging.info("重新加载语料包...")
        load_corpus()

# 启动热重载线程
threading.Thread(target=corpus_reloader, daemon=True).start()

# 在语料库中查找匹配的回答
def find_in_corpus(user_input):
    # 1. 关键词匹配（快速匹配）
    user_keywords = re.findall(r'[\w]+', user_input)
    matched_pairs = set()
    
    for kw in user_keywords:
        if kw in corpus_index:
            for pair in corpus_index[kw]:
                matched_pairs.add(pair)
    
    # 2. 模糊匹配（更准确）
    best_match = None
    best_score = 0
    
    for category, pairs in corpus_data.items():
        for question, answer in pairs:
            # 计算相似度
            score = fuzz.partial_ratio(user_input, question)
            
            # 如果匹配度足够高，直接返回
            if score > 85:
                logging.debug(f"[语料匹配] 匹配度{score}%: Q: {question} -> A: {answer}")
                return answer
            
            # 记录最佳匹配
            if score > best_score:
                best_score = score
                best_match = answer
    
    # 3. 如果找到较好的匹配
    if best_score > 70:
        logging.debug(f"[语料匹配] 最佳匹配度{best_score}%")
        return best_match
    
    # 4. 检查关键词匹配的结果
    if matched_pairs:
        # 选择第一个匹配项
        question, answer = next(iter(matched_pairs))
        logging.debug(f"[语料匹配] 关键词匹配: Q: {question} -> A: {answer}")
        return answer
    
    return None

def main_chat(user_input, chat_session):
    try:
        logging.debug(f"[收到输入] {user_input}")

        # 先在语料库中查找匹配
        corpus_reply = find_in_corpus(user_input)
        if corpus_reply:
            chat_session["messages"] += [
                {"role": "user", "content": user_input},
                {"role": "assistant", "content": corpus_reply}
            ]
            return corpus_reply

        # 身份检测拦截
        for pattern, reply in identity_patterns.items():
            if re.search(pattern, user_input, re.IGNORECASE):
                logging.debug(f"[身份拦截] 匹配模式: {pattern}")
                chat_session["messages"] += [
                    {"role": "user", "content": user_input},
                    {"role": "assistant", "content": reply}
                ]
                return reply

        # 动态记忆强化
        chat_session["dialog_round"] = chat_session.get("dialog_round", 0) + 1
        if chat_session["dialog_round"] % 3 == 0:
            reminders = [
                "【温馨提醒】可以说说：子女近况、养生心得、老照片故事",
                "【记忆提示】聊聊：年轻时的工作、传统节日习俗、老物件故事",
                "【话题建议】谈谈：晨练趣事、菜场见闻、电视剧观后感"
            ]
            reminder_index = chat_session["dialog_round"] % 3
            if reminder_index < len(reminders):
                logging.debug(f"[记忆强化] 插入提示: {reminders[reminder_index]}")
                chat_session["messages"].insert(1, {"role": "system", "content": reminders[reminder_index]})

        # 上下文管理
        if len(chat_session["messages"]) > 15:
            keep_messages = [chat_session["messages"][0]] + chat_session["messages"][-14:]
            chat_session["messages"] = keep_messages
            logging.debug(f"[上下文截断] 保留消息数: {len(chat_session['messages'])}")

        # 生成回复
        chat_session["messages"].append({"role": "user", "content": user_input})
        logging.debug(f"[发送给Ollama的消息] {chat_session['messages'][-7:]}")

        try:
            # 调用 Ollama 服务（使用带重试的 Session）
            response = session.post(
                ollama_url,
                json={
                    "model": "deepseek-r1:8b",
                    "messages": chat_session["messages"][-7:],
                    "options": model_params
                },
                timeout=300  # 超时时间设为 300 秒（5分钟）
            )
            
            # 调试日志
            logging.debug(f"[原始HTTP响应文本] {response.text}")
            data = response.json()
            logging.debug(f"[解析后的JSON对象] {data}")
            
            # 提取回复内容
            if "choices" in data and len(data["choices"]) > 0:
                message = data["choices"][0].get("message", {})
                reply = message.get("content", "")
            else:
                reply = data.get("message", {}).get("content", "")
            
            logging.debug(f"[提取的message.content] {reply}")

            # 后处理
            reply = reply.replace("AI", "小悦").replace("模型", "助手")
            reply = re.sub(r'<think>.*?</think>\s*', '', reply, flags=re.DOTALL).strip()
            logging.debug(f"[最终处理后回复] {reply}")
            
        except Exception as e:
            logging.error(f"[Ollama调用失败] 错误类型：{type(e)}, 错误信息：{str(e)}")
            return "服务暂时不可用"

        # 更新消息历史（即使回复为空）
        chat_session["messages"].append({"role": "assistant", "content": reply})
        return reply
        
    except Exception as e:
        logging.error("[严重错误] 完整堆栈跟踪：")
        traceback.print_exc()
        logging.error(f"[错误摘要] {str(e)}")
        return "刚才有点走神了，您再说一遍好吗？"
