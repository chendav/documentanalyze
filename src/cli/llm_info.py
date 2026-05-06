from __future__ import annotations

from src.pipeline import build_runtime
from src.utils import dump_json


def main() -> None:
    runtime = build_runtime()
    client = runtime.llm_client
    payload = {
        "provider": client.provider,
        "model": client.model,
        "configured": client.configured,
    }
    if not client.configured:
        payload["reason"] = client.reason
    print(dump_json(payload))


if __name__ == "__main__":
    main()
