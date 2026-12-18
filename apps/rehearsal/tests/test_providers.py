import os

from rehearsal.providers import load_dotenv


def test_dotenv_reads_export_lines_quotes_and_trailing_comments(tmp_path, monkeypatch) -> None:
    for key in ("RH_A", "RH_B", "RH_C"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("RH_D", "from-the-environment")
    env = tmp_path / ".env"
    env.write_text('export RH_A=abc\nRH_B=xyz # my key\nRH_C="has # inside"  # comment\nRH_D=ignored\n', encoding="utf-8")
    load_dotenv(env)
    assert (os.environ["RH_A"], os.environ["RH_B"], os.environ["RH_C"]) == ("abc", "xyz", "has # inside")
    assert os.environ["RH_D"] == "from-the-environment"
