from __future__ import annotations

import argparse

from src.config import load_settings
from src.llm import build_llm_client, override_llm_settings
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate text with the configured LLM provider.")
    parser.add_argument("prompt")
    parser.add_argument("--system-prompt", default=None)
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--timeout-seconds", type=float, default=None)
    parser.add_argument("--max-output-tokens", type=int, default=None)
    args = parser.parse_args()

    settings = override_llm_settings(
        load_settings(),
        provider=args.provider,
        model=args.model,
        api_key=args.api_key,
        base_url=args.base_url,
        temperature=args.temperature,
        timeout_seconds=args.timeout_seconds,
    )
    client = build_llm_client(settings)
    if not client.configured:
        raise SystemExit(client.reason)

    response = client.generate(
        args.prompt,
        system_prompt=args.system_prompt,
        temperature=settings.llm_temperature,
        max_output_tokens=args.max_output_tokens,
    )
    print(
        dump_json(
            {
                "provider": response.provider,
                "model": response.model,
                "content": response.content,
            }
        )
    )


if __name__ == "__main__":
    main()
