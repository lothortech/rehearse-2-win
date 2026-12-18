# ComfyUI voice tools

The optional stdio MCP server gives an operator six named actions. A host running the adapter builds the graph internally and sends it to ComfyUI over its native API. There is no extra listening port. This does not install a node in ComfyUI or automatically assign generated audio in the app.

Use a trusted ComfyUI instance with Qwen3Loader, Qwen3CustomVoice and SaveAudio. In a separate Python environment install `python -m pip install 'mcp>=1.12,<2' httpx`. Configure your MCP client to launch that environment's Python with the absolute path to `tools/voice_mcp.py` as its argument. Pass COMFYUI_URL as an environment variable, for example `http://127.0.0.1:8188`. Use an encrypted private network for a remote server. REHEARSAL_QWEN_SIZE accepts 0.6B (default) or 1.7B.

| Tool | Behavior |
| --- | --- |
| list_voices | Read speaker choices from the live Qwen3 node |
| queue_status | Count pending and active jobs without displaying prompts |
| generate_voice | Accept text, speaker, optional direction. Returns a job ID |
| voice_result | Check a job from the current session and return output names or failure status |

Try listing speakers, checking the queue, then generating “I spent seven years learning how to light it.” with an available voice. Ask for the result with the returned ID in the same session. Queue acceptance does not confirm rendering. A missing history entry may be pending or unavailable.

The fixed English workflow uses BF16, auto attention, seed 42 and a Hugging Face CustomVoice model. It may download weights on first use. Dialogue is limited to 1,200 characters and direction to 250. FLAC files go to the server's output/rehearsal directory. Prompts may persist in ComfyUI history or audio metadata. The adapter has no general graph submission, shell, queue cancellation or GPU unloading tools. If memory runs out, schedule the job when more VRAM is free. The adapter does not interrupt other workloads.

## Private cast profiles and cached playback

The adapter also exposes **list_profiles** and **render_profile**. These use saved Qwen3 voice prompts with the 1.7B Base model. They are separate from built-in CustomVoice speakers. Restart the MCP client after updating the adapter to discover the new tools.

1. In ComfyUI, use an authorized adult reference clip and its accurate transcript with Qwen3PromptMaker. Save the prompt with Qwen3SavePrompt under a new name such as `ll_keeper_v1`. Use lowercase letters, digits and underscores after `ll_`. Use a new version when the voice changes. Never commit voice data. For operator automation, the Python helper `prepare_profile` accepts a fresh name, a WAV basename under the server's input/llvoices folder, and a transcript. It is deliberately unavailable as a remote MCP action.
2. Run **list_profiles**, then **render_profile** with the chosen profile, a line and optional integer seed. Inspect **voice_result** using that job ID. These operations require the Base weights, the prompt loader and the clone node. Verify the performance before batch use.
3. Create a private manifest at `data/cast-audio/1.json`, replacing 1 with the script ID. Keys are exact character labels. For example, use `{"MIRA":"ll_keeper_v1","OTIS":"ll_clock_v1"}`. The batch utility reads this file, skips directions, strips inline actions and skips personal recordings. Actors outside the manifest use ordinary speech.
4. In the app checkout install FFmpeg and the Python dependencies above. Set COMFYUI_URL in the environment. Check GPU and queue availability first. Use the same Python environment as the MCP adapter or install its dependencies in a separate one. The batch command uses the same graph builders directly without requiring an MCP client.

```sh
python -m tools.render_cast 1
python -m tools.render_cast 1 --scene 2 --render
python -m tools.render_cast 1 --render
```

The default dry run prints missing line IDs and profile names. The optional scene argument is the database scene ID. Rendering sends dialogue to the configured ComfyUI host, waits for each job, converts returned FLAC to normalized mono WAV and writes each complete take atomically. The generic command does not judge transcription or acting quality. Review every take before relying on it. Re-running skips existing takes. To regenerate a specific take, move its matching WAV out of the cache first.

Reload the studio and expand **Cast voices** for scene coverage and previews. The default playback order is personal recording, matching generated clip, assigned Piper voice, then system speech. Select **Recordings & standard speech** to bypass generated voices or **Device voice** to bypass clips. The first short hint uses ordinary synthesis. Full read-backs can use a generated take.

The cache key hashes the script ID, character, versioned profile and spoken words. A renamed scene or a changed parenthetical leaves the clip usable. Changing words or profile makes the old take inaccessible from the line endpoint. Old files remain on disk for rollback. Keep the cache private and include it in backups separately from recordings. All profiles and clips live outside source control. No SQLite migration is required.
