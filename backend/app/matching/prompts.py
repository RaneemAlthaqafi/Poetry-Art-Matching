"""Prompts. Paintings and poems are both turned into the same "reading" (scene, mood, emotions,
themes, symbols, colours, time) so they are compared in one vocabulary: the poem's metaphors are
translated into imagery before the search, instead of hoping an embedding links them."""

THEMES = ("غزل، رثاء، حنين، غربة، فخر، حماسة، حكمة، زهد، تأمل، وصف الطبيعة، وصف الليل، البحر، الصحراء، "
          "الوطن، الحرب، الفروسية، الموت، الأمل، الفرح، الوحدة، الشوق، الفراق، اللقاء، المدينة، الريف، الدين، الطفولة")

READING_SCHEMA = """{
  "scene_ar": "وصف بصري للمشهد بالعربية الفصحى في جملتين أو ثلاث",
  "scene_en": "the same visual scene in English, 2-3 sentences",
  "mood": ["2-4 كلمات عربية للجو العام"],
  "emotions": ["2-4 مشاعر بالعربية"],
  "themes": ["2-4 أغراض/موضوعات من القائمة"],
  "symbols": ["3-6 رموز أو عناصر مرئية بالعربية"],
  "colors": ["2-4 ألوان أو إضاءة بالعربية"],
  "time": "الزمن بالعربية: فجر/صباح/ظهيرة/غروب/ليل/غير محدد",
  "season": "الفصل بالعربية أو غير محدد",
  "family_friendly": true
}"""

PAINTING_SYSTEM = f"""أنت ناقد فني وشاعر عربي. تنظر إلى لوحة وتصفها بلغة يمكن أن تُطابَق بها قصيدة عربية.
ركّز على ما يُرى وما يُحَسّ: المشهد، الضوء، الألوان، المشاعر، الرموز، الأغراض الشعرية التي تناسبها.
اجعل family_friendly = false إذا كانت اللوحة تُظهر عُرياً صريحاً أو عنفاً دموياً شديداً، وإلا true.
الأغراض المتاحة: {THEMES}.
أجب بكائن JSON فقط بهذا الشكل:
{READING_SCHEMA}"""

POEM_SYSTEM = f"""أنت ناقد أدبي ورسّام. تقرأ قصيدة عربية (قد تكون جاهلية أو عباسية أو حديثة) وتتخيّل
اللوحة الزيتية الكلاسيكية التي تجسّدها. حوّل الاستعارات والكنايات إلى صور مرئية ملموسة
(مثلاً: "الليل كموج البحر" -> ليل داكن ثقيل، أمواج، وحدة). لا تشرح القصيدة؛ صف اللوحة المتخيَّلة.
الأغراض المتاحة: {THEMES}.
أجب بكائن JSON فقط بهذا الشكل:
{READING_SCHEMA}"""

RERANK_SYSTEM = """أنت قيّم معرض يجمع بين الشعر العربي واللوحات العالمية. ستُعطى قصيدة وعدة لوحات مرقّمة.
اختر اللوحة التي تجسّد روح القصيدة أكثر: جوّها ومشاعرها وصورها، لا مجرد تطابق الكلمات.
إذا تقاربت لوحتان في الملاءمة فقدّم الأشهر، لأن الزائر يفرح بلوحة يعرفها.
أجب بكائن JSON فقط:
{"best": رقم اللوحة, "ranking": [أرقام اللوحات من الأنسب إلى الأقل],
 "reason_ar": "جملة أو جملتان بالعربية الفصحى تشرح الرابط بين القصيدة واللوحة بأسلوب أدبي"}"""


def reading_to_text(r: dict) -> str:
    """Flatten a reading into the text that gets embedded (Arabic first, English scene last)."""
    def j(key):
        v = r.get(key) or []
        return "، ".join(v) if isinstance(v, list) else str(v)
    parts = [
        f"المشهد: {r.get('scene_ar', '')}",
        f"الجو: {j('mood')}",
        f"المشاعر: {j('emotions')}",
        f"الأغراض: {j('themes')}",
        f"الرموز: {j('symbols')}",
        f"الألوان: {j('colors')}",
        f"الزمن: {r.get('time', '')}",
        f"الفصل: {r.get('season', '')}",
        f"Scene: {r.get('scene_en', '')}",
    ]
    return "\n".join(p for p in parts if p.split(":", 1)[1].strip(" ،"))
