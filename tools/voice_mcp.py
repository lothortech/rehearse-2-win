"""Narrow stdio interface to one operator-configured ComfyUI host."""
import os
from uuid import UUID, uuid4

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Rehearsal voices")
base = os.environ["COMFYUI_URL"].rstrip("/")
jobs = set()


def get(path):
    response = httpx.get(base + path, timeout=15, trust_env=False)
    response.raise_for_status()
    return response.json()


@mcp.tool()
def list_voices() -> list[str]:
    """List the live Qwen3 Custom Voice speaker choices."""
    info = get("/object_info/Qwen3CustomVoice")
    return info["Qwen3CustomVoice"]["input"]["required"]["speaker"][0]


@mcp.tool()
def queue_status() -> dict:
    """Count active and pending ComfyUI jobs without exposing prompts."""
    queue = get("/queue")
    return {key: len(queue[key]) for key in ("queue_running", "queue_pending")}


@mcp.tool()
def generate_voice(text: str, speaker: str, direction: str = "") -> str:
    """Queue one English line with Qwen3 and save a FLAC on the server. Returns job ID."""
    if not text.strip() or len(text) > 1200 or len(direction) > 250:
        raise ValueError("Use 1–1200 characters of dialogue and up to 250 of direction")
    if speaker not in list_voices():
        raise ValueError("Choose a speaker from list_voices")
    size = os.getenv("REHEARSAL_QWEN_SIZE", "0.6B")
    if size not in ("0.6B", "1.7B"):
        raise ValueError("Unsupported model size")
    graph = {
        "1": {"class_type": "Qwen3Loader", "inputs": {
            "repo_id": f"Qwen/Qwen3-TTS-12Hz-{size}-CustomVoice",
            "source": "HuggingFace", "precision": "bf16", "attention": "auto"}},
        "2": {"class_type": "Qwen3CustomVoice", "inputs": {
            "model": ["1", 0], "text": text, "speaker": speaker, "language": "English",
            "seed": 42, "instruct": direction}},
        "3": {"class_type": "SaveAudio", "inputs": {
            "audio": ["2", 0], "filename_prefix": "rehearsal/" + uuid4().hex}},
    }
    response = httpx.post(base + "/prompt", json={"prompt": graph},
                          timeout=30, trust_env=False)
    response.raise_for_status()
    job = str(UUID(response.json()["prompt_id"]))
    jobs.add(job)
    return job


@mcp.tool()
def voice_result(job: str) -> dict:
    """Return status and output file names for a job from this MCP session."""
    if job not in jobs:
        raise ValueError("Unknown job in this session")
    record = get("/history/" + job).get(job)
    if not record:
        return {"status": "pending or unavailable"}
    files = record.get("outputs", {}).get("3", {}).get("audio", [])
    messages = record.get("status", {}).get("messages", [])
    oom = any("out of memory" in str(msg.get("exception_message", "")).lower()
              for kind, msg in messages if kind == "execution_error")
    return {"status": "out of memory" if oom else record.get("status", {}).get("status_str", "unknown"),
            "audio": [{k: f.get(k) for k in ("filename", "subfolder", "type")} for f in files]}


if __name__ == "__main__":
    mcp.run(transport="stdio")
