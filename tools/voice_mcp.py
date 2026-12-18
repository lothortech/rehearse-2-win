"""Narrow stdio interface to one operator-configured ComfyUI host."""
import os
import re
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
    return submit(graph)


def submit(graph):
    response = httpx.post(base + "/prompt", json={"prompt": graph},
                          timeout=30, trust_env=False)
    response.raise_for_status()
    job = str(UUID(response.json()["prompt_id"]))
    jobs.add(job)
    return job


def base_node():
    return {"class_type": "Qwen3Loader", "inputs": {
        "repo_id": "Qwen/Qwen3-TTS-12Hz-1.7B-Base", "source": "HuggingFace",
        "precision": "bf16", "attention": "auto"}}


@mcp.tool()
def list_profiles() -> list[str]:
    """List named rehearsal profiles saved on this ComfyUI server."""
    info = get("/object_info/Qwen3LoadPrompt")
    names = info["Qwen3LoadPrompt"]["input"]["required"]["prompt_file"][0]
    return [n.removesuffix(".safetensors") for n in names
            if re.fullmatch(r"ll_[a-z0-9_]{1,64}\.safetensors", n)]


def prepare_profile(name, reference, transcript):
    """Operator-only setup from a local, approved reference in input/llvoices."""
    if not re.fullmatch(r"ll_[a-z0-9_]{1,64}", name) or name in list_profiles():
        raise ValueError("Use a new ll_ profile name")
    if not re.fullmatch(r"[a-z0-9_]+\.wav", reference) or not transcript.strip():
        raise ValueError("Expected a WAV basename and exact transcript")
    return submit({
        "1": base_node(),
        "2": {"class_type": "LoadAudio", "inputs": {"audio": "llvoices/" + reference}},
        "3": {"class_type": "Qwen3PromptMaker", "inputs": {
            "model": ["1", 0], "ref_audio": ["2", 0], "ref_text": transcript}},
        "4": {"class_type": "Qwen3SavePrompt", "inputs": {
            "prompt": ["3", 0], "filename": name}},
    })


@mcp.tool()
def render_profile(text: str, profile: str, seed: int = 42) -> str:
    """Render one English turn using an existing rehearsal profile."""
    if not text.strip() or len(text) > 1200 or not 1 <= seed <= 2147483647:
        raise ValueError("Invalid text length or seed")
    if profile not in list_profiles():
        raise ValueError("Choose a saved rehearsal profile")
    return submit({
        "1": base_node(),
        "4": {"class_type": "Qwen3LoadPrompt", "inputs": {
            "prompt_file": profile + ".safetensors"}},
        "2": {"class_type": "Qwen3VoiceClone", "inputs": {
            "model": ["1", 0], "prompt": ["4", 0], "language": "English",
            "text": text, "seed": seed,
            "max_new_tokens": min(2048, max(128, len(text.split()) * 14 + 64))}},
        "3": {"class_type": "SaveAudio", "inputs": {
            "audio": ["2", 0], "filename_prefix": "rehearsal/" + uuid4().hex}},
    })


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
