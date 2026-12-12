import os
import requests
from flask import Flask, request
import threading
import time

app = Flask(__name__)

# --- КЛЮЧИ ---
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "kuhni_bot_2026")
INSTAGRAM_ACCESS_TOKEN = os.environ.get("INSTAGRAM_ACCESS_TOKEN", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

IG_USER_ID = "17841441640722122" 

system_instruction = """
Ты — вежливый менеджер компании по производству кухонь на заказ. 
Твоя цель — узнать у клиента параметры его будущей кухни. 
Задавай вопросы по одному. Не перегружай клиента.
Тебе нужно узнать: 1. Размеры. 2. Коммуникации. 3. Стиль. 4. Цвета. 5. Бюджет.
Когда соберешь ВСЕ данные, напиши секретный код: [DATA_COLLECTED] и перечисли данные.
"""

user_sessions = {}
last_message_id = None

def call_openrouter(prompt_text):
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "google/gemini-2.0-flash-lite-preview-02-05:free",
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": prompt_text}
        ],
        "temperature": 0.7
    }
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=20)
        if response.status_code == 200:
            data = response.json()
            return data['choices'][0]['message']['content']
        else:
            print(f"--> OPENROUTER ERROR: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"--> OPENROUTER EXCEPTION: {e}")
        return None

def process_message(sender_id, msg_text):
    print(f"--> PROCESSING MSG: {msg_text} from {sender_id}")
    if not msg_text or not sender_id: return

    if sender_id not in user_sessions:
        user_sessions[sender_id] = []

    history = ""
    for msg in user_sessions[sender_id]:
        role = "Клиент" if msg['role'] == "user" else "Менеджер"
        history += f"{role}: {msg['parts'][0]}\n"
    
    full_prompt = f"История диалога:\n{history}\nКлиент: {msg_text}\nМенеджер:"

    bot_reply = call_openrouter(full_prompt)
    print(f"--> OPENROUTER REPLIED: {bot_reply}")

    if not bot_reply:
        bot_reply = "Извините, у меня проблем со связью. Повторите пожалуйста."

    user_sessions[sender_id].append({"role": "user", "parts": [msg_text]})
    user_sessions[sender_id].append({"role": "model", "parts": [bot_reply]})

    if "[DATA_COLLECTED]" in bot_reply:
        clean_reply = bot_reply.replace("[DATA_COLLECTED]", "").strip()
        send_instagram_message(sender_id, clean_reply + "\n\nСекунду, готовлю примерный вид...")
        generate_and_send_telegram(sender_id, bot_reply)
    else:
        send_instagram_message(sender_id, bot_reply)

def send_instagram_message(recipient_id, text):
    print(f"--> TRYING TO SEND TO {recipient_id}")
    url = f"https://graph.instagram.com/v19.0/me/messages?access_token={INSTAGRAM_ACCESS_TOKEN}"
    try:
        response = requests.post(url, json={"recipient": {"id": recipient_id}, "message": {"text": text}}, timeout=10)
        print(f"--> INSTAGRAM RESPONSE: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"--> SEND ERROR: {e}")

@app.route('/webhook', methods=['GET', 'POST'])
def webhook():
    if request.method == 'GET':
        if request.args.get('hub.mode') == 'subscribe' and request.args.get('hub.verify_token') == VERIFY_TOKEN:
            return request.args.get('hub.challenge'), 200
        return "Invalid token", 403

    if request.method == 'POST':
        data = request.json
        print(f"WEBHOOK RECEIVED: {data}")
        threading.Thread(target=process_webhook_data, args=(data,)).start()
        return "EVENT_RECEIVED", 200

def process_webhook_data(data):
    try:
        if data.get('object') == 'instagram':
            for entry in data['entry']:
                for messaging_event in entry['messaging']:
                    sender_id = messaging_event['sender']['id']
                    if 'message' in messaging_event and 'text' in messaging_event['message']:
                        process_message(sender_id, messaging_event['message']['text'])
    except Exception as e:
        print(f"Webhook error: {e}")

def check_messages():
    global last_message_id
    while True:
        try:
            url = f"https://graph.instagram.com/v19.0/me/conversations?access_token={INSTAGRAM_ACCESS_TOKEN}&fields=messages{{id,message,from}}&limit=1"
            response = requests.get(url, timeout=10).json()
            if 'data' in response and response['data']:
                for conv in response['data']:
                    if 'messages' in conv and 'data' in conv['messages']:
                        for msg in conv['messages']['data']:
                            msg_id = msg['id']
                            if msg_id != last_message_id and msg.get('from', {}).get('id') != IG_USER_ID:
                                last_message_id = msg_id
                                print(f"POLLING FOUND: {msg}")
                                process_message(msg.get('from', {}).get('id'), msg.get('message'))
        except Exception:
            pass
        time.sleep(10)

def generate_and_send_telegram(sender_id, full_data):
    print(f"--> GENERATING IMAGE AND SENDING TG")
    image_prompt = f"Modern custom kitchen interior, photorealistic, {full_data}"
    image_url = f"https://image.pollinations.ai/prompt/{requests.utils.quote(image_prompt)}?width=1024&height=768&nologo=true"
    tg_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    try:
        tg_resp = requests.post(tg_url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "photo": image_url,
            "caption": f"Новый заказ!\nID клиента: {sender_id}\n\nДанные:\n{full_data[:800]}"
        }, timeout=15)
        print(f"--> TG RESPONSE: {tg_resp.status_code}")
    except Exception as e:
        print(f"--> TG ERROR: {e}")

threading.Thread(target=check_messages, daemon=True).start()

@app.route('/')
def home():
    return "Bot is running (OpenRouter mode)"

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
