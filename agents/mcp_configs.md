# Connecting AI Assistants & Coding Agents to Beforewear MCP

Beforewear runs **one shared protocol** across Beforewear Studio, the Python SDK (`pip install beforewear`), and the hosted MCP server (`https://mcp.beforewear.com/`).

## 1. Zero-Account Open Garment Door (Free — No Token Required)

Connect any MCP host to `https://mcp.beforewear.com/` to immediately call `garment.find`, `garment.look`, and `garment.reference`:

### Claude Code
```bash
claude mcp add --transport http beforewear https://mcp.beforewear.com/
```

### Codex CLI
```bash
codex mcp add beforewear --url https://mcp.beforewear.com/
```

### Cursor / Windsurf / Generic `mcp.json`
```json
{
  "mcpServers": {
    "beforewear": {
      "url": "https://mcp.beforewear.com/"
    }
  }
}
```

Try asking your assistant immediately:
> *"Find me a heavyweight black hoodie on Beforewear, show it front and back on a man, and give me a reference prompt block I can pass to an image model."*

---

## 2. Authenticated Full Studio Access (Custom Logos, Designs, Mockups, Print ZIPs, Builds)

Connect to `https://mcp.beforewear.com/mcp/` for interactive OAuth sign-in, or pass a Personal Access Token (`vbl_pat_...` from Studio → Connect) via `Authorization: Bearer` (replace `<YOUR_BEFOREWEAR_TOKEN>` using your client's secret or environment-variable syntax, and never commit tokens into version control):

```json
{
  "mcpServers": {
    "beforewear-studio": {
      "url": "https://mcp.beforewear.com/mcp/",
      "headers": {
        "Authorization": "Bearer <YOUR_BEFOREWEAR_TOKEN>"
      }
    }
  }
}
```

Once connected, agents can create designs, place local/HTTPS logos, render on-model photos, export 150 dpi piece print files, inspect fabric drape physics, and request parametric custom garment builds.
