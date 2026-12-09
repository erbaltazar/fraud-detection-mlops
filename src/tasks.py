import os
from huey import RedisHuey
from groq import Groq

# Connect to the Upstash Redis instance
raw_host = os.getenv("FEAST_REDIS_HOST", "localhost:6379")
redis_host = raw_host if ":" in raw_host else f"{raw_host}:6379"
redis_password = os.getenv("FEAST_REDIS_PASSWORD", "")
connection_url = (
    f"rediss://:{redis_password}@{redis_host}"
    if redis_password
    else f"redis://{redis_host}"
)

# read_timeout=30 keeps BRPOP open for 30s to stay well inside Upstash free-tier command limits
huey = RedisHuey("fraud_xai_queue", url=connection_url, read_timeout=30)
groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


@huey.task(retries=3, retry_delay=10)  # Retries mitigate Groq 429 Too Many Requests errors
def generate_fraud_explanation(transaction_id: str, fraud_probability: float, features: dict):
    prompt = (
        f"You are a financial risk analyst. Explain why a transaction with the following "
        f"features received a fraud probability score of {fraud_probability:.2f}.\n"
        f"Transaction ID: {transaction_id}\n"
        f"Features: {features}\n"
        f"Keep the explanation concise and professional to meet MAS FEAT guidelines."
    )

    try:
        chat_completion = groq_client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model=GROQ_MODEL,
        )
        explanation = chat_completion.choices[0].message.content
        print(f"[XAI Result for {transaction_id}]: {explanation}")
        return explanation
    except Exception as e:
        print(f"Groq API error for {transaction_id}: {e}")
        raise e