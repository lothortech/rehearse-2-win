# ComfyUI voice tools

The optional stdio MCP server gives an operator four named actions. A host running the adapter builds the graph internally and sends it to ComfyUI over its native API. There is no extra listening port. This does not install a node in ComfyUI or automatically assign generated audio in the app.

Use a trusted ComfyUI instance with Qwen3Loader, Qwen3CustomVoice and SaveAudio. In a separate Python environment install `python -m pip install 'mcp>=1.12,<2' httpx`. Configure your MCP client to launch that environment's Python with the absolute path to `tools/voice_mcp.py` as its argument. Pass COMFYUI_URL as an environment variable, for example `http://127.0.0.1:8188`. Use an encrypted private network for a remote server. REHEARSAL_QWEN_SIZE accepts 0.6B (default) or 1.7B.

| Tool | Behavior |
| --- | --- |
| list_voices | Read speaker choices from the live Qwen3 node |
| queue_status | Count pending and active jobs without displaying prompts |
| generate_voice | Accept text, speaker, optional direction. Returns a job ID |
| voice_result | Check a job from the current session and return output names or failure status |

Try listing speakers, checking the queue, then generating “I spent seven years learning how to light it.” with an available voice. Ask for the result with the returned ID in the same session. Queue acceptance does not confirm rendering. A missing history entry may be pending or unavailable.

The fixed English workflow uses BF16, auto attention, seed 42 and a Hugging Face CustomVoice model. It may download weights on first use. Dialogue is limited to 1,200 characters and direction to 250. FLAC files go to the server's output/rehearsal directory. Prompts may persist in ComfyUI history or audio metadata. The adapter has no general graph submission, shell, queue cancellation or GPU unloading tools. If memory runs out, schedule the job when more VRAM is free. The adapter does not interrupt other workloads.
