from pathlib import Path

from lexwatch.citations import articles_for_url, url_law_id
from lexwatch.lawtext import parse_page
from lexwatch.sources import decode_body, sniff_charset

P = "https://www.planalto.gov.br/ccivil_03/"
FIXTURE = Path(__file__).parent / "fixtures" / "l8245.htm"
PT = "Presidência da República, locação de imóvel"


def test_sniff_prefers_bom_then_header_then_meta():
    assert sniff_charset("text/html; charset=windows-1252", b"\xef\xbb\xbfx") == "utf-8-sig"
    assert sniff_charset("text/html; charset=windows-1252", b'<meta charset="utf-8">') == "windows-1252"
    assert sniff_charset("text/html", b'<meta charset="iso-8859-1">') == "iso-8859-1"


def test_unlabeled_legacy_bytes_fall_back_to_windows_1252():
    assert decode_body("text/html", PT.encode("windows-1252")) == PT
    assert decode_body("text/html", PT.encode("utf-8")) == PT


def test_planalto_page_keeps_accents_and_newest_wording():
    arts = parse_page(decode_body("text/html", FIXTURE.read_bytes()))
    assert len(arts) > 80
    art4 = arts["4"]
    assert "locatário" in art4.text
    assert "54-A" in art4.text  # 2012 wording, not the unstruck 2009 one above it
    assert art4.latest_year() == 2012


def test_struck_text_is_dropped():
    html = "<p><strike>Art. 9º Texto antigo.</strike></p><p>Art. 9º Texto novo. (Redação dada pela Lei nº 1.234, de 2020)</p>"
    art = parse_page(html)["9"]
    assert "antigo" not in art.text and art.latest_year() == 2020


def test_article_suffix_needs_no_space():
    arts = parse_page("<p>Art. 147 - O empregado</p><p>Art. 216-A. Sem prejuízo</p>")
    assert set(arts) == {"147", "216-A"}


def test_citation_parser_picks_the_url_act():
    assert articles_for_url("Lei 8.213/1991, art. 60, §§ 3º e 4º, e Decreto 3.048/1999, art. 72, III", P + "leis/l8213cons.htm") == ["60"]
    assert articles_for_url("Lei 8.213/1991, arts. 60 e 63, e Decreto 3.048/1999, art. 72", P + "decreto/d3048.htm") == ["72"]
    assert articles_for_url("Lei 8.213/1991, arts. 25, I, e 27-A", P + "leis/l8213cons.htm") == ["25", "27-A"]
    assert articles_for_url("Código Civil, arts. 1.784 e 1.829", P + "leis/2002/l10406compilada.htm") == ["1784", "1829"]
    assert articles_for_url("Código de Defesa do Consumidor, art. 49, Decreto 7.962/2013, art. 1º", P + "leis/l8078compilado.htm") == ["49"]
    assert articles_for_url("Constituição, art. 239, § 3º (redação da EC 135/2024)", P + "constituicao/emendas/emc/emc135.htm") == ["239"]
    assert articles_for_url("Lei 8.213/1991, art. 76, e IN PRES/INSS 128/2022, art. 373", P + "leis/l8213cons.htm") == ["76"]


def test_url_law_id():
    assert url_law_id(P + "constituicao/constituicaocompilado.htm") == "cf"
    assert url_law_id(P + "leis/lcp/lcp123.htm") == "123"
    assert url_law_id(P + "decreto-lei/del5452.htm") == "5452"


def test_queue_review_guards(tmp_path, monkeypatch):
    from lexwatch import agent
    monkeypatch.setattr(agent, "QUEUE", tmp_path / "q.jsonl")
    fn = getattr(agent.queue_review, "__wrapped__", None) or getattr(agent.queue_review, "fn", agent.queue_review)
    agent._SEEN.clear()
    assert "no citation" in fn("renda-autonomo", "nao-existe", "check", "x")
    assert "before queueing" in fn("renda-autonomo", "limite-de-faturamento-do-mei", "outdated", "x")
    agent._SEEN[("carteira-trabalho-digital", "contrato-escrito-por-ate-2-anos")] = False
    assert "only allowed verdict is check" in fn("carteira-trabalho-digital", "contrato-escrito-por-ate-2-anos", "still_correct", "x")
    assert fn("carteira-trabalho-digital", "contrato-escrito-por-ate-2-anos", "check", "x").startswith("queued")
