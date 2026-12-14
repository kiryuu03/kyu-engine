import os


def call(prompt):
    api_key = os.getenv("ANTHROPIC_API_KEY")
    model = os.getenv("ANTHROPIC_MODEL")

    if not api_key or not model:
        raise RuntimeError("Claude API key or model is not configured.")

    from anthropic import Anthropic

    client = Anthropic(api_key=api_key)
    response = client.messages.create(
        model=model,
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}]
    )

    return "\n".join(
        block.text
        for block in response.content
        if block.type == "text"
    )
