# Deployment runbook

Target: Ubuntu 24.04 on the Contabo VPS.

The MCP gateway is independent of the ACP relay. Do not edit the relay's source, systemd unit, or Nginx virtual host when deploying this project.

## Production layout

- Repository checkout: `/opt/acp-mcp`
- Virtual environment: `/opt/acp-mcp/.venv`
- Service user: `acpadmin`
- Local listener: `127.0.0.1:8765`
- Public endpoint: `https://mcp.arclabs.co.za/mcp`
- Upstream relay: `https://relay.arclabs.co.za`

## Deployment sequence

After the production server implementation and tests have been committed:

1. Fetch the intended Git revision.
2. Install pinned requirements into the service virtual environment.
3. Run syntax checks and automated tests.
4. Restart only `acp-mcp.service`.
5. Check systemd status and logs.
6. Run the MCP client integration test against the local listener.
7. Verify the public HTTPS endpoint through Nginx.

Do not deploy an unreviewed revision directly to production.

## Operational checks

```bash
sudo systemctl status acp-mcp --no-pager -l
sudo journalctl -u acp-mcp -n 60 --no-pager
sudo ss -ltnp | grep 8765
curl -i https://mcp.arclabs.co.za/mcp
```

A plain HTTP GET to an MCP endpoint is not a complete protocol test. Use the repository's MCP client integration test to verify initialization and tool calls.

## Rollback

Before deploying, record the currently deployed Git commit. If the new revision fails validation, restore the previous known-good revision and restart only the MCP service. Never alter the ACP relay as part of an MCP rollback.
