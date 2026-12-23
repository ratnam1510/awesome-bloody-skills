---
name: blood-mcp
description: Use when building, extending, debugging, or testing Model Context Protocol (MCP) servers in Blood using this repository's pure-Blood SDK (pkg/mcp, pkg/mcp_stdio, pkg/mcp_http), covering tools, JSON Schema validation, resources/templates, prompts, completions, logging, progress, MRTR input_required, async tasks, stdio framing, and Streamable HTTP.
license: MIT
metadata:
  target-language: blood
  blood-snapshot: v0.0.19
  sdk-packages: pkg/mcp, pkg/mcp_stdio, pkg/mcp_http
---

# Building MCP Servers in Blood

Build pure-Blood, zero-`unsafe`, zero-FFI **Model Context Protocol (MCP)** servers with strict capability isolation using the workspace packages:

| Package | Capabilities | Use |
| --- | --- | --- |
| `pkg/mcp` | `[]` | Sans-I/O protocol constants, error types, schema types, RFC 6570 URI templates, strict JSON codecs, JSON Schema validator + `SchemaBuilder`, pagination, `TaskStore`, `Subscriptions`, `ServerState`, `Catalog`, `Server<H>`, `StdioFramer`, SSE `EventStore`, `StreamableHttp<H>`. |
| `pkg/mcp_stdio` | `[.Stdio]` | Live newline-delimited stdio runner (`serve`, `serve_with_max_frame`). Diagnostics write strictly to stderr; handles broken pipes cleanly. |
| `pkg/mcp_http` | `[.Net]` | Minimal HTTP/1.1 + SSE adapter on `std.sys.Net` (`parse_http_request`, `parse_http_request_with_max`, `encode_http_response`, `encode_http_error_json`, `serve_tcp`, `handle_connection`). Single-connection sequential accept loop; run behind a TLS-terminating reverse proxy for HTTPS or concurrent SSE streams. |

## Core Design Rules (Blood `v0.0.19`)

1. **Keep domain logic capability-free**: `pkg/mcp` has `caps: []`. Keep `Handler` implementations pure whenever possible and isolate `.Stdio` / `.Net` at the binary root (`provide { std.sys.SystemStdio } { ... }`).
2. **Data-oriented catalogs (no stored closures)**: Blood closures are second-class and cannot live in structs. Declare tools, resources, templates, prompts, and completion candidates as data in `mcp.Catalog`, then dispatch inside `impl mcp.Handler for MyHandler`.
3. **Validate tool arguments explicitly**: Call `h.catalog.validate_tool_call(params)?` (or `mcp.validate_json_schema(schema, params.arguments_json)?`) before parsing `arguments_json`. Note:
   - Unknown JSON Schema `type` names fail validation.
   - `minLength` / `maxLength` count Unicode code points, not UTF-8 bytes.
   - Prefer `SchemaBuilder.build_checked()?` when passing dynamic `raw_prop` JSON.
4. **Protocol eras**:
   - **Stateless `2026-07-28`**: `server/discover`, self-describing `params._meta` (`io.modelcontextprotocol/protocolVersion`, `clientCapabilities`, `logLevel`), `Mcp-Method`/`Mcp-Name` routing headers, `subscriptions/listen`, MRTR `input_required` (`requestState`/`inputResponses`), and tasks (`tasks/get`, `tasks/update`, `tasks/cancel`).
   - **Stateful `2024-11-05`–`2025-11-25`**: `initialize`/`notifications/initialized`, `ping`, `logging/setLevel`, `resources/subscribe`/`unsubscribe`, `tasks/list`, `tasks/result`, `Mcp-Session-Id`, `Last-Event-ID` SSE replay, and server→client `roots/list`, `sampling/createMessage`, `elicitation/create`.
   - Under `enforce_initialize: true`, only `ProtocolEra.Stateless` (`2026-07-28`) bypasses `initialize`, `notifications/initialized` requires `.Initializing`, and `initialize` negotiates from `ServerConfig.supported_versions`.
5. **Client responses & server→client requests**:
   - Queue requests with `st.queue_roots_list_request()`, `st.queue_sampling_request(...)`, or `st.queue_elicitation_request(...)` after checking `ctx.client_capabilities`.
   - `Server.handle_bytes` automatically routes incoming JSON-RPC responses (both `result` and `error`) to `st.complete_server_request(resp.id)` and `Handler.on_client_response(mut st, response_json)` without emitting a reply.
6. **HTTP transport invariants**:
   - `StreamableHttp` only mints `Mcp-Session-Id` when `initialize` returns a JSON-RPC `result` (not an `error`).
   - Outbound notifications from notification-only `202` and non-SSE `200 application/json` `POST`s are buffered in `pending_sse` and drained on the next `GET` SSE stream.
   - When `enable_cors: true`, CORS headers are applied to `OPTIONS`, `POST`, `GET`, `DELETE`, and error responses (`Access-Control-Allow-Origin`, `Vary: Origin`, `Access-Control-Expose-Headers`).
   - `SessionStore.create()` emits sequential IDs for tests/sans-I/O use; production hosts should register CSPRNG IDs via `SessionStore.create_with_id`.
   - `StreamableHttp` shares one `Server<H>` state across sessions — note or isolate per session if building a multi-tenant HTTP server.
7. **Blood syntax hygiene**: Omit trailing `;` on `const` declarations, annotate non-owning slice bindings (`let line_bytes: [u8] = ...`), clone borrowed `for` elements when storing them (`msg.clone()`), and escape dynamic error strings with `std.json.Writer`.

## Minimal Server Pattern

Reference implementation: `examples/echo_server/main.blood` (tools with `outputSchema` + `structuredContent`, logging + `progressToken` notifications, MRTR `input_required`, async tasks, static & URI-template resources, prompts, completions).

```blood
namespace my_mcp

priv struct MyHandler {
    priv catalog: mcp.Catalog,
}

impl mcp.Handler for MyHandler {
    fn list_tools(
        mut h: MyHandler,
        mut st: mcp.ServerState,
        ctx: mcp.RequestContext,
        cursor: Option<str>,
    ) -> mcp.Page<mcp.Tool> fails { mcp.Error } {
        h.catalog.list_tools(cursor, st.config.page_size)?
    }

    fn call_tool(
        mut h: MyHandler,
        mut st: mcp.ServerState,
        ctx: mcp.RequestContext,
        params: mcp.CallToolParams,
    ) -> mcp.CallOutcome fails { mcp.Error } {
        let _ = h.catalog.validate_tool_call(params)?
        if params.name == "ping_msg" {
            let doc = std.json.Doc.parse(params.arguments_json) catch {
                std.json.Bad { .. } => fail mcp.Error.invalid_params("arguments must be valid JSON"),
            }
            let msg = match doc.root().get("message") {
                .Some(v) => v.as_str() ?? "",
                .None => "",
            }
            st.queue_log(ctx.effective_log_level, .Info, .Some("ping_msg"), "\"ok\"")
            return mcp.CallOutcome.text(msg)
        }
        fail mcp.Error.invalid_params("unknown tool: ${params.name}")
    }
}

pub fn build_server() -> mcp.Server<MyHandler> {
    let catalog = mcp.Catalog.new().add_tool(
        mcp.Tool.new("ping_msg", "Echo a short message").with_input_schema(
            mcp.SchemaBuilder.object()
                .string_prop("message", "Text to return", true)
                .no_additional_properties()
                .build(),
        ),
    )
    let config = catalog.to_config(mcp.Implementation.new("my-mcp", "0.1.0"))
    mcp.Server.new(config, MyHandler { catalog })
}

pub fn main() -> u8 {
    provide { std.sys.SystemStdio } {
        let srv = build_server()
        try {
            mcp_stdio.serve(mut srv)?
            0u8
        } catch {
            std.sys.IoError { .. } => 1u8,
        }
    }
}
```

## Verification Checklist

Run after any change to an MCP server or SDK package:

```sh
blood check
blood test
blood lint
python3 skills/migrating-to-blood/scripts/check_migration.py pkg/ examples/
```

For stdio servers, also build and smoke-test over a pipe:

- `server/discover` and `initialize`
- `tools/list` and `tools/call` (verifying `structuredContent`, `notifications/message`, `notifications/progress`)
- MRTR `input_required` and continuation with `requestState` + `inputResponses`
- `tasks/get` and `tasks/cancel` (verifying `lastUpdatedAt` is preserved, not overwritten with `"cancelled"`)
- Deterministic stdio unit test using `std.sys.Stdio.Capture` (see `pkg/mcp_stdio/mcp_stdio_tests.blood`)

For HTTP servers, verify `POST` (SSE + JSON + notification-only `202`), `GET` (`Last-Event-ID` replay + buffered notifications), `DELETE`, `OPTIONS` CORS headers, failed `initialize` (no session minted), oversized `Content-Length` (`413`), and `Transfer-Encoding: chunked` (`501`).
