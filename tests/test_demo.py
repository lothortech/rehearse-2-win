import app


def test_demo_formats():
    cast = {"MIRA", "OTIS", "NELL", "SOL", "PIP"}
    scenes = app.parse_script(app.DEMO_FILE.read_text())
    assert scenes == app.parse_script(app.DEMO_FILE.with_suffix(".txt").read_text())
    assert len(scenes) == 6
    speakers = set()
    for n, scene in enumerate(scenes):
        assert scene["title"].startswith(f"Scene {n % 3 + 1} ")
        items = scene["items"]
        assert any(i["text"].startswith("MUSIC NO.") and i["kind"] == "direction" for i in items)
        assert any(i["character"] == "MIRA" for i in items)
        speakers.update(i["character"] for i in items if i["kind"] == "dialogue")
    assert speakers == cast
