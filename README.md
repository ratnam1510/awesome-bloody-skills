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
| [`pkg/mcp_client`](pkg/mcp_client) | `[.Process, .Env, .Clock]` | Client for stdio servers: starts one as a child process, lists its tools and calls them. |
| [`pkg/mcp_gateway`](pkg/mcp_gateway) | `[.Stdio, .Process, .Env, .Clock, .Fs]` | Many MCP servers behind one, with tool allowlists, rate limits and a call log. |
| [`examples/mcp_gateway_cli`](examples/mcp_gateway_cli) | `[.Stdio, .Process, .Env, .Clock, .Fs]` | The `mcp-gateway` program. See [its guide](pkg/mcp_gateway/README.md). |
| [`examples/echo_server`](examples/echo_server) | `[.Stdio]` | Reference MCP server binary demonstrating tools (`outputSchema` + `structuredContent`), static & template resources, prompts, completions, logging, progress, MRTR `input_required`, and tasks. |
| [`examples/blood_dev_mcp`](examples/blood_dev_mcp) | `[.Stdio, .Fs, .Process, .Env]` | Native developer MCP server exposing `blood check`/`test`/`lint`/`map`/`show`/`guide`, all 10 `skills/`, and allowlisted offline auditors over stdio. |

## Install

In any Blood project (`blood` `v0.0.19`+):

```sh
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp_stdio
# optional HTTP/1.1 + SSE adapter:
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp_http
# optional client and gateway:
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp_client --caps .Process,.Env,.Clock
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp_gateway --caps .Stdio,.Process,.Env,.Clock,.Fs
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

## Calling a server

```blood
provide { std.sys.SystemProcess, std.sys.SystemEnv, std.sys.Clock.Live } {
    let cmd = mcp_client.server_command("my-mcp-server", [], "", [])
    let client = mcp_client.Client.connect(cmd, mcp.Implementation.new("my-app", "0.1.0"))?
    defer mcp_client.Client.close(move client)
    let tools = client.list_tools()?
    let result = client.call_tool("echo", "{\"message\":\"hi\"}")?
}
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

## Verification

```sh
blood load .
blood test
blood check
blood lint
blood build echo_server.main --release -o /tmp/echo-mcp
blood build mcp_gateway_cli.main --release -o /tmp/mcp-gateway
blood build blood_dev_mcp.main --release -o /tmp/blood-dev-mcp
```
