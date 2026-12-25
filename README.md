# Blood MCP Server SDK

A complete, pure-Blood, zero-`unsafe`, zero-FFI **Model Context Protocol (MCP) Server SDK** built with strict capability isolation.

Supports both protocol eras out of the box:
- **Stateless `2026-07-28`**: `server/discover`, self-describing `params._meta` envelopes (`io.modelcontextprotocol/protocolVersion`, `clientCapabilities`, `logLevel`), `UnsupportedProtocolVersionError` (`-32003`), `Mcp-Method`/`Mcp-Name` routing headers, `subscriptions/listen`, Multi Round-Trip Requests (`input_required` + `requestState`/`inputResponses`), and the `io.modelcontextprotocol/tasks` extension (`tasks/get`, `tasks/update`, `tasks/cancel`).
- **Legacy stateful `2024-11-05` – `2025-11-25`**: `initialize`/`notifications/initialized`, `ping`, `logging/setLevel`, `resources/subscribe`/`unsubscribe`, `tasks/list`, `tasks/result`, Streamable HTTP sessions (`Mcp-Session-Id`), `Last-Event-ID` SSE resumability, and client-facing `roots/list`, `sampling/createMessage` (with `tools` & `toolChoice`), and `elicitation/create` (form + URL modes).

## Packages

| Package | Capabilities | Purpose |
| --- | --- | --- |
| [`pkg/mcp`](pkg/mcp) | `[]` | Pure sans-I/O protocol constants, error types, full schema types, RFC 6570 URI templates, strict JSON codecs, JSON Schema validator + builder, pagination cursors, state/task/subscription stores, `Catalog`, `Server<H>`, `StdioFramer`, SSE `EventStore`, and `StreamableHttp<H>`. |
| [`pkg/mcp_stdio`](pkg/mcp_stdio) | `[.Stdio]` | Live newline-delimited stdio server runner (`serve` / `serve_with_max_frame`). Diagnostics write strictly to stderr; handles broken pipes cleanly. |
| [`pkg/mcp_http`](pkg/mcp_http) | `[.Net]` | Minimal-capability HTTP/1.1 + SSE server adapter on `std.sys.Net` (no external HTTP/TLS deps). Run behind a TLS-terminating reverse proxy for HTTPS. |
| [`examples/echo_server`](examples/echo_server) | `[.Stdio]` | Reference MCP server binary demonstrating tools (`outputSchema` + `structuredContent`), static & template resources, prompts, completions, logging, progress, MRTR `input_required`, and tasks. |
| [`examples/blood_dev_mcp`](examples/blood_dev_mcp) | `[.Stdio, .Fs, .Process, .Env]` | Native developer MCP server exposing `blood check`/`test`/`lint`/`map`/`show`/`guide`, all 10 `skills/`, and allowlisted offline auditors over stdio. |
| [`pkg/blood_infer`](pkg/blood_infer) | `[]` | Pure sans-I/O LLM inference engine supporting SafeTensors (`F32`, `F16`, `BF16`) and GGUF v2/v3 (`F32`, `F16`, `BF16`, `Q8_0`, `Q4_0`, `Q5_0`, `Q4_K`, `Q6_K`), 4-row tiled hardware `std.simd.i8x16.sdot` / `f16x8` / `f32x8` kernels, multi-core `std.tasks` row parallelism, broad decoder architecture support (Llama 1–4, Qwen2/3/3.5, Mistral/Mistral3, Gemma 1–4 incl. E2B PLE + shared KV + double-wide MLP + proportional RoPE, Phi-2/3, Mixtral/Qwen2-MoE/Qwen3-MoE, OLMo2, Granite, StarCoder2, InternLM2, SmolLM3, Yi, DeepSeek), SentencePiece/Gemma4 + GPT-2 byte-level BPE tokenizer, and deterministic sampler. |
| [`examples/infer_cli`](examples/infer_cli) | `[.Fs, .Stdio, .Clock, .Env, .Scheduler]` | `~680 KB` native GGUF inference CLI with streaming output, sampling flags, and `--single-thread` vs multi-core `PoolTasks` benchmarking. |

## Install

In any Blood project (`blood` `v0.0.19`+):

```sh
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp_stdio
# optional HTTP/1.1 + SSE adapter:
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp_http
```

## Quick start

```blood
let catalog = mcp.Catalog.new()
    .add_tool(
        mcp.Tool.new("echo", "Echo text")
            .with_input_schema(
                mcp.SchemaBuilder.object()
                    .string_prop("message", "Text to echo", true)
                    .no_additional_properties()
                    .build(),
            ),
    )
    .add_resource(
        mcp.Resource.new("mem://info", "info"),
        mcp.ResourceContent.text("mem://info", "hello", .Some("text/plain")),
    )
```

Implement `mcp.Handler` (delegating to `catalog.*` as shown in [`examples/echo_server/main.blood`](examples/echo_server/main.blood)), then serve over stdio or HTTP:

```blood
let config = catalog.to_config(mcp.Implementation.new("my-mcp", "0.1.0"))
let server = mcp.Server.new(config, my_handler)
mcp_stdio.serve(mut server)?
```

## `blood-dev-mcp` (Blood CLI + Skills MCP Server)

Build a single native stdio MCP server binary (`~847 KB`, zero `unsafe`, zero FFI) that exposes the Blood CLI (`blood_check`, `blood_test`, `blood_lint`, `blood_map`, `blood_show`, `blood_guide`), all 10 repository skills (`list_skills`, `read_skill`, `blood://skills`, `blood://skills/{name}`, `blood://skills/{name}/references/{file}`), and allowlisted offline auditors (`audit_blood`) plus the `review_blood` prompt:

```sh
blood build blood_dev_mcp.main --release -o ~/.local/bin/blood-dev-mcp
```

Add it to any MCP client (Claude Code, Cursor, Codex, kiln, etc.):

```json
{
  "mcpServers": {
    "blood-dev": {
      "command": "blood-dev-mcp",
      "env": {
        "BLOOD_BIN": "/path/to/blood",
        "BLOOD_DEV_SKILLS_DIR": "/path/to/awesome-bloody-skills/skills"
      }
    }
  }
}
```

## `infer_cli` (Pure-Blood GGUF LLM Runner)

Build a single `~680 KB` native binary (zero `unsafe`, zero FFI) to run real GGUF v2/v3 models (`F32`, `F16`, `BF16`, `Q8_0`, `Q4_0`, `Q5_0`, `Q4_K`, `Q6_K`) across all CPU cores via `std.tasks.PoolTasks`:

```sh
blood build infer_cli.main --release --opt 3 --lto thin -o /tmp/infer_cli
BLOOD_THREADS=6 /tmp/infer_cli --model path/to/model.gguf --prompt "Once upon a time" --max-tokens 64
```

Measured on Apple M6 (12 cores: 2 Super + 4 Performance + 6 Efficiency, CPU-only vs `llama.cpp` `237d044` built with `-DGGML_METAL=OFF -mcpu=native+dotprod+i8mm+nosve+sme`):

| Model | Arch / Size | `blood_infer` 1T | `llama.cpp` 1T | `blood_infer` 6T | `llama.cpp` 6T | `blood_infer` 12T | `llama.cpp` 12T |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `SmolLM2-135M-Q8_0` | `llama` / 136 MiB | **267.3** | 395.5 | **345.8** | 571.2 | **313.2** | 84.9 |
| `SmolLM2-135M-Q4_K_M` | `llama` / 99 MiB | **158.7** | 259.5 | **237.2** | 604.0 | **233.6** | 100.6 |
| `Qwen2.5-0.5B-Q4_0` | `qwen2` / 403 MiB | **78.1** | 131.8 | **150.2** | 264.1 | **148.0** | 54.8 |
| `Qwen3-0.6B-Q4_K_M` | `qwen3` / 373 MiB | **41.8** | 82.4 | **87.0** | 204.9 | **87.8** | 36.5 |
| `gemma-3-270m-Q8_0` | `gemma3` / 272 MiB | **139.6** | 203.5 | **238.4** | 326.1 | **220.9** | 75.5 |
| `gemma-4-E2B-Q4_0` | `gemma4` / 2.63 GiB | **15.0** | 26.1 | **39.4** | 60.3 | **40.4** | 21.9 |

*(All values are decode tokens/sec. `blood_infer` is 1.8×–3.7× faster than `llama.cpp` at default 12 threads on M6's heterogeneous cores, and reaches 42%–73% of `llama.cpp`'s optimal 6-thread P+S-core speed with zero `unsafe` and zero FFI.)*

## Verification

```sh
blood load .
blood test
blood check
blood lint
blood build echo_server.main --release -o /tmp/echo-mcp
blood build blood_dev_mcp.main --release -o /tmp/blood-dev-mcp
blood build infer_cli.main --release -o /tmp/infer_cli
```
