# noinspection PyProtectedMember

from unittest.mock import MagicMock, patch

import pytest

from ankidraft.database.models.cards import NoteTypeModel
from ankidraft.utils.anki_renderer import (
    _is_empty,
    _process_conditionals,
    _process_front_side,
    _process_latex_blocks,
    _sanitize_fields,
    normalize_duplicate_text,
    project_audit_text,
    render_anki_card,
    render_card_text,
)

pytestmark = pytest.mark.unit


def test_normalize_duplicate_text_canonicalizes_math_presentation_without_erasing_discriminants() -> None:
    first = normalize_duplicate_text(r"<p>Norme 1 : $\tilde{\|A\|}_{\infty}$</p>")
    equivalent = normalize_duplicate_text(r"<p>norme 1: $|||a|||_{\infty}$</p>")
    distinct = normalize_duplicate_text(r"<p>Norme 2 : $|||A|||_{\infty}$</p>")

    assert first == equivalent
    assert first != distinct


def test_normalize_duplicate_text_removes_markup_and_media_paths_but_keeps_visible_unicode() -> None:
    rendered = normalize_duplicate_text('<div>Énergie&nbsp; <img src="long/private/path/schema.svg"> α</div>')

    assert rendered == "énergie x α"
    assert normalize_duplicate_text("Énergie") == normalize_duplicate_text("E\u0301nergie")


def test_project_audit_text_ignores_markup_media_names_and_math_source() -> None:
    rendered = (
        "<div>Énergie&nbsp;: $\\sum_{i=1}^{1000} " + "x_i + " * 80 + "x_i$</div><img src='dossier/nom-de-fichier-extremement-long.png'>"
        "<script>mot invisible " + "encore " * 80 + "</script><style>.invisible { color: red; }</style>"
    )

    projected = project_audit_text(rendered)

    assert projected.startswith("Énergie :")
    assert "nom-de-fichier" not in projected
    assert "invisible" not in projected
    assert len(projected) < 30
    assert len(projected.split()) == 4


def test_project_audit_text_counts_each_supported_formula_as_one_atom() -> None:
    formulas = [
        r"$" + "x + " * 80 + r"x$",
        r"$$" + "x + " * 80 + r"x$$",
        r"\(" + "x + " * 80 + r"x\)",
        r"\[" + "x + " * 80 + r"x\]",
        r"[latex]" + "x + " * 80 + "x[/latex]",
        r"[$]" + "x + " * 80 + "x[/$]",
        r"[$$]" + "x + " * 80 + "x[/$$]",
        r"[math]" + "x + " * 80 + "x[/math]",
    ]

    for formula in formulas:
        projected = project_audit_text("Avant " + formula + " après")
        assert len(projected) == len("Avant  après") + 1
        assert len(projected.split()) == 3


def test_render_card_text_excludes_script_and_style_contents() -> None:
    result = render_card_text(
        "<div>Visible</div><script>hiddenWords()</script><style>.hidden{}</style>",
        {},
    )

    assert result == "Visible"


@pytest.mark.parametrize(
    "media_html",
    [
        '<img src="images/very-long-name.png">',
        "[sound:audio/very-long-name.mp3]",
        '<audio controls><source src="audio/very-long-name.mp3"></audio>',
        '<video controls src="video/very-long-name.mp4"></video>',
        "<svg><path d='very-long-vector-data'/></svg>",
    ],
)
def test_project_audit_text_counts_media_as_one_atom(media_html: str) -> None:
    projected = project_audit_text(render_card_text(media_html, {}))

    assert projected == "x"


def test_is_empty():
    """Vérifie la détection de champs HTML considérés comme 'vides' par Anki."""
    assert _is_empty("")
    assert _is_empty("   ")
    assert _is_empty("<br>")
    assert _is_empty("<div>&nbsp;</div>")

    assert not _is_empty("Texte")
    assert not _is_empty("<b>Gras</b>")


def test_sanitize_fields():
    """Vérifie la conversion des listes et des None pour le moteur."""
    raw: dict[str, str | list[str]] = {"Texte": "Normal", "Liste": ["A", "B"], "Vide": ""}
    safe = _sanitize_fields(raw)

    assert safe["Texte"] == "Normal"
    assert safe["Liste"] == "A<br>B"
    assert safe["Vide"] == ""


def test_process_conditionals():
    """Vérifie les blocs {{#Champ}} (si plein) et {{^Champ}} (si vide)."""
    fields = {"Plein": "Info", "Vide": ""}

    # 1. Condition Positive (Le texte doit rester)
    html_pos = "Début {{#Plein}}Le champ est plein{{/Plein}} Fin"
    assert _process_conditionals(html_pos, fields) == "Début Le champ est plein Fin"

    # 2. Condition Positive sur champ vide (Le texte doit disparaître)
    html_pos_empty = "Début {{#Vide}}Invisible{{/Vide}} Fin"
    assert _process_conditionals(html_pos_empty, fields) == "Début  Fin"

    # 3. Condition Négative (S'affiche uniquement si vide)
    html_neg = "Début {{^Vide}}Le champ est vide !{{/Vide}} Fin"
    assert _process_conditionals(html_neg, fields) == "Début Le champ est vide ! Fin"


def test_process_front_side():
    """Vérifie que la balise {{FrontSide}} injecte bien le recto sans les balises orphelines."""
    fields = {"Recto": "Question1"}

    # Le Recto d'origine (avec un bloc conditionnel vide qui devrait être nettoyé)
    front_html = "{{Recto}} {{#Inconnu}}Texte{{/Inconnu}}"

    # Le Verso qui demande l'injection du Recto
    back_html = "Voici la réponse. Rappel : {{FrontSide}}"

    result = _process_front_side(back_html, front_html, fields)

    assert "Question1" in result
    assert "{{#Inconnu}}" not in result  # Nettoyage réussi


def test_render_anki_card_integration():
    """Test global du rendu final."""
    raw_html = "<b>{{Recto}}</b><br>{{Verso}}"
    css = ".card { color: red; }"
    fields: dict[str, str | list[str]] = {"Recto": "Q?", "Verso": "R!"}

    result = render_anki_card(raw_html=raw_html, css=css, fields_dict=fields, is_recto=True)

    # Vérifications de structure HTML
    assert "<html>" in result
    assert ".card { color: red; }" in result
    assert "katex" in result

    # Vérifications des données
    assert "<b>Q?</b><br>R!" in result


def test_render_anki_card_theme_defaults_keep_preview_readable():
    """Le rendu applique un contraste de base dans les deux thèmes."""
    light = render_anki_card(raw_html="{{Recto}}", css="", fields_dict={"Recto": "Question"}, is_dark_mode=False)
    dark = render_anki_card(raw_html="{{Recto}}", css="", fields_dict={"Recto": "Question"}, is_dark_mode=True)

    assert "body { background-color: #f8fafc; color: #1e293b;" in light
    assert "body.nightMode { background-color: #1e2128; color: #e2e8f0;" in light
    assert '<body class="">' in light
    assert '<body class="nightMode">' in dark
    assert ".nightMode .card { background-color: #1e2128; color: #e2e8f0; }" in dark


def test_process_media_references_images_and_sounds(tmp_path, monkeypatch):
    """Vérifie la réécriture des balises d'images et de son [sound:...] dans le HTML."""
    from ankidraft.utils.anki_renderer import _process_media_references

    media_dir = tmp_path / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("ankidraft.utils.paths.get_media_dir", lambda *_: media_dir)

    # Création d'une fausse image et d'un faux fichier audio
    test_img = media_dir / "carte_france.png"
    test_img.write_bytes(b"image content")
    test_audio = media_dir / "prononciation.mp3"
    test_audio.write_bytes(b"audio content")

    raw_html = '<div><img src="carte_france.png" alt="France"><img src="https://example.com/logo.png">[sound:prononciation.mp3][sound:introuvable.mp3]</div>'

    processed = _process_media_references(raw_html)

    # 1. Image locale résolue en URL file://
    assert 'src="file://' in processed
    assert "carte_france.png" in processed

    # 2. Image distante non modifiée
    assert 'src="https://example.com/logo.png"' in processed

    # 3. Audio existant converti en lecteur HTML5 <audio>
    assert "<audio controls" in processed
    assert "prononciation.mp3" in processed

    # 4. Audio manquant avec repli visuel propre
    assert "🔊 introuvable.mp3" in processed


def test_render_anki_card_newline_conversion_and_palette_cleaning() -> None:
    """Vérifie que render_anki_card remplace palette(text) et convertit \n en <br> pour les champs multilignes."""
    fields = {"Front": "Ligne 1\nLigne 2\nLigne 3", "Back": "Réponse directe"}
    css = ".card { color: palette(text); font-size: 20px; }"

    rendered = render_anki_card(
        raw_html="{{Front}}",
        css=css,
        fields_dict=fields,
        is_recto=True,
    )

    # Vérifier que palette(text) a été assaini
    assert "palette(text)" not in rendered
    assert "inherit" in rendered

    # Vérifier que les retours à la ligne \n ont été convertis en <br>
    assert "Ligne 1<br>Ligne 2<br>Ligne 3" in rendered


def _make_mock_compiler(ready: bool = True, filename: str = "latex-abc123.svg") -> MagicMock:
    """Crée un LatexCompilerService mock."""
    compiler = MagicMock()
    compiler.is_ready.return_value = ready
    compiler.compile_snippet_to_media.return_value = filename
    return compiler


def _make_mock_note_type(latex_pre: str = "", latex_post: str = "", latex_svg: bool = True) -> MagicMock:
    """Crée un NoteTypeModel mock avec les champs LaTeX."""
    mock = MagicMock(spec=NoteTypeModel)
    mock.latex_pre = latex_pre
    mock.latex_post = latex_post
    mock.latex_svg = latex_svg
    return mock


def test_process_latex_blocks_compiler_ready_replaces_with_img() -> None:
    """[latex]...[/latex] est remplacé par <img class="latex" src="..."> quand le compilateur est prêt."""
    html = "Texte avant [latex]\\frac{1}{2}[/latex] texte après"
    compiler = _make_mock_compiler(ready=True)
    note_type = _make_mock_note_type()

    result = _process_latex_blocks(html, note_type, compiler)

    assert '<img class="latex" src="latex-abc123.svg">' in result
    assert "[latex]" not in result
    assert "[/latex]" not in result
    compiler.compile_snippet_to_media.assert_called_once_with("\\frac{1}{2}", note_type)


def test_process_latex_blocks_compiler_not_ready_fallback_span() -> None:
    """Repli sur <span class="af-latex-uncompiled"> quand le compilateur n'est pas prêt."""
    html = "Formule [latex]E = mc^2[/latex] ici"
    compiler = _make_mock_compiler(ready=False)
    note_type = _make_mock_note_type()

    result = _process_latex_blocks(html, note_type, compiler)

    assert '<span class="af-latex-uncompiled"' in result
    assert "E = mc^2" in result
    assert "[latex]" not in result
    compiler.compile_snippet_to_media.assert_not_called()


def test_process_latex_blocks_dollar_variants() -> None:
    """Les variantes [$]...[/$] et [$$]...[/$$] sont aussi gérées."""
    html = "Inline [$]\\alpha[/$] et display [$$]\\sum_{i=1}^n x_i[/$$]"
    compiler = _make_mock_compiler(ready=True)
    note_type = _make_mock_note_type()

    result = _process_latex_blocks(html, note_type, compiler)

    assert '<img class="latex" src="latex-abc123.svg">' in result
    assert "[$]" not in result
    assert "[/$]" not in result
    assert "[$$]" not in result
    assert "[/$$]" not in result
    assert compiler.compile_snippet_to_media.call_count == 2


def test_process_latex_blocks_compiler_exception_fallback() -> None:
    """En cas d'exception de compilation, repli sur span de secours."""
    html = "Test [latex]\\undefined[/latex]"
    compiler = _make_mock_compiler(ready=True)
    compiler.compile_snippet_to_media.side_effect = Exception("Erreur compilation")
    note_type = _make_mock_note_type()

    result = _process_latex_blocks(html, note_type, compiler)

    assert '<span class="af-latex-uncompiled"' in result
    assert "\\undefined" in result


def test_process_latex_blocks_none_compiler_fallback() -> None:
    """Quand compiler_service est None, repli sur span."""
    html = "Test [latex]x^2[/latex]"
    result = _process_latex_blocks(html, None, None)

    assert '<span class="af-latex-uncompiled"' in result
    assert "x^2" in result


@pytest.mark.parametrize(
    ("line_breaks", "arrow"),
    [
        (("\n", "\n"), "->"),
        (("<br/>", "<br />"), "-&gt;"),
        (("<BR>", "<br>"), "-&amp;gt;"),
    ],
    ids=["sauts-de-ligne", "entite-html", "entite-doublement-echappee"],
)
def test_render_anki_card_latex_with_compiler_ready(line_breaks: tuple[str, str], arrow: str) -> None:
    """Le compilateur reçoit le TeX du champ et le HTML environnant est conservé."""
    first_break, second_break = line_breaks
    latex_field = rf"[latex]\schemestart{first_break}\chemfig{{A}}\arrow{{{arrow}[\(\ce{{H+}}\)]}}{second_break}\chemfig{{B}}\schemestop[/latex]"
    expected_snippet = "\n".join((r"\schemestart", r"\chemfig{A}\arrow{->[\(\ce{H+}\)]}", r"\chemfig{B}\schemestop"))
    note_type = _make_mock_note_type()

    with patch("ankidraft.utils.anki_renderer.LatexCompilerService") as mock_compiler_cls:
        compiler_instance = _make_mock_compiler(ready=True)
        mock_compiler_cls.return_value = compiler_instance

        result = render_anki_card(
            raw_html="{{Introduction}}<div>{{Schema}}</div>",
            css="",
            fields_dict={"Introduction": "<em>A -&amp;gt; B</em>", "Schema": latex_field},
            is_recto=True,
            note_type=note_type,
        )

    compiler_instance.compile_snippet_to_media.assert_called_once_with(expected_snippet, note_type)
    assert '<em>A -&amp;gt; B</em><div><img class="latex" src="latex-abc123.svg"></div>' in result
    assert "af-latex-uncompiled" not in result


def test_render_anki_card_latex_preserves_tex_alignment() -> None:
    snippet = r"$\begin{array}{cc}0&noteworthy;\end{array}$"
    note_type = _make_mock_note_type()
    compiler = _make_mock_compiler()

    with patch("ankidraft.utils.anki_renderer.LatexCompilerService", return_value=compiler):
        render_anki_card("{{Formule}}", "", {"Formule": f"[latex]{snippet}[/latex]"}, note_type=note_type)

    compiler.compile_snippet_to_media.assert_called_once_with(snippet, note_type)


def test_render_anki_card_latex_without_compiler_fallback() -> None:
    """render_anki_card utilise le span de repli quand aucun note_type n'est fourni."""
    raw_html = "Formule : [latex]\\frac{1}{2}[/latex]"
    css = ""
    fields = {}

    result = render_anki_card(
        raw_html=raw_html,
        css=css,
        fields_dict=fields,
        is_recto=True,
        note_type=None,
    )

    assert '<span class="af-latex-uncompiled"' in result
    assert "\\frac{1}{2}" in result
    assert "[latex]" not in result


def test_render_anki_card_katex_delimiters_preserved() -> None:
    """Les délimiteurs KaTeX $..$ et \\(..\\) sont préservés (non convertis en SVG)."""
    raw_html = "Math inline : $x^2$ et \\(\\alpha\\)"
    css = ""
    fields = {}
    note_type = _make_mock_note_type()

    result = render_anki_card(
        raw_html=raw_html,
        css=css,
        fields_dict=fields,
        is_recto=True,
        note_type=note_type,
    )

    assert "$x^2$" in result
    assert "\\(\\alpha\\)" in result
