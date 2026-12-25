# mcp_gateway

Puts many MCP servers behind one. Your MCP client starts a single program, and the gateway starts the rest, decides which tools it may see and call, limits how often, and keeps a log.

## Use it

```sh
blood build mcp_gateway_cli.main --release -o ~/.local/bin/mcp-gateway
mcp-gateway --check gateway.json
```

Move the servers from your client's configuration to `gateway.json`:

```json
{
  "logFile": "/Users/me/mcp-calls.jsonl",
  "mcpServers": {
    "github": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-github"],
      "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "..." },
      "allow": ["get_*", "list_*", "search_*"],
      "callsPerMinute": 30
    },
    "files": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/Users/me/work"],
      "deny": ["write_file", "move_file"]
    }
  }
}
```

Then give the client only the gateway:

```json
{ "mcpServers": { "gateway": { "command": "mcp-gateway", "args": ["/Users/me/gateway.json"] } } }
```

Tools appear as `server__tool`, for example `github__search_code`.

## Settings for each server

| Field | Meaning |
| --- | --- |
| `command`, `args`, `cwd` | How to start it |
| `env` | Variables added to the gateway's own environment |
| `allow` | Tools clients may see and call. All of them if left out, none if `[]` |
| `deny` | Tools they may not, even if `allow` names them |
| `callsPerMinute` | Most calls in any 60 seconds. No limit if left out |
| `timeoutMs` | Longest a call may take. 5 minutes if left out |
| `disabled` | `true` leaves the server out |

`*` at the end of a tool name in `allow` or `deny` matches any rest. Unknown fields are errors, so a misspelled `allow` can't open everything up.

`logFile` gets one JSON line per call with the time, server, tool, outcome and duration. Arguments and results are never logged.

## Behavior

- Calls run at the same time, also to one server. A slow tool doesn't hold up others.
- Tool definitions, arguments, results and errors pass through unchanged, apart from the tool's name.
- If a server exits, its running calls fail, its tools disappear, and the others go on. It isn't started again until the gateway is.
- Timed-out and cancelled calls are cancelled at the server too.

## Limits

- Tools only. Prompts and resources aren't passed on, and servers can't use sampling, elicitation or roots.
- Only stdio servers, and only protocol revisions with an `initialize` handshake (up to `2025-11-25`).
- The policy decides which tools can be called. It doesn't look at arguments and doesn't sandbox servers, which run with your user's rights.

## As a library

`Gateway` is the routing on its own, without I/O: feed it messages and the time, and carry out the `Action`s it returns. `serve` runs it on stdin and stdout.

Add this to your `package.blood` first, since the gateway passes access on to `mcp_client`:

```blood
grants: [Grant { via: ["mcp_gateway", "mcp_client"], caps: [.Clock, .Env, .Process] }]
```

```sh
blood pkg add github:ratnam1510/awesome-bloody-skills@main --path pkg/mcp_gateway --caps Stdio,Process,Env,Clock,Fs
```
