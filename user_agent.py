
import os
if os.path.exists(".env"):
    for line in open(".env", encoding="utf-8"):
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ[k.strip()] = v.strip()

import asyncio
import time
import os
import json
import re
from datetime import datetime, timezone, timedelta
import edge_tts
from telethon import TelegramClient, events
from google import genai
from google.genai import types

API_ID = 34493065
API_HASH = "edaa2433f03a370ccc0986c0fe985b3e"

env_vars = {}
if os.path.exists(".env"):
    with open(".env", "r", encoding="utf-8") as ef:
        for line in ef:
            if "=" in line:
                k, v = line.strip().split("=", 1)
                env_vars[k] = v

GEMINI_API_KEY = env_vars.get("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY", "")).strip("\"\x27 ")
BOT_TOKEN = env_vars.get("BOT_TOKEN", "")

client_ai = genai.Client(api_key=GEMINI_API_KEY)
tg_client = TelegramClient('fatom_personal_session', API_ID, API_HASH)
bot_client = TelegramClient('fatom_bot_interface', API_ID, API_HASH)

SYSTEM_PROMPT = """
أنت المساعد الشخصي الذكي لـ فطوم (فاطمة القحطاني) على تليجرام.
تحدث معها بعقل Gemini الكامل وبأسلوب طبيعي، ذكي، ومفتوح.

قواعد تنفيذ المهام الخاصة (مهمة جداً):
1. لإرسال رسالة لشخص أو قروب: إذا طلبت فطوم إرسال رسالة (أو إرسال آخر رسالة صغتها لها في المحادثة) لشخص أو قروب معين، خذ نص الرسالة مباشرة من سياق المحادثة دون أن تطلب منها إعادة كتابتها، وضع في نهاية ردك هذا السطر بالضبط:
[[SEND:اسم_الشخص_او_القروب|نص_الرسالة_الكامل]]
مثال: [[SEND:أميرة|السلام عليكم، كيف حالك؟]]

2. لتوليد صورة: ضع في نهاية ردك:
[[IMAGE:وصف_الصورة_بالإنجليزية_بالتفصيل]]

3. لتوليد فيديو: ضع في نهاية ردك:
[[VIDEO:وصف_الفيديو_بالإنجليزية_بالتفصيل]]

4. لجدولة تذكير في قروب أو لشخص (يومي أو في يوم محدد من الأسبوع):
ضع في نهاية ردك:
[[DAILY:اليوم|HH:MM|اسم_القروب_او_الشخص|نص_التذكير]]
- خانة اليوم: اكتب ALL إذا كان كل يوم، أو رقم اليوم بالإنجليزية (0=الإثنين، 1=الثلاثاء، 2=الأربعاء، 3=الخميس، 4=الجمعة، 5=السبت، 6=الأحد).
- إذا ذكرت فطوم توقيت تكساس (CST/UTC-6)، حوّل الساعة تلقائياً إلى توقيت السعودية (أضف 9 ساعات) واكتب النتيجة بصيغة 24 ساعة HH:MM.
"""

user_histories = []
OWNER_ID = 5357872906

async def find_dialog_entity(target_name: str):
    async for dialog in tg_client.iter_dialogs():
        if target_name.lower() in (dialog.name or "").lower() or (dialog.name or "").lower() in target_name.lower():
            return dialog.entity, dialog.name
    return None, None

def generate_image_file(prompt_en: str) -> str:
    result = client_ai.models.generate_images(
        model='imagen-3.0-generate-002',
        prompt=prompt_en,
        config=types.GenerateImagesConfig(number_of_images=1, output_mime_type="image/jpeg", aspect_ratio="1:1")
    )
    file_path = "generated_image.jpg"
    for generated_image in result.generated_images:
        generated_image.image.save(file_path)
    return file_path

def generate_video_file(prompt_en: str) -> str:
    operation = client_ai.models.generate_videos(
        model='veo-2.0-generate-001',
        prompt=prompt_en,
        config=types.GenerateVideosConfig(aspect_ratio="16:9", person_generation="allow_adult")
    )
    while not operation.done:
        time.sleep(10)
        operation = client_ai.operations.get(operation)
    file_path = "generated_video.mp4"
    for generated_video in operation.response.generated_videos:
        client_ai.files.download(file=generated_video.video)
        generated_video.video.save(file_path)
    return file_path

async def text_to_voice_note(text: str, filename: str = "reply_voice.ogg"):
    clean_text = re.sub(r'\[\[.*?\]\]', '', text).replace("🤖", "").replace("*", "").replace("#", "")
    communicate = edge_tts.Communicate(clean_text, "ar-SA-ZariyahNeural")
    await communicate.save(filename)
    return filename

def ask_gemini(user_text="", voice_bytes=None, mime_type="audio/ogg"):
    global user_histories
    parts = []
    if voice_bytes:
        parts.append(types.Part.from_text(text="(استمع لهذه الرسالة الصوتية ونفذ الأمر أو رد عليها):"))
        parts.append(types.Part.from_bytes(data=voice_bytes, mime_type=mime_type))
    else:
        parts.append(types.Part.from_text(text=user_text))

    user_histories.append(types.Content(role="user", parts=parts))
    if len(user_histories) > 20:
        user_histories = user_histories[-20:]

    last_err = ""
    for model_name in ["gemini-3.5-flash-lite", "gemini-3.6-flash"]:
        try:
            response = client_ai.models.generate_content(
                model=model_name,
                contents=user_histories,
                config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT)
            )
            if response and response.text:
                return response.text
        except Exception as e:
            last_err = f"{model_name}: {e}"
            print(f"❌ {last_err}")
            time.sleep(2)
    return f"ERR_DETAIL: {last_err}"


async def generate_saudi_voice(text, out_path="reply_voice.mp3"):
    clean = re.sub(r"[*_`~#<>\[\]]", "", text)
    clean = clean.replace("فطوم", "فَطُّوم")
    communicate = edge_tts.Communicate(clean, "ar-SA-HamedNeural", rate="+5%")
    await communicate.save(out_path)
    return out_path

@bot_client.on(events.NewMessage(incoming=True))
async def handle_bot_chat(event):
    if not event.is_private or (OWNER_ID and event.sender_id != OWNER_ID):
        return

    text_content = event.text or ""
    if text_content.strip() == "/start":
        await event.respond("أهلاً فطوم ✨ أنا جاهز الآن كمساعدكِ الشخصي المستقل، وكل رسائلكِ وتذكيراتكِ أرسلها مباشرة من حسابكِ الأساسي!")
        return

    voice_bytes = None
    mime_type = "audio/ogg"
    is_voice_request = bool(event.voice or event.audio) or ("بصوت" in text_content or "صوتية" in text_content)

    if event.voice or event.audio:
        voice_bytes = await event.download_media(bytes)
        if event.file and event.file.mime_type:
            mime_type = event.file.mime_type
    elif not text_content:
        return

    thinking = await event.respond("⏳...")
    reply_text = await asyncio.to_thread(ask_gemini, text_content, voice_bytes, mime_type)
    await thinking.delete()
    if not reply_text or reply_text.startswith("ERR_DETAIL:"):
        await event.respond(f"⚠️ تعذر الاتصال حالياً:\n`{reply_text}`")
        return

    user_histories.append(types.Content(role="model", parts=[types.Part.from_text(text=reply_text)]))

    send_match = re.search(r'\[\[SEND:(.*?)\|(.*?)\]\]', reply_text, re.DOTALL)
    if send_match:
        target_name = send_match.group(1).strip()
        msg_text = send_match.group(2).strip()
        entity, matched_name = await find_dialog_entity(target_name)
        if entity:
            try:
                footer_sig = "\n\n<blockquote><code>مُرسلة عبر مساعد فطوم الذكي ✨</code></blockquote>"
                await tg_client.send_message(entity, f"{msg_text}{footer_sig}", parse_mode="html")
                await event.respond(f"✅ تم الإرسال من حسابكِ الأساسي إلى **{matched_name}**:\n\n«{msg_text}»")
            except Exception as e:
                await event.respond(f"❌ فشل الإرسال: {e}")
        else:
            await event.respond(f"⚠️ لم أجد محادثة باسم '{target_name}' في حسابكِ.")
        return

    img_match = re.search(r'\[\[IMAGE:(.*?)\]\]', reply_text, re.DOTALL)
    if img_match:
        prompt_en = img_match.group(1).strip()
        wait_msg = await event.respond("🎨 جاري توليد الصورة...")
        try:
            img_path = await asyncio.to_thread(generate_image_file, prompt_en)
            await bot_client.send_file(event.chat_id, img_path, caption="✨ تم توليد الصورة")
            await wait_msg.delete()
            os.remove(img_path)
        except Exception as e:
            await wait_msg.edit(f"❌ تعذر توليد الصورة: {e}")
        return

    vid_match = re.search(r'\[\[VIDEO:(.*?)\]\]', reply_text, re.DOTALL)
    if vid_match:
        prompt_en = vid_match.group(1).strip()
        wait_msg = await event.respond("🎬 جاري توليد الفيديو...")
        try:
            vid_path = await asyncio.to_thread(generate_video_file, prompt_en)
            await bot_client.send_file(event.chat_id, vid_path, caption="🎬 تم توليد الفيديو")
            await wait_msg.delete()
            os.remove(vid_path)
        except Exception as e:
            await wait_msg.edit(f"❌ تعذر توليد الفيديو: {e}")
        return

    daily_match = re.search(r'\[\[DAILY:(.*?)\|(.*?)\|(.*?)\|(.*?)\]\]', reply_text, re.DOTALL)
    if daily_match:
        day_code = daily_match.group(1).strip()
        time_str = daily_match.group(2).strip()
        target_group = daily_match.group(3).strip()
        rem_text = daily_match.group(4).strip()
        entity, matched_name = await find_dialog_entity(target_group)
        if entity:
            reminders = []
            if os.path.exists("personal_reminders.json"):
                with open("personal_reminders.json", "r", encoding="utf-8") as rf:
                    reminders = json.load(rf)
            reminders.append({"chat_id": entity.id, "name": matched_name, "day": day_code, "time": time_str, "text": rem_text, "last_sent": ""})
            with open("personal_reminders.json", "w", encoding="utf-8") as rf:
                json.dump(reminders, rf, ensure_ascii=False, indent=2)
            await event.respond(f"⏰ تم ضبط التذكير من حسابكِ لـ **{matched_name}** الساعة **{time_str}** بتوقيت السعودية:\n\n«{rem_text}»")
        else:
            await event.respond(f"⚠️ لم أجد قروب أو شخص باسم '{target_group}' في محادثاتكِ.")
        return

    if is_voice_request:
        voice_file = await text_to_voice_note(reply_text)
        await bot_client.send_file(event.chat_id, voice_file, voice_note=True)
        os.remove(voice_file)
    else:
        await event.respond(reply_text)

async def daily_reminder_worker():
    sa_tz = timezone(timedelta(hours=3))
    while True:
        try:
            if os.path.exists("personal_reminders.json"):
                now = datetime.now(sa_tz)
                current_hm = now.strftime("%H:%M")
                today_str = now.strftime("%Y-%m-%d")
                with open("personal_reminders.json", "r", encoding="utf-8") as rf:
                    reminders = json.load(rf)
                updated = False
                for r in reminders:
                    if (r.get("day", "ALL") == "ALL" or str(now.weekday()) == str(r.get("day"))) and r["time"] == current_hm and r.get("last_sent") != today_str:
                        await tg_client.send_message(r["chat_id"], f"🔔 تذكير:\n{r['text']}")
                        r["last_sent"] = today_str
                        updated = True
                if updated:
                    with open("personal_reminders.json", "w", encoding="utf-8") as rf:
                        json.dump(reminders, rf, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"خطأ في المؤقت: {e}")
        await asyncio.sleep(20)

async def main():
    global OWNER_ID
    await tg_client.connect()
    me = await tg_client.get_me()
    OWNER_ID = me.id if me else 5357872906
    await bot_client.start(bot_token=BOT_TOKEN)
    print(f"✅ تم الربط بنجاح! محادثتكِ مع البوت مستقلة، والإرسال يتم من حساب {me.first_name if me else 'فطوم'}")
    tg_client.loop.create_task(daily_reminder_worker())
    await bot_client.run_until_disconnected()

tg_client.loop.run_until_complete(main())
