import pytest

pytest.importorskip("mcp")


def test_named_profile_graph(monkeypatch):
    monkeypatch.setenv("COMFYUI_URL", "http://localhost:8188")
    from tools import voice_mcp as api
    monkeypatch.setattr(api, "list_profiles", lambda: ["ll_one"])
    monkeypatch.setattr(api, "submit", lambda g: g)
    graph = api.render_profile("Try the door.", "ll_one")
    assert graph["4"]["inputs"]["prompt_file"] == "ll_one.safetensors"
    assert graph["2"]["inputs"]["prompt"] == ["4", 0]
    assert graph["1"]["inputs"]["repo_id"].endswith("-Base")
    with pytest.raises(ValueError):
        api.render_profile("hello", "../unknown")
    with pytest.raises(ValueError):
        api.prepare_profile("ll_one", "ref.wav", "hello")
    with pytest.raises(ValueError):
        api.prepare_profile("ll_two", "../ref.wav", "hello")


def test_audio_fetch(tmp_path, monkeypatch):
    import shutil
    import subprocess
    import wave
    if not shutil.which("ffmpeg"):
        pytest.skip("requires FFmpeg")
    monkeypatch.setenv("COMFYUI_URL", "http://localhost:8188")
    from tools import render_cast
    data = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-f", "lavfi",
                                    "-i", "sine=duration=0.5", "-f", "flac", "pipe:1"])
    class Download:
        content = data
        def raise_for_status(self):
            pass
    monkeypatch.setattr(render_cast.api.httpx, "get", lambda *a, **k: Download())
    path = tmp_path / "sample.wav"
    render_cast.fetch_wav({}, path)
    with wave.open(str(path)) as w:
        assert w.getframerate() == 24000 and w.getnchannels() == 1
        assert w.getnframes() == 12000
