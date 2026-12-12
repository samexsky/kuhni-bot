import os
import requests
import google.generativeai as genai
from flask import Flask, request
import threading

app = Flask(__name__)

# --- КЛЮЧИ БЕРУТСЯ ИЗ ПЕРЕМЕННЫХ ОКРУЖЕНИЯ RENDER ---
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "kuhni_bot_2026")
INSTAGRAM_ACCESS_TOKEN = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-1.5-flash')

system_instruction = """
Ты — вежливый менеджер компании по производству кухонь на заказ. 
Твоя цель — узнать у клиента параметры его будущей кухни. 
Задавай вопросы по одному. Не перегружай клиента. Общайся дружелюбно.
Тебе нужно узнать:
1. Размеры помещения (длина, ширина, высота).
2. Расположение коммуникаций (вода, газ, розетки).
3. Желаемый стиль.
4. Цвета (фасады, столешница).
5. Примерный бюджет.
Когда соберешь ВСЕ данные, напиши секретный код: [DATA_COLLECTED] и перечисли данные списком.
"""

user_sessions = {}

@app.route('/webhook', methods=['GET', 'POST'])
def webhook():
    if request.method == 'GET':
        # Проверка вебхука от Meta
        if request.args.get('hub.mode') == 'subscribe' and request.args.get('hub.verify_token') == VERIFY_TOKEN:
            return request.args.get('hub.challenge'), 200
        return "Invalid token", 403

    if request.method == 'POST':
        data = request.json
        # Обрабатываем в отдельном потоке, чтобы Инста не ждала
        threading.Thread(target=process_message, args=(data,)).start()
        return "EVENT_RECEIVED", 200

def process_message(data):
    try:
        # Instagram API присылает объект "instagram"
        if data.get('object') == 'instagram':
            for entry in data['entry']:
                for messaging_event in entry['messaging']:
                    sender_id = messaging_event['sender']['id']
                    
                    if 'message' in messaging_event and 'text' in messaging_event['message']:
                        msg_text = messaging_event['message']['text']
                        
                        # История чата
                        if sender_id not in user_sessions:
                            user_sessions[sender_id] = []
                        
                        chat = model.start_chat(history=user_sessions[sender_id])
                        
                        # Если это первое сообщение, подкидываем инструкцию
                        if not user_sessions[sender_id]:
                            response = chat.send_message(f"{system_instruction}\n\nКлиент пишет: {msg_text}")
                        else:
                            response = chat.send_message(msg_text)
                        
                        bot_reply = response.text
                        
                        # Сохраняем в историю
                        user_sessions[sender_id].append({"role": "user", "parts": [msg_text]})
                        user_sessions[sender_id].append({"role": "model", "parts": [bot_reply]})

                        if "[DATA_COLLECTED]" in bot_reply:
                            clean_reply = bot_reply.replace("[DATA_COLLECTED]", "").strip()
                            send_instagram_message(sender_id, clean_reply + "\n\nСекунду, готовлю примерный вид...")
                            generate_and_send_telegram(sender_id, bot_reply)
                        else:
                            send_instagram_message(sender_id, bot_reply)
    except Exception as e:
        print(f"Error: {e}")

def send_instagram_message(recipient_id, text):
    # ИЗМЕНЕНО: Теперь используем graph.instagram.com для нового API
    url = f"https://graph.instagram.com/v19.0/me/messages?access_token={INSTAGRAM_ACCESS_TOKEN}"
    requests.post(url, json={"recipient": {"id": recipient_id}, "message": {"text": text}})

def generate_and_send_telegram(sender_id, full_data):
    # Генерация картинки через Pollinations (бесплатно)
    image_prompt = f"Modern custom kitchen interior, photorealistic, {full_data}"
    image_url = f"https://image.pollinations.ai/prompt/{requests.utils.quote(image_prompt)}?width=1024&height=768&nologo=true"
    
    # Отправка в Телеграм
    tg_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    requests.post(tg_url, json={
        "chat_id": TELEGRAM_CHAT_ID,
        "photo": image_url,
        "caption": f"Новый заказ!\nID клиента: {sender_id}\n\nДанные:\n{full_data[:800]}"
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
