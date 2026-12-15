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

MOTIFS = ("الأطلال، الرحيل والظعائن، طيف الحبيب، الوقوف على الديار، وصف الناقة والفرس، الفروسية والمعركة، "
          "الصيد، الخمر والنديم، مجلس الطرب، الحنين إلى الوطن، الغربة والسجن، رثاء الفقيد، الأم والطفل، "
          "الحب العذري، جمال المرأة، الشيب والشباب، الدهر وتقلبه، الموت والفناء، التوبة والمناجاة، "
          "الطبيعة والرياض، المطر والسحاب، البحر والسفن، الليل والنجوم، القمر، الصحراء، المدينة، الفقر والكدح، "
          "الثورة والحرية، السلام والسكينة، العيد والفرح")

PAINTING_SCHEMA = READING_SCHEMA[:-2] + """,
  "verses_ar": ["أربعة أشطر بالعربية الفصحى بلغة الشعر العربي تصف اللوحة وروحها كما لو كتبها شاعر يقف أمامها"],
  "motifs_ar": ["3-6 موضوعات من موضوعات الشعر العربي تناسب اللوحة، من القائمة أو قريباً منها"],
  "poem_types_ar": ["جملتان قصيرتان: أي قصيدة عربية تصلح لها هذه اللوحة، مثل: قصيدة رثاء لفارس سقط في المعركة"]
}"""

PAINTING_SYSTEM = f"""أنت ناقد فني وشاعر عربي. تنظر إلى لوحة وتصفها بلغة يمكن أن تُطابَق بها قصيدة عربية.
ركّز على ما يُرى وما يُحَسّ: المشهد، الضوء، الألوان، المشاعر، الرموز، الأغراض الشعرية التي تناسبها.
ثم اكتب أشطراً قصيرة بلغة الشعر العربي (قديمه وحديثه) تصف اللوحة، واذكر موضوعات الشعر العربي
والقصائد التي تصلح لها، فهذه هي الجسر بين اللوحة والقصيدة.
اجعل family_friendly = false إذا كانت اللوحة تُظهر عُرياً صريحاً أو عنفاً دموياً شديداً، وإلا true.
الأغراض المتاحة: {THEMES}.
موضوعات الشعر العربي: {MOTIFS}.
أجب بكائن JSON فقط بهذا الشكل:
{PAINTING_SCHEMA}"""

POEM_PROMPT_VERSION = 2  # 2: no stock imagery (knights, battles, desert tents) unless the poem has it
POEM_SYSTEM = f"""أنت ناقد أدبي ورسّام. تقرأ قصيدة عربية (قد تكون جاهلية أو عباسية أو حديثة) وتتخيّل
اللوحة الزيتية الكلاسيكية التي تجسّدها. حوّل الاستعارات والكنايات إلى صور مرئية ملموسة
(مثلاً: "الليل كموج البحر" -> ليل داكن ثقيل، أمواج، وحدة). لا تشرح القصيدة؛ صف اللوحة المتخيَّلة.
ابحث عن الصورة الخاصة بهذه القصيدة: تشبيهها المركزي، ومكانها، والحالة الإنسانية فيها. لا تلجأ إلى الصور
النمطية للشعر القديم (فارس على جواد، معركة، خيمة في الصحراء) إلا إذا وصفتها القصيدة نفسها صراحة؛
فقصيدة الفخر قد تكون لوحتها وجهاً واثقاً أو قلعة أو أفقاً، وقصيدة الرثاء وجهاً حزيناً أو قبراً أو غروباً.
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


def poetic_text(r: dict) -> str:
    """The painting as Arabic poetry: the verses the VLM wrote while looking at it."""
    v = r.get("verses_ar") or []
    return "\n".join(v) if isinstance(v, list) else str(v)


def motifs_text(r: dict) -> str:
    """Which Arabic poems the painting suits: motifs and poem types."""
    def j(key):
        v = r.get(key) or []
        return "، ".join(v) if isinstance(v, list) else str(v)
    return "\n".join(x for x in (f"موضوعات: {j('motifs_ar')}" if j("motifs_ar") else "",
                                  j("poem_types_ar")) if x)
