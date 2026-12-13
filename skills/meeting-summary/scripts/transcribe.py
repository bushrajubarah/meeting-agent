#!/usr/bin/env python3
"""Transcribe a meeting recording (video or audio) with Gemini.

Usage: python3 scripts/transcribe.py <recording>

Reads GEMINI_API_KEY (and optional GEMINI_MODEL) from the .env file in the
user's Meeting Agent folder (see workspace.py). Uploads the file through the Gemini Files API (video is accepted
directly, no MP3 conversion), saves the transcript to
02_outputs/_processing/<date> <name>/transcript.txt and prints MEETING_DIR=...
Standard library only.
"""
import datetime
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request

import workspace

ROOT = workspace.prepare()
API = "https://generativelanguage.googleapis.com"

PROMPT = """فرّغ التسجيل كاملًا حرفيًا من البداية إلى النهاية.

مهم جدًا:
- لا تلخص المحتوى.
- لا تختصر أي نقاش.
- لا تستخرج القرارات أو المهام.
- لا تعيد صياغة الكلام.
- اكتب جميع الحوارات والمناقشات الموجودة في التسجيل.
- حافظ على ترتيب الحديث كما حدث زمنيًا.
- إذا أمكن تمييز المتحدثين، ميّز بينهم.
- إذا كانت كلمة غير واضحة، اكتب [غير واضح] بدل تخمينها.

المطلوب في هذه المرحلة هو التفريغ النصي الكامل فقط (Full Transcript)، وليس ملخصًا للاجتماع.

إذا كان التسجيل فيديو، أضف بعد نهاية التفريغ قسمًا قصيرًا بعنوان "معلومات ظاهرة على الشاشة"، واكتب فيه فقط ما يساعد على معرفة العميل والمشروع كما هو مكتوب: الشعارات وأسماء الجهات داخل العروض، عناوين العروض، أسماء الملفات المعروضة، وعنوان الاجتماع. لا تخمّن، ولا تنقل أي كلمات مرور أو مفاتيح أو إيميلات أو أرقام جوال أو محادثات خاصة. إذا لم يظهر شيء من ذلك، لا تضف القسم."""

EXTRA_TYPES = {
    ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav",
    ".aac": "audio/aac", ".ogg": "audio/ogg", ".flac": "audio/flac",
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
}


def fail(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def call(req, timeout=600):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.headers, r.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if e.code in (400, 401, 403) and "API key" in body:
            fail("مفتاح Gemini غير صحيح. افتح ملف .env وتأكد من GEMINI_API_KEY.")
        fail("Gemini HTTP %s: %s" % (e.code, body[:800]))
    except OSError as e:
        fail("NET=blocked ما قدرت أتصل بـ Gemini: %s" % e)


def main():
    if len(sys.argv) < 2:
        fail("usage: transcribe.py <recording>")
    src = os.path.abspath(os.path.expanduser(sys.argv[1]))
    if not os.path.isfile(src):
        fail("الملف غير موجود: " + src)

    env = workspace.load_env(ROOT)
    key = env.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY", "")
    if not key:
        fail("ما في مفتاح Gemini. افتح ملف .env في مجلد Meeting Agent وحط المفتاح بعد GEMINI_API_KEY=")
    model = env.get("GEMINI_MODEL") or "gemini-3.6-flash"
    model = model.replace("models/", "")

    ext = os.path.splitext(src)[1].lower()
    mime = EXTRA_TYPES.get(ext) or mimetypes.guess_type(src)[0]
    if not mime or not mime.split("/")[0] in ("audio", "video"):
        fail("نوع الملف غير مدعوم: " + ext)
    size = os.path.getsize(src)
    name = os.path.basename(src)
    print("رفع %s (%.1f MB) ..." % (name, size / 1e6), flush=True)

    # 1) start resumable upload
    req = urllib.request.Request(
        API + "/upload/v1beta/files",
        data=json.dumps({"file": {"display_name": name}}).encode(),
        method="POST",
        headers={
            "x-goog-api-key": key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(size),
            "X-Goog-Upload-Header-Content-Type": mime,
            "Content-Type": "application/json",
        },
    )
    headers, _ = call(req)
    upload_url = headers.get("x-goog-upload-url")
    if not upload_url:
        fail("Gemini لم يرجع رابط الرفع")

    # 2) upload bytes (streamed from disk)
    with open(src, "rb") as f:
        req = urllib.request.Request(
            upload_url, data=f, method="POST",
            headers={
                "Content-Length": str(size),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
        )
        _, body = call(req, timeout=3600)
    info = json.loads(body)["file"]
    file_name, file_uri = info["name"], info["uri"]

    # 3) wait until processed
    state = info.get("state", "PROCESSING")
    while state == "PROCESSING":
        print("Gemini يجهز الملف ...", flush=True)
        time.sleep(5)
        _, body = call(urllib.request.Request(
            API + "/v1beta/" + file_name, headers={"x-goog-api-key": key}))
        state = json.loads(body).get("state")
    if state != "ACTIVE":
        fail("Gemini ما قدر يعالج الملف (state=%s)" % state)

    # 4) transcribe
    print("التلخيص جاري بموديل %s ..." % model, flush=True)
    payload = {
        "contents": [{"parts": [
            {"text": PROMPT},
            {"file_data": {"mime_type": mime, "file_uri": file_uri}},
        ]}],
        "generationConfig": {"maxOutputTokens": 65536, "temperature": 0},
    }
    req = urllib.request.Request(
        API + "/v1beta/models/%s:generateContent" % model,
        data=json.dumps(payload).encode(), method="POST",
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    text = ""
    for attempt in range(3):
        try:
            _, body = call(req, timeout=1800)
            data = json.loads(body)
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts).strip()
            finish = data["candidates"][0].get("finishReason")
            if text:
                break
        except (KeyError, IndexError, json.JSONDecodeError):
            pass
        time.sleep(5)

    # 5) delete uploaded file from Gemini
    try:
        call(urllib.request.Request(
            API + "/v1beta/" + file_name, method="DELETE",
            headers={"x-goog-api-key": key}), timeout=60)
    except SystemExit:
        pass

    if not text:
        fail("Gemini رجّع نص فاضي")
    if finish == "MAX_TOKENS":
        print("تنبيه: النص وصل الحد الأقصى وممكن يكون ناقص في آخره.", flush=True)

    stamp = datetime.date.fromtimestamp(os.path.getmtime(src)).isoformat()
    stem = os.path.splitext(name)[0].replace("/", "-")
    folder = stem if stem.startswith(stamp) else "%s %s" % (stamp, stem)
    out_dir = os.path.join(ROOT, "02_outputs", "_processing", folder)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "transcript.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(out_dir, "source.json"), "w", encoding="utf-8") as f:
        json.dump({"recording": src, "date": stamp, "model": model}, f, ensure_ascii=False)

    print("تم تجهيز النص: %d حرف" % len(text))
    print("MEETING_DIR=" + out_dir)


if __name__ == "__main__":
    main()
