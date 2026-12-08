"""Run the Supabase-backed chat API on loopback for local development."""

import argparse

import uvicorn
from fastapi import HTTPException, Request
from pydantic import SecretStr

from v_me_50.api.application import create_app
from v_me_50.factory import create_engine
from v_me_50.settings import LLMSettings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--ollama-port", type=int, help="Use a local Ollama model for generation")
    parser.add_argument("--model", default="qwen3:4b-instruct-2507-q4_K_M", help="Ollama model tag")
    args = parser.parse_args()

    llm_settings = None
    if args.ollama_port is not None:
        llm_settings = LLMSettings(
            api_key=SecretStr("ollama"),
            model=args.model,
            base_url=f"http://127.0.0.1:{args.ollama_port}/v1",
            timeout_seconds=90,
            max_retries=0,
            structured_output_method="function_calling",
        )

    allowed_origins = {f"http://{host}:{port}" for host in ("localhost", "127.0.0.1")
                       for port in (5173, 5174, args.port)}

    def local_user(request: Request) -> str:
        origin = request.headers.get("origin")
        if (request.client is None or request.client.host != "127.0.0.1"
                or request.headers.get("sec-fetch-site") == "cross-site"
                or (origin is not None and origin not in allowed_origins)):
            raise HTTPException(status_code=403, detail="The demo accepts requests from the local app.")
        return "local-demo"

    app = create_app(verified_user=local_user, engine_factory=lambda: create_engine(llm_settings=llm_settings))
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)


if __name__ == "__main__":
    main()
