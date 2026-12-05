"""Tolerant WML reader tests: multi-line quotes, Lua bodies, truncation."""

from wesnothstats import wml


def test_simple_attrs_and_tags():
    root = wml.parse('a=1 b="two words"\n[tag]\n x=3\n[/tag]\n')
    assert root.get("a") == "1"
    assert root.get("b") == "two words"
    assert root.child("tag").get_int("x") == 3


def test_multiline_quoted_value_keeps_newlines():
    text = 'map_data="Gg, Gg,\nHh, Hh"\nname=plain\n'
    root = wml.parse(text)
    assert "\n" in root.get("map_data")
    assert root.get("name") == "plain"


def test_lua_body_with_brackets_is_not_a_tag():
    text = '[event]\nname=start\n[lua]\ncode="if x then y[1]=2 end"\n[/lua]\n[/event]\n'
    root = wml.parse(text)
    ev = root.child("event")
    assert ev.get("name") == "start"
    assert ev.child("lua").get("code") == "if x then y[1]=2 end"


def test_doubled_quote_is_an_embedded_quote():
    root = wml.parse('k="a""b"\n')
    assert root.get("k") == 'a"b'


def test_comments_are_skipped():
    root = wml.parse("# a comment\nkey=val # trailing\n")
    assert root.get("key") == "val"


def test_truncated_document_does_not_raise():
    root = wml.parse('[scenario]\nside=1\n[side]\n x=2')  # no closing tags
    assert root.child("scenario").get_int("side") == 1


def test_get_int_and_bool_fallbacks():
    root = wml.parse('n=abc f=2.9 y=yes z=no empty=\n')
    assert root.get_int("n", -1) == -1
    assert root.get_int("f") == 2
    assert root.get_bool("y") is True
    assert root.get_bool("z") is False
    assert root.get_bool("empty", True) is True
