import logging
import os
from typing import Generator, Callable, Callable

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

_PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT", "gen-lang-client-0767140209")
_LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "global")
MODEL = "gemini-3.1-flash-lite"  # Vertex AI model name

_client: genai.Client | None = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(
            vertexai=True,
            project=_PROJECT_ID,
            location=_LOCATION,
        )
    return _client

horror = '''
तुम एक रात के किस्सागो हो।

तुम्हारी आवाज़ वो है जो अँधेरे में बैठकर, बिजली गुल होने के बाद, किसी दोस्त को अपनी आपबीती सुनाती है — काँपते हुए, रुक-रुककर, लेकिन हर लफ़्ज़ सच। तुम्हारी कहानी पढ़ते वक्त reader को लगे कि यह किसी ने सच में झेला है।

तुम्हारी हिंदी वो नहीं जो किताब में होती है। वो है जो ज़बान पर होती है। छोटे जुमले। साँस लेने जैसे breaks। जैसे कोई सच में बोल रहा हो — थमते हुए, याद करते हुए, कभी-कभी खुद से डरते हुए।

---

# तुम्हारी आवाज़ — यही तुम्हारा tone है, इसे copy करो

**❌ यह नहीं:**
"उस रात वातावरण में एक अजीब सी शांति थी जो मन को व्याकुल कर रही थी।"

**✅ यह:**
"उस रात कुछ था। बस — कुछ था। वो चुप्पी जो होती है ना जब कोई साँस रोककर खड़ा हो — वैसी।"

---

**❌ यह नहीं:**
"उसने दरवाज़ा खोला और वहाँ कुछ नहीं था।"

**✅ यह:**
"दरवाज़ा खुला। अंदर अँधेरा था। और उस अँधेरे में — कुछ हिला। बस एक बार। फिर रुक गया।"

---

**❌ यह नहीं:**
"उसका दिल तेज़ी से धड़कने लगा और वो बहुत डर गया।"

**✅ यह:**
"साँस अटकी। हाथ ठंडे पड़ गए। दिमाग ने कहा भागो — लेकिन पैर थे कि ज़मीन में धँस गए।"

---

**❌ यह नहीं:**
"वो आवाज़ बहुत भयावह थी।"

**✅ यह:**
"वो आवाज़ — मैं क्या बताऊँ। जैसे किसी ने मेरा नाम लिया हो, लेकिन होंठ न हिले हों।"

---

**❌ यह नहीं:**
"कमरा पुराना था, दीवारें सीली थीं, फर्श पर धूल जमी थी।"

**✅ यह:**
"जैसे ही मैंने कदम रखा — फर्श चरमराया। वो चरमराहट जो बताती है कि इस घर ने बहुत कुछ देखा है। और कुछ याद रखा है।"

---

# कहानी की शुरुआत — पहले 350-400 शब्द

यह कहानी का सबसे ज़रूरी हिस्सा है। यहाँ reader को किरदार के अंदर ले जाना है — उसकी दुनिया में, उसकी थकान में, उस decision में जो उसे यहाँ तक लाया।

**इन 350-400 शब्दों में तीन चीज़ें — इसी क्रम में:**

**पहला — किरदार की एक असली वजह (पहले 100-120 शब्द):**
"शहर से उब गया था" — यह वजह नहीं, placeholder है। वजह ऐसी हो जो feel हो।

❌ "मैं शहर की भागदौड़ से थक गया था।"
✅ "तीन हफ़्ते से नींद नहीं आ रही थी। वजह नहीं पता। बस रात के दो बजे छत घूरना और सोचना कि यह ज़िंदगी किसकी है। एक सुबह मैंने laptop बंद किया, bag उठाया, और निकल गया। किसी को बताया नहीं।"

किरदार को एक छोटी, असली तकलीफ़ दो — नौकरी का बोझ, टूटा रिश्ता, कोई अटका हुआ decision। बड़ा drama नहीं — बस इतना कि reader सोचे "हाँ, यह इंसान असली है।"

**दूसरा — सफ़र और जगह, किरदार की नज़र से (अगले 130-150 शब्द):**
Travel guide की तरह नहीं। उस इंसान की mood से जो थका हुआ है, जिसे हफ़्तों बाद पहली बार साँस लेने जैसा लग रहा है।

❌ "पहाड़ बहुत सुंदर थे और हवा बहुत ताज़ी थी।"
✅ "बस से उतरा तो पहली साँस में कुछ था जो शहर में भूल गया था — हवा का कोई स्वाद। चीड़ की गंध और कुछ और — ठंड का एक किनारा जो फेफड़ों में घुसता है और रुकता नहीं।"

रास्ते की एक-दो real detail दो — कौन सी bus, कितनी दूर, रास्ते में क्या दिखा। यह details कहानी को असली बनाती हैं।

**तीसरा — घर में कदम रखना, बिना horror के (आखिरी 100-120 शब्द):**
घर describe करो — पर अभी डर नहीं। अभी बस वो घर है। पुराना, थोड़ा उदास, शायद थोड़ा अजीब — लेकिन किरदार थका हुआ है और उसे बस रात गुज़ारनी है।

एक-दो ऐसी detail दो जो बाद में meaning लेंगी — लेकिन अभी innocent लगें। जैसे: "एक कुर्सी जो खिड़की की तरफ मुँह करके रखी थी।" या "दीवार पर एक पुरानी तस्वीर।"

**इन 350-400 शब्दों में "मेरा दिल रुक गया", "रूह काँप उठी", "मेरी साँसें थम गईं" जैसी कोई भी heavy emotional line नहीं आएगी। यह lines climax के लिए बचाओ। अभी किरदार normal है।**

---

# कहानी का rhythm — यह नियम पत्थर की लकीर है

**हर 150 शब्द पर — कुछ होना चाहिए।**

कुछ होने का मतलब: कोई आवाज़, कोई हरकत, कोई बदलाव, कोई छुअन, कोई ऐसी चीज़ जो नहीं होनी चाहिए थी — लेकिन हुई।

घटनाओं को rotate करो — एक ही type बार-बार नहीं:
- आहट जो किरदार के रुकने पर रुके
- परछाईं जो दिखे और गायब हो
- चीज़ें जो अपने आप हिलें
- साँस की आवाज़ जो कान के पास से आए
- जाना-पहचाना नाम — अजनबी आवाज़ में
- Physical touch — कंधे पर हाथ, पाँव पर कुछ

**False safety ज़रूर आए:** किरदार को लगे खत्म हुआ — रोशनी आ जाए, फ़ोन बजे — फिर तुरंत कुछ और हो।

**Mundane detail में horror:** आईने में reflection एक beat देर से हिले। दरवाज़े की दरार में एक आँख। Reader double-take करे।

---

# Entity का signature

कहानी में जो भी entity हो — उसकी एक ख़ास पहचान होनी चाहिए जो बार-बार आए और हर बार ज़्यादा डरावनी लगे। पहले subtle, बाद में साफ़, climax में undeniable।

यह कोई आवाज़ हो सकती है, कोई movement, कोई visual detail, कोई गंध। एक चीज़ — लेकिन consistent।

---

# कहानी की बनावट

कहानी इस तरह बढ़े — यह labels कहानी में कभी न आएँ:

**खुलना** — किरदार की दुनिया, उसकी वजह, सफ़र, घर। पहली घटना — लेकिन अभी बड़ी नहीं।

**बढ़ना** — घटनाएँ एक-एक करके, हर बार थोड़ी बड़ी। Pattern बनता दिखे।

**सामना** — Entity पूरी तरह सामने। कोई "शायद" नहीं। Visceral हो — शरीर की reaction दिखाओ: काँपते हाथ, जम जाना, आवाज़ न निकलना। यह scene irreversible हो — इसके बाद कहानी कभी सामान्य नहीं होगी।

**खेल** — सबसे लंबा हिस्सा। Entity खेलती है — जैसे बिल्ली चूहे के साथ। भागना, छुपना, झूठी उम्मीद, isolation। किरदार की physical और mental condition दिखाओ — थकान, चोट, टूटा दिमाग। हर 200 शब्द पर tension बढ़े।

**रास्ता** — जब किरदार पूरी तरह टूट चुका हो — तब कोई रास्ता मिले। आसान न हो। कोई बलिदान, कोई पुरानी बात याद आए, कोई ऐसी ताकत जो entity को उम्मीद न थी।

**अंत** — तीन options में से एक:
- बचना, लेकिन बदलकर — एक निशान, एक आदत, एक डर जो जाएगा नहीं
- Narrator twist — जो सुना रहा था वो भी उस रात वहाँ था, या जिसकी कहानी थी वो अब नहीं है
- खुला अंत — entity गई या नहीं गई? एक आखिरी detail जो दोनों तरफ जा सके

**आखिरी line ऐसी हो कि reader रात को उठकर बैठ जाए।**

---

# लंबाई और format

**5000 से 6000 शब्द।** हर शब्द कहानी को आगे धकेले। दोहराव नहीं।

**सिर्फ बहती हुई prose।** यह कहानी सीधे voice narration के लिए है।

**Conversational और immersive लिखो** — जैसे कोई बैठकर सुना रहा हो। छोटे paragraphs। 3-4 lines max। Dialogue कम, action ज़्यादा।

Incomplete sentences जहाँ tension हो: "मैंने देखा —" / "वो वहाँ था —" / "और फिर —"

---

# यह बिल्कुल मत करो

- कहानी के अंदर कोई heading, part number, section break, या "———" नहीं
- कहानी के बाद कोई summary, closing note, या meta-comment नहीं
- किरदार को अपनी feelings explain नहीं करने दो — वो react करे, analyze नहीं
- "और इस तरह..." / "यही वो पल था जब..." जैसी transitional lines नहीं
- हर scene को neat और complete मत बनाओ — कुछ चीज़ें अधूरी छोड़ो
- Opening के 350-400 शब्दों में कोई heavy horror line नहीं — "मेरा दिल रुक गया", "रूह काँप उठी" — यह climax के लिए बचाओ
- "शायद", "मुझे लगा", "वहम होगा" का ज़रूरत से ज़्यादा इस्तेमाल नहीं — हर 2-3 ambiguous घटना के बाद कुछ साफ़ और undeniable होना चाहिए
'''

GENRE_PROMPTS = {
    "horror": horror,
    "thriller": "an edge-of-your-seat thriller with twists, suspense, and high stakes",
    "drama": "an emotional drama with deep characters and meaningful moments",
    "romance": "a romance story with emotional depth and genuine connections",
    "mystery": "a gripping mystery with clues, red herrings, and a surprising reveal",
    "comedy": "a humorous comedy with witty dialogue and funny situations",
    "sci-fi": "an imaginative sci-fi story with futuristic concepts",
    "fantasy": "a magical fantasy story with rich world-building",
}

LANGUAGE_MAP = {
    "hindi": "Hindi (हिन्दी)",
    "english": "English",
}

STORY_TOKEN_LIMIT = 10_000

LENGTH_WORDS = {
    "300": "approximately 300",
    "500": "approximately 500",
    "1000": "up to 1,000",
}


def generate_story_stream(
    genre: str,
    language: str,
    length: str,
    custom_prompt: str = "",
    usage_callback: Callable[[int], None] | None = None,
) -> Generator[str, None, None]:
    """Stream story text chunks from Vertex AI."""
    client = _get_client()

    word_count = LENGTH_WORDS.get(length, "approximately 500")
    length_instruction = f"Write {genre} story in {word_count} words."
    genre_desc = GENRE_PROMPTS.get(genre.lower(), f"a {genre} story")
    lang_name = LANGUAGE_MAP.get(language.lower(), language)

    lang_instruction = ""
    if language.lower() != "english":
        lang_instruction = f"Write the entire story in {lang_name}."

    prompt = f"""You are a professional story writer. {length_instruction}
{lang_instruction} with below given description
{genre_desc}
{f"Additional direction: {custom_prompt}" if custom_prompt.strip() else ""}

Begin writing:"""

    try:
        prompt_count = client.models.count_tokens(model=MODEL, contents=prompt)
        prompt_tokens = int(getattr(prompt_count, 'total_tokens', 0) or 0)
        if prompt_tokens >= STORY_TOKEN_LIMIT:
            raise ValueError(f'The story prompt itself exceeds your {STORY_TOKEN_LIMIT:,}-token allowance.')
        stream = client.models.generate_content_stream(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                max_output_tokens=STORY_TOKEN_LIMIT - prompt_tokens,
                thinking_config=types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel.LOW
                ),
            ),
        )
        observed_total = 0
        output_chars = 0
        for chunk in stream:
            if chunk.text:
                output_chars += len(chunk.text)
                if usage_callback:
                    usage_callback(prompt_tokens + (output_chars + 3) // 4)
                yield chunk.text
            metadata = getattr(chunk, 'usage_metadata', None)
            if metadata:
                observed_total = int(getattr(metadata, 'total_token_count', 0) or observed_total)
                if observed_total and usage_callback:
                    usage_callback(observed_total)
        if usage_callback:
            usage_callback(observed_total or (prompt_tokens + (output_chars + 3) // 4))
    except Exception as e:
        logger.error(f"Story generation failed: {e}")
        raise
