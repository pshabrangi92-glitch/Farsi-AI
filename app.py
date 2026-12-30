
from flask import Flask, request, jsonify, send_from_directory
from google import genai
from google.genai import types
import os
import json
import re

app = Flask(__name__)

# اتصال به Gemini
API_KEY = os.environ.get("GEMINI_API_KEY")

if not API_KEY:
    raise RuntimeError("کلید GEMINI_API_KEY پیدا نشد!")

client = genai.Client(
    api_key=API_KEY,
    http_options=types.HttpOptions(
        timeout=120000,
        retry_options=types.HttpRetryOptions(
            attempts=5,
            initial_delay=1.0,
            max_delay=10.0,
            http_status_codes=[408, 429, 500, 502, 503, 504, 529]
        )
    )
)

MODEL = "gemini-3.5-flash-lite"

SYSTEM_PROMPT = """
تو معلم حرفه‌ای زبان و ادبیات فارسی هستی.
همیشه فارسی، دقیق، مهربان و آموزشی پاسخ بده.
مطالب را متناسب با پایه دانش‌آموز توضیح بده.
فقط در زمینه آموزش زبان و ادبیات فارسی فعالیت کن.
"""


# استخراج و اصلاح JSON
def extract_json(text):
    if not text:
        raise ValueError("پاسخ خالی از هوش مصنوعی دریافت شد.")

    text = text.strip()

    # حذف علامت‌های کد
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    # پیدا کردن محدوده JSON
    start = text.find("{")
    end = text.rfind("}")

    if start != -1 and end != -1:
        text = text[start:end + 1]

    # تلاش اول
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # حذف ویرگول‌های اضافی
    cleaned = re.sub(r",\s*([}\]])", r"\1", text)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # تلاش دوم: درخواست اصلاح JSON از Gemini
    repair_prompt = f"""
متن زیر یک JSON خراب است.

وظیفه تو:
- آن را به JSON معتبر تبدیل کن.
- اطلاعات و محتوای اصلی را حفظ کن.
- هیچ سؤال یا پاسخی را حذف نکن.
- فقط ساختار JSON را اصلاح کن.
- تمام کلیدها و متن‌ها باید با دابل کوتیشن باشند.
- هیچ توضیحی بیرون از JSON ننویس.

متن:
{text}
"""

    repair_response = client.models.generate_content(
        model=MODEL,
        contents=repair_prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            max_output_tokens=6000
        )
    )

    repaired = repair_response.text or ""
    repaired = repaired.strip()

    repaired = re.sub(r"^```(?:json)?\s*", "", repaired)
    repaired = re.sub(r"\s*```$", "", repaired)

    return json.loads(repaired)


@app.route("/")
def home():
    return send_from_directory(".", "index.html")


# گفت‌وگو با معلم
@app.route("/ask", methods=["POST"])
def ask():
    try:
        data = request.get_json(silent=True) or {}
        question = str(data.get("question", "")).strip()

        if not question:
            return jsonify({
                "error": "لطفاً سؤال خود را بنویس."
            }), 400

        response = client.models.generate_content(
            model=MODEL,
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                max_output_tokens=2000
            )
        )

        if not response.text:
            raise ValueError("پاسخ متنی دریافت نشد.")

        return jsonify({
            "answer": response.text
        })

    except Exception as error:
        print("ASK ERROR:", repr(error))

        return jsonify({
            "error": "ارتباط با معلم هوشمند برقرار نشد."
        }), 502


# ساخت آزمون
@app.route("/create_exam", methods=["POST"])
def create_exam():
    try:
        data = request.get_json(silent=True) or {}

        topic = str(data.get("topic", "")).strip()
        grade = str(data.get("grade", "هفتم"))
        exam_type = data.get("type", "mixed")
        count = int(data.get("count", 5))

        if not topic:
            return jsonify({
                "error": "موضوع آزمون را بنویسید."
            }), 400

        if exam_type not in ["mcq", "written", "mixed"]:
            return jsonify({
                "error": "نوع آزمون معتبر نیست."
            }), 400

        if count not in [5, 10, 15]:
            return jsonify({
                "error": "تعداد سؤال معتبر نیست."
            }), 400

        type_instruction = {
            "mcq": "تمام سؤال‌ها چهارگزینه‌ای باشند.",
            "written": "تمام سؤال‌ها تشریحی باشند.",
            "mixed": "سؤال‌ها ترکیبی از چهارگزینه‌ای و تشریحی باشند."
        }

        prompt = f"""
برای دانش‌آموز پایه {grade} از موضوع «{topic}»
یک آزمون فارسی با دقیقاً {count} سؤال طراحی کن.

نوع آزمون:
{type_instruction[exam_type]}

قوانین:
- سؤال‌ها دقیق و مناسب پایه دانش‌آموز باشند.
- سؤال تکراری نساز.
- سؤال‌ها از موضوع خواسته‌شده باشند.
- برای هر سؤال چهارگزینه‌ای دقیقاً ۴ گزینه بنویس.
- پاسخ صحیح را مشخص کن.
- خروجی فقط JSON معتبر باشد.
- از دابل کوتیشن برای کلیدها و متن‌ها استفاده کن.
- بعد از آخرین مورد ویرگول اضافه نگذار.
- هیچ توضیحی بیرون از JSON ننویس.

ساختار خروجی:

{{
 "questions": [
  {{
   "type": "mcq",
   "question": "متن سؤال",
   "options": [
    "گزینه اول",
    "گزینه دوم",
    "گزینه سوم",
    "گزینه چهارم"
   ],
   "correct_index": 0,
   "answer": "پاسخ صحیح",
   "explanation": "توضیح پاسخ"
  }},
  {{
   "type": "written",
   "question": "متن سؤال تشریحی",
   "answer": "پاسخ نمونه و کامل",
   "explanation": "معیارهای پاسخ درست"
  }}
 ]
}}

شماره correct_index از صفر شروع می‌شود.
"""

        response = client.models.generate_content(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                max_output_tokens=6000
            )
        )

        result = extract_json(response.text)

        questions = result.get("questions", [])

        if not isinstance(questions, list):
            raise ValueError("ساختار سؤال‌ها معتبر نیست.")

        if len(questions) != count:
            raise ValueError(
                f"تعداد سؤال‌ها درست نیست: {len(questions)}"
            )

        for q in questions:

            if not isinstance(q, dict):
                raise ValueError("ساختار یکی از سؤال‌ها نامعتبر است.")

            if not q.get("question"):
                raise ValueError("متن یکی از سؤال‌ها خالی است.")

            if q.get("type") == "mcq":

                options = q.get("options", [])

                if not isinstance(options, list) or len(options) != 4:
                    raise ValueError(
                        "یکی از سؤال‌ها چهار گزینه معتبر ندارد."
                    )

                correct_index = int(q.get("correct_index", -1))

                if not 0 <= correct_index <= 3:
                    raise ValueError(
                        "پاسخ صحیح یکی از سؤال‌ها نامعتبر است."
                    )

            elif q.get("type") == "written":

                if not q.get("answer"):
                    raise ValueError(
                        "پاسخ نمونه یکی از سؤال‌های تشریحی خالی است."
                    )

            else:
                raise ValueError("نوع سؤال نامعتبر است.")

        return jsonify({
            "questions": questions
        })

    except Exception as error:
        print("CREATE EXAM ERROR:", repr(error))

        return jsonify({
            "error": "ساخت آزمون با مشکل روبه‌رو شد. دوباره امتحان کن."
        }), 502


# تصحیح آزمون و نمره‌دهی
@app.route("/grade_exam", methods=["POST"])
def grade_exam():
    try:
        data = request.get_json(silent=True) or {}

        questions = data.get("questions", [])
        answers = data.get("answers", [])

        if not questions or len(questions) != len(answers):
            return jsonify({
                "error": "اطلاعات پاسخ‌ها کامل نیست."
            }), 400

        total = len(questions)

        written_items = []
        results = []
        earned_points = 0

        for i, q in enumerate(questions):

            student_answer = str(answers[i]).strip()

            if q.get("type") == "mcq":

                correct_index = int(q.get("correct_index", -1))

                is_correct = (
                    student_answer != ""
                    and student_answer == str(correct_index)
                )

                if is_correct:
                    earned_points += 1

                results.append({
                    "index": i,
                    "type": "mcq",
                    "correct": is_correct,
                    "student_answer": student_answer,
                    "correct_answer": q.get("answer", ""),
                    "feedback": (
                        "آفرین! پاسخ درست است."
                        if is_correct
                        else "پاسخ درست: " + str(q.get("answer", ""))
                    )
                })

            elif q.get("type") == "written":

                written_items.append({
                    "index": i,
                    "question": q.get("question", ""),
                    "expected_answer": q.get("answer", ""),
                    "rubric": q.get("explanation", ""),
                    "student_answer": student_answer
                })

            else:
                return jsonify({
                    "error": "نوع سؤال نامعتبر است."
                }), 400

        # تصحیح سؤال‌های تشریحی
        if written_items:

            grading_prompt = f"""
پاسخ‌های تشریحی دانش‌آموز را مانند یک معلم منصف فارسی تصحیح کن.

برای هر پاسخ:
- پاسخ دانش‌آموز را با پاسخ نمونه مقایسه کن.
- اگر پاسخ ناقص است، نمره متناسب بده.
- اگر پاسخ خالی است، نمره صفر بده.
- به پاسخ درست با بیان متفاوت نیز نمره بده.
- از صفر تا یک نمره بده.
- بازخورد کوتاه و آموزشی بنویس.

اطلاعات:
{json.dumps(written_items, ensure_ascii=False)}

فقط JSON معتبر برگردان:

{{
 "grades": [
  {{
   "index": 0,
   "score": 0.8,
   "feedback": "توضیح درباره پاسخ دانش‌آموز"
  }}
 ],
 "overall_feedback": "توصیه کلی به دانش‌آموز"
}}

شماره index باید دقیقاً مطابق اطلاعات ورودی باشد.
"""

            response = client.models.generate_content(
                model=MODEL,
                contents=grading_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    max_output_tokens=3000
                )
            )

            grading = extract_json(response.text)

            grades = grading.get("grades", [])

            grade_map = {}

            for item in grades:

                index = int(item["index"])

                if index not in [
                    x["index"] for x in written_items
                ]:
                    continue

                score = max(
                    0,
                    min(1, float(item["score"]))
                )

                grade_map[index] = {
                    "score": score,
                    "feedback": str(
                        item.get("feedback", "پاسخ بررسی شد.")
                    )
                }

            for item in written_items:

                i = item["index"]

                grade = grade_map.get(i, {
                    "score": 0,
                    "feedback": "تصحیح این پاسخ کامل نشد."
                })

                earned_points += grade["score"]

                results.append({
                    "index": i,
                    "type": "written",
                    "score": grade["score"],
                    "student_answer": item["student_answer"],
                    "correct_answer": item["expected_answer"],
                    "feedback": grade["feedback"]
                })

            overall_feedback = grading.get(
                "overall_feedback",
                "به تمرین ادامه بده!"
            )

        else:
            overall_feedback = (
                "آفرین! آزمون چهارگزینه‌ای را به پایان رساندی."
            )

        # محاسبه نمره از ۲۰
        score = round(
            (earned_points / total) * 20,
            2
        )

        results.sort(key=lambda x: x["index"])

        report_lines = []

        for item in results:
            report_lines.append(
                f"سؤال {item['index'] + 1}: {item['feedback']}"
            )

        feedback = (
            f"نمره نهایی: {score} از ۲۰\n\n"
            + "\n".join(report_lines)
            + "\n\nنظر معلم:\n"
            + overall_feedback
        )

        return jsonify({
            "score": score,
            "feedback": feedback,
            "results": results
        })

    except Exception as error:
        print("GRADE EXAM ERROR:", repr(error))

        return jsonify({
            "error": "تصحیح آزمون با مشکل روبه‌رو شد."
        }), 502


if __name__ == "__main__":

    print("================================")
    print("معلم هوشمند فارسی")
    print("مدل:", MODEL)
    print("آدرس: http://127.0.0.1:5000")
    print("================================")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
