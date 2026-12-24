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
| [`pkg/blood_infer`](pkg/blood_infer) | `[]` | Pure sans-I/O LLM inference engine supporting SafeTensors (`F32`, `F16`, `BF16`) and GGUF v2/v3 (`F32`, `F16`, `BF16`, `Q8_0`, `Q4_0`, `Q5_0`, `Q4_K`, `Q6_K`), hardware `std.simd.i8x16.sdot` / `f16x8` / `f32x8` kernels, multi-core `std.tasks` row parallelism, broad decoder architecture support (Llama, Qwen2/3, Mistral/Mistral3, Gemma/Gemma2/Gemma3, Phi-2/3, Mixtral/Qwen2-MoE/Qwen3-MoE, OLMo2, Granite, StarCoder2, InternLM2, SmolLM3, Yi, DeepSeek), SentencePiece + GPT-2 byte-level BPE tokenizer, and deterministic sampler. |
| [`examples/infer_cli`](examples/infer_cli) | `[.Fs, .Stdio, .Clock, .Env, .Scheduler]` | `~668 KB` native GGUF inference CLI with streaming output, sampling flags, and `--single-thread` vs multi-core `PoolTasks` benchmarking. |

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

Build a single `~668 KB` native binary (zero `unsafe`, zero FFI) to run real GGUF v2/v3 models (`F32`, `F16`, `BF16`, `Q8_0`, `Q4_0`, `Q5_0`, `Q4_K`, `Q6_K`) across all CPU cores via `std.tasks.PoolTasks`:

```sh
blood build infer_cli.main --release -o /tmp/infer_cli
/tmp/infer_cli --model path/to/model.gguf --prompt "Once upon a time" --max-tokens 64
```

Measured on Apple M6 (12 cores, `--release`, hardware `std.simd.i8x16.sdot` + fused `Q/K/V` + fused `gate/up/GLU`):
- `SmolLM2-135M-Instruct-Q8_0.gguf` (`llama`, 144 MB): **`272.6 tok/s`** (**39.3 GB/s** effective, `3.9 ms` parse)
- `SmolLM2-135M-Instruct-Q4_K_M.gguf` (`llama`, 105 MB, `Q5_0`/`Q4_K`/`Q6_K`/`Q8_0`): **`108.6 tok/s`** (`6.0 ms` parse)
- `Qwen2.5-0.5B-Instruct-Q4_0.gguf` (`qwen2`, 428 MB, QKV bias, 151k vocab): **`122.5 tok/s`** (**52.4 GB/s** effective, `13.3 ms` parse)
- `Qwen3-0.6B-Q4_K_M.gguf` (`qwen3`, 396 MB, `Q4_K`/`Q6_K`, `head_dim=128`, QK-norm, 151k vocab): **`63.2 tok/s`** (**25.0 GB/s** effective, `15.0 ms` parse)
- `gemma-3-270m-it-Q8_0.gguf` (`gemma3`, 291 MB, `head_dim=256`, QK-norm, GeGLU, pre/post norms, 5:1 SWA, `rope_theta_swa=10k`, 262k vocab): **`211.1 tok/s`** (**61.4 GB/s** effective, `15.4 ms` parse)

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
