"""Passo 3 — primeiro teste: o SDK OpenMinion chama a Groq e usa uma ferramenta."""

from pathlib import Path

from openminion import Agent, ProviderError, tool


@tool(min_scope="READ_ONLY", idempotent=True)
def count_lines(path: str) -> str:
    """Conta quantas linhas tem um arquivo de texto."""
    text = Path(path).read_text(encoding="utf-8")
    return f"{path} tem {len(text.splitlines())} linhas"


def main() -> None:
    try:
        with Agent(
            instructions="Responda em português, de forma curta. Use as ferramentas quando precisar.",
            tools=[count_lines],
            session_id="hello-test",
        ) as agent:
            result = agent.run("Quantas linhas tem o arquivo hello.py?")
            print("RESPOSTA:", result.text)
            print("SESSÃO:", result.session_id)
    except ProviderError as exc:
        print(f"Erro do provedor: {exc}")


if __name__ == "__main__":
    main()
