# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in the Beforewear Python SDK, or any
authentication, authorization, or API issue affecting `mcp.beforewear.com` or
`beforewear.com`, **please do not open a public GitHub issue.**

Instead, report it privately via one of:

1. **GitHub Private Vulnerability Reporting** on this repository (Security → Advisories → Report a vulnerability), or
2. Email **security@beforewear.com** with a clear description and reproduction steps.

We will acknowledge receipt within 3 business days and coordinate a fix before
public disclosure.

## Handling Tokens Safely

- Never commit Personal Access Tokens (`vbl_pat_...`) or OAuth tokens to source control.
- Pass tokens via environment variables or a secret manager rather than hardcoding them in scripts.
- Revoke compromised tokens immediately in [Beforewear Studio](https://beforewear.com) under **Connect**.
