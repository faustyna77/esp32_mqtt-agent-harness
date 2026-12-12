from functools import lru_cache

from openai import OpenAI

from config import model_config


@lru_cache(maxsize=4)
def client_for(base_url, api_key):
    return OpenAI(base_url=base_url, api_key=api_key, timeout=90.0)


def chat_completion(messages, tools):
    config = model_config()
    return client_for(config["base_url"], config["api_key"]).chat.completions.create(
        model=config["model"], messages=messages, tools=tools,
        tool_choice="auto", stream=True,
    )
