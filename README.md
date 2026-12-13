# Meeting Agent
**By Bushra Jubarah, Creative AI Motion Designer**

يحوّل تسجيل أي اجتماع (فيديو أو صوت) إلى تقرير Word: ملخص، قرارات، مهام، ومواعيد.

## المتطلبات
جهاز ماك أو ويندوز (دعم ويندوز تجريبي)، تطبيق Claude مع Claude Code، ومفتاح Gemini من https://aistudio.google.com/apikey

على ويندوز ثبّت Python أول من https://www.python.org/downloads وفعّل خيار Add to PATH.

## مهم
يشتغل في تطبيق Claude على الكمبيوتر، من تبويب **Code** وجلسة **Local**. ما يشتغل من الشات العادي أو Cowork، لأنها تمنع الاتصال بـ Gemini.

## التثبيت
في تطبيق Claude: **Customize ← Plugins ← Add ← Add marketplace ← Add from a repository**، واكتب `bushrajubarah/meeting-agent`، وبعدها ثبّت meeting-agent.

أو من Claude Code في الطرفية:
```
/plugin install meeting-agent --marketplace bushrajubarah/meeting-agent
```

## أول مرة
1. افتح جلسة جديدة في تبويب Code.
2. اكتب: لخص الميتنج
3. ينشئ لك مجلد `Documents/Meeting Agent` ويفتح ملف `.env`. الصق مفتاح Gemini بعد `GEMINI_API_KEY=` واحفظ.
4. يفتح لك مجلد التسجيلات. اسحب التسجيل فيه واكتب: تم

## كل اجتماع
حط التسجيل في `Documents/Meeting Agent/01_recordings` واكتب: لخص الميتنج. يوصلك ملف Word على سطح المكتب، ونسخة منه تنحفظ في `Documents/Meeting Agent/02_outputs`.

## الخصوصية
التسجيل يُرفع إلى Google Gemini عشان التلخيص، ثم يطلب السكربت حذفه. المفتاح يبقى على جهازك في ملف `.env`، فلا تشاركه.

## الرخصة
الاستخدام مجاني. يُمنع البيع أو إعادة النشر بدون إذن. التفاصيل في ملف LICENSE.

## للتواصل
Bushra Jubarah, Creative AI Motion Designer
bushra@bushrajubarah.com | 0501029093
